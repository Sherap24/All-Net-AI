"""/sessions: upload, list, detail, preview, analyze, delete, corrections, missed shots."""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession
from starlette.datastructures import UploadFile

from server.app.config import Settings
from server.app.db import utcnow
from server.app.deps import current_user, get_db, get_settings, get_signer, get_storage, owned_session
from server.app.models import (
    LABEL_KIND_CORRECTION,
    LABEL_KIND_MISSED_SHOT,
    SOURCE_APP_CORRECTION,
    SOURCE_APP_MISSED,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_PREVIEW_READY,
    STATUS_QUEUED,
    STATUS_UPLOADED,
    AnalysisSession,
    Label,
    User,
)
from server.app.routes.account import delete_session_files
from server.app.security import TokenSigner
from server.app.serializers import MediaUrls, labels_for, session_out, shot_out, summary_out
from server.app import entitlements as ent
from server.app.storage import LocalStorage

router = APIRouter()

CAMERA_POSITIONS = ("side", "behind", "baseline", "front", "other")
ORIENTATIONS = ("landscape", "portrait")
VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".3gp")
CHUNK = 1024 * 1024


def base_url(request: Request, settings: Settings) -> str:
    return settings.public_base_url or str(request.base_url)


def urls_for(request: Request, settings: Settings, signer: TokenSigner, sess: AnalysisSession) -> MediaUrls:
    return MediaUrls(base_url(request, settings), signer, sess)


def _opt_enum(value, allowed, field):
    if value is None or str(value).strip() == "":
        return None
    value = str(value).strip().lower()
    if value not in allowed:
        raise HTTPException(status_code=422, detail=f"{field} must be one of: {', '.join(allowed)}.")
    return value


@router.post("/sessions", status_code=201)
async def create_session(
    request: Request,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
    storage: LocalStorage = Depends(get_storage),
):
    limit = settings.max_upload_bytes
    too_big = f"Video is larger than the {settings.max_upload_mb} MB upload limit."
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit + 1024 * 1024:
        raise HTTPException(status_code=413, detail=too_big)
    try:
        form = await request.form(max_files=1, max_fields=20)
    except Exception as exc:  # malformed multipart
        raise HTTPException(status_code=422, detail=f"Could not read the upload: {exc}")
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise HTTPException(status_code=422, detail="Attach the video as the 'file' field.")
    filename = upload.filename or "video.mp4"
    ext = Path(filename).suffix.lower()
    ctype = (upload.content_type or "").lower()
    if ext not in VIDEO_EXTS and not ctype.startswith("video/"):
        raise HTTPException(status_code=422, detail="Upload a video file (MP4 or MOV).")
    if ext not in VIDEO_EXTS:
        ext = ".mp4"

    title = (str(form.get("title") or "")).strip()[:120] or f"Session {utcnow():%b %d}"
    camera = _opt_enum(form.get("camera_position"), CAMERA_POSITIONS, "camera_position")
    orientation = _opt_enum(form.get("orientation"), ORIENTATIONS, "orientation")
    notes = str(form.get("notes") or "")[:2000]

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    size = 0
    try:
        with tmp:
            while True:
                chunk = await upload.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail=too_big)
                tmp.write(chunk)
        if size == 0:
            raise HTTPException(status_code=422, detail="The uploaded file is empty.")
        sess = AnalysisSession(
            user_id=user.id,
            title=title,
            camera_position=camera,
            orientation=orientation,
            notes=notes,
            status=STATUS_UPLOADED,
            progress=0.0,
            original_filename=filename[:255],
            size_bytes=size,
        )
        db.add(sess)
        db.flush()
        sess.raw_key = f"sessions/{sess.id}/raw/upload{ext}"
        storage.move_file(sess.raw_key, Path(tmp.name))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        await upload.close()
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)
    worker = getattr(request.app.state, "worker", None)
    if worker is not None:
        worker.notify()
    db.refresh(sess)
    return session_out(sess, user, urls_for(request, settings, signer, sess))


@router.get("/sessions")
def list_sessions(
    request: Request,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
):
    rows = db.scalars(
        select(AnalysisSession)
        .where(AnalysisSession.user_id == user.id)
        .order_by(AnalysisSession.created_at.desc())
    ).all()
    return {"sessions": [summary_out(s, urls_for(request, settings, signer, s)) for s in rows]}


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
):
    sess = owned_session(db, user, session_id)
    return session_out(sess, user, urls_for(request, settings, signer, sess))


@router.get("/sessions/{session_id}/preview")
def get_preview(
    session_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
):
    sess = owned_session(db, user, session_id)
    if not sess.preview_key or sess.frame_w is None:
        if sess.status == STATUS_FAILED:
            raise HTTPException(status_code=409, detail=sess.error or "The setup preview failed.")
        raise HTTPException(status_code=409, detail="The setup preview is not ready yet.")
    urls = urls_for(request, settings, signer, sess)
    return {
        "frame_url": urls.url(sess.preview_key),
        "frame_w": sess.frame_w,
        "frame_h": sess.frame_h,
        "fps": sess.fps,
        "duration_s": sess.duration_s,
        "proposed_hoop": sess.proposed_hoop,
        "proposal_reason": sess.proposal_reason,
        # Additive: a box to prefill the hoop editor when there is no proposal.
        # It is never treated as confirmed.
        "starting_box": sess.starting_box,
    }


class HoopBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float


class AnalyzeIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hoop: Optional[HoopBox] = None


@router.post("/sessions/{session_id}/analyze", status_code=202)
def analyze(
    session_id: str,
    body: AnalyzeIn,
    request: Request,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
    storage: LocalStorage = Depends(get_storage),
):
    from src.vision.setup_preview import validate_hoop_box

    sess = owned_session(db, user, session_id)
    rerun = sess.status in (STATUS_DONE, STATUS_FAILED) and sess.frame_w is not None
    if sess.status != STATUS_PREVIEW_READY and not rerun:
        raise HTTPException(
            status_code=409,
            detail=f"This session cannot be analyzed while it is {sess.status.replace('_', ' ')}.",
        )
    if not sess.raw_key or not storage.exists(sess.raw_key):
        raise HTTPException(
            status_code=409,
            detail="The original video is no longer stored, so it cannot be analyzed again. Upload it again.",
        )
    hoop = None
    if body.hoop is not None:
        hoop = body.hoop.model_dump()
        if not all(math.isfinite(v) for v in hoop.values()):
            raise HTTPException(status_code=422, detail="hoop box values must be numbers")
        problem = validate_hoop_box(hoop, int(sess.frame_w), int(sess.frame_h))
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    if rerun:
        # Shot ids can change between runs, so per-shot corrections no longer apply.
        for lab in [lab for lab in sess.labels if lab.kind == LABEL_KIND_CORRECTION]:
            sess.labels.remove(lab)
    sess.hoop = hoop
    sess.hoop_confirmed = hoop is not None
    sess.status = STATUS_QUEUED
    sess.progress = 0.0
    sess.error = None
    sess.results = None
    sess.job_claimed_at = None
    sess.job_worker = None
    db.commit()
    worker = getattr(request.app.state, "worker", None)
    if worker is not None:
        worker.notify()
    return session_out(sess, user, urls_for(request, settings, signer, sess))


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    storage: LocalStorage = Depends(get_storage),
):
    sess = owned_session(db, user, session_id)
    db.delete(sess)
    db.commit()
    delete_session_files(storage, session_id)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Corrections and missed shots
# ---------------------------------------------------------------------------


class CorrectionIn(BaseModel):
    label: Literal["made", "missed", "not_a_shot", "cant_tell"]
    note: Optional[str] = None


class MissedShotIn(BaseModel):
    time_s: float
    label: Literal["made", "missed"]


def _done_shot(sess: AnalysisSession, shot_id: int):
    if sess.status != STATUS_DONE or not sess.results:
        raise HTTPException(status_code=409, detail="The analysis is not finished yet.")
    for shot in sess.results.get("shots") or []:
        if int(shot["shot_id"]) == shot_id:
            return shot
    raise HTTPException(status_code=404, detail="Shot not found.")


@router.put("/sessions/{session_id}/shots/{shot_id}/correction")
def put_correction(
    session_id: str,
    shot_id: int,
    body: CorrectionIn,
    request: Request,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
):
    sess = owned_session(db, user, session_id)
    shot = _done_shot(sess, shot_id)
    corrections, _ = labels_for(sess)
    label = corrections.get(shot_id)
    note = (body.note or "").strip()[:1000] or None
    if label is None:
        label = Label(
            user_id=user.id,
            session_id=sess.id,
            shot_id=shot_id,
            kind=LABEL_KIND_CORRECTION,
            label=body.label,
            note=note,
            label_source=SOURCE_APP_CORRECTION,
        )
        sess.labels.append(label)
    else:
        label.label = body.label
        label.note = note
        label.updated_at = utcnow()
    db.commit()
    return shot_out(shot, label, urls_for(request, settings, signer, sess), ent.entitlements(user))


@router.delete("/sessions/{session_id}/shots/{shot_id}/correction", status_code=204)
def delete_correction(
    session_id: str,
    shot_id: int,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    sess = owned_session(db, user, session_id)
    _done_shot(sess, shot_id)
    corrections, _ = labels_for(sess)
    label = corrections.get(shot_id)
    if label is not None:
        sess.labels.remove(label)
        db.commit()
    return Response(status_code=204)


@router.post("/sessions/{session_id}/missed-shot", status_code=201)
def report_missed_shot(
    session_id: str,
    body: MissedShotIn,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    sess = owned_session(db, user, session_id)
    if sess.status != STATUS_DONE:
        raise HTTPException(status_code=409, detail="The analysis is not finished yet.")
    if not math.isfinite(body.time_s) or body.time_s < 0 or (
        sess.duration_s is not None and body.time_s > sess.duration_s + 1.0
    ):
        raise HTTPException(status_code=422, detail="time_s must be within the video.")
    label = Label(
        user_id=user.id,
        session_id=sess.id,
        shot_id=None,
        kind=LABEL_KIND_MISSED_SHOT,
        label=body.label,
        time_s=round(float(body.time_s), 3),
        label_source=SOURCE_APP_MISSED,
    )
    db.add(label)
    db.commit()
    return {"id": label.id, "time_s": label.time_s, "label": label.label, "is_attempt": 1}
