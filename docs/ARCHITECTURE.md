# Architecture Specification — College Portal Bug Tracking System

## 1. System Overview

The **College Portal Bug Tracking System** enforces structured defect intake, role-based triage, deterministic state-machine transitions, automated module owner routing, SLA deadline tracking, and module defect-density telemetry.

```mermaid
flowchart LR
    UI["Frontend UI (/static & /)"] -->|REST + X-User-Id| API["FastAPI App (backend/app.py)"]
    API --> RBAC["Actor & Role Guard"]
    RBAC --> BugSvc["Bug Service"]
    RBAC --> MetricsSvc["Metrics & SLA Service"]
    BugSvc --> Workflow["Workflow State Machine"]
    BugSvc --> Routing["Module Routing Service"]
    BugSvc --> DB[(SQLite via SQLAlchemy 2.x)]
    MetricsSvc --> DB
```

## 2. Role-Based Access Control (RBAC) Matrix

All mutating endpoints require an `X-User-Id` header mapped to a registered user in the `users` table (missing or unknown IDs return `HTTP 401`). Unauthorized role actions return `HTTP 403`.

| Action | `reporter` | `developer` | `qa_lead` |
| :--- | :---: | :---: | :---: |
| View bugs & metrics | Yes | Yes | Yes |
| Submit new defect (`Open`) | Yes | Yes | Yes |
| Post discussion comment | Yes | Yes | Yes |
| Triage (`Open` -> `Triaged`) & adjust severity | No | No | Yes |
| Assign / auto-route defect | No | Yes | Yes |
| Start work (`Triaged` / `Reopened` -> `In Progress`) | No | Yes | Yes |
| Submit fix (`In Progress` -> `Ready for QA`) | No | Yes | Yes |
| Verify & close (`Ready for QA` -> `Verified Closed`) | No | No | Yes |
| Fail QA verification (`Ready for QA` -> `Reopened`) | No | No | Yes |
| Reopen closed defect (`Verified Closed` -> `Reopened`) | Yes | No | Yes |

## 3. Defect Workflow State Machine

```mermaid
stateDiagram-v2
    [*] --> Open: Submit Bug (Any Role)
    Open --> Triaged: QA Lead Triage
    Triaged --> InProgress: Dev / QA Lead
    InProgress --> ReadyForQA: Dev / QA Lead
    ReadyForQA --> VerifiedClosed: QA Lead Only
    ReadyForQA --> Reopened: QA Lead (Verification Failed)
    VerifiedClosed --> Reopened: QA Lead / Reporter
    Reopened --> InProgress: Dev / QA Lead
    Reopened --> Triaged: QA Lead Re-triage
```

### Guard Rules
1. **No state skipping**: `Open -> Verified Closed`, `Open -> In Progress`, `Triaged -> Verified Closed`, and `In Progress -> Verified Closed` are rejected with `HTTP 400`.
2. **No non-QA closure**: `Ready for QA -> Verified Closed` by `developer` or `reporter` is rejected with `HTTP 403`.
3. **Immutable audit trail**: Every submission, triage, assignment, transition, and comment appends a `BugAuditLog` row.

## 4. SLA & Defect-Density Formulas

### SLA Targets by Severity
| Severity | Target Resolution Window | Default Priority | Severity Weight |
| :--- | :---: | :---: | :---: |
| `Critical` | 4 hours | `P0` | 4 |
| `High` | 24 hours | `P1` | 3 |
| `Medium` | 72 hours | `P2` | 2 |
| `Low` | 168 hours | `P3` | 1 |

- **Active defects**: `is_sla_breached = utcnow > sla_deadline`
- **Closed defects**: `is_sla_breached = resolved_at > sla_deadline`
- **SLA Compliance Rate (%)**: `(sla_within_count / total_bugs) * 100`
- **Module Defect Density**: `total_bugs / module_kloc`
- **Weighted Defect Score**: `sum(severity_weight for bug in module)`

## 5. REST API Endpoints

- `GET /health` — Service liveness check
- `GET /api/meta` — Domain enums, SLA policies, and state-machine transition map
- `GET /api/users` | `POST /api/users` — User directory & registration
- `GET /api/bugs` | `POST /api/bugs` — Defect listing with filters & validated intake
- `GET /api/bugs/{bug_id}` — Full ticket detail with comments and audit trail
- `POST /api/bugs/{bug_id}/triage` — QA Lead triage and module routing
- `POST /api/bugs/{bug_id}/transition` — Guarded state-machine transition
- `POST /api/bugs/{bug_id}/assign` — Manual or auto-routed developer assignment
- `POST /api/bugs/{bug_id}/comments` — Comment creation
- `GET /api/metrics` — SLA compliance, MTTT, MTTR, reopen rate, and module defect density
