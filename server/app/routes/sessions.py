"""/sessions: upload, list, detail, preview, analyze, delete, corrections, missed shots."""

from __future__ import annotations

import math
import secrets
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DBSession

from server.app.config import Settings
from server.app.db import utcnow
from server.app import pipeline_adapter, quotas
from server.app.deps import (
    ApiError,
    current_user,
    get_db,
    get_settings,
    get_signer,
    get_storage,
    owned_session,
)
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
from server.app.uploads import ReceivedUpload, fmt_minutes, receive_video_upload, sniff_container, unsupported

router = APIRouter()

CAMERA_POSITIONS = ("side", "behind", "baseline", "front", "other")
ORIENTATIONS = ("landscape", "portrait")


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


TITLE_MAX = 120
NOTES_MAX = 500
NOTE_MAX = 500


def _text_field(value, field: str, max_len: int) -> str:
    text = str(value or "").strip()
    if len(text) > max_len:
        raise ApiError(422, f"{field} must be at most {max_len} characters.", "field_too_long")
    return text


def upload_precheck(
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: LocalStorage = Depends(get_storage),
) -> User:
    """Quota checks that need no body; runs (in the threadpool) before the upload is read."""
    quotas.check_upload_allowed(db, user, settings, storage)
    return user


@router.get("/sessions/upload-check")
def upload_check(
    user: User = Depends(upload_precheck),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: LocalStorage = Depends(get_storage),
):
    """Ask before sending a large file: 200 with limits, or the same 409/413/429/503 the upload would get."""
    return {"ok": True, **quotas.usage_summary(db, user, settings, storage)}


@router.get("/me/limits")
def my_limits(
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: LocalStorage = Depends(get_storage),
):
    return quotas.usage_summary(db, user, settings, storage)


def _finish_upload(
    received: ReceivedUpload,
    user_id: str,
    db: DBSession,
    settings: Settings,
    storage: LocalStorage,
) -> AnalysisSession:
    """Validate the stored file and create the session (sync: runs in the threadpool)."""
    fields = received.fields
    title = _text_field(fields.get("title"), "title", TITLE_MAX) or f"Session {utcnow():%b %d}"
    camera = _opt_enum(fields.get("camera_position"), CAMERA_POSITIONS, "camera_position")
    orientation = _opt_enum(fields.get("orientation"), ORIENTATIONS, "orientation")
    notes = _text_field(fields.get("notes"), "notes", NOTES_MAX)

    ext = sniff_container(received.head)
    if ext is None:
        raise unsupported("This file is not a supported video. Upload an MP4, MOV or WebM video.")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in again.")
    q = quotas.check_upload_allowed(db, user, settings, storage, incoming_bytes=received.size)
    try:
        probe = pipeline_adapter.probe_video(received.path)
    except ValueError as exc:
        raise ApiError(
            422,
            f"We couldn't read this video ({exc}). Try exporting it as MP4 (H.264) and upload again.",
            "video_unreadable",
        )
    if probe.width < 64 or probe.height < 64:
        raise ApiError(422, "This video is too small to analyze.", "video_unreadable")
    if probe.width * probe.height > settings.max_video_pixels:
        raise ApiError(
            422,
            f"This video's resolution ({probe.width}x{probe.height}) is too high. "
            "Record or export at 4K or lower (1080p works best).",
            "video_resolution",
        )
    # Small tolerance: container durations are rounded and include a last frame.
    if probe.duration_s is not None and probe.duration_s > q.max_video_s * 1.01 + 0.5:
        raise ApiError(
            422,
            f"This video is {probe.duration_s / 60:.1f} minutes long. The limit is "
            f"{fmt_minutes(q.max_video_s)}: trim it and upload again.",
            "video_too_long",
        )

    # Take the user's row lock and count again, so parallel uploads cannot all pass the check above.
    db.execute(update(User).where(User.id == user.id).values(email=User.email))
    quotas.check_upload_allowed(db, user, settings, storage, incoming_bytes=received.size)
    sess = AnalysisSession(
        user_id=user.id,
        title=title,
        camera_position=camera,
        orientation=orientation,
        notes=notes,
        status=STATUS_UPLOADED,
        progress=0.0,
        original_filename=received.filename or None,
        size_bytes=received.size,
        fps=probe.fps,
        frame_count=probe.frame_count,
        duration_s=probe.duration_s,
    )
    db.add(sess)
    db.flush()
    # Random server-side name; the client's file name is only a label.
    sess.raw_key = f"sessions/{sess.id}/raw/{secrets.token_hex(8)}{ext}"
    storage.move_file(sess.raw_key, received.path)
    received.path = None
    quotas.record_usage(db, user.id, quotas.EVENT_UPLOAD, {"session_id": sess.id, "bytes": received.size})
    db.commit()
    db.refresh(sess)
    return sess


@router.post("/sessions", status_code=201)
async def create_session(
    request: Request,
    user: User = Depends(upload_precheck),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
    storage: LocalStorage = Depends(get_storage),
):
    received = await receive_video_upload(
        request, storage.root / "tmp", settings.max_upload_bytes, settings.max_upload_mb
    )
    try:
        sess = await run_in_threadpool(_finish_upload, received, user.id, db, settings, storage)
    except Exception:
        db.rollback()
        raise
    finally:
        received.discard()
    worker = getattr(request.app.state, "worker", None)
    if worker is not None:
        worker.notify()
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
    quotas.check_analysis_allowed(db, user, settings)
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
    sess.job_attempts = 0
    sess.job_started_at = None
    quotas.record_usage(db, user.id, quotas.EVENT_ANALYSIS, {"session_id": sess.id, "rerun": rerun})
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
    note: Optional[str] = Field(default=None, max_length=NOTE_MAX)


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
    note = (body.note or "").strip() or None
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


# Two reports this close together (seconds) are the same shot.
MISSED_SHOT_TOLERANCE_S = 0.5


def _reports_at(db: DBSession, sess: AnalysisSession, time_s: float) -> List[Label]:
    """The reported shot nearest to ``time_s`` within the tolerance, or [].

    More than one row only for exact repeats stored before reports were de-duplicated.
    """
    # Takes the session's write lock first, so parallel requests (a double tap) see each other's rows.
    db.execute(
        update(AnalysisSession).where(AnalysisSession.id == sess.id).values(updated_at=utcnow())
    )
    rows = db.scalars(
        select(Label)
        .where(Label.session_id == sess.id, Label.kind == LABEL_KIND_MISSED_SHOT)
        .order_by(Label.id)
    ).all()

    def off(lab: Label) -> float:
        return round(abs((lab.time_s or 0.0) - time_s), 3)

    nearest = min(rows, key=off, default=None)
    if nearest is None or off(nearest) > MISSED_SHOT_TOLERANCE_S:
        return []
    return [lab for lab in rows if lab.time_s == nearest.time_s]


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
    same = _reports_at(db, sess, body.time_s)
    if same:
        label = same[0]
        label.label = body.label
        for extra in same[1:]:
            db.delete(extra)
    else:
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


@router.delete("/sessions/{session_id}/missed-shot", status_code=204)
def delete_missed_shot(
    session_id: str,
    time_s: float,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    sess = owned_session(db, user, session_id)
    if not math.isfinite(time_s):
        raise HTTPException(status_code=422, detail="time_s must be a number.")
    for label in _reports_at(db, sess, time_s):
        db.delete(label)
    db.commit()
    return Response(status_code=204)
