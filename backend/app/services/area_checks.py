"""Area checks, the reference side: the checklist, the shifts, the settings,
and the per-person settings on users. Rules only - endpoints do the HTTP."""

import re
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AreaCheckSettings,
    AreaCheckShift,
    ChecklistItem,
    ChecklistItemAreaType,
    Location,
)
from app.models.enums import AreaType, ChecklistDomain
from app.schemas.area_checks import (
    AreaCheckSettingsUpdate,
    ChecklistItemCreate,
    ChecklistItemUpdate,
    ShiftCreate,
    ShiftUpdate,
)
from app.services import area_checklist_defaults as defaults
from app.services.custom_fields import field_error
from app.services.errors import Conflict, ValidationFailed

log = structlog.get_logger(__name__)

AREA_TYPE_LABELS: dict[AreaType, str] = {
    AreaType.WARD: "Ward",
    AreaType.ICU: "ICU",
    AreaType.OPERATING_THEATRE: "Operating theatre",
    AreaType.EMERGENCY: "Emergency",
    AreaType.LABORATORY: "Laboratory",
    AreaType.PHARMACY: "Pharmacy",
    AreaType.STORE: "Store",
    AreaType.CORRIDOR: "Corridor / waiting area",
    AreaType.WASHROOM: "Washroom",
    AreaType.OFFICE: "Office",
    AreaType.KITCHEN: "Kitchen",
    AreaType.WASTE_STORAGE: "Waste storage area",
}

CODE_PREFIX = {
    ChecklistDomain.IPC: "IPC",
    ChecklistDomain.SAFETY: "SAF",
    ChecklistDomain.EQUIPMENT: "EQP",
}

MAX_ACTIVE_SHIFTS = 6


# --- settings ---------------------------------------------------------------------


def get_settings_row(db: Session) -> AreaCheckSettings:
    row = db.get(AreaCheckSettings, 1)
    if row is None:
        row = AreaCheckSettings(id=1)
        db.add(row)
        db.flush()
    return row


def update_settings(db: Session, body: AreaCheckSettingsUpdate) -> AreaCheckSettings:
    row = get_settings_row(db)
    changes = body.model_dump(exclude_unset=True)
    for name, value in changes.items():
        if value is None:
            raise ValidationFailed([field_error(name, "Cannot be null")])
    window = changes.get("window_minutes", row.window_minutes)
    reminder = changes.get("reminder_minutes", row.reminder_minutes)
    if reminder >= window:
        raise ValidationFailed(
            [field_error("reminder_minutes", "The reminder must come before the window closes")]
        )
    for name, value in changes.items():
        setattr(row, name, value)
    return row


# --- checklist --------------------------------------------------------------------


def list_checklist(
    db: Session,
    *,
    include_inactive: bool = False,
    area_type: AreaType | None = None,
    domain: ChecklistDomain | None = None,
) -> list[ChecklistItem]:
    query = select(ChecklistItem).order_by(ChecklistItem.domain, ChecklistItem.code)
    if not include_inactive:
        query = query.where(ChecklistItem.is_active)
    if domain is not None:
        query = query.where(ChecklistItem.domain == domain)
    if area_type is not None:
        query = query.where(
            ChecklistItem.id.in_(
                select(ChecklistItemAreaType.checklist_item_id).where(
                    ChecklistItemAreaType.area_type == area_type
                )
            )
        )
    return list(db.scalars(query))


def _next_code(db: Session, domain: ChecklistDomain) -> str:
    prefix = CODE_PREFIX[domain]
    numbers = [
        int(match.group(1))
        for code in db.scalars(select(ChecklistItem.code).where(ChecklistItem.domain == domain))
        if (match := re.fullmatch(rf"{prefix}-(\d+)", code))
    ]
    return f"{prefix}-{max(numbers, default=0) + 1:02d}"


def _set_area_types(item: ChecklistItem, area_types: list[AreaType]) -> None:
    wanted = set(area_types)
    # Through the relationship, so each added and removed link is audited.
    item.area_links = [link for link in item.area_links if link.area_type in wanted]
    have = {link.area_type for link in item.area_links}
    for area_type in AreaType:
        if area_type in wanted and area_type not in have:
            item.area_links.append(ChecklistItemAreaType(area_type=area_type))


def create_checklist_item(db: Session, body: ChecklistItemCreate) -> ChecklistItem:
    code = body.code or _next_code(db, body.domain)
    taken = db.scalar(select(ChecklistItem.id).where(ChecklistItem.code == code))
    if taken is not None:
        raise Conflict(f"The code {code} is already used by another checklist item")
    item = ChecklistItem(
        code=code, **body.model_dump(exclude={"code", "area_types"}), area_links=[]
    )
    _set_area_types(item, body.area_types)
    db.add(item)
    db.flush()
    return item


def update_checklist_item(db: Session, item: ChecklistItem, body: ChecklistItemUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    for required in ("title", "visual_cues", "default_severity", "area_types", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "Cannot be null")])
    area_types = changes.pop("area_types", None)
    for name, value in changes.items():
        setattr(item, name, value)
    if area_types is not None:
        _set_area_types(item, body.area_types or [])
    db.flush()


# --- shifts -----------------------------------------------------------------------


def list_shifts(db: Session, *, include_inactive: bool = False) -> list[AreaCheckShift]:
    query = select(AreaCheckShift).order_by(AreaCheckShift.start_time, AreaCheckShift.id)
    if not include_inactive:
        query = query.where(AreaCheckShift.is_active)
    return list(db.scalars(query))


def _check_shift(db: Session, shift: AreaCheckShift) -> None:
    """Two active shifts cannot start at the same minute, and there is a
    sensible upper limit on how often people are asked."""
    if not shift.is_active:
        return
    others = [s for s in list_shifts(db) if s.id != shift.id]
    start = shift.start_time.replace(second=0, microsecond=0)
    if any(s.start_time.replace(second=0, microsecond=0) == start for s in others):
        raise Conflict("Another active shift already starts at that time")
    if len(others) >= MAX_ACTIVE_SHIFTS:
        raise Conflict(f"There can be at most {MAX_ACTIVE_SHIFTS} active shifts")


def create_shift(db: Session, body: ShiftCreate) -> AreaCheckShift:
    shift = AreaCheckShift(
        name=body.name,
        is_active=True,
        start_time=body.start_time.replace(second=0, microsecond=0, tzinfo=None),
    )
    _check_shift(db, shift)
    db.add(shift)
    db.flush()
    return shift


def update_shift(db: Session, shift: AreaCheckShift, body: ShiftUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    for name, value in changes.items():
        if value is None:
            raise ValidationFailed([field_error(name, "Cannot be null")])
    if "start_time" in changes:
        changes["start_time"] = changes["start_time"].replace(second=0, microsecond=0, tzinfo=None)
    for name, value in changes.items():
        setattr(shift, name, value)
    _check_shift(db, shift)
    db.flush()


# --- per-person settings (PATCH /users/{id}) ----------------------------------------


def check_user_settings(db: Session, changes: dict[str, Any]) -> None:
    """Validates the area-check fields of a user update, and tidies the shift
    list in place (sorted, no repeats; an empty list means "every shift")."""
    errors = []
    location_id = changes.get("location_id")
    if location_id is not None:
        location = db.get(Location, location_id)
        if location is None or not location.is_active:
            errors.append(field_error("location_id", "Location not found"))
    shift_ids = changes.get("area_check_shift_ids")
    if shift_ids is not None:
        known = set(db.scalars(select(AreaCheckShift.id)))
        if set(shift_ids) - known:
            errors.append(field_error("area_check_shift_ids", "Unknown shift"))
        changes["area_check_shift_ids"] = sorted(set(shift_ids)) or None
    if errors:
        raise ValidationFailed(errors)


# --- defaults ---------------------------------------------------------------------


def ensure_defaults(db: Session) -> None:
    """Fills an empty checklist and an empty shift list with the starter set,
    and creates the settings row. Safe to run at every start: it never touches
    a table an administrator has already put something in."""
    get_settings_row(db)
    if not db.scalar(select(func.count()).select_from(AreaCheckShift)):
        for name, start in defaults.SHIFTS:
            db.add(AreaCheckShift(name=name, start_time=start))
        log.info("area_check_shifts_seeded", shifts=len(defaults.SHIFTS))
    if not db.scalar(select(func.count()).select_from(ChecklistItem)):
        for domain, code, title, cues, area_types, severity, source in defaults.CHECKLIST:
            db.add(
                ChecklistItem(
                    code=code,
                    domain=domain,
                    title=title,
                    visual_cues=cues,
                    default_severity=severity,
                    source_reference=source,
                    area_links=[ChecklistItemAreaType(area_type=a) for a in area_types],
                )
            )
        log.info("area_checklist_seeded", items=len(defaults.CHECKLIST))
    db.flush()


def apply_standard(db: Session, *, dry_run: bool = False) -> dict[str, list[str]]:
    """Brings the checklist up to the one built from the standards
    (`area_checklist_defaults.CHECKLIST`). New codes are added; an existing
    code gets the standard's title, wording, area types and sources. Nothing
    is deleted, a code never changes, and what an administrator decided - an
    item's severity, and whether it is switched on - is left alone. Items that
    are not in the standard list (added by hand) are not touched."""
    have = {item.code: item for item in db.scalars(select(ChecklistItem))}
    report: dict[str, list[str]] = {
        "added": [],
        "changed": [],
        "unchanged": [],
        "not_in_standard": [],
    }
    for domain, code, title, cues, area_types, severity, source in defaults.CHECKLIST:
        item = have.get(code)
        if item is None:
            report["added"].append(code)
            if not dry_run:
                db.add(
                    ChecklistItem(
                        code=code,
                        domain=domain,
                        title=title,
                        visual_cues=cues,
                        default_severity=severity,
                        source_reference=source,
                        area_links=[ChecklistItemAreaType(area_type=a) for a in area_types],
                    )
                )
            continue
        same = (
            item.title == title
            and item.visual_cues == cues
            and item.source_reference == source
            and set(item.area_types) == set(area_types)
        )
        report["unchanged" if same else "changed"].append(code)
        if not same and not dry_run:
            item.title, item.visual_cues, item.source_reference = title, cues, source
            _set_area_types(item, list(area_types))
    standard = {row[1] for row in defaults.CHECKLIST}
    report["not_in_standard"] = sorted(code for code in have if code not in standard)
    if not dry_run:
        db.flush()
        log.info(
            "area_checklist_standard_applied",
            added=len(report["added"]),
            changed=len(report["changed"]),
        )
    return report
