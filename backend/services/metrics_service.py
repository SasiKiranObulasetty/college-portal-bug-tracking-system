"""SLA compliance, severity distribution, and module defect-density metrics."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import (
    ACTIVE_STATUSES,
    MODULES,
    PRIORITIES,
    SEVERITIES,
    SEVERITY_WEIGHTS,
    STATUSES,
)
from backend.models import Bug, ModuleBaseline
from backend.schemas import MetricsResponse, ModuleDensityMetric
from backend.services.workflow import evaluate_sla, utcnow_naive


def compute_metrics(db: Session) -> MetricsResponse:
    """Compute real-time QA defect, SLA compliance, MTTR/MTTT, and defect-density metrics."""
    bugs = db.scalars(select(Bug)).all()
    baselines = {b.module: b for b in db.scalars(select(ModuleBaseline)).all()}
    now = utcnow_naive()

    by_severity = {sev: 0 for sev in SEVERITIES}
    by_status = {st: 0 for st in STATUSES}
    by_priority = {prio: 0 for prio in PRIORITIES}

    active_count = 0
    closed_count = 0
    reopened_count = 0
    reopen_events = 0
    sla_breached_count = 0
    sla_within_count = 0

    triage_durations: list[float] = []
    resolve_durations: list[float] = []

    module_stats: dict[str, dict[str, int]] = {
        mod: {
            "total": 0,
            "active": 0,
            "critical": 0,
            "weighted": 0,
            "breached": 0,
        }
        for mod in MODULES
    }

    for bug in bugs:
        if bug.severity in by_severity:
            by_severity[bug.severity] += 1
        if bug.status in by_status:
            by_status[bug.status] += 1
        if bug.priority in by_priority:
            by_priority[bug.priority] += 1

        if bug.status in ACTIVE_STATUSES:
            active_count += 1
        if bug.status == "Verified Closed":
            closed_count += 1
        if bug.status == "Reopened":
            reopened_count += 1
        if bug.reopen_count > 0:
            reopen_events += 1

        is_breached, _ = evaluate_sla(
            bug.sla_deadline, bug.status, bug.resolved_at, now=now
        )
        if is_breached:
            sla_breached_count += 1
        else:
            sla_within_count += 1

        if bug.triaged_at is not None:
            triage_hrs = max(
                0.0, (bug.triaged_at - bug.created_at).total_seconds() / 3600.0
            )
            triage_durations.append(triage_hrs)

        if bug.resolved_at is not None:
            resolve_hrs = max(
                0.0, (bug.resolved_at - bug.created_at).total_seconds() / 3600.0
            )
            resolve_durations.append(resolve_hrs)

        m_stat = module_stats.setdefault(
            bug.module,
            {"total": 0, "active": 0, "critical": 0, "weighted": 0, "breached": 0},
        )
        m_stat["total"] += 1
        if bug.status in ACTIVE_STATUSES:
            m_stat["active"] += 1
        if bug.severity == "Critical":
            m_stat["critical"] += 1
        m_stat["weighted"] += SEVERITY_WEIGHTS.get(bug.severity, 1)
        if is_breached:
            m_stat["breached"] += 1

    total_bugs = len(bugs)
    sla_compliance = (
        round((sla_within_count / total_bugs) * 100.0, 2) if total_bugs > 0 else 100.0
    )
    reopen_rate = (
        round((reopen_events / total_bugs) * 100.0, 2) if total_bugs > 0 else 0.0
    )
    avg_triage = (
        round(sum(triage_durations) / len(triage_durations), 2)
        if triage_durations
        else None
    )
    avg_resolve = (
        round(sum(resolve_durations) / len(resolve_durations), 2)
        if resolve_durations
        else None
    )

    density_rows: list[ModuleDensityMetric] = []
    for mod in sorted(module_stats.keys()):
        stat = module_stats[mod]
        baseline = baselines.get(mod)
        kloc = baseline.kloc if baseline and baseline.kloc > 0 else 10.0
        density = round(stat["total"] / kloc, 3)
        density_rows.append(
            ModuleDensityMetric(
                module=mod,
                kloc=kloc,
                total_bugs=stat["total"],
                active_bugs=stat["active"],
                critical_bugs=stat["critical"],
                weighted_defect_score=stat["weighted"],
                defect_density_per_kloc=density,
                sla_breached_count=stat["breached"],
                default_assignee_id=baseline.default_assignee_id if baseline else None,
            )
        )

    density_rows.sort(
        key=lambda row: (row.defect_density_per_kloc, row.weighted_defect_score),
        reverse=True,
    )

    return MetricsResponse(
        total_bugs=total_bugs,
        active_bugs=active_count,
        closed_bugs=closed_count,
        reopened_bugs=reopened_count,
        reopen_rate_pct=reopen_rate,
        sla_breached_count=sla_breached_count,
        sla_within_count=sla_within_count,
        sla_compliance_rate_pct=sla_compliance,
        avg_time_to_triage_hours=avg_triage,
        avg_time_to_resolve_hours=avg_resolve,
        by_severity=by_severity,
        by_status=by_status,
        by_priority=by_priority,
        module_defect_density=density_rows,
    )
