"""Pydantic v2 request and response schemas for strict API validation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RoleType = Literal["reporter", "developer", "qa_lead"]
SeverityType = Literal["Critical", "High", "Medium", "Low"]
PriorityType = Literal["P0", "P1", "P2", "P3"]
StatusType = Literal[
    "Open",
    "Triaged",
    "In Progress",
    "Ready for QA",
    "Verified Closed",
    "Reopened",
]
ModuleType = Literal[
    "Admissions",
    "Course Registration",
    "LMS & Assignments",
    "Gradebook & Exams",
    "Fee & Billing",
    "Auth & SSO",
    "Hostel & Transport",
    "Library Portal",
]


class ScreenshotMetadata(BaseModel):
    """Validated metadata describing a defect screenshot attachment."""

    filename: str = Field(..., min_length=3, max_length=160)
    mime_type: Literal["image/png", "image/jpeg", "image/webp", "image/gif"] = "image/png"
    size_kb: int = Field(..., ge=1, le=20480)
    width: int | None = Field(default=None, ge=100, le=10000)
    height: int | None = Field(default=None, ge=100, le=10000)
    caption: str | None = Field(default=None, max_length=240)


class UserResponse(BaseModel):
    """Public user directory record."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    display_name: str
    role: RoleType
    specialty_module: str | None = None


class UserCreate(BaseModel):
    """Payload to register a new portal user."""

    id: str | None = Field(default=None, min_length=3, max_length=64)
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    display_name: str = Field(..., min_length=2, max_length=120)
    role: RoleType
    specialty_module: ModuleType | None = None


class BugCreate(BaseModel):
    """Payload to submit a new defect ticket."""

    title: str = Field(..., min_length=5, max_length=200)
    module: ModuleType
    severity: SeverityType
    priority: PriorityType | None = None
    steps_to_reproduce: str = Field(..., min_length=10, max_length=4000)
    expected_result: str = Field(..., min_length=5, max_length=2000)
    actual_result: str = Field(..., min_length=5, max_length=2000)
    environment: str | None = Field(default=None, max_length=120)
    screenshot_metadata: ScreenshotMetadata | None = None

    @field_validator("title", "steps_to_reproduce", "expected_result", "actual_result")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank or whitespace only.")
        return cleaned


class BugTriageRequest(BaseModel):
    """QA Lead triage payload to validate severity/priority and route assignee."""

    severity: SeverityType | None = None
    priority: PriorityType | None = None
    assignee_id: str | None = None
    auto_route: bool = True
    note: str | None = Field(default=None, max_length=500)


class BugTransitionRequest(BaseModel):
    """State-machine transition request with optional note and assignee."""

    target_status: StatusType
    note: str | None = Field(default=None, max_length=500)
    assignee_id: str | None = None


class BugAssignRequest(BaseModel):
    """Manual or automated assignee routing payload."""

    assignee_id: str | None = None
    auto_route: bool = False
    note: str | None = Field(default=None, max_length=500)


class CommentCreate(BaseModel):
    """Payload to post a defect discussion comment."""

    body: str = Field(..., min_length=2, max_length=2000)

    @field_validator("body")
    @classmethod
    def strip_body(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Comment must contain at least 2 non-whitespace characters.")
        return cleaned


class CommentResponse(BaseModel):
    """Serialized defect comment."""

    id: int
    bug_id: int
    author_id: str
    author_name: str
    author_role: str
    body: str
    created_at: datetime


class AuditLogResponse(BaseModel):
    """Serialized audit trail event."""

    id: int
    bug_id: int
    actor_id: str
    actor_name: str
    actor_role: str
    action: str
    from_state: str | None
    to_state: str | None
    note: str | None
    created_at: datetime


class BugSummaryResponse(BaseModel):
    """Defect summary returned in list and board views."""

    id: int
    bug_key: str
    title: str
    module: str
    severity: SeverityType
    priority: PriorityType
    status: StatusType
    steps_to_reproduce: str
    expected_result: str
    actual_result: str
    environment: str | None
    screenshot_metadata: ScreenshotMetadata | None
    reporter_id: str
    reporter_name: str
    assignee_id: str | None
    assignee_name: str | None
    sla_hours: int
    sla_deadline: datetime
    is_sla_breached: bool
    sla_hours_delta: float
    triaged_at: datetime | None
    resolved_at: datetime | None
    reopen_count: int
    created_at: datetime
    updated_at: datetime
    allowed_next_statuses: list[StatusType]


class BugDetailResponse(BugSummaryResponse):
    """Full defect detail including comments and immutable audit trail."""

    comments: list[CommentResponse]
    audit_logs: list[AuditLogResponse]


class ModuleDensityMetric(BaseModel):
    """Defect density and SLA compliance metrics for a portal module."""

    module: str
    kloc: float
    total_bugs: int
    active_bugs: int
    critical_bugs: int
    weighted_defect_score: int
    defect_density_per_kloc: float
    sla_breached_count: int
    default_assignee_id: str | None


class MetricsResponse(BaseModel):
    """Comprehensive QA, SLA, and defect-density metrics payload."""

    total_bugs: int
    active_bugs: int
    closed_bugs: int
    reopened_bugs: int
    reopen_rate_pct: float
    sla_breached_count: int
    sla_within_count: int
    sla_compliance_rate_pct: float
    avg_time_to_triage_hours: float | None
    avg_time_to_resolve_hours: float | None
    by_severity: dict[str, int]
    by_status: dict[str, int]
    by_priority: dict[str, int]
    module_defect_density: list[ModuleDensityMetric]
