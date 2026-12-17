"""FastAPI app: ``uvicorn server.app.main:app``."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from server.app import entitlements
from server.app.config import Settings
from server.app.db import init_db, make_engine, make_session_factory
from server.app.deps import ProRequired
from server.app.routes import account, misc, sessions
from server.app.security import TokenSigner
from server.app.storage import LocalStorage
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
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    entitlements.configure(settings.beta_all_pro)

    engine = make_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)
    storage = LocalStorage(settings.storage_dir)
    worker = Worker(settings, session_factory, storage)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.worker_inline:
            worker.release_stale_claims()
            worker.start_thread()
        try:
            yield
        finally:
            worker.stop()

    app = FastAPI(title="All Net AI beta API", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.storage = storage
    app.state.signer = TokenSigner(
        settings.secret_key, settings.auth_token_ttl_s, settings.media_token_ttl_s
    )
    app.state.worker = worker

    allow_all = settings.cors_origins == ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=not allow_all,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def _on_validation(_request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": _validation_message(exc)})

    @app.exception_handler(ProRequired)
    async def _on_pro_required(_request: Request, exc: ProRequired):
        return JSONResponse(
            status_code=403,
            content={"detail": exc.detail, "code": "pro_required", "feature": exc.feature},
        )

    for router in (misc.router, account.router, sessions.router):
        app.include_router(router, prefix=API_PREFIX)

    @app.get("/health", include_in_schema=False)
    def root_health():
        return {"status": "ok"}

    return app


def __getattr__(name: str):
    # ``server.app.main:app`` is built on first access so importing this module
    # (e.g. in tests) does not create the default database.
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
