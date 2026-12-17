"""Serve the Expo web export (the PWA) from the API container, same origin.

Enabled when ``WEB_DIST_DIR`` points at a directory with an ``index.html``
(``npx expo export -p web`` output). Routes are registered after the API, so
``/api/*``, ``/health`` and ``/docs`` keep their handlers; everything else is
a file from the export or, for app routes like ``/session/<id>/hoop``, the SPA
shell ``index.html``.

Headers: the app pages get ``WEB_CSP`` (the API and media keep the strict
``API_CSP`` from ``http_guards``). Content-hashed bundles under
``/_expo/static`` and ``/assets`` are cached for a year; ``index.html`` and the
manifest are revalidated on every load so a deploy takes effect at once.
"""

from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response

log = logging.getLogger("allnet.web")

# The export has no inline scripts (checked by tests and in server/README.md);
# react-native-web injects <style> elements at runtime, hence 'unsafe-inline'
# for styles only. blob: is for the picked video's object URL.
WEB_CSP = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
    "font-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'none'"
)
# The record button opens the phone camera through <input capture>; allow the
# camera for this origin only (the API keeps camera=()).
WEB_PERMISSIONS = "camera=(self), microphone=(self), geolocation=()"

IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "no-cache"
SHORT = "public, max-age=3600"

HASHED_PREFIXES = ("_expo/static/", "assets/")
NO_FALLBACK_PREFIXES = ("api/", "_expo/", "assets/", "icons/")

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/ttf", ".ttf")


def _headers(cache: str) -> dict:
    return {
        "cache-control": cache,
        "content-security-policy": WEB_CSP,
        "permissions-policy": WEB_PERMISSIONS,
    }


def _cache_for(rel: str) -> str:
    if rel.startswith(HASHED_PREFIXES):
        return IMMUTABLE
    if rel in ("index.html", "manifest.json", "metadata.json") or rel.endswith(".html"):
        return REVALIDATE
    return SHORT


def resolve_web_dist(path: Optional[str]) -> Optional[Path]:
    if not path:
        return None
    root = Path(path).expanduser().resolve()
    if not (root / "index.html").is_file():
        log.warning("WEB_DIST_DIR=%s has no index.html: the web app is not served", path)
        return None
    return root


def mount_web_app(app: FastAPI, root: Path) -> None:
    index = root / "index.html"

    def _serve(rel: str, method: str = "GET"):
        if rel == "api" or rel.startswith("api/"):
            # Unknown API path (any method): the API's JSON 404, never the app shell.
            raise HTTPException(status_code=404, detail="Not Found")
        if method not in ("GET", "HEAD"):
            raise HTTPException(status_code=405, detail="Method Not Allowed")
        requested = rel
        if rel == "" or rel.endswith("/"):
            rel = rel + "index.html"
        candidate = (root / rel).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            raise HTTPException(status_code=404, detail="Not Found")
        if candidate.is_file():
            media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
            return FileResponse(candidate, media_type=media_type, headers=_headers(_cache_for(rel)))
        # Missing bundles, icons and API paths are real 404s (JSON): serving
        # index.html there would hide the error behind a MIME-type failure.
        last = requested.rstrip("/").rsplit("/", 1)[-1]
        if requested.startswith(NO_FALLBACK_PREFIXES) or "." in last:
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(index, media_type="text/html", headers=_headers(REVALIDATE))

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def web_index():
        return _serve("")

    # All methods, so a POST to an unknown /api path is still a JSON 404 rather
    # than a 405 from this GET-only route.
    @app.api_route(
        "/{path:path}",
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def web_files(path: str, request: Request) -> Response:
        return _serve(path, request.method)

    log.info("serving the web app from %s", root)
