"""/admin/stats: beta metrics for the owner, protected by ``ADMIN_TOKEN``.

    curl -H "Authorization: Bearer $ADMIN_TOKEN" https://api.example.com/api/v1/admin/stats

Without ``ADMIN_TOKEN`` set the route answers 404, as if it did not exist.
"""

from __future__ import annotations

import logging
import shutil
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DBSession

from server.app.config import Settings
from server.app.db import iso, utcnow
from server.app.deps import bearer_token, get_db, get_settings, get_storage
from server.app.models import AnalysisSession, Event, User
from server.app.quotas import QUEUE_STATUSES, dir_size
from server.app.security import constant_time_equals
from server.app.storage import LocalStorage

router = APIRouter()
log = logging.getLogger("allnet.admin")


def require_admin(request: Request, settings: Settings = Depends(get_settings)) -> None:
    if not settings.admin_token:
        raise HTTPException(status_code=404, detail="Not Found")
    supplied = bearer_token(request) or request.headers.get("x-admin-token")
    if not constant_time_equals(supplied, settings.admin_token):
        log.warning("rejected admin request")
        raise HTTPException(status_code=401, detail="Admin token required.")


def _mb(n: int) -> float:
    return round(n / (1024 * 1024), 1)


@router.get("/admin/stats", dependencies=[Depends(require_admin)])
def admin_stats(
    request: Request,
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: LocalStorage = Depends(get_storage),
):
    now = utcnow()
    week = now - timedelta(days=7)
    day = now - timedelta(days=1)
    by_status = dict(
        db.execute(select(AnalysisSession.status, func.count()).group_by(AnalysisSession.status)).all()
    )
    events = dict(
        db.execute(
            select(Event.name, func.count())
            .where(Event.created_at >= week)
            .group_by(Event.name)
            .order_by(func.count().desc())
        ).all()
    )
    active_users_7d = db.scalar(
        select(func.count(func.distinct(Event.user_id))).where(Event.created_at >= week)
    )
    done_times = db.scalars(
        select(AnalysisSession.processing_s)
        .where(AnalysisSession.processing_s.is_not(None), AnalysisSession.created_at >= week)
    ).all()
    disk = shutil.disk_usage(storage.root)
    worker = getattr(request.app.state, "worker", None)
    return {
        "generated_at": iso(now),
        "env": settings.env,
        "users": {
            "total": db.scalar(select(func.count()).select_from(User)) or 0,
            "new_24h": db.scalar(select(func.count()).select_from(User).where(User.created_at >= day)) or 0,
            "new_7d": db.scalar(select(func.count()).select_from(User).where(User.created_at >= week)) or 0,
            "active_7d": active_users_7d or 0,
            "consent_training": db.scalar(
                select(func.count()).select_from(User).where(User.consent_training.is_(True))
            ) or 0,
        },
        "sessions": {
            "total": sum(by_status.values()),
            "by_status": by_status,
            "created_24h": db.scalar(
                select(func.count()).select_from(AnalysisSession).where(AnalysisSession.created_at >= day)
            ) or 0,
            "avg_processing_s_7d": round(sum(done_times) / len(done_times), 1) if done_times else None,
        },
        "queue": {
            "depth": sum(by_status.get(s, 0) for s in QUEUE_STATUSES),
            "queued": by_status.get("queued", 0),
            "processing": by_status.get("processing", 0),
            "cap": settings.max_queue,
            "worker_alive": bool(worker and worker.is_alive()),
        },
        "events_7d": events,
        "disk": {
            "storage_mb": _mb(dir_size(storage.root)),
            "free_mb": _mb(disk.free),
            "total_mb": _mb(disk.total),
        },
    }
