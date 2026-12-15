"""Defect lifecycle operations, triage, filtering, comments, and audit logging."""

from __future__ import annotations

import json
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from backend.config import DEFAULT_PRIORITY_BY_SEVERITY
from backend.models import Bug, BugAuditLog, BugComment, User
from backend.schemas import (
    AuditLogResponse,
    BugAssignRequest,
    BugCreate,
    BugDetailResponse,
    BugSummaryResponse,
    BugTransitionRequest,
    BugTriageRequest,
    CommentCreate,
    CommentResponse,
    ScreenshotMetadata,
)
from backend.services.routing import resolve_default_assignee, validate_assignee
from backend.services.workflow import (
    compute_sla_deadline,
    evaluate_sla,
    get_allowed_next_statuses,
    get_sla_hours,
    utcnow_naive,
    validate_transition,
)


def _parse_screenshot_metadata(raw_json: str | None) -> ScreenshotMetadata | None:
    if not raw_json:
        return None
    return ScreenshotMetadata.model_validate(json.loads(raw_json))


def serialize_bug_summary(
    bug: Bug,
    actor_role: str | None = None,
    now: datetime | None = None,
) -> BugSummaryResponse:
    """Serialize a Bug ORM instance into a BugSummaryResponse."""
    is_breached, sla_delta = evaluate_sla(
        bug.sla_deadline, bug.status, bug.resolved_at, now=now
    )
    return BugSummaryResponse(
        id=bug.id,
        bug_key=bug.bug_key,
        title=bug.title,
        module=bug.module,
        severity=bug.severity,  # type: ignore[arg-type]
        priority=bug.priority,  # type: ignore[arg-type]
        status=bug.status,  # type: ignore[arg-type]
        steps_to_reproduce=bug.steps_to_reproduce,
        expected_result=bug.expected_result,
        actual_result=bug.actual_result,
        environment=bug.environment,
        screenshot_metadata=_parse_screenshot_metadata(bug.screenshot_metadata_json),
        reporter_id=bug.reporter_id,
        reporter_name=bug.reporter.display_name if bug.reporter else bug.reporter_id,
        assignee_id=bug.assignee_id,
        assignee_name=bug.assignee.display_name if bug.assignee else None,
        sla_hours=bug.sla_hours,
        sla_deadline=bug.sla_deadline,
        is_sla_breached=is_breached,
        sla_hours_delta=sla_delta,
        triaged_at=bug.triaged_at,
        resolved_at=bug.resolved_at,
        reopen_count=bug.reopen_count,
        created_at=bug.created_at,
        updated_at=bug.updated_at,
        allowed_next_statuses=get_allowed_next_statuses(bug.status, actor_role),  # type: ignore[arg-type]
    )


def serialize_bug_detail(
    bug: Bug,
    actor_role: str | None = None,
    now: datetime | None = None,
) -> BugDetailResponse:
    """Serialize a Bug ORM instance including comments and audit history."""
    summary = serialize_bug_summary(bug, actor_role=actor_role, now=now)
    comments = [
        CommentResponse(
            id=c.id,
            bug_id=c.bug_id,
            author_id=c.author_id,
            author_name=c.author.display_name if c.author else c.author_id,
            author_role=c.author.role if c.author else "unknown",
            body=c.body,
            created_at=c.created_at,
        )
        for c in bug.comments
    ]
    audit_logs = [
        AuditLogResponse(
            id=log.id,
            bug_id=log.bug_id,
            actor_id=log.actor_id,
            actor_name=log.actor.display_name if log.actor else log.actor_id,
            actor_role=log.actor.role if log.actor else "unknown",
            action=log.action,
            from_state=log.from_state,
            to_state=log.to_state,
            note=log.note,
            created_at=log.created_at,
        )
        for log in bug.audit_logs
    ]
    return BugDetailResponse(**summary.model_dump(), comments=comments, audit_logs=audit_logs)


def _generate_next_bug_key(db: Session) -> str:
    max_id = db.scalar(select(func.max(Bug.id))) or 0
    return f"BUG-{max_id + 1001}"


def _record_audit(
    db: Session,
    bug_id: int,
    actor_id: str,
    action: str,
    from_state: str | None = None,
    to_state: str | None = None,
    note: str | None = None,
) -> None:
    db.add(
        BugAuditLog(
            bug_id=bug_id,
            actor_id=actor_id,
            action=action,
            from_state=from_state,
            to_state=to_state,
            note=note,
        )
    )


def _get_bug_or_404(db: Session, bug_id: int) -> Bug:
    stmt = (
        select(Bug)
        .options(
            selectinload(Bug.reporter),
            selectinload(Bug.assignee),
            selectinload(Bug.comments).selectinload(BugComment.author),
            selectinload(Bug.audit_logs).selectinload(BugAuditLog.actor),
        )
        .where(Bug.id == bug_id)
    )
    bug = db.scalars(stmt).first()
    if bug is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Defect with id {bug_id} not found.",
        )
    return bug


def create_bug(db: Session, payload: BugCreate, actor: User) -> BugDetailResponse:
    """Create a new defect in Open status with initial SLA deadline and audit log."""
    now = utcnow_naive()
    priority = payload.priority or DEFAULT_PRIORITY_BY_SEVERITY[payload.severity]
    sla_hours = get_sla_hours(payload.severity)
    sla_deadline = compute_sla_deadline(now, payload.severity)

    bug = Bug(
        bug_key=_generate_next_bug_key(db),
        title=payload.title,
        module=payload.module,
        severity=payload.severity,
        priority=priority,
        status="Open",
        steps_to_reproduce=payload.steps_to_reproduce,
        expected_result=payload.expected_result,
        actual_result=payload.actual_result,
        environment=payload.environment,
        screenshot_metadata_json=(
            payload.screenshot_metadata.model_dump_json()
            if payload.screenshot_metadata
            else None
        ),
        reporter_id=actor.id,
        assignee_id=None,
        sla_hours=sla_hours,
        sla_deadline=sla_deadline,
        created_at=now,
        updated_at=now,
    )
    db.add(bug)
    db.flush()

    _record_audit(
        db,
        bug_id=bug.id,
        actor_id=actor.id,
        action="BUG_SUBMITTED",
        from_state=None,
        to_state="Open",
        note=f"Submitted with severity {bug.severity} ({bug.priority}) in {bug.module}.",
    )
    db.commit()
    return serialize_bug_detail(_get_bug_or_404(db, bug.id), actor_role=actor.role)


def list_bugs(
    db: Session,
    *,
    severity: str | None = None,
    status_filter: str | None = None,
    module: str | None = None,
    assignee_id: str | None = None,
    search: str | None = None,
    sla_breached: bool | None = None,
    actor_role: str | None = None,
) -> list[BugSummaryResponse]:
    """List defects matching optional filters."""
    stmt = (
        select(Bug)
        .options(selectinload(Bug.reporter), selectinload(Bug.assignee))
        .order_by(Bug.created_at.desc(), Bug.id.desc())
    )
    if severity:
        stmt = stmt.where(Bug.severity == severity)
    if status_filter:
        stmt = stmt.where(Bug.status == status_filter)
    if module:
        stmt = stmt.where(Bug.module == module)
    if assignee_id:
        stmt = stmt.where(Bug.assignee_id == assignee_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Bug.title.ilike(term),
                Bug.bug_key.ilike(term),
                Bug.module.ilike(term),
                Bug.actual_result.ilike(term),
            )
        )

    bugs = db.scalars(stmt).all()
    now = utcnow_naive()
    summaries = [serialize_bug_summary(b, actor_role=actor_role, now=now) for b in bugs]
    if sla_breached is not None:
        summaries = [s for s in summaries if s.is_sla_breached == sla_breached]
    return summaries


def get_bug_detail(
    db: Session, bug_id: int, actor_role: str | None = None
) -> BugDetailResponse:
    """Return full defect details, comments, and audit history."""
    bug = _get_bug_or_404(db, bug_id)
    return serialize_bug_detail(bug, actor_role=actor_role)


def triage_bug(
    db: Session, bug_id: int, payload: BugTriageRequest, actor: User
) -> BugDetailResponse:
    """Triage an Open or Reopened defect (qa_lead only), updating severity/SLA and routing."""
    if actor.role != "qa_lead":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only users with 'qa_lead' role can triage defects.",
        )

    bug = _get_bug_or_404(db, bug_id)
    validate_transition(bug.status, "Triaged", actor.role)

    previous_status = bug.status
    now = utcnow_naive()

    notes: list[str] = []
    if payload.severity and payload.severity != bug.severity:
        old_sev = bug.severity
        bug.severity = payload.severity
        bug.sla_hours = get_sla_hours(payload.severity)
        bug.sla_deadline = compute_sla_deadline(bug.created_at, payload.severity)
        notes.append(f"Severity adjusted {old_sev} -> {payload.severity}")

    if payload.priority and payload.priority != bug.priority:
        old_prio = bug.priority
        bug.priority = payload.priority
        notes.append(f"Priority adjusted {old_prio} -> {payload.priority}")
    elif payload.severity and not payload.priority:
        bug.priority = DEFAULT_PRIORITY_BY_SEVERITY[bug.severity]

    if payload.assignee_id:
        assignee = validate_assignee(db, payload.assignee_id)
        bug.assignee_id = assignee.id
        notes.append(f"Assigned to {assignee.display_name}")
    elif payload.auto_route:
        routed = resolve_default_assignee(db, bug.module)
        if routed:
            bug.assignee_id = routed.id
            notes.append(f"Auto-routed to {routed.display_name}")

    bug.status = "Triaged"
    if bug.triaged_at is None:
        bug.triaged_at = now
    bug.updated_at = now

    if payload.note:
        notes.append(payload.note.strip())

    _record_audit(
        db,
        bug_id=bug.id,
        actor_id=actor.id,
        action="BUG_TRIAGED",
        from_state=previous_status,
        to_state="Triaged",
        note="; ".join(notes) if notes else "Triaged by QA Lead.",
    )
    db.commit()
    return serialize_bug_detail(_get_bug_or_404(db, bug.id), actor_role=actor.role)


def transition_bug(
    db: Session, bug_id: int, payload: BugTransitionRequest, actor: User
) -> BugDetailResponse:
    """Execute a strictly guarded state-machine transition on a defect."""
    bug = _get_bug_or_404(db, bug_id)
    previous_status = bug.status
    target_status = payload.target_status

    validate_transition(previous_status, target_status, actor.role)

    now = utcnow_naive()
    notes: list[str] = []

    if payload.assignee_id:
        if actor.role not in {"qa_lead", "developer"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only QA Leads or Developers can update assignee during transition.",
            )
        assignee = validate_assignee(db, payload.assignee_id)
        bug.assignee_id = assignee.id
        notes.append(f"Assignee set to {assignee.display_name}")
    elif target_status == "In Progress" and bug.assignee_id is None and actor.role == "developer":
        bug.assignee_id = actor.id
        notes.append(f"Claimed by {actor.display_name}")

    bug.status = target_status
    bug.updated_at = now

    if target_status == "Triaged" and bug.triaged_at is None:
        bug.triaged_at = now
    elif target_status == "Verified Closed":
        bug.resolved_at = now
    elif target_status == "Reopened":
        bug.reopen_count += 1
        bug.resolved_at = None

    if payload.note:
        notes.append(payload.note.strip())

    _record_audit(
        db,
        bug_id=bug.id,
        actor_id=actor.id,
        action="STATUS_TRANSITION",
        from_state=previous_status,
        to_state=target_status,
        note="; ".join(notes) if notes else f"Transitioned {previous_status} -> {target_status}.",
    )
    db.commit()
    return serialize_bug_detail(_get_bug_or_404(db, bug.id), actor_role=actor.role)


def assign_bug(
    db: Session, bug_id: int, payload: BugAssignRequest, actor: User
) -> BugDetailResponse:
    """Assign or auto-route a defect to a valid developer or QA Lead."""
    if actor.role not in {"qa_lead", "developer"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reporters cannot reassign defects.",
        )

    bug = _get_bug_or_404(db, bug_id)

    if payload.auto_route:
        assignee = resolve_default_assignee(db, bug.module)
        if assignee is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No assignable developer available for module '{bug.module}'.",
            )
    elif payload.assignee_id:
        assignee = validate_assignee(db, payload.assignee_id)
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide either 'assignee_id' or set 'auto_route=true'.",
        )

    old_assignee = bug.assignee.display_name if bug.assignee else "Unassigned"
    bug.assignee_id = assignee.id
    bug.updated_at = utcnow_naive()

    note = f"Reassigned from {old_assignee} to {assignee.display_name}"
    if payload.note:
        note = f"{note}; {payload.note.strip()}"

    _record_audit(
        db,
        bug_id=bug.id,
        actor_id=actor.id,
        action="BUG_ASSIGNED",
        from_state=bug.status,
        to_state=bug.status,
        note=note,
    )
    db.commit()
    return serialize_bug_detail(_get_bug_or_404(db, bug.id), actor_role=actor.role)


def add_comment(
    db: Session, bug_id: int, payload: CommentCreate, actor: User
) -> CommentResponse:
    """Attach a discussion comment to an existing defect."""
    bug = _get_bug_or_404(db, bug_id)
    comment = BugComment(bug_id=bug.id, author_id=actor.id, body=payload.body)
    db.add(comment)
    db.flush()

    _record_audit(
        db,
        bug_id=bug.id,
        actor_id=actor.id,
        action="COMMENT_ADDED",
        from_state=bug.status,
        to_state=bug.status,
        note=payload.body[:140],
    )
    db.commit()
    db.refresh(comment)
    return CommentResponse(
        id=comment.id,
        bug_id=comment.bug_id,
        author_id=actor.id,
        author_name=actor.display_name,
        author_role=actor.role,
        body=comment.body,
        created_at=comment.created_at,
    )
