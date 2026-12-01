"""Maintenance records: what each item is due, and recording that it was done.

The dates are the same ones the alerts and the dashboard read
(`services/due_dates`): category date fields recognised by key. Warranty is
not maintenance, so it is not here.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.models import Item, RepairLog, User
from app.models.enums import AlertType
from app.schemas.alerts import ItemRef
from app.schemas.lifecycle import RepairRead
from app.schemas.maintenance import (
    MaintenanceDue,
    MaintenanceRecord,
    MaintenanceRepair,
    MaintenanceSummary,
    RepairState,
)
from app.services import items as item_service
from app.services import lifecycle
from app.services.custom_fields import field_error
from app.services.due_dates import SOURCE_BY_TYPE, _parse, current_due_date, due_dates
from app.services.errors import Conflict, ValidationFailed


@dataclass(frozen=True)
class Kind:
    name: str
    alert_type: AlertType
    next_key: str  # custom field holding the date it is due
    last_key: str | None  # custom field holding when it was last done
    label: str


KINDS = {
    kind.name: kind
    for kind in (
        Kind("calibration", AlertType.CALIBRATION_DUE, "next_calibration_due",
             "last_calibration_date", "calibration"),
        Kind("service", AlertType.SERVICE_DUE, "next_service_due", "last_service_date", "service"),
        Kind("amc", AlertType.AMC_EXPIRY, "amc_expiry", None, "maintenance contract"),
    )
}  # fmt: skip
HORIZON_DAYS = 365


def _found(
    db: Session,
    *,
    department_id: int | None,
    kind: str | None,
    within_days: int,
    overdue_only: bool,
    today: date,
) -> list[tuple[date, int, Kind]]:
    """(due date, item id, kind) for everything overdue or due in the window,
    most urgent first. Ids and dates only: no item is loaded."""
    until = today - timedelta(days=1) if overdue_only else today + timedelta(days=within_days)
    found: list[tuple[date, int, Kind]] = []
    for entry in KINDS.values():
        if kind and entry.name != kind:
            continue
        source = SOURCE_BY_TYPE[entry.alert_type]
        dates = due_dates(db, source, until=until, department_id=department_id)
        found += [(when, item_id, entry) for item_id, when in dates.items()]
    found.sort(key=lambda row: (row[0], row[1], row[2].name))
    return found


def _entry(item: Item, entry: Kind, when: date, today: date) -> MaintenanceDue:
    return MaintenanceDue(
        item=item,
        kind=entry.name,  # type: ignore[arg-type]
        due_date=when,
        days_left=(when - today).days,
        overdue=when < today,
        last_done=_parse(item.custom_fields.get(entry.last_key)) if entry.last_key else None,
    )


def due_page(
    db: Session,
    *,
    department_id: int | None,
    kind: str | None = None,
    within_days: int = 90,
    overdue_only: bool = False,
    limit: int,
    offset: int = 0,
    today: date | None = None,
) -> tuple[list[MaintenanceDue], int]:
    """Everything overdue, plus what falls due within `within_days`, most
    urgent first - one page of it, and how many there are in all. Only the
    items on the page are loaded, however long the whole list is.
    `department_id` None = every department."""
    today = today or clock.today()
    found = _found(
        db,
        department_id=department_id,
        kind=kind,
        within_days=within_days,
        overdue_only=overdue_only,
        today=today,
    )
    page = found[offset : offset + limit]
    items = {
        item.id: item
        for item in db.scalars(
            select(Item)
            .where(Item.id.in_({item_id for _, item_id, _ in page}))
            .options(*item_service.ITEM_LOAD_OPTIONS)
        )
    }
    return [_entry(items[item_id], entry, when, today) for when, item_id, entry in page], len(found)


def entry_for(
    item: Item, kind: str, *, within_days: int = 90, today: date | None = None
) -> MaintenanceDue | None:
    """The item's own line on the list for this kind of maintenance, or None
    when it has no such date, has left service, or the date is further off
    than `within_days`. Reads the item only."""
    today = today or clock.today()
    entry = KINDS[kind]
    when = current_due_date(item, SOURCE_BY_TYPE[entry.alert_type])
    if when is None or when > today + timedelta(days=within_days):
        return None
    return _entry(item, entry, when, today)


def summary(
    db: Session, *, department_id: int | None, today: date | None = None
) -> MaintenanceSummary:
    """Counts for the badge, from dates alone: no item is loaded."""
    today = today or clock.today()
    found = _found(
        db, department_id=department_id, kind=None, within_days=90, overdue_only=False, today=today
    )
    days = [(when - today).days for when, _item_id, _entry in found]
    return MaintenanceSummary(
        overdue=sum(left < 0 for left in days),
        due_30=sum(0 <= left <= 30 for left in days),
        due_90=sum(left >= 0 for left in days),
        open_repairs=db.scalar(
            select(func.count()).select_from(_repairs(department_id, "open").subquery())
        )
        or 0,
    )


# --- repairs ---------------------------------------------------------------------------


def _repairs(department_id: int | None, state: RepairState) -> Any:
    query = (
        select(RepairLog)
        .join(Item, Item.id == RepairLog.item_id)
        .where(RepairLog.deleted_at.is_(None), Item.deleted_at.is_(None))
    )
    if department_id is not None:
        query = query.where(Item.department_id == department_id)
    if state == "open":
        query = query.where(RepairLog.closed_at.is_(None))
    elif state == "closed":
        query = query.where(RepairLog.closed_at.is_not(None))
    return query


def repairs_page(
    db: Session,
    *,
    department_id: int | None,
    state: RepairState = "open",
    limit: int,
    offset: int = 0,
    today: date | None = None,
) -> tuple[list[MaintenanceRepair], int]:
    """Repairs of items not deleted: open ones first, the longest-open at the
    top; then closed ones, the latest first. `department_id` None = all."""
    today = today or clock.today()
    query = _repairs(department_id, state)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    repairs = db.scalars(
        query.order_by(
            RepairLog.closed_at.is_not(None),
            RepairLog.repair_date.asc(),
            RepairLog.closed_at.desc(),
            RepairLog.id,
        )
        .options(selectinload(RepairLog.logged_by), selectinload(RepairLog.closed_by))
        .limit(limit)
        .offset(offset)
    ).all()
    items = {
        item.id: item
        for item in db.scalars(
            select(Item)
            .where(Item.id.in_({repair.item_id for repair in repairs}))
            .options(*item_service.ITEM_LOAD_OPTIONS)
        )
    }
    rows = []
    for repair in repairs:
        until = clock.local_date(repair.closed_at) if repair.closed_at else today
        rows.append(
            MaintenanceRepair(
                **RepairRead.model_validate(repair).model_dump(),
                item=ItemRef.model_validate(items[repair.item_id]),
                days_open=max((until - repair.repair_date).days, 0),
            )
        )
    return rows, total


def record(
    db: Session,
    item: Item,
    body: MaintenanceRecord,
    today: date | None = None,
    *,
    viewer: User | None = None,
) -> Item:
    """Writes the work into the item: when it was done and when it is next
    due. The item is changed through the ORM, so the audit trail has it. The
    caller commits. `viewer`: the person recording (see `ensure_mutable`)."""
    lifecycle.ensure_mutable(item, viewer=viewer)
    today = today or clock.today()
    kind = KINDS[body.kind]
    if current_due_date(item, SOURCE_BY_TYPE[kind.alert_type]) is None and not _tracks(item, kind):
        raise Conflict(f"This kind of item does not have a {kind.label} date to record")
    errors: list[dict[str, Any]] = []
    if body.done_on is not None and body.done_on > today:
        errors.append(field_error("done_on", "Cannot be in the future"))
    if body.next_due <= (body.done_on or today - timedelta(days=1)):
        errors.append(field_error("next_due", "Must be after the date the work was done"))
    if body.next_due > today + timedelta(days=HORIZON_DAYS * 10):
        errors.append(field_error("next_due", "That is more than ten years away"))
    if errors:
        raise ValidationFailed(errors)

    values = dict(item.custom_fields or {})
    values[kind.next_key] = body.next_due.isoformat()
    if kind.last_key and body.done_on is not None and _has_field(item, kind.last_key):
        values[kind.last_key] = body.done_on.isoformat()
    item.custom_fields = values  # reassigned, so the change is seen and audited
    return item


def _has_field(item: Item, key: str) -> bool:
    return any(field.key == key and field.is_active for field in item.category.fields)


def _tracks(item: Item, kind: Kind) -> bool:
    """The item's category has the date field, even if this item has no date yet."""
    return _has_field(item, kind.next_key)
