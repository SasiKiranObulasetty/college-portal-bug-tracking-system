"""Shared pytest fixtures with isolated temporary SQLite databases."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJ_DIR = Path(__file__).resolve().parent.parent
if str(PROJ_DIR) not in sys.path:
    sys.path.insert(0, str(PROJ_DIR))

from backend.app import app  # noqa: E402
from backend.db import get_session_factory, init_db  # noqa: E402
from backend.models import Bug, BugAuditLog, BugComment  # noqa: E402

REPORTER_ID = "usr-reporter-01"
DEVELOPER_ID = "usr-dev-01"
QA_LEAD_ID = "usr-qa-lead-01"


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_bug_tracker.db"
    monkeypatch.setenv("BUG_TRACKER_DB_PATH", str(db_file))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SEED_DEMO_DATA", "true")

    init_db(seed=True, database_url=f"sqlite:///{db_file.as_posix()}")

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def clean_client(client: TestClient) -> TestClient:
    """Provide a TestClient with seeded users/baselines but zero pre-existing bugs."""
    session_factory = get_session_factory()
    with session_factory() as db:
        db.query(BugComment).delete()
        db.query(BugAuditLog).delete()
        db.query(Bug).delete()
        db.commit()
    return client


def valid_bug_payload(**overrides) -> dict:
    """Return a valid bug submission payload with optional overrides."""
    base = {
        "title": "Course registration fails with 500 on prerequisite check",
        "module": "Course Registration",
        "severity": "High",
        "priority": "P1",
        "environment": "Chrome 131 / Windows 11",
        "steps_to_reproduce": "1. Open Registration.\n2. Add CS-402.\n3. Click Enroll.",
        "expected_result": "Student enrolls or receives prerequisite warning.",
        "actual_result": "Server returns HTTP 500 Internal Server Error.",
        "screenshot_metadata": {
            "filename": "enroll_500.png",
            "mime_type": "image/png",
            "size_kb": 320,
            "width": 1440,
            "height": 900,
            "caption": "Enroll endpoint 500 trace",
        },
    }
    base.update(overrides)
    return base
