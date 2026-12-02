"""Reading the activity log (the `audit_log` table) for administrators.

Writing is elsewhere and automatic: `app.db.audit`. This module only turns
rows into something a person can read - one sentence per entry - and filters.
"""

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditLog, Item, User
from app.models.enums import AuditAction
from app.schemas.audit import AuditFieldChange, AuditItemRef, AuditLogEntry

# Table -> what to call one of its rows.
LABELS = {
    "items": "item",
    "item_photos": "photo",
    "repair_logs": "repair",
    "status_history": "status change",
    "transfers": "transfer",
    "change_requests": "request",
    "users": "user account",
    "departments": "department",
    "locations": "location",
    "categories": "category",
    "category_fields": "category field",
    "alerts": "alert",
    "import_templates": "saved import matching",
    "item_sightings": "sighting",
    "problem_reports": "problem report",
    "verifications": "stock-take",
    "verification_entries": "stock-take entry",
    "voided_asset_numbers": "voided asset number",
    "store_materials": "store material",
    "stores": "store",
}
VERBS = {AuditAction.CREATE: "Added", AuditAction.UPDATE: "Changed", AuditAction.DELETE: "Deleted"}
BOOKKEEPING = {"id", "created_at", "updated_at"}
REPORT_NAMES = {
    "inventory": "the inventory spreadsheet",
    "asset-register": "the asset register",
    "department-inventory": "the department-wise inventory",
    "condemned-disposed-register": "the condemned and disposed register",
    "repair-history": "the repair history",
    "qr-stickers": "a sheet of QR stickers",
    "area-check-compliance": "the area check compliance report",
    "verification": "a stock-take report",
}


def query(
    *,
    user_id: int | None = None,
    actions: Sequence[AuditAction] | None = None,
    entity_type: str | None = None,
    item_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Select[tuple[AuditLog]]:
    """Dates are whole days in the hospital's time zone, both included."""
    statement = select(AuditLog)
    zone = get_settings().timezone
    if user_id is not None:
        statement = statement.where(AuditLog.user_id == user_id)
    if actions:
        statement = statement.where(AuditLog.action.in_(actions))
    if entity_type:
        statement = statement.where(AuditLog.entity_type == entity_type)
    if item_id is not None:
        # The item's own record, and everything recorded against it.
        # Compared as text, the way ix_audit_log_after/before_item_id hold it.
        about_item = AuditLog.after["item_id"].astext == str(item_id)
        was_about_item = AuditLog.before["item_id"].astext == str(item_id)
        own_record = (AuditLog.entity_type == "items") & (AuditLog.entity_id == item_id)
        statement = statement.where(own_record | about_item | was_about_item)
    if date_from is not None:
        statement = statement.where(
            AuditLog.created_at >= datetime.combine(date_from, time.min, tzinfo=zone)
        )
    if date_to is not None:
        end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=zone)
        statement = statement.where(AuditLog.created_at < end)
    return statement


def _item_id(row: AuditLog) -> int | None:
    if row.entity_type == "items":
        return row.entity_id
    for snapshot in (row.after, row.before):
        value = (snapshot or {}).get("item_id")
        if isinstance(value, int):
            return value
    return None


def _named(row: AuditLog) -> str:
    """A name for the record from its own values, e.g. the username."""
    values = {**(row.before or {}), **(row.after or {})}
    for key in ("username", "name", "label", "full_name", "code"):
        if values.get(key):
            return f" {values[key]}"
    return ""


def _summary(row: AuditLog, item: Item | None, users: dict[int, User]) -> str:
    details: dict[str, Any] = row.after or {}
    if row.action == AuditAction.LOGIN:
        return "Signed in"
    if row.action == AuditAction.LOGOUT:
        return "Signed out"
    if row.action == AuditAction.LOGIN_FAILED:
        blocked = " - blocked after too many attempts" if details.get("blocked") else ""
        return f"Failed sign-in as “{details.get('username', '?')}”{blocked}"
    if row.action == AuditAction.DOWNLOAD:
        report = str(details.get("report", "a report"))
        count = f" ({details['items']} items)" if "items" in details else ""
        return f"Downloaded {REPORT_NAMES.get(report, report)}{count}"
    if row.action == AuditAction.ASSISTANT:
        return "Asked ANA a question"
    if row.action == AuditAction.PHOTO_VIEW:
        return f"Viewed area-check photo #{row.entity_id}"
    if row.action == AuditAction.SCAN:
        return _scan_summary(details, item)

    label = LABELS.get(row.entity_type, row.entity_type.replace("_", " "))
    about = f" {item.asset_id} ({item.name})" if item is not None else ""
    if row.entity_type == "items":
        if row.action == AuditAction.CREATE:
            return f"Registered item{about}"
        if row.action == AuditAction.DELETE:
            return f"Deleted item{about}"
        fields = ", ".join(sorted(set(details) - BOOKKEEPING)).replace("_", " ")
        return f"Changed item{about}: {fields}" if fields else f"Changed item{about}"
    if row.entity_type == "users":
        target = users.get(row.entity_id)
        who = f" {target.full_name} ({target.username})" if target else _named(row)
        if row.action == AuditAction.CREATE:
            return f"Created user account{who}"
        changed = set(details) - BOOKKEEPING
        # A password change also dates itself and settles "must change it".
        if "password_hash" in changed and changed <= {
            "password_hash",
            "password_changed_at",
            "must_change_password",
        }:
            return f"Changed the password of{who}"
        if details.get("is_active") is False:
            return f"Deactivated user account{who}"
        if details.get("is_active") is True and (row.before or {}).get("is_active") is False:
            return f"Reactivated user account{who}"
        return f"Changed user account{who}: {', '.join(sorted(changed)).replace('_', ' ')}"
    if row.entity_type == "status_history" and row.action == AuditAction.CREATE:
        old, new = details.get("old_status"), details.get("new_status")
        change = f"{old} to {new}" if old else str(new)
        return f"Status of{about or ' an item'} set: {change}".replace("_", " ")
    if row.entity_type == "voided_asset_numbers" and row.action == AuditAction.CREATE:
        return f"Voided asset number {details.get('asset_id', '?')}: {details.get('reason', '')}"
    target = f" for{about}" if about else _named(row)
    return f"{VERBS[row.action]} {label}{target}"


def _scan_summary(details: dict[str, Any], item: Item | None) -> str:
    where = (
        f" during stock-take #{details['verification_id']}" if "verification_id" in details else ""
    )
    if item is not None:
        how = " (serial number)" if details.get("matched_by") == "serial" else ""
        return f"Scanned {item.asset_id} ({item.name}){how}{where}"
    matches = details.get("matches", 0)
    if matches:
        return f"Scanned serial number “{details.get('code', '?')}”: {matches} items{where}"
    return f"Scanned “{details.get('code', '?')}”: no item found{where}"


def _changes(row: AuditLog) -> list[AuditFieldChange]:
    if row.action not in VERBS:
        return []  # an event: its details are in the summary
    before, after = row.before or {}, row.after or {}
    fields = sorted(set(before) | set(after))
    if row.action != AuditAction.UPDATE:
        fields = [field for field in fields if field not in BOOKKEEPING]
    return [
        AuditFieldChange(field=field, before=before.get(field), after=after.get(field))
        for field in fields
    ]


def entries(db: Session, rows: Sequence[AuditLog]) -> list[AuditLogEntry]:
    item_ids = {item_id for row in rows if (item_id := _item_id(row)) is not None}
    user_ids = {row.user_id for row in rows if row.user_id} | {
        row.entity_id for row in rows if row.entity_type == "users" and row.entity_id
    }
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_(item_ids)))}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids)))}
    result = []
    for row in rows:
        item = items.get(_item_id(row) or 0)
        result.append(
            AuditLogEntry(
                id=row.id,
                created_at=row.created_at,
                user=users.get(row.user_id) if row.user_id else None,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                summary=_summary(row, item, users),
                item=AuditItemRef(id=item.id, asset_id=item.asset_id, name=item.name)
                if item is not None
                else None,
                changes=_changes(row),
                request_id=row.request_id,
            )
        )
    return result
