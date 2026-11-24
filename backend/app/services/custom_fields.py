"""Validation of items.custom_fields against the category's field definitions."""

import math
import re
from datetime import date
from typing import Any

from app.models.category import Category, CategoryField
from app.models.enums import FieldType

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
MAX_TEXT_LENGTH = 500


def field_error(field: str, message: str) -> dict[str, Any]:
    """Same shape as FastAPI's own 422 errors, so clients handle one format."""
    return {"loc": ["body", *field.split(".")], "msg": message, "type": "value_error"}


def _problem(field: CategoryField, value: Any) -> str | None:
    match field.field_type:
        case FieldType.TEXT:
            if not isinstance(value, str):
                return "Must be text"
            if len(value) > MAX_TEXT_LENGTH:
                return f"Must be at most {MAX_TEXT_LENGTH} characters"
        case FieldType.NUMBER:
            # bool is a subclass of int in Python; it is not a number here.
            if isinstance(value, bool) or not isinstance(value, int | float):
                return "Must be a number"
            if not math.isfinite(value):
                return "Must be a finite number"
        case FieldType.DATE:
            try:
                # fromisoformat alone also takes week dates ("2026-W01-1"),
                # which the due-date check and SQL comparisons do not read.
                if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
                    raise ValueError
                date.fromisoformat(value)
            except ValueError:
                return "Must be a date in YYYY-MM-DD format"
        case FieldType.SELECT:
            if value not in (field.options or []):
                return f"Must be one of: {', '.join(map(str, field.options or []))}"
        case FieldType.BOOLEAN:
            if not isinstance(value, bool):
                return "Must be true or false"
    return None


def validate_custom_fields(
    category: Category, values: dict[str, Any], errors: list[dict[str, Any]]
) -> dict[str, Any]:
    """Returns the cleaned values; appends any problems to `errors`.

    Empty values (null, "") are dropped. Values for fields an admin has since
    deactivated are kept untouched so old data is not lost on edit.
    """
    definitions = {field.key: field for field in category.fields}
    clean: dict[str, Any] = {}

    for key, value in values.items():
        field = definitions.get(key)
        if field is None:
            errors.append(field_error(f"custom_fields.{key}", "Unknown field for this category"))
            continue
        if isinstance(value, str):
            value = value.strip()
        if value is None or value == "":
            continue
        if field.is_active and (problem := _problem(field, value)):
            errors.append(field_error(f"custom_fields.{key}", problem))
            continue
        clean[key] = value

    for field in definitions.values():
        if field.is_active and field.is_required and field.key not in clean:
            errors.append(field_error(f"custom_fields.{field.key}", "This field is required"))

    return clean
