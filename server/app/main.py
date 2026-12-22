"""FastAPI app: ``uvicorn server.app.main:app``."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from server.app import entitlements
from server.app.config import Settings
from server.app.db import init_db, make_engine, make_session_factory
from server.app.deps import ProRequired
from server.app.http_guards import (
    BodySizeLimitMiddleware,
    SecurityHeadersMiddleware,
    install_log_redaction,
)
from server.app.ratelimit import RateLimitMiddleware, SlidingWindowLimiter
from server.app.routes import account, admin, misc, sessions
from server.app.security import TokenSigner
from server.app.storage import LocalStorage
from server.app.webapp import mount_web_app, resolve_web_dist
from server.app.worker import Worker

API_PREFIX = "/api/v1"

log = logging.getLogger("allnet")


def _validation_message(exc: RequestValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path")]
        msg = err.get("msg", "invalid value")
        parts.append(f"{'.'.join(loc)}: {msg}" if loc else msg)
    return "; ".join(parts) or "Invalid request."


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate()  # refuses unsafe production settings (ConfigError)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    install_log_redaction()
    if settings.is_production and not settings.admin_token:
        log.info("ADMIN_TOKEN is not set: /api/v1/admin/stats is disabled")
    if settings.is_production and not settings.public_base_url:
        log.warning("PUBLIC_BASE_URL is not set: behind an HTTPS proxy or tunnel, media links will be http://")
    entitlements.configure(settings.beta_all_pro)

    engine = make_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)
    storage = LocalStorage(settings.storage_dir)
    worker = Worker(settings, session_factory, storage)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.worker_inline:
            # This process is the only worker: claims left in the DB belong to
            # a process that died (restart, OOM). Re-queue them now; a job that
            # keeps killing the worker is failed after MAX_JOB_ATTEMPTS.
            worker.release_stale_claims(all_claims=True)
            worker.remove_dead_jobs(all_jobs=True)
            worker.start_thread()
        try:
            yield
        finally:
            worker.stop()

    docs = settings.docs_enabled
    app = FastAPI(
        title="All Net AI beta API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.storage = storage
    signer = TokenSigner(settings.secret_key, settings.auth_token_ttl_s, settings.media_token_ttl_s)
    app.state.signer = signer
    app.state.worker = worker
    app.state.limiter = SlidingWindowLimiter()

    # Middleware: the last added runs first. Order (outer -> inner):
    # CORS -> security headers -> body size guard -> rate limit -> routes, so
    # 413/429 answers still get CORS and security headers.
    app.add_middleware(
        RateLimitMiddleware, settings=settings, limiter=app.state.limiter, signer=signer
    )
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_json_bytes=settings.max_json_body_bytes,
        max_upload_bytes=settings.max_upload_bytes,
    )
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)
    if settings.cors_origins:
        allow_all = "*" in settings.cors_origins
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"] if allow_all else settings.cors_origins,
            # Bearer tokens, not cookies: credentials mode is never needed.
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Accept"],
            expose_headers=["Retry-After"],
            max_age=600,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _on_http_error(_request: Request, exc: StarletteHTTPException):
        content = {"detail": exc.detail}
        code = getattr(exc, "code", None)
        if code:
            content["code"] = code
            content.update(getattr(exc, "extra", None) or {})
        return JSONResponse(status_code=exc.status_code, content=content, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _on_validation(_request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": _validation_message(exc)})

    @app.exception_handler(ProRequired)
    async def _on_pro_required(_request: Request, exc: ProRequired):
        return JSONResponse(
            status_code=403,
            content={"detail": exc.detail, "code": "pro_required", "feature": exc.feature},
        )

    for router in (misc.router, account.router, sessions.router, admin.router):
        app.include_router(router, prefix=API_PREFIX)

    @app.get("/health", include_in_schema=False)
    def root_health():
        return {"status": "ok"}

    # Last: the web app's catch-all must not shadow API, /health or /docs routes.
    web_root = resolve_web_dist(settings.web_dist_dir)
    if web_root is not None:
        mount_web_app(app, web_root)

    return app


def __getattr__(name: str):
    # ``server.app.main:app`` is built on first access so importing this module
    # (e.g. in tests) does not create the default database.
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
