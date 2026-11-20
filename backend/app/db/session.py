from collections.abc import Iterator
from functools import lru_cache

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.db.audit  # noqa: F401  (registers the audit-trail session listener)
from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request. Endpoints commit explicitly."""
    with get_sessionmaker()() as session:
        session.info["request_id"] = getattr(request.state, "request_id", None)
        yield session


def get_session_factory() -> sessionmaker[Session]:
    """For work that outlives the request (background jobs): call the result
    to open a session of its own, as a context manager."""
    return get_sessionmaker()
