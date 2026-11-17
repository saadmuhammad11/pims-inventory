from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import DbSession, require
from app.core.permissions import Permission
from app.models import AuditLog, User
from app.models.enums import AuditAction
from app.schemas.audit import AuditLogEntry
from app.schemas.common import Page
from app.services import audit_log

router = APIRouter(prefix="/audit-log", tags=["audit"])

Auditor = Annotated[User, Depends(require(Permission.AUDIT_VIEW))]


@router.get("", summary="The activity log: who did what, and when")
def list_audit_log(
    _: Auditor,
    db: DbSession,
    user_id: Annotated[int | None, Query(description="Only what this user did")] = None,
    action: Annotated[
        list[AuditAction] | None, Query(description="Repeat for several kinds of action")
    ] = None,
    entity_type: Annotated[
        str | None,
        Query(max_length=60, description="Only this kind of record, e.g. `items` or `users`"),
    ] = None,
    item_id: Annotated[int | None, Query(description="Everything recorded about one item")] = None,
    date_from: Annotated[date | None, Query(description="From this day (included)")] = None,
    date_to: Annotated[date | None, Query(description="To this day (included)")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AuditLogEntry]:
    """Administrators only. Newest first.

    Every change to a record is here automatically (`create`, `update`,
    `delete`, with the fields that changed), together with sign-ins, failed
    sign-ins, sign-outs, downloads of reports and exports, and use of the
    assistant. Entries can never be edited or removed. Passwords are never
    recorded, and neither is what anyone asked the assistant."""
    statement = audit_log.query(
        user_id=user_id,
        actions=action,
        entity_type=entity_type,
        item_id=item_id,
        date_from=date_from,
        date_to=date_to,
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = db.scalars(statement.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).all()
    return Page(items=audit_log.entries(db, rows), total=total, limit=limit, offset=offset)
