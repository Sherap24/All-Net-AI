"""Request dependencies and API errors."""

from __future__ import annotations

from typing import Iterator, Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session as DBSession

from server.app.config import Settings
from server.app.models import AnalysisSession, User
from server.app.security import TokenSigner
from server.app.storage import LocalStorage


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
    token = bearer_token(request)
    uid = signer.read_auth_token(token) if token else None
    user = db.get(User, uid) if uid else None
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def owned_session(db: DBSession, user: User, session_id: str) -> AnalysisSession:
    sess = db.get(AnalysisSession, session_id)
    if sess is None or sess.user_id != user.id:
        raise HTTPException(status_code=404, detail="Session not found.")
    return sess
