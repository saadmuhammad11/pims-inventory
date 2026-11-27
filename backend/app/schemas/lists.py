from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.models.enums import ListKind


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return " ".join(value.split()) or None
    return value


def _tidy(value: Any) -> Any:
    return " ".join(value.split()) if isinstance(value, str) else value


Value = Annotated[str, BeforeValidator(_tidy), StringConstraints(min_length=1, max_length=200)]
Code = Annotated[
    Annotated[str, StringConstraints(max_length=40)] | None, BeforeValidator(_blank_to_none)
]
Text = Annotated[
    Annotated[str, StringConstraints(max_length=1000)] | None, BeforeValidator(_blank_to_none)
]


class ListValueRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: ListKind
    value: str
    # The hospital's own code for it (e.g. MFR-01), if any.
    code: str | None
    # Item names only: the category the name belongs to (null = any).
    category_id: int | None
    # Other names for the same thing, comma-separated; typed values matching
    # one of them are saved as `value`.
    aliases: str | None
    details: str | None
    is_active: bool


class ListValueCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "value": "Air Conditioner - Wall Mounted Split",
                "code": "ITM-AC-01",
                "category_id": 5,
                "aliases": "Split AC, Wall Type",
                "details": "Wall mounted indoor unit with an outdoor condensing unit",
            }
        }
    )

    value: Value
    code: Code = None
    # Only for the item_name list.
    category_id: int | None = None
    aliases: Text = None
    details: Text = None


class ListValueUpdate(BaseModel):
    """Partial update. Renaming a value does not change items that already
    hold the old text. Set `is_active` to false to take it off the forms."""

    model_config = ConfigDict(extra="forbid")

    value: Value | None = None
    code: Code = None
    category_id: int | None = None
    aliases: Text = None
    details: Text = None
    is_active: bool | None = None


class UnlistedValue(BaseModel):
    """A value items hold that is on no list entry - a candidate to add, or a
    misspelling to correct."""

    value: str
    items: int
