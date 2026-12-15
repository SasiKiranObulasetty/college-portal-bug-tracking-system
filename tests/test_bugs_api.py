"""Integration tests for defect submission, validation, filtering, and comments."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import QA_LEAD_ID, REPORTER_ID, valid_bug_payload


def test_health_and_frontend_served(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    assert "College Portal Bug Tracker" in home.text

    meta = client.get("/api/meta")
    assert meta.status_code == 200
    assert "Critical" in meta.json()["severities"]
    assert "Verified Closed" in meta.json()["statuses"]


def test_submit_bug_with_screenshot_metadata(clean_client: TestClient) -> None:
    resp = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(),
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "Open"
    assert data["severity"] == "High"
    assert data["priority"] == "P1"
    assert data["sla_hours"] == 24
    assert data["screenshot_metadata"]["filename"] == "enroll_500.png"
    assert data["reporter_id"] == REPORTER_ID
    assert len(data["audit_logs"]) == 1
    assert data["audit_logs"][0]["action"] == "BUG_SUBMITTED"


def test_submit_bug_validation_rejects_blank_and_invalid_module(clean_client: TestClient) -> None:
    blank_title = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(title="     "),
    )
    assert blank_title.status_code == 422

    bad_module = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(module="Unknown Module"),
    )
    assert bad_module.status_code == 422

    oversize_shot = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(
            screenshot_metadata={
                "filename": "huge.png",
                "mime_type": "image/png",
                "size_kb": 50000,
            }
        ),
    )
    assert oversize_shot.status_code == 422


def test_list_bugs_filters_by_severity_status_module_and_search(clean_client: TestClient) -> None:
    clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(
            title="SSO login timeout on mobile",
            module="Auth & SSO",
            severity="Critical",
            priority="P0",
        ),
    )
    clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(
            title="Library footer spacing glitch",
            module="Library Portal",
            severity="Low",
            priority="P3",
        ),
    )

    crit = clean_client.get("/api/bugs", params={"severity": "Critical"}).json()
    assert len(crit) == 1
    assert crit[0]["module"] == "Auth & SSO"

    search = clean_client.get("/api/bugs", params={"search": "footer"}).json()
    assert len(search) == 1
    assert search[0]["severity"] == "Low"

    open_list = clean_client.get("/api/bugs", params={"status": "Open"}).json()
    assert len(open_list) == 2


def test_get_nonexistent_bug_returns_404(client: TestClient) -> None:
    resp = client.get("/api/bugs/999999")
    assert resp.status_code == 404


def test_add_comment_and_audit_trail(clean_client: TestClient) -> None:
    created = clean_client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(),
    ).json()
    bug_id = created["id"]

    comment_resp = clean_client.post(
        f"/api/bugs/{bug_id}/comments",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"body": "Reproduced on staging build 2026.12.14."},
    )
    assert comment_resp.status_code == 201
    assert comment_resp.json()["author_role"] == "qa_lead"

    detail = clean_client.get(f"/api/bugs/{bug_id}").json()
    assert len(detail["comments"]) == 1
    assert any(log["action"] == "COMMENT_ADDED" for log in detail["audit_logs"])
