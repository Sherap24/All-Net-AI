"""All server settings, read from environment variables in one place."""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

log = logging.getLogger("allnet.config")

REPO_ROOT = Path(__file__).resolve().parents[2]


def _bool(value: Optional[str], default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _int_or_none(value: Optional[str]) -> Optional[int]:
    if value is None or value.strip() == "" or value.strip() == "0":
        return None
    return int(value)


def normalize_database_url(url: str) -> str:
    """Accept Heroku/Render style ``postgres://`` URLs and pick the psycopg 3 driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class ConfigError(RuntimeError):
    """The server refuses to start with an unsafe production configuration."""


WEAK_SECRETS = {
    "", "secret", "changeme", "change-me", "dev", "dev-only-change-me", "test-secret",
    "password", "secret-key", "your-secret-key",
}
MIN_SECRET_LEN = 32
MIN_ADMIN_TOKEN_LEN = 24


def _csv(value: Optional[str]) -> Optional[List[str]]:
    if value is None:
        return None
    return [v.strip() for v in value.split(",") if v.strip()]


_UNITS = {
    "s": 1, "sec": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hour": 3600, "hours": 3600,
    "d": 86400, "day": 86400, "days": 86400,
}


def parse_rate(spec: str) -> Tuple[int, float]:
    """``"10/15min"`` -> ``(10, 900.0)``. ``"5/hour"``, ``"120/min"``, ``"3/30s"`` also work."""
    import re

    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d*\.?\d*)\s*([a-z]+)\s*", (spec or "").lower())
    if not m or m.group(3) not in _UNITS:
        raise ValueError(f"invalid rate limit {spec!r}; use e.g. 10/15min, 5/hour, 120/min")
    count = int(m.group(1))
    mult = float(m.group(2)) if m.group(2) else 1.0
    window = mult * _UNITS[m.group(3)]
    if count <= 0 or window <= 0:
        raise ValueError(f"invalid rate limit {spec!r}")
    return count, window


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./data/allnet.db"
    storage_dir: Path = Path("./data/storage")
    max_upload_mb: int = 500
    beta_all_pro: bool = True
    secret_key: str = ""
    cors_origins: List[str] = field(default_factory=lambda: ["*"])
    worker_inline: bool = True
    max_frames: Optional[int] = None
    trial_days: int = 0
    auth_token_ttl_s: int = 30 * 24 * 3600
    media_token_ttl_s: int = 2 * 3600
    worker_poll_s: float = 1.0
    job_stale_s: int = 15 * 60
    public_base_url: Optional[str] = None
    yolo_model_path: Optional[str] = None
    # Built Expo web export (``npx expo export -p web``) served at "/" (same origin as the API).
    web_dist_dir: Optional[str] = None

    # --- deployment / security ---------------------------------------------
    env: str = "development"  # ENV: development | production
    enable_docs: Optional[bool] = None  # None: docs only outside production
    admin_token: Optional[str] = None
    trust_proxy_headers: bool = False
    max_json_body_kb: int = 64

    # --- rate limits ("count/window"; see parse_rate) -------------------------
    rate_limit_enabled: bool = True
    rate_signup: str = "5/hour"
    rate_login: str = "10/15min"
    rate_api: str = "120/min"
    rate_events: str = "60/min"
    rate_media: str = "300/min"

    # --- compute protection -------------------------------------------------
    max_queue: int = 10  # global: uploaded + queued + processing
    job_timeout_s: int = 30 * 60
    max_job_attempts: int = 2
    abandoned_upload_h: float = 24.0
    max_video_pixels: int = 3840 * 2160
    # Plan quota overrides from env: {"free": {"uploads_per_day": 5}, ...}
    quota_overrides: Dict[str, Dict[str, float]] = field(default_factory=dict)
    beta_quota_plan: str = "free"  # quotas for users who are Pro only via BETA_ALL_PRO

    @property
    def is_production(self) -> bool:
        return self.env.strip().lower() in ("production", "prod")

    @property
    def docs_enabled(self) -> bool:
        if self.enable_docs is not None:
            return bool(self.enable_docs)
        return not self.is_production

    def validate(self) -> None:
        """Raise ``ConfigError`` for settings that are unsafe in production."""
        for spec in (self.rate_signup, self.rate_login, self.rate_api, self.rate_events, self.rate_media):
            try:
                parse_rate(spec)
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
        if not self.is_production:
            return
        secret = self.secret_key or ""
        if (
            secret.strip().lower() in WEAK_SECRETS
            or len(secret) < MIN_SECRET_LEN
            or len(set(secret)) < 10
        ):
            raise ConfigError(
                "ENV=production needs a strong SECRET_KEY (at least 32 random characters, "
                "e.g. `openssl rand -hex 32`). Refusing to start."
            )
        if "*" in self.cors_origins:
            raise ConfigError(
                "ALLOWED_ORIGINS='*' is not allowed in production. List the web origins "
                "that may call the API (the native app needs none)."
            )
        if self.admin_token is not None and len(self.admin_token) < MIN_ADMIN_TOKEN_LEN:
            raise ConfigError(f"ADMIN_TOKEN must be at least {MIN_ADMIN_TOKEN_LEN} characters.")

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        env = os.environ
        app_env = (env.get("ENV") or env.get("APP_ENV") or "development").strip().lower()
        production = app_env in ("production", "prod")
        secret = env.get("SECRET_KEY", "")
        if not secret and not production:
            secret = secrets.token_urlsafe(48)
            log.warning(
                "SECRET_KEY is not set: using a random key, so every login token "
                "stops working when the server restarts. Set SECRET_KEY in production."
            )
        origins = _csv(env.get("ALLOWED_ORIGINS"))
        if origins is None:
            origins = _csv(env.get("CORS_ORIGINS"))  # older name
        if origins is None:
            origins = [] if production else ["*"]
        docs = env.get("ENABLE_DOCS")
        settings = cls(
            database_url=normalize_database_url(
                env.get("DATABASE_URL", "sqlite:///./data/allnet.db")
            ),
            storage_dir=Path(env.get("STORAGE_DIR", "./data/storage")),
            max_upload_mb=int(env.get("MAX_UPLOAD_MB", "500")),
            beta_all_pro=_bool(env.get("BETA_ALL_PRO"), True),
            secret_key=secret,
            cors_origins=origins,
            worker_inline=_bool(env.get("WORKER_INLINE"), True),
            max_frames=_int_or_none(env.get("MAX_FRAMES")),
            trial_days=int(env.get("TRIAL_DAYS", "0") or 0),
            auth_token_ttl_s=int(env.get("AUTH_TOKEN_TTL_S", str(30 * 24 * 3600))),
            media_token_ttl_s=int(env.get("MEDIA_TOKEN_TTL_S", str(2 * 3600))),
            worker_poll_s=float(env.get("WORKER_POLL_S", "1.0")),
            job_stale_s=int(env.get("JOB_STALE_S", str(15 * 60))),
            public_base_url=(env.get("PUBLIC_BASE_URL") or None),
            yolo_model_path=(env.get("YOLO_MODEL_PATH") or None),
            web_dist_dir=(env.get("WEB_DIST_DIR") or None),
            env=app_env,
            enable_docs=None if docs is None or docs.strip() == "" else _bool(docs, False),
            admin_token=(env.get("ADMIN_TOKEN") or None),
            trust_proxy_headers=_bool(env.get("TRUST_PROXY_HEADERS"), False),
            max_json_body_kb=int(env.get("MAX_JSON_BODY_KB", "64")),
            rate_limit_enabled=_bool(env.get("RATE_LIMIT_ENABLED"), True),
            rate_signup=env.get("RATE_LIMIT_SIGNUP", "5/hour"),
            rate_login=env.get("RATE_LIMIT_LOGIN", "10/15min"),
            rate_api=env.get("RATE_LIMIT_API", "120/min"),
            rate_events=env.get("RATE_LIMIT_EVENTS", "60/min"),
            rate_media=env.get("RATE_LIMIT_MEDIA", "300/min"),
            max_queue=int(env.get("MAX_QUEUE", "10")),
            job_timeout_s=int(float(env.get("JOB_TIMEOUT_MIN", "30")) * 60),
            max_job_attempts=int(env.get("MAX_JOB_ATTEMPTS", "2")),
            abandoned_upload_h=float(env.get("ABANDONED_UPLOAD_HOURS", "24")),
            max_video_pixels=int(env.get("MAX_VIDEO_PIXELS", str(3840 * 2160))),
            quota_overrides=_quota_overrides(env),
            beta_quota_plan=(env.get("BETA_QUOTA_PLAN") or "free").strip().lower(),
        )
        return replace(settings, **overrides) if overrides else settings

    @property
    def max_json_body_bytes(self) -> int:
        return self.max_json_body_kb * 1024

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


QUOTA_ENV_KEYS = {
    # env suffix -> quota field (see entitlements.Quotas)
    "UPLOADS_PER_DAY": "uploads_per_day",
    "ANALYSES_PER_DAY": "analyses_per_day",
    "MAX_PENDING": "max_pending",
    "MAX_VIDEO_MIN": "max_video_s",
    "STORAGE_MB": "storage_mb",
}


def _quota_overrides(env) -> Dict[str, Dict[str, float]]:
    """``QUOTA_FREE_UPLOADS_PER_DAY=5``, ``QUOTA_PRO_MAX_VIDEO_MIN=15`` ..."""
    out: Dict[str, Dict[str, float]] = {}
    for plan in ("free", "pro"):
        for suffix, key in QUOTA_ENV_KEYS.items():
            raw = env.get(f"QUOTA_{plan.upper()}_{suffix}")
            if raw is None or raw.strip() == "":
                continue
            value = float(raw)
            if suffix == "MAX_VIDEO_MIN":
                value *= 60
            out.setdefault(plan, {})[key] = value
    return out
