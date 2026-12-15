"""SQLAlchemy ORM models for users, defects, audit trail, comments, and baselines."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db import Base


def utcnow() -> datetime:
    """Return naive UTC timestamp consistent with SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    """Portal user with role-based access control."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    specialty_module: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class ModuleBaseline(Base):
    """Module code size baseline (KLOC) and default routing owner."""

    __tablename__ = "module_baselines"

    module: Mapped[str] = mapped_column(String(80), primary_key=True)
    kloc: Mapped[float] = mapped_column(Float, nullable=False)
    default_assignee_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    default_assignee: Mapped[User | None] = relationship("User")


class Bug(Base):
    """Core defect ticket entity with workflow state, SLA deadline, and metadata."""

    __tablename__ = "bugs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bug_key: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    module: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Open", index=True)

    steps_to_reproduce: Mapped[str] = mapped_column(Text, nullable=False)
    expected_result: Mapped[str] = mapped_column(Text, nullable=False)
    actual_result: Mapped[str] = mapped_column(Text, nullable=False)
    environment: Mapped[str | None] = mapped_column(String(120), nullable=True)
    screenshot_metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    reporter_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    assignee_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    sla_deadline: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    triaged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reopen_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    reporter: Mapped[User] = relationship("User", foreign_keys=[reporter_id])
    assignee: Mapped[User | None] = relationship("User", foreign_keys=[assignee_id])
    comments: Mapped[list[BugComment]] = relationship(
        "BugComment", back_populates="bug", cascade="all, delete-orphan", order_by="BugComment.created_at"
    )
    audit_logs: Mapped[list[BugAuditLog]] = relationship(
        "BugAuditLog", back_populates="bug", cascade="all, delete-orphan", order_by="BugAuditLog.created_at"
    )


class BugComment(Base):
    """Discussion comment attached to a defect ticket."""

    __tablename__ = "bug_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bug_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("bugs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    bug: Mapped[Bug] = relationship("Bug", back_populates="comments")
    author: Mapped[User] = relationship("User")


class BugAuditLog(Base):
    """Immutable audit event recording state transitions, assignments, and triage."""

    __tablename__ = "bug_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bug_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("bugs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    bug: Mapped[Bug] = relationship("Bug", back_populates="audit_logs")
    actor: Mapped[User] = relationship("User")
