"""Operational tables: short-lived rows that protect the API, not inventory
records. Not audited; pruned by the scheduler."""

from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, intpk


class LoginAttempt(Base):
    """A failed sign-in, kept for the rate limiter (see services/login_throttle)."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_username_created_at", "username", "created_at"),
        Index("ix_login_attempts_ip_created_at", "ip", "created_at"),
    )

    id: Mapped[intpk]
    username: Mapped[str]  # as typed, lower-cased; may not exist
    ip: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class BackupNotice(Base):
    """A backup problem the administrators have already been told about, so
    the scheduler (which checks every few minutes, and restarts) tells them
    once. `key` names the problem: "failure:<epoch>" or "stale:<day>"."""

    __tablename__ = "backup_notices"

    id: Mapped[intpk]
    key: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class IdempotencyKey(Base):
    """The response given to a request that carried an `Idempotency-Key`, so a
    retry of the same request gets the same answer instead of acting twice."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "operation", "key", name="uq_idempotency_keys_user_op_key"),
    )

    id: Mapped[intpk]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str]  # the endpoint's operationId, e.g. "create_item"
    key: Mapped[str]
    request_hash: Mapped[str]  # sha256 of the request body
    status_code: Mapped[int]
    response: Mapped[Any] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
