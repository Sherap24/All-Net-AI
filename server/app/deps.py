"""Request dependencies and API errors."""

from __future__ import annotations

from typing import Iterator, Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session as DBSession

from server.app.config import Settings
from server.app.models import AnalysisSession, User
from server.app.security import TokenSigner
from server.app.storage import LocalStorage


class ApiError(HTTPException):
    """An HTTP error whose JSON body carries a machine-readable ``code``."""

    def __init__(self, status_code: int, detail: str, code: str,
                 headers: Optional[dict] = None, **extra):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code
        self.extra = extra


class ProRequired(Exception):
    def __init__(self, feature: str, detail: Optional[str] = None):
        self.feature = feature
        self.detail = detail or "This feature is part of All Net AI Pro."


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_signer(request: Request) -> TokenSigner:
    return request.app.state.signer


def get_storage(request: Request) -> LocalStorage:
    return request.app.state.storage


def get_db(request: Request) -> Iterator[DBSession]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def bearer_token(request: Request) -> Optional[str]:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return None


def current_user(
    request: Request,
    db: DBSession = Depends(get_db),
    signer: TokenSigner = Depends(get_signer),
) -> User:
    claims = signer.read_auth_claims(bearer_token(request))
    user = db.get(User, claims[0]) if claims else None
    if user is not None and int(user.token_version or 0) != claims[1]:
        user = None  # token issued before a password change
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def owned_session(db: DBSession, user: User, session_id: str) -> AnalysisSession:
    """The caller's session or 404 (never 403: do not reveal other users' ids)."""
    if not session_id or len(session_id) > 64:
        raise HTTPException(status_code=404, detail="Session not found.")
    sess = db.get(AnalysisSession, session_id)
    if sess is None or sess.user_id != user.id:
        raise HTTPException(status_code=404, detail="Session not found.")
    return sess
