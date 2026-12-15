"""FastAPI application entrypoint, RBAC actor resolution, API routes, and static UI mount."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import (
    FRONTEND_DIR,
    MODULES,
    PRIORITIES,
    ROLES,
    SEVERITIES,
    SLA_HOURS_BY_SEVERITY,
    STATUSES,
)
from backend.db import get_db, init_db
from backend.models import User
from backend.schemas import (
    BugAssignRequest,
    BugCreate,
    BugDetailResponse,
    BugSummaryResponse,
    BugTransitionRequest,
    BugTriageRequest,
    CommentCreate,
    CommentResponse,
    MetricsResponse,
    UserCreate,
    UserResponse,
)
from backend.services import bug_service, metrics_service
from backend.services.workflow import ALLOWED_TRANSITIONS, TRANSITION_ROLE_MATRIX


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and seed demo records idempotently at startup."""
    init_db()
    yield


app = FastAPI(
    title="College Portal Bug Tracking System",
    description=(
        "Role-based QA defect tracking, strict workflow state-machine guards, "
        "module routing, SLA monitoring, and defect-density analytics."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


def resolve_required_actor(
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
    db: Session = Depends(get_db),
) -> User:
    """Resolve authenticated actor from X-User-Id header or raise 401 Unauthorized."""
    if not x_user_id or not x_user_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing 'X-User-Id' header. Select an active user identity.",
        )
    actor = db.get(User, x_user_id.strip())
    if actor is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Unknown user identity '{x_user_id}'.",
        )
    return actor


def resolve_optional_actor(
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
    db: Session = Depends(get_db),
) -> User | None:
    """Resolve optional actor for read endpoints to customize allowed_next_statuses."""
    if not x_user_id or not x_user_id.strip():
        return None
    return db.get(User, x_user_id.strip())


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok", "service": "college-portal-bug-tracker"}


@app.get("/api/meta", tags=["metadata"])
def get_metadata() -> dict:
    """Return workflow states, roles, severities, modules, and SLA targets."""
    return {
        "roles": list(ROLES),
        "severities": list(SEVERITIES),
        "priorities": list(PRIORITIES),
        "statuses": list(STATUSES),
        "modules": list(MODULES),
        "sla_hours_by_severity": SLA_HOURS_BY_SEVERITY,
        "allowed_transitions": {k: list(v) for k, v in ALLOWED_TRANSITIONS.items()},
        "transition_role_matrix": {
            f"{src} -> {dst}": sorted(roles)
            for (src, dst), roles in TRANSITION_ROLE_MATRIX.items()
        },
    }


@app.get("/api/users", response_model=list[UserResponse], tags=["users"])
def list_users(
    role: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[User]:
    """List registered portal users optionally filtered by role."""
    stmt = select(User).order_by(User.role, User.display_name)
    if role:
        stmt = stmt.where(User.role == role)
    return list(db.scalars(stmt).all())


@app.post(
    "/api/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["users"],
)
def create_user(payload: UserCreate, db: Session = Depends(get_db)) -> User:
    """Register a new reporter, developer, or qa_lead user."""
    existing = db.scalars(select(User).where(User.username == payload.username)).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Username '{payload.username}' is already registered.",
        )
    user_id = payload.id or f"usr-{payload.role}-{payload.username}"
    if db.get(User, user_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"User id '{user_id}' already exists.",
        )

    user = User(
        id=user_id,
        username=payload.username,
        display_name=payload.display_name,
        role=payload.role,
        specialty_module=payload.specialty_module,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.get("/api/bugs", response_model=list[BugSummaryResponse], tags=["bugs"])
def list_bugs(
    severity: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    module: str | None = Query(default=None),
    assignee_id: str | None = Query(default=None),
    search: str | None = Query(default=None),
    sla_breached: bool | None = Query(default=None),
    actor: User | None = Depends(resolve_optional_actor),
    db: Session = Depends(get_db),
) -> list[BugSummaryResponse]:
    """List defects with optional severity, status, module, SLA, and search filters."""
    return bug_service.list_bugs(
        db,
        severity=severity,
        status_filter=status_filter,
        module=module,
        assignee_id=assignee_id,
        search=search,
        sla_breached=sla_breached,
        actor_role=actor.role if actor else None,
    )


@app.post(
    "/api/bugs",
    response_model=BugDetailResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["bugs"],
)
def submit_bug(
    payload: BugCreate,
    actor: User = Depends(resolve_required_actor),
    db: Session = Depends(get_db),
) -> BugDetailResponse:
    """Submit a new defect ticket into the Open triage queue."""
    return bug_service.create_bug(db, payload, actor)


@app.get("/api/bugs/{bug_id}", response_model=BugDetailResponse, tags=["bugs"])
def get_bug(
    bug_id: int,
    actor: User | None = Depends(resolve_optional_actor),
    db: Session = Depends(get_db),
) -> BugDetailResponse:
    """Retrieve complete defect metadata, comments, and audit trail."""
    return bug_service.get_bug_detail(db, bug_id, actor_role=actor.role if actor else None)


@app.post("/api/bugs/{bug_id}/triage", response_model=BugDetailResponse, tags=["workflow"])
def triage_bug(
    bug_id: int,
    payload: BugTriageRequest,
    actor: User = Depends(resolve_required_actor),
    db: Session = Depends(get_db),
) -> BugDetailResponse:
    """QA Lead triage: validate severity/priority, auto-route or assign, and mark Triaged."""
    return bug_service.triage_bug(db, bug_id, payload, actor)


@app.post(
    "/api/bugs/{bug_id}/transition",
    response_model=BugDetailResponse,
    tags=["workflow"],
)
def transition_bug(
    bug_id: int,
    payload: BugTransitionRequest,
    actor: User = Depends(resolve_required_actor),
    db: Session = Depends(get_db),
) -> BugDetailResponse:
    """Transition defect status subject to strict state-machine and RBAC guards."""
    return bug_service.transition_bug(db, bug_id, payload, actor)


@app.post("/api/bugs/{bug_id}/assign", response_model=BugDetailResponse, tags=["workflow"])
def assign_bug(
    bug_id: int,
    payload: BugAssignRequest,
    actor: User = Depends(resolve_required_actor),
    db: Session = Depends(get_db),
) -> BugDetailResponse:
    """Assign a defect manually or via module-based auto-routing."""
    return bug_service.assign_bug(db, bug_id, payload, actor)


@app.post(
    "/api/bugs/{bug_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["bugs"],
)
def add_comment(
    bug_id: int,
    payload: CommentCreate,
    actor: User = Depends(resolve_required_actor),
    db: Session = Depends(get_db),
) -> CommentResponse:
    """Post a comment on a defect ticket."""
    return bug_service.add_comment(db, bug_id, payload, actor)


@app.get("/api/metrics", response_model=MetricsResponse, tags=["metrics"])
def get_metrics(db: Session = Depends(get_db)) -> MetricsResponse:
    """Return SLA compliance, severity/status counts, MTTR/MTTT, and module defect density."""
    return metrics_service.compute_metrics(db)


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_frontend() -> FileResponse:
        """Serve the single-page QA Bug Tracking System UI."""
        return FileResponse(FRONTEND_DIR / "index.html")
