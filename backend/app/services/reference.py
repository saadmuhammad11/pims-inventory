"""Admin management of categories, custom fields, departments and locations.

Nothing here is ever hard-deleted: reference data is switched off with
is_active so that existing items keep pointing at something real.
"""

import re
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Category, CategoryField, Item
from app.models.enums import FieldType
from app.schemas.reference import (
    CategoryFieldCreate,
    CategoryFieldUpdate,
    CategoryUpdate,
    FieldUsage,
    ValueCount,
)
from app.services.custom_fields import field_error
from app.services.errors import Conflict, ValidationFailed

MAX_OPTIONS = 100
_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_TRUE, _FALSE = {"true", "yes", "y", "1"}, {"false", "no", "n", "0"}


def commit_or_conflict(db: Session, message: str) -> None:
    """Commits; a unique-constraint violation becomes a 409 with `message`."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict(message) from None


# --- categories ---------------------------------------------------------------------


def item_counts(db: Session) -> dict[int, int]:
    """Items ever registered per category - deleted ones too, since their
    asset ids still carry the category code."""
    return dict(db.execute(select(Item.category_id, func.count()).group_by(Item.category_id)).all())


def update_category(db: Session, category: Category, body: CategoryUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "code", "is_active", "is_critical"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "Cannot be null")])

    if "code" in changes and changes["code"] != category.code:
        in_use = db.scalar(
            select(func.count()).select_from(Item).where(Item.category_id == category.id)
        )
        if in_use:
            raise Conflict(
                f"The code cannot be changed: {in_use} item(s) already have asset ids "
                f"containing {category.code}"
            )
    for field, value in changes.items():
        setattr(category, field, value)


# --- custom fields --------------------------------------------------------------------


def key_from_label(label: str) -> str:
    """'Screen size (inches)' -> 'screen_size_inches'."""
    key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:50].rstrip("_")
    if not key:
        return "field"
    return key if key[0].isalpha() else f"f_{key}"[:50]


def _clean_options(
    field_type: FieldType, options: list[str] | None, errors: list[dict[str, Any]]
) -> list[str] | None:
    if field_type != FieldType.SELECT:
        return None  # options only mean something for select fields
    cleaned = list(dict.fromkeys(o.strip() for o in options or [] if o and o.strip()))
    if not cleaned:
        errors.append(field_error("options", "A select field needs at least one option"))
    elif len(cleaned) > MAX_OPTIONS:
        errors.append(field_error("options", f"At most {MAX_OPTIONS} options"))
    return cleaned


def create_field(db: Session, category: Category, body: CategoryFieldCreate) -> CategoryField:
    errors: list[dict[str, Any]] = []
    options = _clean_options(body.field_type, body.options, errors)
    if errors:
        raise ValidationFailed(errors)

    taken = {field.key for field in category.fields}
    key = body.key or key_from_label(body.label)
    if body.key and key in taken:
        raise Conflict(f"This category already has a field with the key '{key}'")
    base, suffix = key, 2
    while key in taken:  # generated key collides: screen_size -> screen_size_2
        key = f"{base[:47]}_{suffix}"
        suffix += 1

    field = CategoryField(
        category_id=category.id,
        key=key,
        label=body.label,
        field_type=body.field_type,
        options=options,
        is_required=body.is_required,
        ai_extractable=body.ai_extractable,
        help_text=body.help_text,
        display_order=max((f.display_order for f in category.fields), default=0) + 10,
    )
    db.add(field)
    return field


def _items_with_value(field: CategoryField) -> Any:
    return select(Item).where(
        Item.category_id == field.category_id, Item.custom_fields.has_key(field.key)
    )


def field_usage(db: Session, field: CategoryField) -> FieldUsage:
    value = Item.custom_fields[field.key]
    total = db.scalar(select(func.count()).select_from(_items_with_value(field).subquery())) or 0
    rows = db.execute(
        select(value, func.count())
        .where(Item.category_id == field.category_id, Item.custom_fields.has_key(field.key))
        .group_by(value)
        .order_by(func.count().desc())
        .limit(10)
    ).all()
    return FieldUsage(
        items_with_value=total, values=[ValueCount(value=v, items=n) for v, n in rows]
    )


class _Unconvertible(Exception):
    pass


def convert_value(value: Any, to_type: FieldType, options: list[str] | None) -> Any:
    """`value` as the new type, or _Unconvertible. Only lossless conversions:
    nothing is rounded, truncated or guessed."""
    match to_type:
        case FieldType.TEXT:
            if isinstance(value, bool):
                return "Yes" if value else "No"
            return str(value)
        case FieldType.NUMBER:
            if isinstance(value, bool):
                raise _Unconvertible
            if isinstance(value, int | float):
                return value
            if isinstance(value, str) and _NUMBER.fullmatch(value.strip()):
                number = float(value)
                return int(number) if number.is_integer() else number
        case FieldType.DATE:
            if isinstance(value, str):
                try:
                    return date.fromisoformat(value.strip()).isoformat()
                except ValueError:
                    pass
        case FieldType.BOOLEAN:
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value.strip().lower() in _TRUE | _FALSE:
                return value.strip().lower() in _TRUE
        case FieldType.SELECT:
            text = convert_value(value, FieldType.TEXT, None)
            match = next((o for o in options or [] if o.lower() == text.strip().lower()), None)
            if match is not None:
                return match
    raise _Unconvertible


def _convert_stored_values(
    db: Session,
    field: CategoryField,
    to_type: FieldType,
    options: list[str] | None,
    confirmed: bool,
) -> None:
    """Brings the values items already hold in line with the field's new type
    or options. All or nothing: if any value cannot be converted, or the
    caller has not confirmed, nothing is changed."""
    items = list(db.scalars(_items_with_value(field)))
    if not items:
        return

    converted: list[tuple[Item, Any]] = []
    failures: list[str] = []
    for item in items:
        try:
            converted.append((item, convert_value(item.custom_fields[field.key], to_type, options)))
        except _Unconvertible:
            failures.append(repr(item.custom_fields[field.key]))

    target = to_type.value if to_type != FieldType.SELECT else "the new list of options"
    if failures:
        examples = ", ".join(sorted(set(failures))[:5])
        raise Conflict(
            f"{len(failures)} of {len(items)} item(s) have a value that does not fit {target} "
            f"(e.g. {examples}). Nothing was changed. Correct those items first, or add a new "
            "field instead."
        )
    if not confirmed:
        raise Conflict(
            f"{len(items)} item(s) have a value for this field and would be converted to "
            f"{target}. Send confirm_conversion=true to go ahead."
        )
    for item, value in converted:
        if value != item.custom_fields[field.key] or type(value) is not type(
            item.custom_fields[field.key]
        ):
            # Reassigned (not mutated) so the change is detected and audited.
            item.custom_fields = {**item.custom_fields, field.key: value}


def update_field(db: Session, field: CategoryField, body: CategoryFieldUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    confirmed = changes.pop("confirm_conversion", False)
    for required in ("label", "field_type", "is_required", "ai_extractable", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "Cannot be null")])

    new_type = changes.get("field_type", field.field_type)
    errors: list[dict[str, Any]] = []
    new_options = _clean_options(new_type, changes.get("options", field.options), errors)
    if errors:
        raise ValidationFailed(errors)

    type_changed = new_type != field.field_type
    options_removed = new_type == FieldType.SELECT and bool(
        set(field.options or []) - set(new_options or [])
    )
    if type_changed or options_removed:
        _convert_stored_values(db, field, new_type, new_options, confirmed)

    changes["options"] = new_options
    for attribute, value in changes.items():
        setattr(field, attribute, value)


def reorder_fields(db: Session, category: Category, field_ids: list[int]) -> None:
    own = {field.id: field for field in category.fields}
    if len(set(field_ids)) != len(field_ids) or set(field_ids) != set(own):
        raise ValidationFailed(
            [field_error("field_ids", "Must list every field of this category exactly once")]
        )
    for position, field_id in enumerate(field_ids, start=1):
        own[field_id].display_order = position * 10
