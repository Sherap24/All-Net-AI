"""ASGI guards: request body size limit, security headers, log redaction."""

from __future__ import annotations

import json
import logging
import re
from fastapi import HTTPException

UPLOAD_PATH = "/api/v1/sessions"
UPLOAD_OVERHEAD = 1024 * 1024  # multipart boundaries + form fields


class BodyTooLarge(HTTPException):
    def __init__(self, detail: str = "Request body is too large."):
        super().__init__(status_code=413, detail=detail)
        self.code = "body_too_large"


def _json_response(status: int, payload: dict):
    body = json.dumps(payload).encode()
    return (
        {"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"connection", b"close"),
        ]},
        {"type": "http.response.body", "body": body},
    )


class BodySizeLimitMiddleware:
    """Refuse bodies over the limit, by Content-Length up front and by counting
    the bytes actually received (chunked bodies and lying headers).

    The video upload route gets ``max_upload_bytes`` (+1 MB for the multipart
    envelope); everything else gets ``max_json_bytes``.
    """

    def __init__(self, app, max_json_bytes: int, max_upload_bytes: int):
        self.app = app
        self.max_json = int(max_json_bytes)
        self.max_upload = int(max_upload_bytes) + UPLOAD_OVERHEAD

    def limit_for(self, scope) -> int:
        if scope.get("method") == "POST" and scope.get("path", "").rstrip("/") == UPLOAD_PATH:
            return self.max_upload
        return self.max_json

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope)
        too_big = "Request body is too large."
        if limit == self.max_upload:
            too_big = f"Video is larger than the {(limit - UPLOAD_OVERHEAD) // (1024 * 1024)} MB upload limit."
        for name, value in scope.get("headers") or []:
            if name.lower() == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = -1
                if declared > limit:
                    start, body = _json_response(413, {"detail": too_big, "code": "upload_too_large"
                                                       if limit == self.max_upload else "body_too_large"})
                    await send(start)
                    await send(body)
                    return
        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge(too_big)
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except BodyTooLarge as exc:
            if started:
                raise
            start, body = _json_response(413, {"detail": exc.detail, "code": "upload_too_large"
                                               if limit == self.max_upload else "body_too_large"})
            await send(start)
            await send(body)


API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox"


class SecurityHeadersMiddleware:
    """Headers for a JSON + media API. ``/docs`` (when enabled) keeps a CSP that
    lets Swagger UI load from its CDN."""

    def __init__(self, app, hsts: bool = False, docs_paths=("/docs", "/redoc", "/openapi.json")):
        self.app = app
        self.hsts = hsts
        self.docs_paths = tuple(docs_paths)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        is_docs = path.startswith(self.docs_paths)
        is_media = path.startswith("/api/v1/media/")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                present = {k.lower() for k, _ in headers}

                def add(name: bytes, value: bytes):
                    if name not in present:
                        headers.append((name, value))

                add(b"x-content-type-options", b"nosniff")
                add(b"referrer-policy", b"no-referrer")
                add(b"x-frame-options", b"DENY")
                add(b"permissions-policy", b"camera=(), microphone=(), geolocation=()")
                add(b"cross-origin-opener-policy", b"same-origin")
                if not is_docs:
                    add(b"content-security-policy", API_CSP.encode())
                if not is_media and not is_docs:
                    # JSON may carry tokens and personal data: never cache it.
                    add(b"cache-control", b"no-store")
                if self.hsts:
                    add(b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                message = dict(message)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


_SECRET_QUERY = re.compile(r"([?&](?:t|token|access_token)=)[^&\s\"]+", re.IGNORECASE)


def redact(text: str) -> str:
    return _SECRET_QUERY.sub(r"\1[redacted]", text)


class RedactSecretsFilter(logging.Filter):
    """Strip ``?t=<media token>`` (and similar) from log lines, e.g. uvicorn's access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and record.args:
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.msg, str):
            record.msg = redact(record.msg)
        return True


def install_log_redaction(names=("uvicorn.access", "uvicorn.error", "allnet")) -> None:
    for name in names:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactSecretsFilter) for f in logger.filters):
            logger.addFilter(RedactSecretsFilter())

