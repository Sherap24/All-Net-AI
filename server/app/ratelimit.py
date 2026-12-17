"""In-process rate limiting (no Redis): a thread-safe sliding-window log.

One API process serves the beta, so limits live in memory and reset on
restart. Requests are keyed by user id when the bearer (or media) token is
valid, otherwise by client IP. ``X-Forwarded-For`` / ``CF-Connecting-IP`` are
honoured only with ``TRUST_PROXY_HEADERS=true`` (behind Caddy or a Cloudflare
tunnel); otherwise anybody could pick their own bucket.

Limits (``count/window``, see ``config.parse_rate``):

* ``signup``  per IP                       (``RATE_LIMIT_SIGNUP``, 5/hour)
* ``login``   per IP and per email         (``RATE_LIMIT_LOGIN``, 10/15min; failed attempts per email)
* ``events``  ``POST /events`` per user    (``RATE_LIMIT_EVENTS``, 60/min)
* ``media``   ``/media/...`` per user      (``RATE_LIMIT_MEDIA``, 300/min)
* ``api``     every other ``/api/v1`` call (``RATE_LIMIT_API``, 120/min)
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections import deque
from typing import Deque, Dict, Optional, Tuple

from server.app.config import Settings, parse_rate
from server.app.security import TokenSigner

API_PREFIX = "/api/v1"
EXEMPT_PATHS = {"/health", f"{API_PREFIX}/health"}

RATE_LIMITED_DETAIL = "Too many requests. Please wait a moment and try again."


class SlidingWindowLimiter:
    """``hit(key, limit, window)`` -> ``None`` if allowed (and counted), else seconds to wait."""

    def __init__(self, max_keys: int = 100_000, clock=time.monotonic):
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._clock = clock
        self._ops = 0

    def _prune(self, key: str, window: float, now: float) -> Deque[float]:
        q = self._hits.get(key)
        if q is None:
            q = deque()
            self._hits[key] = q
        cutoff = now - window
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def _gc(self, now: float) -> None:
        # Drop idle keys now and then so memory stays bounded under key churn.
        self._ops += 1
        if self._ops % 1000 and len(self._hits) < self._max_keys:
            return
        horizon = now - 86400
        for k in [k for k, q in self._hits.items() if not q or q[-1] < horizon]:
            del self._hits[k]
        if len(self._hits) >= self._max_keys:  # still full: forget the stalest half
            stale = sorted(self._hits, key=lambda k: self._hits[k][-1] if self._hits[k] else 0)
            for k in stale[: len(stale) // 2]:
                del self._hits[k]

    def check(self, key: str, limit: int, window: float) -> Optional[float]:
        """Like ``hit`` but does not count the request."""
        with self._lock:
            now = self._clock()
            q = self._prune(key, window, now)
            if len(q) >= limit:
                return max(0.0, q[0] + window - now)
            return None

    def hit(self, key: str, limit: int, window: float) -> Optional[float]:
        with self._lock:
            now = self._clock()
            self._gc(now)
            q = self._prune(key, window, now)
            if len(q) >= limit:
                return max(0.0, q[0] + window - now)
            q.append(now)
            return None

    def record(self, key: str, window: float) -> None:
        """Count one event without checking (e.g. a failed login)."""
        with self._lock:
            now = self._clock()
            self._prune(key, window, now).append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def retry_after_header(seconds: float) -> str:
    return str(max(1, int(math.ceil(seconds))))


def client_ip(scope_or_request, trust_proxy_headers: bool) -> str:
    """Client IP from the ASGI scope (or a Request). Proxy headers only when trusted."""
    scope = getattr(scope_or_request, "scope", scope_or_request)
    if trust_proxy_headers:
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        cf = headers.get("cf-connecting-ip", "").strip()
        if cf:
            return cf[:64]
        xff = headers.get("x-forwarded-for", "")
        if xff:
            # The right-most entry was added by our own proxy; entries to its
            # left are whatever the client sent and can be forged.
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if parts:
                return parts[-1][:64]
    client = scope.get("client")
    return (client[0] if client else "unknown")[:64]


def _bearer(headers: Dict[str, str]) -> Optional[str]:
    scheme, _, token = headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def _query_param(query_string: bytes, name: str) -> Optional[str]:
    from urllib.parse import parse_qs

    try:
        values = parse_qs(query_string.decode("latin-1"), max_num_fields=20).get(name)
    except ValueError:
        return None
    return values[0] if values else None


class Rules:
    def __init__(self, settings: Settings):
        self.signup = parse_rate(settings.rate_signup)
        self.login = parse_rate(settings.rate_login)
        self.api = parse_rate(settings.rate_api)
        self.events = parse_rate(settings.rate_events)
        self.media = parse_rate(settings.rate_media)


def classify(method: str, path: str) -> Optional[str]:
    """Bucket for a request; ``None`` = not limited here."""
    if path in EXEMPT_PATHS or not path.startswith(API_PREFIX):
        return None
    sub = path[len(API_PREFIX):]
    if sub == "/auth/signup" and method == "POST":
        return "signup"
    if sub == "/auth/login":
        return None  # limited in the route (needs the email from the body)
    if sub.startswith("/media/"):
        return "media"
    if sub == "/events" and method == "POST":
        return "events"
    return "api"


def json_429(detail: str, retry_after: float) -> Tuple[int, list, bytes]:
    body = json.dumps({"detail": detail, "code": "rate_limited"}).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        (b"retry-after", retry_after_header(retry_after).encode()),
        (b"cache-control", b"no-store"),
    ]
    return 429, headers, body


class RateLimitMiddleware:
    """Pure ASGI middleware applying the per-bucket limits above."""

    def __init__(self, app, settings: Settings, limiter: SlidingWindowLimiter, signer: TokenSigner):
        self.app = app
        self.settings = settings
        self.limiter = limiter
        self.signer = signer
        self.rules = Rules(settings)

    def _identity(self, scope, bucket: str) -> str:
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        uid = self.signer.read_auth_token(_bearer(headers))
        if uid is None and bucket == "media":
            claims = self.signer.read_media_claims(_query_param(scope.get("query_string", b""), "t"), None)
            uid = claims[0] if claims else None
        if uid:
            return f"user:{uid}"
        return f"ip:{client_ip(scope, self.settings.trust_proxy_headers)}"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return
        bucket = classify(scope.get("method", "GET"), scope.get("path", ""))
        if bucket is None:
            await self.app(scope, receive, send)
            return
        limit, window = getattr(self.rules, bucket)
        if bucket == "signup":
            key = f"signup:ip:{client_ip(scope, self.settings.trust_proxy_headers)}"
            detail = "Too many sign-ups from this network. Please try again later."
        else:
            key = f"{bucket}:{self._identity(scope, bucket)}"
            detail = RATE_LIMITED_DETAIL
        wait = self.limiter.hit(key, limit, window)
        if wait is None:
            await self.app(scope, receive, send)
            return
        status, headers, body = json_429(detail, wait)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
