"""Idempotency keys: making a retried request safe.

A client on a bad connection cannot tell "the request never arrived" from
"the answer got lost". It sends the same `Idempotency-Key` header with every
attempt at one logical action; the first attempt that succeeds is remembered
and every later attempt gets that same response back - the action happens once.

Keys are per user and per operation, and are kept for
IDEMPOTENCY_KEY_TTL_HOURS. Only successful responses are remembered: a failed
attempt (validation error, 5xx) may simply be tried again.

To make another endpoint idempotent: `find` before doing the work, `remember`
in the same transaction as the work, and on IntegrityError at commit (two
attempts racing) roll back and `find` again.
"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.ops import IdempotencyKey
from app.services.errors import ValidationFailed


def request_hash(body: Any) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def find(db: Session, user_id: int, operation: str, key: str, body: Any) -> IdempotencyKey | None:
    """The remembered response for this key, if there is one. Raises
    ValidationFailed if the key was used for a *different* request - that is
    a client bug, and replaying the old answer would hide it."""
    cutoff = datetime.now(UTC) - timedelta(hours=get_settings().idempotency_key_ttl_hours)
    stored = db.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.user_id == user_id,
            IdempotencyKey.operation == operation,
            IdempotencyKey.key == key,
        )
    )
    if stored is not None and stored.created_at <= cutoff:
        # Too old to be replayed but not yet pruned: it would still collide
        # with the new row on the unique constraint, so it goes now.
        db.delete(stored)
        db.flush()
        return None
    if stored is not None and stored.request_hash != request_hash(body):
        raise ValidationFailed(
            [
                {
                    "loc": ["header", "Idempotency-Key"],
                    "msg": "This key was already used for a different request. "
                    "Use a new key for each new action.",
                    "type": "value_error",
                }
            ]
        )
    return stored


def remember(
    db: Session, user_id: int, operation: str, key: str, body: Any, status_code: int, response: Any
) -> None:
    """Adds the row to the session; it commits (or not) with the work itself."""
    db.add(
        IdempotencyKey(
            user_id=user_id,
            operation=operation,
            key=key,
            request_hash=request_hash(body),
            status_code=status_code,
            response=response,
        )
    )


def prune(db: Session) -> int:
    cutoff = datetime.now(UTC) - timedelta(hours=get_settings().idempotency_key_ttl_hours)
    removed = db.execute(delete(IdempotencyKey).where(IdempotencyKey.created_at < cutoff)).rowcount
    return removed or 0
