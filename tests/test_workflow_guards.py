"""Tests for strict state-machine transition guards and non-QA closure blocks."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import DEVELOPER_ID, QA_LEAD_ID, REPORTER_ID, valid_bug_payload


def _create_open_bug(client: TestClient) -> int:
    resp = client.post(
        "/api/bugs",
        headers={"X-User-Id": REPORTER_ID},
        json=valid_bug_payload(),
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_blocks_illegal_open_to_verified_closed_skip(clean_client: TestClient) -> None:
    bug_id = _create_open_bug(clean_client)

    # Even QA Lead cannot skip Open -> Verified Closed
    resp = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"target_status": "Verified Closed"},
    )
    assert resp.status_code == 400
    assert "Illegal state transition" in resp.json()["detail"]


def test_blocks_other_illegal_state_skips_and_noop(clean_client: TestClient) -> None:
    bug_id = _create_open_bug(clean_client)

    # Open -> In Progress is blocked (must go through Triaged)
    skip_to_prog = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "In Progress"},
    )
    assert skip_to_prog.status_code == 400

    # Open -> Open no-op is blocked
    noop = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"target_status": "Open"},
    )
    assert noop.status_code == 400


def test_blocks_non_qa_close_by_developer_and_reporter(clean_client: TestClient) -> None:
    bug_id = _create_open_bug(clean_client)

    # Advance cleanly to Ready for QA
    assert (
        clean_client.post(
            f"/api/bugs/{bug_id}/triage",
            headers={"X-User-Id": QA_LEAD_ID},
            json={"auto_route": True},
        ).status_code
        == 200
    )
    assert (
        clean_client.post(
            f"/api/bugs/{bug_id}/transition",
            headers={"X-User-Id": DEVELOPER_ID},
            json={"target_status": "In Progress"},
        ).status_code
        == 200
    )
    assert (
        clean_client.post(
            f"/api/bugs/{bug_id}/transition",
            headers={"X-User-Id": DEVELOPER_ID},
            json={"target_status": "Ready for QA"},
        ).status_code
        == 200
    )

    # Developer CANNOT close Ready for QA -> Verified Closed
    dev_close = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "Verified Closed"},
    )
    assert dev_close.status_code == 403
    assert "not permitted" in dev_close.json()["detail"]

    # Reporter CANNOT close Ready for QA -> Verified Closed
    rep_close = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": REPORTER_ID},
        json={"target_status": "Verified Closed"},
    )
    assert rep_close.status_code == 403


def test_full_lifecycle_open_to_verified_closed_and_audit_logs(clean_client: TestClient) -> None:
    bug_id = _create_open_bug(clean_client)

    triage = clean_client.post(
        f"/api/bugs/{bug_id}/triage",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"severity": "Critical", "auto_route": True},
    )
    assert triage.status_code == 200
    assert triage.json()["status"] == "Triaged"
    assert triage.json()["triaged_at"] is not None

    in_prog = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "In Progress", "note": "Investigating SQL query"},
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["status"] == "In Progress"

    ready_qa = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": DEVELOPER_ID},
        json={"target_status": "Ready for QA", "note": "PR #42 merged"},
    )
    assert ready_qa.status_code == 200

    closed = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"target_status": "Verified Closed", "note": "Verified on QA staging"},
    )
    assert closed.status_code == 200
    body = closed.json()
    assert body["status"] == "Verified Closed"
    assert body["resolved_at"] is not None
    assert len(body["audit_logs"]) == 5


def test_reopen_from_ready_for_qa_and_verified_closed(clean_client: TestClient) -> None:
    bug_id = _create_open_bug(clean_client)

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

    # QA Lead fails verification -> Reopened
    reopen_1 = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": QA_LEAD_ID},
        json={"target_status": "Reopened", "note": "Still reproduces on Firefox"},
    )
    assert reopen_1.status_code == 200
    assert reopen_1.json()["reopen_count"] == 1

    # Developer picks up Reopened -> In Progress -> Ready for QA -> QA Lead closes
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

    # Reporter can reopen a Verified Closed defect if regression occurs
    reopen_2 = clean_client.post(
        f"/api/bugs/{bug_id}/transition",
        headers={"X-User-Id": REPORTER_ID},
        json={"target_status": "Reopened", "note": "Regressed after hotfix"},
    )
    assert reopen_2.status_code == 200
    assert reopen_2.json()["reopen_count"] == 2
    assert reopen_2.json()["resolved_at"] is None
