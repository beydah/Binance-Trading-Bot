"""SQLAlchemy 2.0 database engine, session, and schema lifecycle management."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import get_settings


class Base(DeclarativeBase):
    """Declarative base class for all ledger ORM models."""


_ENGINE_LOCK = threading.RLock()
_ENGINE_CACHE: dict[str, Engine] = {}
_INITIALIZED_URLS: set[str] = set()


def _normalize_database_url(url: str) -> str:
    """Normalize shorthand PostgreSQL URLs to SQLAlchemy 2.0 dialect format."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://") :]
    return cleaned


def resolve_database_url(db_url: str | None = None, data_dir: str | None = None) -> str:
    """Resolve the active SQLAlchemy database URL from argument, settings, or SQLite default."""
    explicit = (db_url or "").strip()
    if explicit:
        return _normalize_database_url(explicit)

    configured = (get_settings().database_url or "").strip()
    if configured:
        return _normalize_database_url(configured)

    target_dir = Path((data_dir if data_dir is not None else get_settings().data_dir) or ".data")
    target_dir.mkdir(parents=True, exist_ok=True)
    db_path = target_dir / "trading_bot.db"
    return f"sqlite:///{db_path.as_posix()}"


def _attach_sqlite_pragmas(engine: Engine) -> None:
    """Configure SQLite connections with WAL mode, normal sync, and foreign key enforcement."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
        finally:
            cursor.close()


def get_engine(db_url: str | None = None) -> Engine:
    """Return a cached SQLAlchemy Engine configured for the resolved database URL."""
    resolved_url = resolve_database_url(db_url)
    with _ENGINE_LOCK:
        cached = _ENGINE_CACHE.get(resolved_url)
        if cached is not None:
            return cached

        if resolved_url.startswith("sqlite"):
            engine = create_engine(
                resolved_url,
                connect_args={"check_same_thread": False, "timeout": 30},
            )
            _attach_sqlite_pragmas(engine)
        elif resolved_url.startswith("postgresql"):
            engine = create_engine(resolved_url, pool_pre_ping=True)
        else:
            engine = create_engine(resolved_url, pool_pre_ping=True)

        _ENGINE_CACHE[resolved_url] = engine
        return engine


@contextmanager
def get_session(db_url: str | None = None) -> Iterator[Session]:
    """Provide a transactional SQLAlchemy Session context manager."""
    engine = get_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db(db_url: str | None = None) -> Engine:
    """Register all ORM models and create missing database tables."""
    # Ensure ORM models are imported before metadata creation.
    import src.data.ledger  # noqa: F401

    resolved_url = resolve_database_url(db_url)
    engine = get_engine(resolved_url)
    with _ENGINE_LOCK:
        Base.metadata.create_all(bind=engine)
        _INITIALIZED_URLS.add(resolved_url)
    return engine


def ensure_initialized(db_url: str | None = None) -> str:
    """Initialize schema once per resolved database URL and return the resolved URL."""
    resolved_url = resolve_database_url(db_url)
    if resolved_url not in _INITIALIZED_URLS:
        init_db(resolved_url)
    return resolved_url


def reset_engine_cache() -> None:
    """Dispose all cached engines and clear initialization state."""
    with _ENGINE_LOCK:
        for engine in _ENGINE_CACHE.values():
            engine.dispose()
        _ENGINE_CACHE.clear()
        _INITIALIZED_URLS.clear()
