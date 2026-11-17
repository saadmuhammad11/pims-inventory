"""Maintenance records: what each item is due, and recording that it was done.

The dates are the same ones the alerts and the dashboard read
(`services/due_dates`): category date fields recognised by key. Warranty is
not maintenance, so it is not here.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.models import Item
from app.models.enums import AlertType
from app.schemas.maintenance import MaintenanceDue, MaintenanceRecord, MaintenanceSummary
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


def due(
    db: Session,
    *,
    department_id: int | None,
    kind: str | None = None,
    within_days: int = 90,
    overdue_only: bool = False,
    today: date | None = None,
) -> list[MaintenanceDue]:
    """Everything overdue, plus what falls due within `within_days`. Most
    urgent first. `department_id` None = every department."""
    today = today or clock.today()
    until = today - timedelta(days=1) if overdue_only else today + timedelta(days=within_days)
    found: list[tuple[date, int, Kind]] = []
    for entry in KINDS.values():
        if kind and entry.name != kind:
            continue
        source = SOURCE_BY_TYPE[entry.alert_type]
        dates = due_dates(db, source, until=until, department_id=department_id)
        found += [(when, item_id, entry) for item_id, when in dates.items()]
    found.sort(key=lambda row: (row[0], row[1]))
    items = {
        item.id: item
        for item in db.scalars(
            select(Item)
            .where(Item.id.in_({item_id for _, item_id, _ in found}))
            .options(*item_service.ITEM_LOAD_OPTIONS)
        )
    }
    return [
        MaintenanceDue(
            item=items[item_id],
            kind=entry.name,  # type: ignore[arg-type]
            due_date=when,
            days_left=(when - today).days,
            overdue=when < today,
            last_done=_parse(items[item_id].custom_fields.get(entry.last_key))
            if entry.last_key
            else None,
        )
        for when, item_id, entry in found
    ]


def summary(db: Session, *, department_id: int | None) -> MaintenanceSummary:
    rows = due(db, department_id=department_id, within_days=90)
    return MaintenanceSummary(
        overdue=sum(row.overdue for row in rows),
        due_30=sum(0 <= row.days_left <= 30 for row in rows),
        due_90=sum(row.days_left >= 0 for row in rows),
    )


def record(db: Session, item: Item, body: MaintenanceRecord, today: date | None = None) -> Item:
    """Writes the work into the item: when it was done and when it is next
    due. The item is changed through the ORM, so the audit trail has it. The
    caller commits."""
    lifecycle.ensure_mutable(item)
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
