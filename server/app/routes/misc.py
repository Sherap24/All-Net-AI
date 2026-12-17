"""/health, /meta/plans, /trends, /events, /media."""

from __future__ import annotations

import json
from pathlib import PurePosixPath
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from server.app import entitlements as ent
from server.app.db import as_utc
from server.app.deps import (
    ProRequired,
    bearer_token,
    current_user,
    get_db,
    get_signer,
    get_storage,
)
from server.app.models import AnalysisSession, Event, User
from server.app.routes.account import done_sessions
from server.app.security import TokenSigner
from server.app.serializers import session_stats
from server.app.storage import LocalStorage, StorageError, media_key, safe_key

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/meta/plans")
def meta_plans():
    return ent.plans_catalog()


@router.get("/trends")
def trends(
    limit: int = Query(30, ge=1, le=365),
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    if not ent.has_feature(user, "trends"):
        raise ProRequired("trends", "Trends across sessions are part of All Net AI Pro.")
    sessions = done_sessions(db, user)
    points = []
    tot = {"attempts": 0, "made": 0, "missed": 0}
    for sess in sessions:
        st = session_stats(sess) or {}
        for k in tot:
            tot[k] += st.get(k, 0)
        points.append(
            {
                "session_id": sess.id,
                "date": as_utc(sess.created_at).date().isoformat(),
                "attempts": st.get("attempts", 0),
                "made": st.get("made", 0),
                "missed": st.get("missed", 0),
                "make_pct": st.get("make_pct"),
            }
        )
    judged = tot["made"] + tot["missed"]
    return {
        "points": points[-limit:],
        "totals": {
            "sessions": len(sessions),
            **tot,
            "make_pct": round(100.0 * tot["made"] / judged, 1) if judged else None,
        },
    }


EVENT_NAMES = (
    "app_open",
    "upload_started",
    "upload_finished",
    "preview_confirmed",
    "preview_skipped",
    "session_viewed",
    "shot_corrected",
    "share_tapped",
)


MAX_EVENT_PROPS_BYTES = 2048


class EventIn(BaseModel):
    name: Literal[EVENT_NAMES]  # type: ignore[valid-type]
    props: Optional[Dict[str, Any]] = Field(default_factory=dict, max_length=50)


@router.post("/events", status_code=204)
def post_event(
    body: EventIn,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    props = body.props or {}
    try:
        size = len(json.dumps(props, separators=(",", ":"), allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Event props must be plain JSON.")
    if size > MAX_EVENT_PROPS_BYTES:
        raise HTTPException(status_code=422, detail="Event props are too large (2 KB max).")
    db.add(Event(user_id=user.id, name=body.name, props=props))
    db.commit()
    return Response(status_code=204)


# Media that needs a Pro entitlement, by top-level name.
PRO_MEDIA = {"clips": "shot_clips", "annotated.mp4": "shot_clips"}


@router.get("/media/{session_id}/{path:path}")
def media(
    session_id: str,
    path: str,
    request: Request,
    t: Optional[str] = None,
    db: DBSession = Depends(get_db),
    signer: TokenSigner = Depends(get_signer),
    storage: LocalStorage = Depends(get_storage),
):
    not_found = HTTPException(status_code=404, detail="Not found.")
    expired = HTTPException(status_code=401, detail="This media link has expired. Reload the session.")
    claims = signer.read_media_claims(t, session_id) if t else None
    if claims is None:
        claims = signer.read_auth_claims(bearer_token(request))
    if claims is None:
        raise expired
    uid, tv = claims
    owner = db.get(User, uid)
    if owner is None or int(owner.token_version or 0) != tv:
        raise expired
    sess = db.get(AnalysisSession, session_id) if len(session_id) <= 64 else None
    if sess is None or sess.user_id != uid:
        raise not_found
    try:
        rel = safe_key(path)
    except StorageError:
        raise not_found
    first = PurePosixPath(rel).parts[0]
    feature = PRO_MEDIA.get(first)
    if feature and not ent.has_feature(owner, feature):
        raise ProRequired(feature)
    try:
        file_path = storage.local_path(media_key(session_id, rel))
    except StorageError:
        raise not_found
    if not file_path.is_file():
        raise not_found
    media_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".mp4": "video/mp4",
    }.get(file_path.suffix.lower(), "application/octet-stream")
    return FileResponse(
        file_path,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )
