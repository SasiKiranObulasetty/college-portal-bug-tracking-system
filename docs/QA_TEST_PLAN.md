# QA Test Plan & Verification Matrix

## 1. Objective
Verify functional correctness, strict workflow state-machine enforcement, role-based access control (RBAC), input validation, automated routing, and SLA/defect-density telemetry for the College Portal Bug Tracking System.

## 2. Test Scope & Strategy
- **Unit & Domain Guard Tests**: Validate `ALLOWED_TRANSITIONS`, `TRANSITION_ROLE_MATRIX`, SLA deadline math, and assignee role rules.
- **API Integration Tests**: Exercise FastAPI endpoints end-to-end against isolated temporary SQLite databases via `pytest` (`tmp_path`).
- **Negative & Boundary Tests**: Verify `400`, `401`, `403`, `404`, and `422` responses for malformed inputs, missing actor headers, illegal workflow skips, and unauthorized role actions.

## 3. Core Test Scenarios

| ID | Category | Scenario | Expected Outcome |
| :--- | :--- | :--- | :--- |
| TC-01 | Intake | Submit bug with valid module, severity, steps, expected/actual, and screenshot metadata | `201 Created`, status `Open`, SLA deadline computed, audit log created |
| TC-02 | Validation | Submit bug with blank title, invalid module, or oversize screenshot (`>20480` KB) | `422 Unprocessable Content` |
| TC-03 | Auth / RBAC | Call mutating endpoints without `X-User-Id` or with unknown user ID | `401 Unauthorized` |
| TC-04 | Workflow Guard | Attempt illegal skips (`Open -> Verified Closed`, `Open -> In Progress`, `In Progress -> Verified Closed`) | `400 Bad Request` with allowed next states in detail |
| TC-05 | RBAC Guard | Developer or Reporter attempts `Ready for QA -> Verified Closed` | `403 Forbidden` (non-QA close blocked) |
| TC-06 | RBAC Guard | Developer or Reporter attempts `POST /api/bugs/{id}/triage` | `403 Forbidden` |
| TC-07 | Happy Path | Full lifecycle `Open -> Triaged -> In Progress -> Ready for QA -> Verified Closed` | `200 OK` at each step, `triaged_at` and `resolved_at` populated, full audit trail |
| TC-08 | Reopen Loop | QA Lead or Reporter reopens `Verified Closed` bug; developer resumes `In Progress` | `reopen_count` increments, `resolved_at` cleared, reopen rate updates |
| TC-09 | Routing | Triage with `auto_route=true` routes to module default owner; assigning to `reporter` fails | Auto-routed to module owner; reporter assignment rejected with `400 Bad Request` |
| TC-10 | Metrics & SLA | Verify severity counts, SLA breach detection, and module `defect_density_per_kloc` | Exact counts, SLA breach flags, and density math match persisted records |
