"""SQLite database engine, session management, and idempotent initialization."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import get_database_url, should_seed_demo_data


class Base(DeclarativeBase):
    """Base declarative class for SQLAlchemy ORM models."""


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_configured_url: str | None = None


def _ensure_sqlite_dir(url: str) -> None:
    if url.startswith("sqlite:///") and ":memory:" not in url:
        raw_path = url.replace("sqlite:///", "", 1)
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def configure_engine(database_url: str | None = None) -> Engine:
    """Create or reconfigure the global SQLAlchemy engine and session factory."""
    global _engine, _SessionLocal, _configured_url
    target_url = database_url or get_database_url()
    if _engine is not None and _configured_url == target_url:
        return _engine

    if _engine is not None:
        _engine.dispose()

    _ensure_sqlite_dir(target_url)
    connect_args = {"check_same_thread": False} if target_url.startswith("sqlite") else {}
    engine = create_engine(target_url, connect_args=connect_args, future=True)
    if target_url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_fk)

    _engine = engine
    _SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    _configured_url = target_url
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the active sessionmaker, configuring the engine if needed."""
    if _SessionLocal is None or _configured_url != get_database_url():
        configure_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def init_db(seed: bool | None = None, database_url: str | None = None) -> None:
    """Create all tables idempotently and optionally seed sample data."""
    from backend import models  # noqa: F401
    from backend.services.seed_service import seed_if_empty

    engine = configure_engine(database_url)
    Base.metadata.create_all(bind=engine)

    do_seed = should_seed_demo_data() if seed is None else seed
    if do_seed:
        session_factory = get_session_factory()
        with session_factory() as db:
            seed_if_empty(db)
