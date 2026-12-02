"""Dates on an item that something must happen by: warranty end, next
calibration, AMC end, next service. One definition, used by the daily alert
check and by the dashboard.

Warranty is a column on every item. The other three are category custom
fields, recognised by their key: any category that has an active *date* field
with one of the keys below takes part (the seed data puts them on Medical
Equipment and HVAC; an admin can add the same key to another category, e.g.
`next_service_due` on Vehicles, and it is picked up with no code change).
"""

import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import CategoryField, Item
from app.models.enums import AlertType, FieldType, ItemStatus

# Items that have left service raise nothing.
RETIRED = (ItemStatus.CONDEMNED, ItemStatus.DISPOSED)
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class DueSource:
    alert_type: AlertType
    # Key in items.custom_fields; None = the items.warranty_expiry column.
    custom_field_key: str | None
    # Name of the Settings field holding the lead time in days.
    lead_setting: str
    # How far back a missed date still raises an alert. An expiry that passed
    # long ago is history, not news (None = however long: work that is overdue
    # stays due until it is done).
    overdue_days: int | None

    def lead_days(self, settings: Settings) -> int:
        return getattr(settings, self.lead_setting)


SOURCES: tuple[DueSource, ...] = (
    DueSource(AlertType.WARRANTY_EXPIRY, None, "alert_warranty_lead_days", 30),
    DueSource(
        AlertType.CALIBRATION_DUE, "next_calibration_due", "alert_calibration_lead_days", None
    ),
    DueSource(AlertType.AMC_EXPIRY, "amc_expiry", "alert_amc_lead_days", 30),
    DueSource(AlertType.SERVICE_DUE, "next_service_due", "alert_service_lead_days", None),
)
SOURCE_BY_TYPE = {source.alert_type: source for source in SOURCES}
# What raises alerts and counts on the dashboard: warranty only (the user,
# 2026-12-02). Calibration, service and AMC are followed by Planned
# maintenance (services/pm.py); alerting on these custom fields as well gave
# two warnings, from two different dates, for one job. SOURCES stays whole
# for GET /maintenance (the API is a contract).
ALERT_SOURCES: tuple[DueSource, ...] = (SOURCE_BY_TYPE[AlertType.WARRANTY_EXPIRY],)


def _parse(value: object) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _ISO_DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _field_is_live(source: DueSource) -> object:
    """SQL condition: the item's category has this key as an active date field."""
    return (
        select(CategoryField.id)
        .where(
            CategoryField.category_id == Item.category_id,
            CategoryField.key == source.custom_field_key,
            CategoryField.field_type == FieldType.DATE,
            CategoryField.is_active,
        )
        .exists()
    )


def due_dates(
    db: Session,
    source: DueSource,
    *,
    until: date,
    since: date | None = None,
    department_id: int | None = None,
    category_id: int | None = None,
) -> dict[int, date]:
    """{item id: due date} for in-service items whose date is on or before
    `until` (and on or after `since`, if given)."""
    query = select(Item.id).where(Item.deleted_at.is_(None), Item.status.not_in(RETIRED))
    if department_id is not None:
        query = query.where(Item.department_id == department_id)
    if category_id is not None:
        query = query.where(Item.category_id == category_id)

    if source.custom_field_key is None:
        query = query.add_columns(Item.warranty_expiry).where(Item.warranty_expiry <= until)
        if since is not None:
            query = query.where(Item.warranty_expiry >= since)
    else:
        # Compared as text: ISO dates sort the same way, and a stray non-date
        # value can then never make the whole query fail on a cast.
        value = Item.custom_fields[source.custom_field_key].astext
        query = query.add_columns(value).where(
            _field_is_live(source), value.is_not(None), value <= until.isoformat()
        )
        if since is not None:
            query = query.where(value >= since.isoformat())

    found: dict[int, date] = {}
    for item_id, raw in db.execute(query):
        due = _parse(raw)
        if due is not None and due <= until and (since is None or due >= since):
            found[item_id] = due
    return found


def current_due_date(item: Item, source: DueSource) -> date | None:
    """The date `source` reads from this item right now, or None if it has
    none (or the item has left service). The Python twin of `due_dates`."""
    if item.deleted_at is not None or item.status in RETIRED:
        return None
    if source.custom_field_key is None:
        return item.warranty_expiry
    live = any(
        field.key == source.custom_field_key
        and field.field_type == FieldType.DATE
        and field.is_active
        for field in item.category.fields
    )
    return _parse(item.custom_fields.get(source.custom_field_key)) if live else None
