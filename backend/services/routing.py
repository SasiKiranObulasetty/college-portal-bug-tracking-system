"""Assignee validation and module-based defect routing service."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import ModuleBaseline, User

ASSIGNABLE_ROLES = frozenset({"developer", "qa_lead"})


def validate_assignee(db: Session, assignee_id: str) -> User:
    """Ensure the target assignee exists and holds an assignable engineering/QA role."""
    user = db.get(User, assignee_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Assignee user '{assignee_id}' not found.",
        )
    if user.role not in ASSIGNABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"User '{user.username}' has role '{user.role}' and cannot be assigned defects. "
                "Assignees must have 'developer' or 'qa_lead' role."
            ),
        )
    return user


def resolve_default_assignee(db: Session, module: str) -> User | None:
    """Resolve the default assignee for a college portal module."""
    baseline = db.get(ModuleBaseline, module)
    if baseline and baseline.default_assignee_id:
        candidate = db.get(User, baseline.default_assignee_id)
        if candidate and candidate.role in ASSIGNABLE_ROLES:
            return candidate

    specialty_dev = db.scalars(
        select(User).where(User.role == "developer", User.specialty_module == module)
    ).first()
    if specialty_dev:
        return specialty_dev

    fallback_dev = db.scalars(
        select(User).where(User.role == "developer").order_by(User.id)
    ).first()
    return fallback_dev
