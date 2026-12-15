"""Configuration, domain constants, and SLA policies for the bug tracker."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
FRONTEND_DIR = BASE_DIR / "frontend"
DEFAULT_SEED_FILE = DATA_DIR / "seed_data.json"

ROLES = ("reporter", "developer", "qa_lead")

SEVERITIES = ("Critical", "High", "Medium", "Low")
PRIORITIES = ("P0", "P1", "P2", "P3")

STATUSES = (
    "Open",
    "Triaged",
    "In Progress",
    "Ready for QA",
    "Verified Closed",
    "Reopened",
)

ACTIVE_STATUSES = ("Open", "Triaged", "In Progress", "Ready for QA", "Reopened")

MODULES = (
    "Admissions",
    "Course Registration",
    "LMS & Assignments",
    "Gradebook & Exams",
    "Fee & Billing",
    "Auth & SSO",
    "Hostel & Transport",
    "Library Portal",
)

# SLA target resolution time in hours per severity level
SLA_HOURS_BY_SEVERITY: dict[str, int] = {
    "Critical": 4,
    "High": 24,
    "Medium": 72,
    "Low": 168,
}

# Severity weights for defect-density weighted index
SEVERITY_WEIGHTS: dict[str, int] = {
    "Critical": 4,
    "High": 3,
    "Medium": 2,
    "Low": 1,
}

DEFAULT_PRIORITY_BY_SEVERITY: dict[str, str] = {
    "Critical": "P0",
    "High": "P1",
    "Medium": "P2",
    "Low": "P3",
}


def get_database_url() -> str:
    """Return SQLAlchemy database URL from environment or default SQLite file."""
    env_url = os.getenv("DATABASE_URL")
    if env_url:
        return env_url
    db_path = os.getenv("BUG_TRACKER_DB_PATH")
    if db_path:
        return f"sqlite:///{Path(db_path).as_posix()}"
    default_db = DATA_DIR / "bug_tracker.db"
    return f"sqlite:///{default_db.as_posix()}"


def should_seed_demo_data() -> bool:
    """Return whether startup should seed realistic sample data when DB is empty."""
    return os.getenv("SEED_DEMO_DATA", "true").strip().lower() in {"1", "true", "yes"}
