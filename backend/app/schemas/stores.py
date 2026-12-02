from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.models.enums import PriceControl


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return " ".join(value.split()) or None
    return value


def _tidy(value: Any) -> Any:
    return " ".join(value.split()) if isinstance(value, str) else value


# Store sheets describe some materials at length (furniture specifications run to 1,600
# characters), so the name is generous.
Name = Annotated[str, BeforeValidator(_tidy), StringConstraints(min_length=1, max_length=2000)]
Short = Annotated[
    Annotated[str, StringConstraints(max_length=100)] | None, BeforeValidator(_blank_to_none)
]
Text = Annotated[
    Annotated[str, StringConstraints(max_length=2000)] | None, BeforeValidator(_blank_to_none)
]


class StoreRead(BaseModel):
    """A store and the department it belongs to."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    department_id: int
    department_name: str
    is_active: bool


class StoreCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {"code": "D-STR-05", "name": "HVAC Store", "department_id": 1}
        },
    )

    code: Annotated[str, BeforeValidator(_tidy), StringConstraints(min_length=1, max_length=20)]
    name: Annotated[str, BeforeValidator(_tidy), StringConstraints(min_length=1, max_length=120)]
    department_id: int


class StoreUpdate(BaseModel):
    """Partial update. `is_active: false` retires the store; nothing is
    deleted. Its materials go with it to another department."""

    model_config = ConfigDict(extra="forbid")

    code: (
        Annotated[str, BeforeValidator(_tidy), StringConstraints(min_length=1, max_length=20)]
        | None
    ) = None
    name: (
        Annotated[str, BeforeValidator(_tidy), StringConstraints(min_length=1, max_length=120)]
        | None
    ) = None
    department_id: int | None = None
    is_active: bool | None = None


class StoreMaterialRead(BaseModel):
    """One material in a store's catalogue. Not an asset: it has no asset id
    and no quantity."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    store_name: str
    # The department the store belongs to.
    department_id: int
    department_name: str
    name: str
    code: str | None
    material_type: str | None
    material_group: str | None
    unit: str | None
    price_control: PriceControl | None
    notes: str | None
    is_active: bool
    # Administrators any store; a manager their own department's.
    can_edit: bool


class StoreMaterialCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "store_id": 5,
                "name": 'Diaphragm Valve 1/2" for chiller vacuum',
                "material_type": "Spare Part",
                "material_group": "HVAC Items",
                "unit": "pcs",
                "price_control": "moving_average",
            }
        },
    )

    # The store. A manager may only give a store of their own department.
    store_id: int | None = None
    # Before stores were their own records (2026-12-02) a store was a
    # department: still accepted when that department has exactly one store.
    department_id: int | None = None
    name: Name
    code: Short = None
    material_type: Short = None
    material_group: Short = None
    unit: Short = None
    price_control: PriceControl | None = None
    notes: Text = None


class StoreMaterialUpdate(BaseModel):
    """Partial update. `is_active: false` retires the material; nothing is
    deleted. The store it belongs to does not change."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    code: Short = None
    material_type: Short = None
    material_group: Short = None
    unit: Short = None
    price_control: PriceControl | None = None
    notes: Text = None
    is_active: bool | None = None


class StoreSummary(BaseModel):
    """A store that has a catalogue, with its active materials per group."""

    store_id: int
    store_name: str
    # The department the store belongs to.
    department_id: int
    department_name: str
    materials: int
    groups: dict[str, int]
