# College Portal Bug Tracking System

A full-stack **Manual QA / SDET** defect management platform built with **FastAPI**, **SQLAlchemy + SQLite**, **Pydantic v2**, and a responsive vanilla **HTML/CSS/JS** triage UI. It solves unstructured student and QA defect reporting by enforcing severity triage, deterministic workflow state-machine guards, role-based access control (RBAC), module-based owner routing, SLA deadline tracking, and module defect-density metrics.

---

## Overview & Problem

In many campus and academic software portals, students and manual QA testers report bugs through ad-hoc forms or chat messages without:
- **Severity & priority triage** tied to resolution SLAs
- **Workflow state guards** preventing tickets from jumping straight from `Open` to `Closed` or being closed by developers without QA verification
- **Defect-density & SLA metrics** showing which portal modules accumulate the highest concentration of critical defects

This system addresses those gaps with a strict finite-state workflow engine, RBAC permissions (`reporter`, `developer`, `qa_lead`), immutable audit logs, and real-time QA telemetry.

---

## Motivation & Objectives

- **Enforce QA governance in code**: Reject illegal state skips (e.g., `Open -> Verified Closed`) with `HTTP 400` and block unauthorized closures (e.g., developer attempting `Ready for QA -> Verified Closed`) with `HTTP 403`.
- **Standardize defect intake**: Require structured reproduction steps, expected vs. actual behavior, portal module classification, environment metadata, and validated screenshot metadata.
- **Automate triage & routing**: Let QA Leads adjust severity/priority and auto-route tickets to module default owners via `module_baselines`.
- **Provide actionable QA telemetry**: Track SLA compliance rate, breached tickets, reopen rate, Mean Time to Triage (MTTT), Mean Time to Resolution (MTTR), and weighted defect density per KLOC across portal modules.

---

## Key Features

- **Role-Based Access Control (RBAC)**:
  - `reporter`: Submit defects, add discussion comments, and reopen `Verified Closed` defects if regressions occur.
  - `developer`: Claim/start `Triaged` or `Reopened` defects (`In Progress`), submit fixes (`Ready for QA`), reassign defects, and comment.
  - `qa_lead`: Triage `Open` defects (override severity/priority, auto-route or assign), verify and close (`Verified Closed`), or fail verification (`Reopened`).
- **Strict State-Machine Workflow**:
  - `Open -> Triaged -> In Progress -> Ready for QA -> Verified Closed`
  - Reopen paths: `Ready for QA -> Reopened`, `Verified Closed -> Reopened`, `Reopened -> In Progress` or `Reopened -> Triaged`
- **Interactive Web UI (`/`)**:
  - Live **Identity Switcher** (`X-User-Id`) to test RBAC permissions directly in the browser
  - **Kanban & Table Triage Board** with search, severity, status, module, and SLA-breach filters
  - **Defect Submission Form** with screenshot metadata fields and a one-click sample defect loader
  - **Ticket Detail & Audit Modal** with guarded workflow transition buttons, QA Lead triage panel, assignee routing, comments, and immutable audit trail
  - **QA Metrics & SLA Dashboard** with KPI cards, severity/status distribution bars, and module defect-density table
- **SLA & Defect-Density Analytics (`/api/metrics`)**:
  - Severity SLA targets: `Critical` (4h), `High` (24h), `Medium` (72h), `Low` (168h)
  - Module defect density (`total_bugs / kloc`) and weighted defect score (`4×Critical + 3×High + 2×Medium + 1×Low`)

---

## Tech Stack

- **Backend**: Python, FastAPI, Pydantic v2, SQLAlchemy 2.x, SQLite, Uvicorn
- **Frontend**: Vanilla HTML5, CSS3, ES6+ JavaScript (served directly by FastAPI at `/` and `/static`)
- **Testing**: `pytest`, `fastapi.testclient.TestClient`, `httpx`, isolated temporary SQLite databases (`tmp_path`)
- **Deployment**: Docker (`deploy/Dockerfile`, `deploy/docker-compose.yml`), Render (`deploy/render.yaml`)

---

## Architecture

```mermaid
flowchart TD
    User["Reporter / Developer / QA Lead"] -->|Browser UI| Frontend["Frontend SPA (frontend/index.html, app.js, styles.css)"]
    Frontend -->|REST + X-User-Id Header| FastAPI["FastAPI App (backend/app.py)"]
    FastAPI --> AuthGuard["Actor & Role Guard (401 / 403)"]
    AuthGuard --> BugSvc["Bug Service (backend/services/bug_service.py)"]
    AuthGuard --> MetricsSvc["Metrics Service (backend/services/metrics_service.py)"]
    BugSvc --> Workflow["State Machine & SLA Engine (backend/services/workflow.py)"]
    BugSvc --> Routing["Module Owner Routing (backend/services/routing.py)"]
    BugSvc --> SQLite[("SQLite Database (SQLAlchemy ORM)")]
    MetricsSvc --> SQLite
```

Additional specifications are available in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/QA_TEST_PLAN.md](docs/QA_TEST_PLAN.md).

---

## Directory Structure

```text
College_Portal_Bug_Tracking_System/
├── backend/
│   ├── __init__.py
│   ├── app.py                  # FastAPI app, lifespan, RBAC header resolution, REST routes, static mount
│   ├── config.py               # Domain constants, SLA hours, weights, env configuration
│   ├── db.py                   # SQLAlchemy engine, session dependency, idempotent init_db()
│   ├── models.py               # User, ModuleBaseline, Bug, BugComment, BugAuditLog ORM models
│   ├── schemas.py              # Pydantic v2 request/response schemas & validators
│   └── services/
│       ├── __init__.py
│       ├── bug_service.py      # CRUD, triage, transitions, assignment, comments, audit trail
│       ├── metrics_service.py  # SLA compliance, MTTR/MTTT, reopen rate, module defect density
│       ├── routing.py          # Assignee role validation & module default routing
│       ├── seed_service.py     # Idempotent demo data loader from data/seed_data.json
│       └── workflow.py         # State machine transition table, RBAC matrix, SLA computation
├── data/
│   └── seed_data.json          # Zero-PII sample users, module KLOC baselines, and initial defects
├── deploy/
│   ├── .env.example
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── render.yaml
├── docs/
│   ├── ARCHITECTURE.md
│   └── QA_TEST_PLAN.md
├── frontend/
│   ├── app.js
│   ├── index.html
│   └── styles.css
├── tests/
│   ├── conftest.py             # Isolated tmp_path SQLite fixtures & TestClient setup
│   ├── test_bugs_api.py
│   ├── test_metrics_and_sla.py
│   ├── test_permissions_and_routing.py
│   └── test_workflow_guards.py
├── .gitignore
├── README.md
└── requirements.txt
```

---

## Prerequisites & Setup

- Python 3.11+ (verified locally on Python 3.14.0)
- `pip` or an existing virtual environment

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt
```

---

## Environment Variables

See `deploy/.env.example`:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DATABASE_URL` | *(unset)* | Optional full SQLAlchemy URL (overrides `BUG_TRACKER_DB_PATH`). |
| `BUG_TRACKER_DB_PATH` | `data/bug_tracker.db` | Local SQLite database file path. |
| `SEED_DEMO_DATA` | `true` | Seeds realistic zero-PII users, module baselines, and sample bugs when the DB is empty. |

---

## Verified Run & Test Commands

### Run the Application Locally

```bash
uvicorn backend.app:app --reload --port 8000
```

Then open:
- Web UI: `http://127.0.0.1:8000/`
- Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/health`

### Run the Automated Test Suite

Verified test run from the project root:

```bash
python -m pytest tests -v
```

Observed result: **`20 passed, 0 failed`** across:
- `tests/test_bugs_api.py` (6 tests): health & UI serving, bug creation with screenshot metadata, Pydantic validation, filtering/search, 404 handling, comments & audit trail
- `tests/test_metrics_and_sla.py` (4 tests): severity/status distributions, SLA breach detection & compliance rate, module defect density per KLOC & weighted score, reopen rate & MTTR/MTTT
- `tests/test_permissions_and_routing.py` (5 tests): 401 missing/unknown actor, 403 non-QA triage block, module auto-routing, 400 block on assigning to reporter, 403 block on reporter reassignment
- `tests/test_workflow_guards.py` (5 tests): illegal `Open -> Verified Closed` skip block, other skip/no-op blocks, non-QA closure blocks for developer/reporter, full lifecycle to `Verified Closed`, reopen loops from `Ready for QA` and `Verified Closed`

---

## Deployment (`deploy/`)

- **Render**: Blueprint manifest provided in `deploy/render.yaml` with health check at `/health`.
- **Docker / Docker Compose**: `deploy/Dockerfile` and `deploy/docker-compose.yml` are configured for containerized execution (`uvicorn backend.app:app --host 0.0.0.0 --port 8000`).
  - *Note*: Container image builds and `docker compose up` were not executed locally because a Docker daemon is not installed on the local Windows host.

---

## Limitations

- **Header-based identity (`X-User-Id`)**: Uses lightweight actor header resolution against the `users` table for RBAC demonstration rather than full OAuth2/JWT password login.
- **Screenshot metadata only**: Stores and validates structured screenshot metadata (`filename`, `mime_type`, `size_kb`, dimensions, `caption`) rather than binary image object storage.
- **Single-node SQLite**: Configured for SQLite out of the box; high-concurrency multi-instance deployments should point `DATABASE_URL` to a managed relational database such as PostgreSQL.
