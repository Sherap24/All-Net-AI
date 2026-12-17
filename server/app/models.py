"""SQLAlchemy models: users, sessions (also the job queue), labels, events."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from server.app.db import Base, utcnow


def new_id() -> str:
    return str(uuid.uuid4())


# Session status lifecycle (see API.md).
STATUS_UPLOADED = "uploaded"
STATUS_PREVIEW_READY = "preview_ready"
STATUS_QUEUED = "queued"
STATUS_PROCESSING = "processing"
STATUS_DONE = "done"
STATUS_FAILED = "failed"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    display_name: Mapped[str] = mapped_column(String(80))
    birth_year: Mapped[int] = mapped_column(Integer)
    consent_analysis: Mapped[bool] = mapped_column(Boolean, default=True)
    consent_training: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    plan_override: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    trial_ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Bumped on password change: tokens carry it, so older tokens stop working.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    sessions: Mapped[List["AnalysisSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class AnalysisSession(Base):
    """One uploaded video. Its ``status`` and ``job_*`` columns are the job queue."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    camera_position: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    orientation: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    status: Mapped[str] = mapped_column(String(20), default=STATUS_UPLOADED, index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Raw upload (never served). Deleted after analysis unless consent_training.
    raw_key: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    raw_retained: Mapped[bool] = mapped_column(Boolean, default=False)
    original_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    video_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Setup preview.
    frame_w: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    frame_h: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    frame_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_s: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    proposed_hoop: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    starting_box: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    proposal_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    preview_key: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    thumbnail_key: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    # Analysis request + results.
    hoop: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    hoop_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    results: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    processing_s: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Job claim (one worker at a time per session).
    job_worker: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    job_claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    job_heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # How many times a job was claimed for this session (a crash-looping video is failed).
    job_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    job_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")
    labels: Mapped[List["Label"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True
    )


LABEL_KIND_CORRECTION = "correction"
LABEL_KIND_MISSED_SHOT = "missed_shot"
SOURCE_APP_CORRECTION = "app_user_correction"
SOURCE_APP_MISSED = "app_user_missed"


class Label(Base):
    """A user's correction of a detected shot, or a shot the app missed."""

    __tablename__ = "labels"
    __table_args__ = (UniqueConstraint("session_id", "shot_id", name="uq_label_session_shot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(20))
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    time_s: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    label_source: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    session: Mapped[AnalysisSession] = relationship(back_populates="labels")


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(40), index=True)
    props: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
