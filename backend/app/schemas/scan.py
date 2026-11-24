from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models.enums import ItemStatus, ProblemType, VerificationOutcome, VerificationStatus
from app.schemas.common import PersonBrief
from app.schemas.lifecycle import ChangeRequestRead, OptionalText, RepairRead
from app.schemas.reference import CategoryBrief, LocationRead
from app.schemas.user import DepartmentRead

# What a sticker or a label can carry: an asset id, a serial number, or
# something else entirely (which then matches nothing).
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ScanRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"code": "PIMS-MED-2026-000123"}})

    code: Code


class ScanItem(BaseModel):
    """An item as the Scan screen shows it. `access` = `read_only` for an item
    another department owns: only what is written on it is shown (no photo,
    no requests) and nothing can be done to it."""

    id: int
    asset_id: str
    name: str
    category: CategoryBrief
    department: DepartmentRead
    location: LocationRead | None
    status: ItemStatus
    condition_rating: int | None
    primary_photo_id: int | None
    is_deleted: bool
    access: Literal["full", "read_only"]
    # Open `GET /items/{id}` (the full item page).
    can_open_detail: bool
    # `POST /items/{id}/problems`.
    can_report_problem: bool
    # `POST /items/{id}/sightings`.
    can_confirm_here: bool
    # Pending requests for this item that this user may approve or reject
    # (`POST /change-requests/{id}/approve|reject`); empty for everyone else.
    pending_requests: list[ChangeRequestRead]


class ScanResult(BaseModel):
    """`matched_by`: `asset_id` (a PIMS sticker), `serial` (a manufacturer's
    barcode - several items can share a serial number), or null with no items
    when the code matched nothing."""

    code: str
    matched_by: Literal["asset_id", "serial"] | None
    items: list[ScanItem]


class ScanSuggestion(BaseModel):
    """One match while typing an asset id."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: str
    name: str
    serial_number: str | None


# --- at the item -------------------------------------------------------------------


class ProblemReportCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {"problem_type": "not_working", "note": "No display", "photo_id": 41}
        }
    )

    problem_type: ProblemType
    note: OptionalText = None
    # A photo uploaded with `POST /photos` (no `item_id`, kind `other`) by the
    # same person; it is attached to the item.
    photo_id: int | None = None


class ProblemReportRead(BaseModel):
    """The repair it opened is what the department and administration follow."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    problem_type: ProblemType
    note: str | None
    photo_id: int | None
    repair: RepairRead
    created_at: datetime
    # The fault ticket it opened (follow it with GET /tickets/{id}).
    ticket_id: int | None = None


class SightingCreate(BaseModel):
    # Where the item was seen. Omitted = where the inventory says it is.
    location_id: int | None = None


class SightingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    location: LocationRead
    # False = seen somewhere other than its registered location: offer a transfer.
    matches_registered: bool
    created_at: datetime


# --- stock-take ------------------------------------------------------------------------


class VerificationCreate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"location_id": 12}})

    location_id: int


class VerificationCounts(BaseModel):
    # Registered at the location (found + missing, or not yet scanned while open).
    expected: int
    found: int
    elsewhere: int
    missing: int


class VerificationRead(BaseModel):
    id: int
    location: LocationRead
    department: DepartmentRead
    status: VerificationStatus
    started_by: PersonBrief
    started_at: datetime
    finished_at: datetime | None
    counts: VerificationCounts


class VerificationEntryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: str
    name: str
    category: CategoryBrief
    department: DepartmentRead
    status: ItemStatus


class VerificationEntryRead(BaseModel):
    # Null for a "missing" row while the session is still open (it is written
    # when the session finishes).
    id: int | None
    outcome: VerificationOutcome
    item: VerificationEntryItem
    registered_location: LocationRead | None
    scanned_at: datetime | None
    flagged: bool
    flag_note: str | None
    # May this user move the item to the counted location now
    # (`POST /items/{id}/transfers`)?
    can_transfer: bool


class VerificationDetail(VerificationRead):
    found: list[VerificationEntryRead]
    elsewhere: list[VerificationEntryRead]
    missing: list[VerificationEntryRead]


class VerificationScanRead(BaseModel):
    """`already_scanned` = this item is on the list already (nothing added);
    `not_found` = the code matched no item."""

    outcome: Literal["found", "elsewhere", "already_scanned", "not_found"]
    item: ScanItem | None
    counts: VerificationCounts


class FlagCreate(BaseModel):
    note: OptionalText = None
