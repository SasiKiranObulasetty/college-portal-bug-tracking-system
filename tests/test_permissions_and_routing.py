"""Tests for RBAC authentication/authorization checks and module assignee routing."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import DEVELOPER_ID, QA_LEAD_ID, REPORTER_ID, valid_bug_payload


def test_missing_or_unknown_actor_returns_401(clean_client: TestClient) -> None:
    missing = clean_client.post("/api/bugs", json=valid_bug_payload())
    assert missing.status_code == 401

    unknown = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": "usr-ghost-99"},
        json=valid_bug_payload(),
    )
    assert unknown.status_code == 401


def test_non_qa_lead_cannot_triage_bug(clean_client: TestClient) -> None:
    bug_id = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(),
    ).json()["id"]

    rep_triage = clean_client.post(
        f"/api/bugs/{bug_id}/triage",
        headers={"X-User-Id": REPORTER_ID},
        json={"auto_route": True},
    )
    assert rep_triage.status_code == 403

    dev_triage = clean_client.post(
        f"/api/bugs/{bug_id}/triage",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"auto_route": True},
    )
    assert dev_triage.status_code == 403


def test_triage_auto_routes_to_module_default_developer(clean_client: TestClient) -> None:
    # Fee & Billing maps to usr-dev-02 in module_baselines
    bug_id = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Fee & Billing", severity="Medium"),
    ).json()["id"]

    triaged = clean_client.post(
        f"/api/bugs/{bug_id}/triage",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"severity": "Critical", "auto_route": True},
    )
    assert triaged.status_code == 200
    body = triaged.json()
    assert body["assignee_id"] == "usr-dev-02"
    assert body["severity"] == "Critical"
    assert body["sla_hours"] == 4


def test_assigning_to_reporter_is_blocked_with_400(clean_client: TestClient) -> None:
    bug_id = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(),
    ).json()["id"]

    bad_assign = clean_client.post(
        f"/api/bugs/{bug_id}/assign",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"assignee_id": REPORTER_ID, "auto_route": False},
    )
    assert bad_assign.status_code == 400
    assert "cannot be assigned defects" in bad_assign.json()["detail"]


def test_reporter_cannot_reassign_defect(clean_client: TestClient) -> None:
    bug_id = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(),
    ).json()["id"]

    resp = clean_client.post(
        f"/api/bugs/{bug_id}/assign",
        headers={"X-User-Id": REPORTER_ID},
        json={"assignee_id": DEVELOPER_ID},
    )
    assert resp.status_code == 403
