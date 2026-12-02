"""Item business rules. Endpoints call these and translate the exceptions."""

from calendar import monthrange
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.config import get_settings
from app.core.permissions import Permission, department_scope, has_permission
from app.models import (
    AiExtraction,
    Category,
    Department,
    Item,
    ItemPhoto,
    Location,
    RepairLog,
    StatusHistory,
    User,
)
from app.models.enums import ItemStatus
from app.schemas.item import ItemCreate, ItemUpdate
from app.services import condition_ratings, lists
from app.services.ai_extraction import ai_filled_fields
from app.services.asset_id import next_asset_id
from app.services.custom_fields import field_error, validate_custom_fields
from app.services.errors import Forbidden, ValidationFailed

# Statuses that need an admin's approval.
RESTRICTED_STATUSES = {ItemStatus.CONDEMNED, ItemStatus.DISPOSED}
SEARCH_COLUMNS = (Item.asset_id, Item.serial_number, Item.manufacturer, Item.model, Item.name)


# Kept under their old names for the item endpoints.
ItemValidationError = ValidationFailed
ItemPermissionError = Forbidden


# --- reading -----------------------------------------------------------------

ITEM_LOAD_OPTIONS = (
    selectinload(Item.category),
    selectinload(Item.department),
    selectinload(Item.location),
    selectinload(Item.photos),
)


def get_item(db: Session, item_id: int, *, include_deleted: bool = False) -> Item | None:
    query = select(Item).where(Item.id == item_id).options(*ITEM_LOAD_OPTIONS)
    if not include_deleted:
        query = query.where(Item.deleted_at.is_(None))
    return db.scalar(query)


def repair_window_start(today: date | None = None) -> date:
    """First day of the replacement-candidate window (N months back)."""
    today = today or clock.today()
    months = today.year * 12 + today.month - 1 - get_settings().replacement_repair_window_months
    year, month = divmod(months, 12)
    return date(year, month + 1, min(today.day, monthrange(year, month + 1)[1]))


def _recent_repairs(item_id_column: Any) -> Any:
    return (
        select(func.count())
        .select_from(RepairLog)
        .where(
            RepairLog.item_id == item_id_column,
            RepairLog.deleted_at.is_(None),
            RepairLog.repair_date >= repair_window_start(),
        )
    )


def recent_repairs_subquery() -> Any:
    """Correlated count of an item's repairs within the replacement window."""
    return _recent_repairs(Item.id).scalar_subquery()


def annotate_repair_stats(db: Session, items: list[Item]) -> list[Item]:
    """Sets `recent_repair_count` (and with it `is_replacement_candidate`) on
    each item with one query. Call before serialising items."""
    if not items:
        return items
    counts = dict(
        db.execute(
            select(RepairLog.item_id, func.count())
            .where(
                RepairLog.item_id.in_([item.id for item in items]),
                RepairLog.deleted_at.is_(None),
                RepairLog.repair_date >= repair_window_start(),
            )
            .group_by(RepairLog.item_id)
        ).all()
    )
    for item in items:
        item.recent_repair_count = counts.get(item.id, 0)
    return items


def like_pattern(term: str) -> str:
    """`term` as an ILIKE 'contains' pattern, with % and _ taken literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def filter_items(
    *,
    q: str | None = None,
    category_id: int | None = None,
    department_id: int | None = None,
    location_id: int | None = None,
    unit: str | None = None,
    has_location: bool | None = None,
    statuses: list[ItemStatus] | None = None,
    condition_min: int | None = None,
    condition_max: int | None = None,
    warranty_expiring_days: int | None = None,
    created_by_id: int | None = None,
    replacement_candidate: bool | None = None,
    imported: bool | None = None,
    import_batch_id: int | None = None,
    has_photo: bool | None = None,
    include_deleted: bool = False,
    today: date | None = None,
) -> Select[tuple[Item]]:
    query = select(Item)
    if not include_deleted:
        query = query.where(Item.deleted_at.is_(None))
    if q:
        # Every word must appear (as a substring, any case) in at least one of
        # asset id, serial number, manufacturer, model or name. Backed by the
        # trigram indexes on those columns.
        for term in q.split():
            pattern = like_pattern(term)
            query = query.where(or_(*(column.ilike(pattern) for column in SEARCH_COLUMNS)))
    if category_id is not None:
        query = query.where(Item.category_id == category_id)
    if department_id is not None:
        query = query.where(Item.department_id == department_id)
    if location_id is not None:
        query = query.where(Item.location_id == location_id)
    if has_location is not None:
        query = query.where(
            Item.location_id.is_not(None) if has_location else Item.location_id.is_(None)
        )
    if unit and unit.strip():
        query = query.where(
            Item.location_id.in_(
                select(Location.id).where(func.lower(Location.unit) == unit.strip().lower())
            )
        )
    if statuses:
        query = query.where(Item.status.in_(statuses))
    if condition_min is not None:
        query = query.where(Item.condition_rating >= condition_min)
    if condition_max is not None:
        query = query.where(Item.condition_rating <= condition_max)
    if warranty_expiring_days is not None:
        today = today or clock.today()
        query = query.where(
            Item.warranty_expiry.between(today, today + timedelta(days=warranty_expiring_days))
        )
    if created_by_id is not None:
        query = query.where(Item.created_by_id == created_by_id)
    if imported is not None:
        query = query.where(
            Item.import_batch_id.is_not(None) if imported else Item.import_batch_id.is_(None)
        )
    if import_batch_id is not None:
        query = query.where(Item.import_batch_id == import_batch_id)
    if has_photo is not None:
        photographed = (
            select(ItemPhoto.id)
            .where(ItemPhoto.item_id == Item.id, ItemPhoto.deleted_at.is_(None))
            .exists()
        )
        query = query.where(photographed if has_photo else ~photographed)
    if replacement_candidate is not None:
        is_candidate = and_(
            Item.status.not_in(RESTRICTED_STATUSES),
            _recent_repairs(Item.id).scalar_subquery()
            >= get_settings().replacement_repair_threshold,
        )
        query = query.where(is_candidate if replacement_candidate else ~is_candidate)
    return query


def find_duplicates(
    db: Session,
    manufacturer: str | None,
    serial_number: str | None,
    *,
    exclude_item_id: int | None = None,
) -> list[Item]:
    """Live items with the same manufacturer + serial number, ignoring case.
    Items without a serial number never count as duplicates."""
    if not serial_number or not serial_number.strip():
        return []
    query = (
        select(Item)
        .where(
            Item.deleted_at.is_(None),
            Item.serial_number.is_not(None),
            func.lower(Item.serial_number) == serial_number.strip().lower(),
            func.lower(func.coalesce(Item.manufacturer, ""))
            == (manufacturer or "").strip().lower(),
        )
        .options(*ITEM_LOAD_OPTIONS)
        .order_by(Item.id)
        .limit(10)
    )
    if exclude_item_id is not None:
        query = query.where(Item.id != exclude_item_id)
    return annotate_repair_stats(db, list(db.scalars(query)))


# --- writing -----------------------------------------------------------------


def _check_references(
    db: Session,
    values: dict[str, Any],
    errors: list[dict[str, Any]],
    *,
    user: User,
    department_id: int | None,
) -> None:
    """Validates whichever foreign keys are present in `values`."""
    if values.get("department_id") is not None:
        department = db.get(Department, values["department_id"])
        if department is None or not department.is_active:
            errors.append(field_error("department_id", "Department not found"))
    if values.get("location_id") is not None:
        location = db.get(Location, values["location_id"])
        if location is None or not location.is_active:
            errors.append(field_error("location_id", "Location not found"))
    custodian_id = values.get("custodian_user_id")
    if custodian_id is not None:
        # An active person of the item's department - and, for anyone but an
        # administrator, nobody else: otherwise any id could be tried to read
        # back the name of every account in the hospital.
        custodian = db.get(User, custodian_id)
        scope = department_scope(user)
        if (
            custodian is None
            or not custodian.is_active
            or (scope is not None and custodian.department_id != department_id)
        ):
            errors.append(field_error("custodian_user_id", "User not found"))


def _active_category(
    db: Session, category_id: int, errors: list[dict[str, Any]]
) -> Category | None:
    category = db.get(Category, category_id)
    if category is None or not category.is_active:
        errors.append(field_error("category_id", "Category not found"))
        return None
    return category


def _check_status_allowed(user: User, status: ItemStatus) -> None:
    if status in RESTRICTED_STATUSES and not has_permission(user, Permission.STATUS_APPROVE):
        raise ItemPermissionError(
            f"Only an administrator can mark an item as {status.value.replace('_', ' ')}"
        )
    # A manager holds status:approve for their department, but writing an item
    # off for good stays with administrators (the rule of can_approve_status).
    if status == ItemStatus.DISPOSED and department_scope(user) is not None:
        raise ItemPermissionError("Only an administrator can mark an item as disposed")


def _claim_photos(
    db: Session, photo_ids: list[int], user: User, errors: list[dict[str, Any]]
) -> list[ItemPhoto]:
    """Photos uploaded ahead of the item: must be unattached and the caller's own."""
    if not photo_ids:
        return []
    photos = list(
        db.scalars(
            select(ItemPhoto)
            .where(
                ItemPhoto.id.in_(photo_ids),
                ItemPhoto.item_id.is_(None),
                ItemPhoto.deleted_at.is_(None),
                ItemPhoto.uploaded_by_id == user.id,
            )
            .with_for_update()
        )
    )
    if len(photos) != len(set(photo_ids)):
        errors.append(
            field_error("photo_ids", "One or more photos were not found or are already in use")
        )
    return sorted(photos, key=lambda photo: photo_ids.index(photo.id))


REQUIRED_LABELS = {
    "manufacturer": "the make (manufacturer)",
    "model": "the model",
    "manufacture_date": "the date of manufacture",
    "purchase_date": "the purchase date",
    "purchase_cost": "the purchase price",
    "location_id": "the location",
    "serial_number": "the serial number",
    "supplier": "the supplier",
    "funding_source": "the funding source",
}


def missing_required(values: dict[str, Any]) -> list[str]:
    """The compulsory registration fields (ITEM_REQUIRED_FIELDS) left empty."""
    return [
        field
        for field in get_settings().item_required_fields
        if values.get(field) is None or values.get(field) == ""
    ]


def create_item(
    db: Session,
    body: ItemCreate,
    user: User,
    *,
    complete: bool = True,
    matcher: lists.Matcher | None = None,
) -> Item:
    """Adds the item (and its history row) to the session; the caller commits.

    `complete=False` is for the bulk import only: an old register often has no
    price or date, and the import reports those as warnings instead. Name,
    manufacturer, supplier and funding source are saved in their managed
    list's spelling (`matcher` lets an import share one)."""
    _check_status_allowed(user, body.status)

    errors: list[dict[str, Any]] = []
    values = body.model_dump(exclude={"custom_fields", "photo_ids"})
    values.update(lists.canonical_item_fields(db, values, matcher))
    if complete:
        errors += [
            field_error(field, f"Required: enter {REQUIRED_LABELS.get(field, field)}")
            for field in missing_required(values)
        ]
    category = _active_category(db, body.category_id, errors)
    _check_references(db, values, errors, user=user, department_id=body.department_id)
    if body.custodian_user_id is not None and body.custodian_name is not None:
        errors.append(field_error("custodian_name", "Give a custodian user or a name, not both"))
    custom_fields = validate_custom_fields(category, body.custom_fields, errors) if category else {}
    if (
        body.condition_rating is not None
        and category is not None
        and not condition_ratings.can_rate(db, user, category.id)
    ):
        errors.append(field_error("condition_rating", condition_ratings.ONLY_EXPERTS))
    photos = _claim_photos(db, body.photo_ids, user, errors)
    extraction = None
    if body.ai_extraction_id is not None:
        extraction = db.get(AiExtraction, body.ai_extraction_id)
        if extraction is None or extraction.requested_by_id != user.id:
            errors.append(field_error("ai_extraction_id", "Extraction not found"))
    if errors:
        raise ItemValidationError(errors)
    assert category is not None

    item = Item(
        **values,
        asset_id=next_asset_id(db, category.code),
        custom_fields=custom_fields,
        created_by_id=user.id,
    )
    if extraction is not None:
        item.ai_filled_fields = ai_filled_fields(extraction, item)
    db.add(item)
    db.flush()

    # The first full-item photo becomes the one shown in lists.
    primary = next((p for p in photos if p.kind == "product"), photos[0] if photos else None)
    for photo in photos:
        photo.item_id = item.id
        photo.is_primary = photo is primary

    db.add(
        StatusHistory(
            item_id=item.id,
            old_status=None,
            new_status=item.status,
            reason="Item registered",
            changed_by_id=user.id,
        )
    )
    # Condition is rated by the category's experts: a rating given here (by
    # one of them) is recorded; otherwise the experts are asked for one,
    # announced after the commit by `condition_ratings.notify_new(db)`.
    if item.condition_rating is not None:
        condition_ratings.record(db, item, user, None)
    else:
        condition_ratings.request(db, item, user)
    return item


NOT_NULLABLE = ("category_id", "name", "custom_fields")


def update_item(db: Session, item: Item, body: ItemUpdate, user: User) -> Item:
    """Applies a partial update to the descriptive fields. Status, department
    and location change only through app.services.lifecycle. The caller commits."""
    changes = body.model_dump(exclude_unset=True)

    errors: list[dict[str, Any]] = [
        field_error(field, "Cannot be null")
        for field in (*NOT_NULLABLE, *get_settings().item_required_fields)
        # A compulsory field can be corrected, but an item that has it cannot lose it.
        if field in changes
        and changes[field] is None
        and (field in NOT_NULLABLE or getattr(item, field) is not None)
    ]
    if errors:
        raise ItemValidationError(errors)

    changes.update(lists.canonical_item_fields(db, changes))
    _check_references(db, changes, errors, user=user, department_id=item.department_id)

    category = item.category
    if "category_id" in changes and changes["category_id"] != item.category_id:
        category = _active_category(db, changes["category_id"], errors)
        if "custom_fields" not in changes:
            errors.append(field_error("custom_fields", "Required when the category changes"))
    if "custom_fields" in changes and category is not None:
        changes["custom_fields"] = validate_custom_fields(
            category, changes["custom_fields"], errors
        )

    rating_changed = (
        "condition_rating" in changes and changes["condition_rating"] != item.condition_rating
    )
    if rating_changed:
        target_category = changes.get("category_id", item.category_id)
        if not condition_ratings.can_rate(db, user, target_category):
            errors.append(field_error("condition_rating", condition_ratings.ONLY_EXPERTS))
        elif changes["condition_rating"] is None:
            errors.append(
                field_error("condition_rating", "A rating cannot be removed - rate it again")
            )

    custodian_user_id = changes.get("custodian_user_id", item.custodian_user_id)
    custodian_name = changes.get("custodian_name", item.custodian_name)
    if custodian_user_id is not None and custodian_name is not None:
        errors.append(field_error("custodian_name", "Give a custodian user or a name, not both"))
    if errors:
        raise ItemValidationError(errors)

    previous = (item.condition_rating, item.category_id)
    for field, value in changes.items():
        setattr(item, field, value)
    if item.category_id != previous[1]:
        condition_ratings.category_changed(db, item)
    if rating_changed:
        condition_ratings.record(db, item, user, previous[0])
    return item


__all__ = [
    "ItemPermissionError",
    "ItemValidationError",
    "annotate_repair_stats",
    "create_item",
    "filter_items",
    "find_duplicates",
    "get_item",
    "update_item",
]
