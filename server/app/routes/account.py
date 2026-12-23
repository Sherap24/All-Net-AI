"""/auth/signup, /auth/login, /me (GET, PATCH, DELETE), /me/summary."""

from __future__ import annotations

import hashlib
import logging
import math
import unicodedata
from datetime import timedelta, timezone, tzinfo
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from server.app.config import Settings, parse_rate
from server.app.db import as_utc, utcnow
from server.app.deps import ApiError, current_user, get_db, get_settings, get_signer, get_storage
from server.app.models import STATUS_DONE, STATUS_FAILED, AnalysisSession, Event, Label, User
from server.app.ratelimit import client_ip, retry_after_header
from server.app.security import (
    DUMMY_HASH,
    MAX_PASSWORD_LEN,
    TokenSigner,
    hash_password,
    verify_password,
)
from server.app.serializers import session_stats, user_out
from server.app.storage import LocalStorage, session_prefix, training_prefix

router = APIRouter()
log = logging.getLogger("allnet.account")

MIN_AGE = 13
MIN_PASSWORD_LEN = 8
AGE_MESSAGE = "You must be 13 or older to join the beta."


class SignupIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str = Field(max_length=1000)
    password: str = Field(max_length=4096)
    display_name: str = Field(max_length=1000)
    birth_year: int
    consent_analysis: bool = False
    consent_training: bool = False


class LoginIn(BaseModel):
    email: str = Field(max_length=1000)
    password: str = Field(max_length=4096)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=4096)
    new_password: str = Field(max_length=4096)


class MePatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    display_name: Optional[str] = Field(default=None, max_length=1000)
    consent_training: Optional[bool] = None


def canonical_email(email: str) -> str:
    """NFKC + trim + lower-case: the form emails are stored and looked up in."""
    return unicodedata.normalize("NFKC", email or "").strip().lower()


def normalize_email(email: str) -> str:
    email = canonical_email(email)
    local, _, domain = email.partition("@")
    if (
        not local
        or "." not in domain
        or "@" in domain
        or len(email) > 254
        or any(ch.isspace() or not ch.isprintable() for ch in email)
        or domain.startswith(".")
        or domain.endswith(".")
    ):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return email


def check_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    if len(password) > MAX_PASSWORD_LEN:
        raise HTTPException(
            status_code=422, detail=f"Password must be at most {MAX_PASSWORD_LEN} characters."
        )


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
    check_new_password(body.password)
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
    log.info("signup user=%s", user.id)
    return {"token": signer.auth_token(user.id, user.token_version or 0), "user": user_out(user)}


LOGIN_FAILED = "Wrong email or password."


def _login_locked(retry_after: float) -> ApiError:
    minutes = max(1, int(math.ceil(retry_after / 60.0)))
    return ApiError(
        429,
        f"Too many sign-in attempts. For your security, sign-in is paused for about "
        f"{minutes} minute{'s' if minutes != 1 else ''}. Try again later.",
        "rate_limited",
        headers={"Retry-After": retry_after_header(retry_after)},
    )


@router.post("/auth/login")
def login(
    body: LoginIn,
    request: Request,
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    signer: TokenSigner = Depends(get_signer),
):
    limiter = request.app.state.limiter
    email = canonical_email(body.email)
    email_key = "login:email:" + hashlib.sha256(email.encode("utf-8")).hexdigest()
    if settings.rate_limit_enabled:
        limit, window = parse_rate(settings.rate_login)
        ip = client_ip(request, settings.trust_proxy_headers)
        wait = limiter.hit(f"login:ip:{ip}", limit, window)
        if wait is None:
            wait = limiter.check(email_key, limit, window)
        if wait is not None:
            raise _login_locked(wait)
    if len(body.password) > MAX_PASSWORD_LEN or len(email) > 320:
        user, ok = None, False  # never hash huge inputs
    else:
        user = db.scalar(select(User).where(User.email == email))
        ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not ok:
        if settings.rate_limit_enabled:
            limiter.record(email_key, parse_rate(settings.rate_login)[1])
        raise HTTPException(status_code=401, detail=LOGIN_FAILED)
    limiter.clear(email_key)
    return {"token": signer.auth_token(user.id, user.token_version or 0), "user": user_out(user)}


@router.post("/me/password")
def change_password(
    body: PasswordChangeIn,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
    signer: TokenSigner = Depends(get_signer),
):
    """Change the password. Every token issued before stops working; the
    response carries a fresh one for this device."""
    user = db.merge(user)
    if len(body.current_password) > MAX_PASSWORD_LEN or not verify_password(
        body.current_password, user.password_hash
    ):
        raise HTTPException(status_code=401, detail="Your current password is not correct.")
    check_new_password(body.new_password)
    user.password_hash = hash_password(body.new_password)
    user.token_version = int(user.token_version or 0) + 1
    db.commit()
    log.info("password changed user=%s", user.id)
    return {"token": signer.auth_token(user.id, user.token_version), "user": user_out(user)}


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
                if sess.status == STATUS_FAILED and sess.raw_key:
                    # Kept only because of the consent (see Worker._drop_failed_raw).
                    storage.delete_prefix(f"{session_prefix(sess.id)}/raw")
                    sess.raw_key = None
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
    log.info("account deleted user=%s", user.id)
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
    """Consecutive days with a shot attempt, ending today (or yesterday if none today yet)."""
    days = set(dates)
    if not days:
        return 0
    day = today if today in days else today - timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= timedelta(days=1)
    return n


def parse_tz(name: Optional[str]) -> tzinfo:
    """An IANA zone such as ``America/New_York``; anything else means UTC."""
    if not name or len(name) > 64:
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):  # unknown, malformed (e.g. ``../x``), a folder
        return timezone.utc


@router.get("/me/summary")
def me_summary(
    tz: Optional[str] = None,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    zone = parse_tz(tz)
    days = []  # the player's calendar days with at least one attempt
    sessions = done_sessions(db, user)
    attempts = made = missed = 0
    for sess in sessions:
        st = session_stats(sess) or {}
        attempts += st.get("attempts", 0)
        made += st.get("made", 0)
        missed += st.get("missed", 0)
        if st.get("attempts"):
            days.append(as_utc(sess.created_at).astimezone(zone).date())
    judged = made + missed
    return {
        "sessions": len(sessions),
        "attempts": attempts,
        "made": made,
        "missed": missed,
        "make_pct": round(100.0 * made / judged, 1) if judged else None,
        "streak_days": streak_days(days, utcnow().astimezone(zone).date()),
    }
