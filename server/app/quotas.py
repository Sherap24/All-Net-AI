"""Compute quotas: per-user daily uploads / analyses, pending sessions, storage,
and the global queue cap. Numbers per plan live in ``entitlements.PLAN_QUOTAS``.

Usage is counted from ``events`` rows the server writes itself
(``server_upload``, ``server_analysis``), so deleting a session does not give
the upload back.
"""

from __future__ import annotations

import math
import os
from datetime import timedelta
from pathlib import Path
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DBSession

from server.app import entitlements as ent
from server.app.config import Settings
from server.app.db import as_utc, utcnow
from server.app.deps import ApiError
from server.app.models import (
    STATUS_PREVIEW_READY,
    STATUS_PROCESSING,
    STATUS_QUEUED,
    STATUS_UPLOADED,
    AnalysisSession,
    Event,
    User,
)
from server.app.storage import LocalStorage, session_prefix, training_prefix

EVENT_UPLOAD = "server_upload"
EVENT_ANALYSIS = "server_analysis"
PENDING_STATUSES = (STATUS_UPLOADED, STATUS_PREVIEW_READY, STATUS_QUEUED, STATUS_PROCESSING)
QUEUE_STATUSES = (STATUS_UPLOADED, STATUS_QUEUED, STATUS_PROCESSING)
DAY = timedelta(hours=24)
BUSY_RETRY_S = 120

SERVER_BUSY = (
    "All Net AI is busy analyzing other players' videos right now. "
    "Please try again in a few minutes."
)


def server_busy() -> ApiError:
    return ApiError(503, SERVER_BUSY, "server_busy", headers={"Retry-After": str(BUSY_RETRY_S)})


def queue_depth(db: DBSession) -> int:
    return int(db.scalar(
        select(func.count()).select_from(AnalysisSession).where(AnalysisSession.status.in_(QUEUE_STATUSES))
    ) or 0)


def _usage_in_last_day(db: DBSession, user_id: str, name: str):
    since = utcnow() - DAY
    rows = db.scalars(
        select(Event.created_at)
        .where(Event.user_id == user_id, Event.name == name, Event.created_at >= since)
        .order_by(Event.created_at)
    ).all()
    return rows


def _retry_after(oldest) -> str:
    oldest = as_utc(oldest)
    wait = (oldest + DAY - utcnow()).total_seconds() if oldest else 3600
    return str(max(60, int(math.ceil(wait))))


def record_usage(db: DBSession, user_id: str, name: str, props: Optional[dict] = None) -> None:
    db.add(Event(user_id=user_id, name=name, props=props or {}))


def pending_count(db: DBSession, user_id: str) -> int:
    return int(db.scalar(
        select(func.count()).select_from(AnalysisSession).where(
            AnalysisSession.user_id == user_id, AnalysisSession.status.in_(PENDING_STATUSES)
        )
    ) or 0)


def dir_size(path: Path) -> int:
    total = 0
    stack = [path]
    while stack:
        p = stack.pop()
        try:
            with os.scandir(p) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except (FileNotFoundError, NotADirectoryError, PermissionError):
            continue
    return total


def user_storage_bytes(storage: LocalStorage, session_ids: Iterable[str]) -> int:
    total = 0
    for sid in session_ids:
        for prefix in (session_prefix(sid), training_prefix(sid)):
            total += dir_size(storage.local_path(prefix))
    return total


def user_session_ids(db: DBSession, user_id: str):
    return db.scalars(select(AnalysisSession.id).where(AnalysisSession.user_id == user_id)).all()


def usage_summary(db: DBSession, user: User, settings: Settings, storage: LocalStorage) -> dict:
    q = ent.quotas_for(user, settings)
    uploads = _usage_in_last_day(db, user.id, EVENT_UPLOAD)
    analyses = _usage_in_last_day(db, user.id, EVENT_ANALYSIS)
    used_bytes = user_storage_bytes(storage, user_session_ids(db, user.id))
    return {
        "limits": {
            "uploads_per_day": q.uploads_per_day,
            "analyses_per_day": q.analyses_per_day,
            "max_pending": q.max_pending,
            "max_video_s": q.max_video_s,
            "storage_mb": q.storage_mb,
            "max_upload_mb": settings.max_upload_mb,
        },
        "used": {
            "uploads_today": len(uploads),
            "analyses_today": len(analyses),
            "pending": pending_count(db, user.id),
            "storage_mb": round(used_bytes / (1024 * 1024), 1),
        },
    }


def check_upload_allowed(db: DBSession, user: User, settings: Settings, storage: LocalStorage,
                         incoming_bytes: int = 0) -> ent.Quotas:
    """Raise ``ApiError`` when this user may not upload now. Cheap: run it
    before reading the request body, and again (with the size) after."""
    q = ent.quotas_for(user, settings)
    uploads = _usage_in_last_day(db, user.id, EVENT_UPLOAD)
    if len(uploads) >= q.uploads_per_day:
        raise ApiError(
            429,
            f"You've reached the limit of {q.uploads_per_day} uploads per day. "
            "You can upload again tomorrow.",
            "daily_upload_limit",
            headers={"Retry-After": _retry_after(uploads[0])},
        )
    pending = pending_count(db, user.id)
    if pending >= q.max_pending:
        raise ApiError(
            409,
            f"You already have {pending} video{'s' if pending != 1 else ''} waiting to be analyzed. "
            "Finish or delete one before uploading another.",
            "too_many_pending",
        )
    if queue_depth(db) >= settings.max_queue:
        raise server_busy()
    used = user_storage_bytes(storage, user_session_ids(db, user.id))
    if used + incoming_bytes > q.storage_mb * 1024 * 1024:
        raise ApiError(
            413,
            f"Your storage is full ({q.storage_mb / 1024:g} GB). Delete old sessions to upload more.",
            "storage_quota",
        )
    return q


def check_analysis_allowed(db: DBSession, user: User, settings: Settings) -> ent.Quotas:
    q = ent.quotas_for(user, settings)
    runs = _usage_in_last_day(db, user.id, EVENT_ANALYSIS)
    if len(runs) >= q.analyses_per_day:
        raise ApiError(
            429,
            f"You've reached the limit of {q.analyses_per_day} analyses per day. Try again tomorrow.",
            "daily_analysis_limit",
            headers={"Retry-After": _retry_after(runs[0])},
        )
    depth = int(db.scalar(
        select(func.count()).select_from(AnalysisSession)
        .where(AnalysisSession.status.in_((STATUS_QUEUED, STATUS_PROCESSING)))
    ) or 0)
    if depth >= settings.max_queue:
        raise server_busy()
    return q


def frame_cap(settings: Settings, max_video_s: float, fps: Optional[float]) -> Optional[int]:
    """Frames to analyse at most: ``MAX_FRAMES`` and the plan's duration limit.

    Guards against containers whose header under-reports the length.
    """
    caps = []
    if settings.max_frames:
        caps.append(int(settings.max_frames))
    if max_video_s and max_video_s > 0:
        rate = fps if fps and 1.0 <= fps <= 1000.0 else 30.0
        caps.append(int(math.ceil(max_video_s * rate)) + 1)
    return min(caps) if caps else None
