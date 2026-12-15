"""Idempotent database seed loader for realistic college portal QA data."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import DEFAULT_SEED_FILE
from backend.models import Bug, BugAuditLog, ModuleBaseline, User
from backend.services.workflow import compute_sla_deadline, get_sla_hours, utcnow_naive


def seed_if_empty(db: Session, seed_path: Path = DEFAULT_SEED_FILE) -> None:
    """Populate users, module baselines, and sample bugs when the database is empty."""
    existing_users = db.scalar(select(func.count()).select_from(User)) or 0
    if existing_users > 0:
        return

    if not seed_path.exists():
        return

    payload = json.loads(seed_path.read_text(encoding="utf-8"))

    for user_row in payload.get("users", []):
        db.add(User(**user_row))
    db.flush()

    for baseline_row in payload.get("module_baselines", []):
        db.add(ModuleBaseline(**baseline_row))
    db.flush()

    now = utcnow_naive()
    for idx, bug_row in enumerate(payload.get("bugs", []), start=1):
        age_hours = float(bug_row.get("age_hours", 1))
        created_at = now - timedelta(hours=age_hours)
        triaged_after = bug_row.get("triaged_after_hours")
        resolved_after = bug_row.get("resolved_after_hours")

        triaged_at = (
            created_at + timedelta(hours=float(triaged_after))
            if triaged_after is not None
            else None
        )
        resolved_at = (
            created_at + timedelta(hours=float(resolved_after))
            if resolved_after is not None
            else None
        )

        severity = bug_row["severity"]
        sla_hours = get_sla_hours(severity)
        sla_deadline = compute_sla_deadline(created_at, severity)
        screenshot = bug_row.get("screenshot_metadata")

        bug = Bug(
            bug_key=f"BUG-{1000 + idx}",
            title=bug_row["title"],
            module=bug_row["module"],
            severity=severity,
            priority=bug_row["priority"],
            status=bug_row["status"],
            steps_to_reproduce=bug_row["steps_to_reproduce"],
            expected_result=bug_row["expected_result"],
            actual_result=bug_row["actual_result"],
            environment=bug_row.get("environment"),
            screenshot_metadata_json=json.dumps(screenshot) if screenshot else None,
            reporter_id=bug_row["reporter_id"],
            assignee_id=bug_row.get("assignee_id"),
            sla_hours=sla_hours,
            sla_deadline=sla_deadline,
            triaged_at=triaged_at,
            resolved_at=resolved_at,
            reopen_count=bug_row.get("reopen_count", 0),
            created_at=created_at,
            updated_at=resolved_at or triaged_at or created_at,
        )
        db.add(bug)
        db.flush()

        db.add(
            BugAuditLog(
                bug_id=bug.id,
                actor_id=bug.reporter_id,
                action="BUG_SUBMITTED",
                from_state=None,
                to_state="Open",
                note=f"Seeded defect in {bug.module} ({bug.severity}/{bug.priority}).",
                created_at=created_at,
            )
        )
        if bug.status != "Open":
            db.add(
                BugAuditLog(
                    bug_id=bug.id,
                    actor_id="usr-qa-lead-01",
                    action="BUG_TRIAGED",
                    from_state="Open",
                    to_state=bug.status,
                    note="Seeded workflow state.",
                    created_at=triaged_at or created_at,
                )
            )

    db.commit()
