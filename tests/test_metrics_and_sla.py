"""Tests for severity metrics, SLA breach detection, and module defect density."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from backend.db import get_session_factory
from backend.models import Bug
from tests.conftest import DEVELOPER_ID, QA_LEAD_ID, REPORTER_ID, valid_bug_payload


def test_severity_and_status_metrics_counts(clean_client: TestClient) -> None:
    clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Auth & SSO", severity="Critical", priority="P0"),
    )
    b2 = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Auth & SSO", severity="High", priority="P1"),
    ).json()
    clean_client.post(
        f"/api/bugs/{b2['id']}/triage",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"auto_route": True},
    )

    metrics = clean_client.get("/api/metrics").json()
    assert metrics["total_bugs"] == 2
    assert metrics["active_bugs"] == 2
    assert metrics["by_severity"]["Critical"] == 1
    assert metrics["by_severity"]["High"] == 1
    assert metrics["by_severity"]["Medium"] == 0
    assert metrics["by_status"]["Open"] == 1
    assert metrics["by_status"]["Triaged"] == 1


def test_sla_breach_detection_and_compliance_rate(clean_client: TestClient) -> None:
    b1 = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Fee & Billing", severity="Critical", priority="P0"),
    ).json()
    clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Library Portal", severity="Low", priority="P3"),
    )

    # Simulate b1 being created 12 hours ago (exceeding 4h Critical SLA)
    session_factory = get_session_factory()
    with session_factory() as db:
        bug = db.get(Bug, b1["id"])
        assert bug is not None
        bug.created_at = bug.created_at - timedelta(hours=12)
        bug.sla_deadline = bug.created_at + timedelta(hours=4)
        db.commit()

    breached_list = clean_client.get("/api/bugs", params={"sla_breached": "true"}).json()
    assert len(breached_list) == 1
    assert breached_list[0]["id"] == b1["id"]
    assert breached_list[0]["is_sla_breached"] is True

    metrics = clean_client.get("/api/metrics").json()
    assert metrics["sla_breached_count"] == 1
    assert metrics["sla_within_count"] == 1
    assert metrics["sla_compliance_rate_pct"] == 50.0


def test_module_defect_density_per_kloc_and_weighted_score(clean_client: TestClient) -> None:
    # Auth & SSO has 9.4 KLOC in seed_data.json
    clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Auth & SSO", severity="Critical", priority="P0"),
    )
    clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Auth & SSO", severity="Medium", priority="P2"),
    )

    metrics = clean_client.get("/api/metrics").json()
    auth_row = next(r for r in metrics["module_defect_density"] if r["module"] == "Auth & SSO")
    assert auth_row["kloc"] == 9.4
    assert auth_row["total_bugs"] == 2
    assert auth_row["critical_bugs"] == 1
    assert auth_row["weighted_defect_score"] == 6  # 4 (Critical) + 2 (Medium)
    assert auth_row["defect_density_per_kloc"] == round(2 / 9.4, 3)


def test_reopen_rate_and_mttr_calculation(clean_client: TestClient) -> None:
    bug_id = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Admissions", severity="Medium", priority="P2"),
    ).json()["id"]

    clean_client.post(
        f"/api/bugs/{bug_id}/triage",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"auto_route": True},
    )
    clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "In Progress"},
    )
    clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "Ready for QA"},
    )
    clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"target_status": "Reopened"},
    )
    clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "In Progress"},
    )
    clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "Ready for QA"},
    )
    clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"target_status": "Verified Closed"},
    )

    metrics = clean_client.get("/api/metrics").json()
    assert metrics["closed_bugs"] == 1
    assert metrics["reopen_rate_pct"] == 100.0
    assert metrics["avg_time_to_triage_hours"] is not None
    assert metrics["avg_time_to_resolve_hours"] is not None
