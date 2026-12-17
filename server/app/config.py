"""All server settings, read from environment variables in one place."""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import List, Optional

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

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        env = os.environ
        secret = env.get("SECRET_KEY", "")
        if not secret:
            secret = secrets.token_urlsafe(48)
            log.warning(
                "SECRET_KEY is not set: using a random key, so every login token "
                "stops working when the server restarts. Set SECRET_KEY in production."
            )
        origins = [o.strip() for o in env.get("CORS_ORIGINS", "*").split(",") if o.strip()]
        settings = cls(
            database_url=normalize_database_url(
                env.get("DATABASE_URL", "sqlite:///./data/allnet.db")
            ),
            storage_dir=Path(env.get("STORAGE_DIR", "./data/storage")),
            max_upload_mb=int(env.get("MAX_UPLOAD_MB", "500")),
            beta_all_pro=_bool(env.get("BETA_ALL_PRO"), True),
            secret_key=secret,
            cors_origins=origins or ["*"],
            worker_inline=_bool(env.get("WORKER_INLINE"), True),
            max_frames=_int_or_none(env.get("MAX_FRAMES")),
            trial_days=int(env.get("TRIAL_DAYS", "0") or 0),
            auth_token_ttl_s=int(env.get("AUTH_TOKEN_TTL_S", str(30 * 24 * 3600))),
            media_token_ttl_s=int(env.get("MEDIA_TOKEN_TTL_S", str(2 * 3600))),
            worker_poll_s=float(env.get("WORKER_POLL_S", "1.0")),
            job_stale_s=int(env.get("JOB_STALE_S", str(15 * 60))),
            public_base_url=(env.get("PUBLIC_BASE_URL") or None),
            yolo_model_path=(env.get("YOLO_MODEL_PATH") or None),
        )
        return replace(settings, **overrides) if overrides else settings

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024
