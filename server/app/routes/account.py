"""/auth/signup, /auth/login, /me (GET, PATCH, DELETE), /me/summary."""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from server.app.config import Settings
from server.app.db import as_utc, utcnow
from server.app.deps import current_user, get_db, get_settings, get_signer, get_storage
from server.app.models import STATUS_DONE, AnalysisSession, Event, Label, User
from server.app.security import DUMMY_HASH, TokenSigner, hash_password, verify_password
from server.app.serializers import session_stats, user_out
from server.app.storage import LocalStorage, session_prefix, training_prefix

router = APIRouter()

MIN_AGE = 13
MIN_PASSWORD_LEN = 8
AGE_MESSAGE = "You must be 13 or older to join the beta."


class SignupIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str
    password: str
    display_name: str
    birth_year: int
    consent_analysis: bool = False
    consent_training: bool = False


class LoginIn(BaseModel):
    email: str
    password: str


class MePatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    display_name: Optional[str] = None
    consent_training: Optional[bool] = None


def normalize_email(email: str) -> str:
    email = (email or "").strip().lower()
    local, _, domain = email.partition("@")
    if not local or "." not in domain or " " in email or len(email) > 320:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return email


def clean_display_name(name: str) -> str:
    name = (name or "").strip()
    if not 1 <= len(name) <= 60:
        raise HTTPException(status_code=422, detail="Display name must be 1 to 60 characters.")
    return name


@router.post("/auth/signup", status_code=201)
def signup(
    body: SignupIn,
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
):
    now = utcnow()
    if body.birth_year < 1900 or body.birth_year > now.year:
        raise HTTPException(status_code=422, detail="Enter a valid birth year.")
    if now.year - body.birth_year < MIN_AGE:
        raise HTTPException(status_code=422, detail=AGE_MESSAGE)
    if body.consent_analysis is not True:
        raise HTTPException(
            status_code=422,
            detail="Consent to video analysis is required to use the beta.",
        )
    if len(body.password) < MIN_PASSWORD_LEN:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    if len(body.password) > 256:
        raise HTTPException(status_code=422, detail="Password is too long.")
    email = normalize_email(body.email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        email=email,
        password_hash=hash_password(body.password),
        display_name=clean_display_name(body.display_name),
        birth_year=body.birth_year,
        consent_analysis=True,
        consent_training=bool(body.consent_training),
        consent_updated_at=now,
        trial_ends_at=(now + timedelta(days=settings.trial_days)) if settings.trial_days > 0 else None,
        created_at=now,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    return {"token": signer.auth_token(user.id), "user": user_out(user)}


@router.post("/auth/login")
def login(
    body: LoginIn,
    db: DBSession = Depends(get_db),
    signer: TokenSigner = Depends(get_signer),
):
    email = (body.email or "").strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not ok:
        raise HTTPException(status_code=401, detail="Wrong email or password.")
    return {"token": signer.auth_token(user.id), "user": user_out(user)}


@router.get("/me")
def get_me(user: User = Depends(current_user)):
    return user_out(user)


@router.patch("/me")
def patch_me(
    body: MePatch,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    storage: LocalStorage = Depends(get_storage),
):
    user = db.merge(user)
    if body.display_name is not None:
        user.display_name = clean_display_name(body.display_name)
    if body.consent_training is not None and body.consent_training != user.consent_training:
        user.consent_training = body.consent_training
        user.consent_updated_at = utcnow()
        if not body.consent_training:
            # Withdrawn consent: drop raw videos that were kept for training.
            for sess in user.sessions:
                if sess.raw_retained:
                    storage.delete_prefix(training_prefix(sess.id))
                    sess.raw_retained = False
                    if sess.raw_key and sess.raw_key.startswith("training/"):
                        sess.raw_key = None
    db.commit()
    return user_out(user)


def delete_session_files(storage: LocalStorage, session_id: str) -> None:
    storage.delete_prefix(session_prefix(session_id))
    storage.delete_prefix(training_prefix(session_id))


@router.delete("/me", status_code=204)
def delete_me(
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    storage: LocalStorage = Depends(get_storage),
):
    user = db.merge(user)
    session_ids = [s.id for s in user.sessions]
    db.query(Event).filter(Event.user_id == user.id).delete(synchronize_session=False)
    db.query(Label).filter(Label.user_id == user.id).delete(synchronize_session=False)
    db.delete(user)
    db.commit()
    for sid in session_ids:
        delete_session_files(storage, sid)
    return Response(status_code=204)


def done_sessions(db: DBSession, user: User):
    return db.scalars(
        select(AnalysisSession)
        .where(AnalysisSession.user_id == user.id, AnalysisSession.status == STATUS_DONE)
        .order_by(AnalysisSession.created_at)
    ).all()


def streak_days(dates, today) -> int:
    """Consecutive days with a session, ending today (or yesterday if none today yet)."""
    days = set(dates)
    if not days:
        return 0
    day = today if today in days else today - timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= timedelta(days=1)
    return n


@router.get("/me/summary")
def me_summary(user: User = Depends(current_user), db: DBSession = Depends(get_db)):
    sessions = done_sessions(db, user)
    attempts = made = missed = 0
    for sess in sessions:
        st = session_stats(sess) or {}
        attempts += st.get("attempts", 0)
        made += st.get("made", 0)
        missed += st.get("missed", 0)
    judged = made + missed
    return {
        "sessions": len(sessions),
        "attempts": attempts,
        "made": made,
        "missed": missed,
        "make_pct": round(100.0 * made / judged, 1) if judged else None,
        "streak_days": streak_days(
            [as_utc(s.created_at).date() for s in sessions], utcnow().date()
        ),
    }
