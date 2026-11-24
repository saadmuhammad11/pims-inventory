from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.models.enums import AuditAction, ItemStatus, RequestStatus, RequestType
from app.schemas.common import PersonBrief
from app.schemas.reference import LocationRead
from app.schemas.user import DepartmentRead


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


OptionalText = Annotated[
    Annotated[str, StringConstraints(max_length=2000)] | None, BeforeValidator(_blank_to_none)
]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
Cost = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Days = Annotated[int, Field(ge=0, le=36500)]


# --- repairs -------------------------------------------------------------------

VendorName = Annotated[
    Annotated[str, StringConstraints(max_length=200)] | None, BeforeValidator(_blank_to_none)
]


class _VendorDates(BaseModel):
    """The vendor's turnaround: called on one day, came on (or after) it."""

    vendor: VendorName = None
    vendor_called_on: date | None = None
    vendor_attended_on: date | None = None

    @model_validator(mode="after")
    def _attended_after_called(self) -> "_VendorDates":
        called, attended = self.vendor_called_on, self.vendor_attended_on
        if called and attended and attended < called:
            raise ValueError("vendor_attended_on cannot be before vendor_called_on")
        return self


class RepairCreate(_VendorDates):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "repair_date": "2026-11-17",
                "issue": "Battery not charging",
                "technician": "Biomed Services",
                "vendor": "Siemens Healthineers",
                "vendor_called_on": "2026-11-17",
                "cost": "4500.00",
                "set_under_repair": True,
            }
        }
    )

    repair_date: date
    issue: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    action_taken: OptionalText = None
    technician: OptionalText = None  # vendor or person
    cost: Cost | None = None
    downtime_days: Days | None = None
    # Also move the item to "under repair" (it returns when the repair is closed).
    set_under_repair: bool = False
    # The repair is already finished: record it as closed straight away.
    completed: bool = False


class RepairClose(_VendorDates):
    """Details usually only known once the work is done; each is optional and,
    if given, replaces what was logged."""

    action_taken: OptionalText = None
    technician: OptionalText = None
    cost: Cost | None = None
    downtime_days: Days | None = None


class RepairUpdate(_VendorDates):
    """The vendor's details, open or closed: often the vendor is called on
    one day and comes days later, while the repair is still open. Only the
    fields sent change; send null to clear one."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {"vendor": "Siemens Healthineers", "vendor_attended_on": "2026-11-20"}
        },
    )


class RepairRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    repair_date: date
    issue: str
    action_taken: str | None
    technician: str | None
    vendor: str | None = None
    vendor_called_on: date | None = None
    vendor_attended_on: date | None = None
    cost: Decimal | None
    downtime_days: int | None
    is_open: bool
    logged_by: PersonBrief
    created_at: datetime
    closed_at: datetime | None
    closed_by: PersonBrief | None


class ItemRestore(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"reason": "Deleted by mistake: the monitor is in Ward 3"}}
    )

    reason: Reason


# --- status changes and transfers ----------------------------------------------


class StatusChangeCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"status": "under_repair", "reason": "Screen is flickering"}}
    )

    status: ItemStatus
    reason: Reason


class TransferCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "to_department_id": 4,
                "to_location_id": 12,
                "reason": "Moved to the new ICU",
            }
        }
    )

    to_department_id: int
    to_location_id: int | None = None
    reason: Reason


class Decision(BaseModel):
    # Required when rejecting.
    remarks: OptionalText = None


class ItemBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: str
    name: str


class ChangeRequestRead(BaseModel):
    """`status` tells the client what happened: `approved` = already applied
    to the item; `pending` = waiting for an administrator."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item: ItemBrief
    request_type: RequestType
    status: RequestStatus
    reason: str
    requested_by: PersonBrief
    requested_at: datetime
    from_status: ItemStatus | None
    target_status: ItemStatus | None
    from_department: DepartmentRead | None
    from_location: LocationRead | None
    to_department: DepartmentRead | None
    to_location: LocationRead | None
    decided_by: PersonBrief | None
    decided_at: datetime | None
    decision_remarks: str | None


# --- timelines ------------------------------------------------------------------


class TransferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_department: DepartmentRead
    from_location: LocationRead | None
    to_department: DepartmentRead
    to_location: LocationRead | None
    reason: str | None
    transferred_by: PersonBrief
    transferred_at: datetime
    # Who asked for it, when that was someone other than who carried it out.
    requested_by: PersonBrief | None


class StatusHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    old_status: ItemStatus | None  # null = the item was registered
    new_status: ItemStatus
    reason: str | None
    changed_by: PersonBrief
    changed_at: datetime
    requested_by: PersonBrief | None


class AuditChange(BaseModel):
    field: str
    before: Any
    after: Any


class AuditEntryRead(BaseModel):
    id: int
    action: AuditAction
    user: PersonBrief | None  # null = the system (e.g. seed script)
    created_at: datetime
    changes: list[AuditChange]
