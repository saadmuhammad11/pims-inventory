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


class StoreMaterialRead(BaseModel):
    """One material in a store's catalogue. Not an asset: it has no asset id
    and no quantity."""

    model_config = ConfigDict(from_attributes=True)

    id: int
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
                "department_id": 12,
                "name": 'Diaphragm Valve 1/2" for chiller vacuum',
                "material_type": "Spare Part",
                "material_group": "HVAC Items",
                "unit": "pcs",
                "price_control": "moving_average",
            }
        },
    )

    # The store (a department). A manager may only give their own.
    department_id: int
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
    """A store (department) that has a catalogue, with its active materials
    per group."""

    department_id: int
    department_name: str
    materials: int
    groups: dict[str, int]
