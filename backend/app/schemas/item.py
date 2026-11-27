from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.models.enums import ItemStatus, PhotoKind
from app.schemas.common import PersonBrief
from app.schemas.condition_ratings import ConditionAssessment
from app.schemas.lifecycle import ChangeRequestRead
from app.schemas.reference import CategoryBrief, LocationRead
from app.schemas.user import DepartmentRead
from app.services.qr import SheetLayout


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _text(max_length: int) -> Any:
    return Annotated[
        Annotated[str, StringConstraints(max_length=max_length)] | None,
        BeforeValidator(_blank_to_none),
    ]


ShortText = _text(200)
LongText = _text(5000)
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Rating = Annotated[int, Field(ge=1, le=10)]
Cost = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class ItemFields(BaseModel):
    """Editable fields shared by create and update."""

    description: LongText = None
    manufacturer: ShortText = None
    model: ShortText = None
    serial_number: ShortText = None
    condition_rating: Rating | None = None
    # When the device was made, from its label (use the 1st if only a month is printed).
    manufacture_date: date | None = None
    purchase_date: date | None = None
    purchase_cost: Cost | None = None
    supplier: ShortText = None
    po_invoice_number: ShortText = None
    funding_source: ShortText = None
    warranty_expiry: date | None = None
    # At most one of the two custodian fields.
    custodian_user_id: int | None = None
    custodian_name: ShortText = None
    notes: LongText = None


class ItemCreate(ItemFields):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "category_id": 2,
                "name": "Patient monitor",
                "department_id": 3,
                "location_id": 7,
                "manufacturer": "Philips",
                "model": "IntelliVue MX450",
                "serial_number": "DE12345678",
                "condition_rating": 8,
                "purchase_date": "2024-03-01",
                "purchase_cost": "1250000.00",
                "warranty_expiry": "2027-03-01",
                "custom_fields": {"criticality": "high", "next_calibration_due": "2027-01-15"},
                "photo_ids": [41, 42],
                "ai_extraction_id": 17,
            }
        }
    )

    category_id: int
    name: Name
    department_id: int
    location_id: int | None = None
    status: ItemStatus = ItemStatus.IN_USE
    # {<category field key>: value}; validated against the category's fields.
    custom_fields: dict[str, Any] = {}
    # The AI auto-fill run (POST /ai/extractions) used for this form, if any.
    # The server records what it suggested and which values the user changed.
    ai_extraction_id: int | None = None
    # Photos uploaded beforehand with POST /photos (without an item_id).
    photo_ids: list[int] = Field(default=[], max_length=20)


class ItemUpdate(ItemFields):
    """Partial update: only fields present in the request body are changed.

    Status, department and location are NOT editable here: use
    `POST /items/{id}/status-changes` and `POST /items/{id}/transfers`, which
    record a reason and go through approval where required."""

    model_config = ConfigDict(extra="forbid")

    category_id: int | None = None
    name: Name | None = None
    custom_fields: dict[str, Any] | None = None


class PhotoRead(BaseModel):
    """Image bytes: GET /photos/{id}/file and GET /photos/{id}/thumbnail."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int | None
    kind: PhotoKind
    is_primary: bool
    content_type: str
    size_bytes: int
    created_at: datetime


class ItemSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: str
    name: str
    category: CategoryBrief
    department: DepartmentRead
    location: LocationRead | None
    status: ItemStatus
    condition_rating: int | None
    manufacturer: str | None
    model: str | None
    serial_number: str | None
    warranty_expiry: date | None
    primary_photo_id: int | None
    is_locked: bool
    # Came from a bulk import of an old register rather than being registered
    # by hand. With `primary_photo_id` null it still needs photographing.
    is_imported: bool
    # Repaired often enough recently that replacement should be considered.
    is_replacement_candidate: bool
    created_at: datetime


class ItemDetail(ItemSummary):
    description: str | None
    manufacture_date: date | None
    purchase_date: date | None
    purchase_cost: Decimal | None
    supplier: str | None
    po_invoice_number: str | None
    funding_source: str | None
    custodian_user: PersonBrief | None
    custodian_name: str | None
    custom_fields: dict[str, Any]
    # {field: {"value": <AI's suggestion>, "confidence": 0-1, "user_changed": bool}}
    ai_filled_fields: dict[str, Any]
    notes: str | None
    created_by: PersonBrief
    updated_at: datetime
    locked_at: datetime | None
    deleted_at: datetime | None
    photos: list[PhotoRead]
    # Derived from the repair log; never stored.
    repair_count: int
    open_repair_count: int
    total_repair_cost: Decimal
    # Repairs within the replacement-candidate window (see is_replacement_candidate).
    recent_repair_count: int
    # Status changes / transfers waiting for an admin's decision.
    pending_requests: list[ChangeRequestRead]
    # Whether the calling user may edit this item.
    can_edit: bool
    # Condition is rated by experts of the item's category: who rated it,
    # whether a rating is awaited, and whether the caller may rate it.
    condition_assessment: ConditionAssessment | None = None


class ItemSaved(ItemDetail):
    """Returned by create and update. `duplicate_warnings` lists other items
    with the same manufacturer + serial number. It is a warning only - the
    item HAS been saved."""

    duplicate_warnings: list[ItemSummary]


class QrSheetRequest(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=500)
    layout: SheetLayout = SheetLayout.A4_21
    # First label to print on (1 = top-left), for part-used sheets.
    start_position: int = Field(default=1, ge=1, le=24)
