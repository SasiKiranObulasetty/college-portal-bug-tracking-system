"""Strict defect state-machine guards, role permissions, and SLA calculations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status

from backend.config import SLA_HOURS_BY_SEVERITY, STATUSES

# Explicit finite state machine: current_state -> allowed target states
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "Open": ("Triaged",),
    "Triaged": ("In Progress",),
    "In Progress": ("Ready for QA",),
    "Ready for QA": ("Verified Closed", "Reopened"),
    "Verified Closed": ("Reopened",),
    "Reopened": ("In Progress", "Triaged"),
}

# Role-based access control per valid transition
TRANSITION_ROLE_MATRIX: dict[tuple[str, str], frozenset[str]] = {
    ("Open", "Triaged"): frozenset({"qa_lead"}),
    ("Triaged", "In Progress"): frozenset({"developer", "qa_lead"}),
    ("In Progress", "Ready for QA"): frozenset({"developer", "qa_lead"}),
    ("Ready for QA", "Verified Closed"): frozenset({"qa_lead"}),
    ("Ready for QA", "Reopened"): frozenset({"qa_lead"}),
    ("Verified Closed", "Reopened"): frozenset({"qa_lead", "reporter"}),
    ("Reopened", "In Progress"): frozenset({"developer", "qa_lead"}),
    ("Reopened", "Triaged"): frozenset({"qa_lead"}),
}


def utcnow_naive() -> datetime:
    """Return current UTC timestamp without tzinfo for SQLite comparison."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_sla_hours(severity: str) -> int:
    """Return SLA hours target for the given severity."""
    if severity not in SLA_HOURS_BY_SEVERITY:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported severity '{severity}'.",
        )
    return SLA_HOURS_BY_SEVERITY[severity]


def compute_sla_deadline(created_at: datetime, severity: str) -> datetime:
    """Compute SLA deadline from ticket creation timestamp and severity."""
    return created_at + timedelta(hours=get_sla_hours(severity))


def evaluate_sla(
    sla_deadline: datetime,
    ticket_status: str,
    resolved_at: datetime | None,
    now: datetime | None = None,
) -> tuple[bool, float]:
    """Return (is_breached, hours_delta_from_deadline).

    Positive delta means hours remaining before deadline; negative means hours overdue.
    """
    reference_time = (
        resolved_at
        if ticket_status == "Verified Closed" and resolved_at is not None
        else (now or utcnow_naive())
    )
    delta_hours = round((sla_deadline - reference_time).total_seconds() / 3600.0, 2)
    return (reference_time > sla_deadline, delta_hours)


def validate_transition(current_status: str, target_status: str, actor_role: str) -> None:
    """Enforce state-machine transitions and role-level authorization.

    Raises:
        HTTPException(400): If the state transition itself is illegal or a no-op.
        HTTPException(403): If the transition is structurally valid but forbidden for actor_role.
    """
    if current_status not in STATUSES or target_status not in STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid workflow status transition '{current_status}' -> '{target_status}'.",
        )

    if current_status == target_status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Defect is already in '{current_status}' state.",
        )

    allowed_targets = ALLOWED_TRANSITIONS.get(current_status, ())
    if target_status not in allowed_targets:
        allowed_str = ", ".join(allowed_targets) if allowed_targets else "none"
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Illegal state transition: '{current_status}' -> '{target_status}'. "
                f"Allowed next state(s): {allowed_str}."
            ),
        )

    permitted_roles = TRANSITION_ROLE_MATRIX.get((current_status, target_status), frozenset())
    if actor_role not in permitted_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Role '{actor_role}' is not permitted to transition from "
                f"'{current_status}' to '{target_status}'. "
                f"Required role(s): {', '.join(sorted(permitted_roles))}."
            ),
        )


def get_allowed_next_statuses(current_status: str, actor_role: str | None = None) -> list[str]:
    """Return allowed next states for current_status, optionally filtered by actor_role."""
    targets = ALLOWED_TRANSITIONS.get(current_status, ())
    if actor_role is None:
        return list(targets)
    return [
        target
        for target in targets
        if actor_role in TRANSITION_ROLE_MATRIX.get((current_status, target), frozenset())
    ]
