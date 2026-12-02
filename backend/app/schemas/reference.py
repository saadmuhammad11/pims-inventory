from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.models.enums import AreaType, FieldType


class LocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    department_id: int
    block: str
    # The ward or unit it is part of (Pharmacy, Medical Ward 3, ...). Null = none.
    unit: str | None = None
    floor: str
    room: str | None
    # What kind of place it is (decides which area-check items apply). Null = not set.
    area_type: AreaType | None = None
    is_active: bool


class CategoryFieldRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    label: str
    field_type: FieldType
    options: list[Any] | None
    is_required: bool
    ai_extractable: bool
    help_text: str | None
    display_order: int
    is_active: bool


class CategoryBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str


class CategoryRead(CategoryBrief):
    description: str | None
    is_active: bool
    # Critical medical equipment: tracked in the downtime report.
    is_critical: bool = False
    # Replacement planning: expected years of service, and what one new unit
    # costs today in PKR (null = purchase price raised by inflation).
    useful_life_years: int | None = None
    replacement_cost: Decimal | None = None
    fields: list[CategoryFieldRead]
    # Items ever registered in this category (deleted ones included).
    item_count: int = 0
    # True once items exist: asset ids contain the code, so it cannot change.
    code_locked: bool = False


# --- admin: managing reference data ---------------------------------------------


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
OptionalText = Annotated[
    Annotated[str, StringConstraints(max_length=500)] | None, BeforeValidator(_blank_to_none)
]
# Appears in asset ids (PIMS-<code>-2026-000123): short, capitals and digits only.
CategoryCode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9]{2,6}$"),
]
DepartmentCode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9-]{2,10}$"),
]
FieldKey = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z][a-z0-9_]{0,49}$")
]
PlaceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


UsefulLife = Annotated[int, Field(ge=1, le=50)]
ReplacementCost = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class CategoryCreate(BaseModel):
    name: Name
    code: CategoryCode
    description: OptionalText = None
    is_critical: bool = False
    useful_life_years: UsefulLife | None = None
    replacement_cost: ReplacementCost | None = None


class CategoryUpdate(BaseModel):
    """Partial update. `code` can only change while the category has no items.
    Set `is_active` to false to retire a category: it disappears from the Add
    Item form; existing items keep it."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    code: CategoryCode | None = None
    description: OptionalText = None
    is_active: bool | None = None
    is_critical: bool | None = None
    # null clears it.
    useful_life_years: UsefulLife | None = None
    replacement_cost: ReplacementCost | None = None


class CategoryFieldCreate(BaseModel):
    label: Name
    # Key inside items.custom_fields. Generated from the label when omitted.
    # It can never be changed afterwards.
    key: FieldKey | None = None
    field_type: FieldType
    # Required for `select`, not allowed otherwise.
    options: list[str] | None = None
    is_required: bool = False
    ai_extractable: bool = False
    help_text: OptionalText = None


class CategoryFieldUpdate(BaseModel):
    """Partial update. The key cannot be changed. Set `is_active` to false to
    hide a field from forms; values already stored on items are kept.

    Changing `field_type` (or removing select options) while items hold values
    for the field: allowed only if every stored value converts cleanly to the
    new type, and only with `confirm_conversion: true`. Otherwise the request
    is refused with 409 and nothing changes."""

    model_config = ConfigDict(extra="forbid")

    label: Name | None = None
    field_type: FieldType | None = None
    options: list[str] | None = None
    is_required: bool | None = None
    ai_extractable: bool | None = None
    help_text: OptionalText = None
    is_active: bool | None = None
    confirm_conversion: bool = False


class FieldOrder(BaseModel):
    # Every field id of the category, in the order they should appear.
    field_ids: list[int] = Field(min_length=1, max_length=200)


class ValueCount(BaseModel):
    value: Any
    items: int


class FieldUsage(BaseModel):
    """How many items hold a value for a field - what a type change would touch."""

    items_with_value: int
    # The most common stored values.
    values: list[ValueCount]


ComponentText = Annotated[
    Annotated[str, StringConstraints(max_length=120)] | None, BeforeValidator(_blank_to_none)
]


class DepartmentCreate(BaseModel):
    name: Name
    code: DepartmentCode
    # A value of the hospital_component list (GET /lists/hospital_component);
    # matched to the list's spelling.
    hospital_component: ComponentText = None


class DepartmentUpdate(BaseModel):
    """Partial update. `hospital_component: null` clears it."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    code: DepartmentCode | None = None
    hospital_component: ComponentText = None
    is_active: bool | None = None


class LocationCreate(BaseModel):
    department_id: int
    block: PlaceText
    unit: Annotated[
        Annotated[str, StringConstraints(max_length=120)] | None, BeforeValidator(_blank_to_none)
    ] = None
    floor: PlaceText
    room: Annotated[
        Annotated[str, StringConstraints(max_length=80)] | None, BeforeValidator(_blank_to_none)
    ] = None
    area_type: AreaType | None = None


class LocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block: PlaceText | None = None
    unit: Annotated[
        Annotated[str, StringConstraints(max_length=120)] | None, BeforeValidator(_blank_to_none)
    ] = None
    floor: PlaceText | None = None
    room: Annotated[
        Annotated[str, StringConstraints(max_length=80)] | None, BeforeValidator(_blank_to_none)
    ] = None
    area_type: AreaType | None = None
    is_active: bool | None = None
