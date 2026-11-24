"""Automatic audit trail.

Every INSERT/UPDATE/DELETE the ORM flushes is copied into audit_log inside the
same transaction, so a change and its audit row commit or roll back together.
Nothing needs to call this module; importing it (app.db.session does) is enough.

Who did it comes from `session.info["actor_id"]`, set by the auth dependency.

Limits: bulk statements (`session.execute(update(...))`) bypass the ORM unit of
work and are NOT audited - change audited rows through ORM objects. JSONB values
must be reassigned, not mutated in place, for the change to be detected.
"""

from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import event, insert, inspect
from sqlalchemy.orm import Session, UOWTransaction

from app.models.audit import AuditLog
from app.models.enums import AuditAction

# Operational tables, not inventory records.
UNAUDITED_TABLES = {
    "audit_log",
    "refresh_tokens",
    "asset_counters",
    "ai_extractions",
    "import_batches",  # holds whole spreadsheets; the items it creates are audited
    "login_attempts",
    "idempotency_keys",
    "backup_notices",
    "notifications",  # each person's inbox; what caused one is audited where it happened
    "push_subscriptions",  # device addresses and keys: secrets, and not records
    "pm_due_notices",  # which due dates were notified (operational, like alerts sent)
    "contract_notices",  # which contract expiries were notified (operational)
    # Area checks: who was asked when (one row per person per shift) and the
    # model's raw output. Submissions, flags, decisions and issues are audited.
    "area_check_rounds",
    "area_check_assignments",
    "area_check_photos",
}
REDACTED_COLUMNS = {"password_hash"}
# Actions that are not a change to a record (see record_event).
EVENT_ACTIONS = {
    AuditAction.LOGIN,
    AuditAction.LOGIN_FAILED,
    AuditAction.LOGOUT,
    AuditAction.DOWNLOAD,
    AuditAction.ASSISTANT,
    AuditAction.PHOTO_VIEW,
    AuditAction.SCAN,
}
REDACTED = "[redacted]"


def _jsonable(key: str, value: Any) -> Any:
    if key in REDACTED_COLUMNS:
        return REDACTED
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _snapshot(obj: Any) -> dict[str, Any]:
    state = inspect(obj)
    # state.dict holds loaded values only: reading it never triggers SQL mid-flush.
    return {
        attr.key: _jsonable(attr.key, state.dict[attr.key])
        for attr in state.mapper.column_attrs
        if state.dict.get(attr.key) is not None
    }


def _diff(obj: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    state = inspect(obj)
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for attr in state.mapper.column_attrs:
        history = state.attrs[attr.key].history
        if not history.has_changes():
            continue
        before[attr.key] = _jsonable(attr.key, history.deleted[0] if history.deleted else None)
        after[attr.key] = _jsonable(attr.key, history.added[0] if history.added else None)
    return before, after


@event.listens_for(Session, "after_flush")
def _write_audit_rows(session: Session, flush_context: UOWTransaction) -> None:
    rows: list[dict[str, Any]] = []

    def add(action: AuditAction, obj: Any, before: dict | None, after: dict | None) -> None:
        rows.append(
            {
                "user_id": session.info.get("actor_id"),
                "request_id": session.info.get("request_id"),
                "action": action,
                "entity_type": obj.__tablename__,
                "entity_id": obj.id,
                "before": before,
                "after": after,
            }
        )

    def audited(obj: Any) -> bool:
        return getattr(obj, "__tablename__", None) not in UNAUDITED_TABLES

    for obj in session.new:
        if audited(obj):
            add(AuditAction.CREATE, obj, None, _snapshot(obj))

    for obj in session.dirty:
        if not audited(obj) or not session.is_modified(obj):
            continue
        before, after = _diff(obj)
        if not after:
            continue
        # A soft delete is a delete as far as the audit trail is concerned.
        soft_deleted = after.get("deleted_at") is not None and before.get("deleted_at") is None
        add(AuditAction.DELETE if soft_deleted else AuditAction.UPDATE, obj, before, after)

    for obj in session.deleted:
        if audited(obj):
            add(AuditAction.DELETE, obj, _snapshot(obj), None)

    if rows:
        session.connection().execute(insert(AuditLog.__table__), rows)


def record_event(
    session: Session,
    action: AuditAction,
    *,
    entity_type: str,
    entity_id: int = 0,
    actor_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Records something a person did that changes no record: signing in or
    out, a failed sign-in, downloading a report, asking the assistant.

    This is the only place such rows are written. Record changes are never
    recorded here - they are written automatically above. The row joins the
    caller's transaction; the caller commits. Never put secrets, passwords or
    the text of a conversation in `details`.

    `entity_id` is the record the event is about (the user who signed in), or
    0 when there is none (a hospital-wide report)."""
    if action not in EVENT_ACTIONS:
        raise ValueError(f"{action} is a record change; it is written automatically")
    session.connection().execute(
        insert(AuditLog.__table__),
        [
            {
                "user_id": actor_id if actor_id is not None else session.info.get("actor_id"),
                "request_id": session.info.get("request_id"),
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "before": None,
                "after": details or None,
            }
        ],
    )
