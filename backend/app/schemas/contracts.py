"""Service contracts with vendors and how the vendor kept its promises."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.models.enums import ContractType
from app.schemas.planning import PlanningItem


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


Vendor = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
ShortText = Annotated[
    Annotated[str, StringConstraints(max_length=200)] | None, BeforeValidator(_blank_to_none)
]
LongText = Annotated[
    Annotated[str, StringConstraints(max_length=2000)] | None, BeforeValidator(_blank_to_none)
]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
ResponseDays = Annotated[int, Field(ge=0, le=365)]
Uptime = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
ContractStatus = Literal["not_started", "active", "expiring", "expired", "cancelled"]


class ContractCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "vendor": "Siemens Healthineers",
                "contract_type": "cmc",
                "reference": "PO-2026-114",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "cost": "4500000.00",
                "response_days": 2,
                "uptime_percent": "95.00",
                "pm_included": True,
                "item_ids": [12, 13],
            }
        }
    )

    vendor: Vendor
    contract_type: ContractType
    reference: ShortText = None
    start_date: date
    end_date: date
    cost: Money | None = None
    # Promised: comes within this many days of being called.
    response_days: ResponseDays | None = None
    # Promised: each covered machine in service at least this share of the time.
    uptime_percent: Uptime | None = None
    pm_included: bool = False
    notes: LongText = None
    item_ids: list[int] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> "ContractCreate":
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date")
        return self


class ContractUpdate(BaseModel):
    """Partial update. Cancel (or hide one entered by mistake) with
    `is_active: false`; nothing is deleted."""

    model_config = ConfigDict(extra="forbid")

    vendor: Vendor | None = None
    contract_type: ContractType | None = None
    reference: ShortText = None
    start_date: date | None = None
    end_date: date | None = None
    cost: Money | None = None
    response_days: ResponseDays | None = None
    uptime_percent: Uptime | None = None
    pm_included: bool | None = None
    notes: LongText = None
    is_active: bool | None = None


class ContractItemsAdd(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"item_ids": [14, 15]}})

    item_ids: list[int] = Field(min_length=1, max_length=500)


class ContractRead(BaseModel):
    id: int
    vendor: str
    contract_type: ContractType
    reference: str | None
    start_date: date
    end_date: date
    cost: Decimal | None
    response_days: int | None
    uptime_percent: Decimal | None
    pm_included: bool
    notes: str | None
    is_active: bool
    # expiring = ends within 60 days.
    status: ContractStatus
    # Days until it ends (negative: ended that many days ago).
    days_left: int
    item_count: int


class ResponseRecord(BaseModel):
    """How the vendor answered the calls on covered items in the contract
    period (repairs with the day it was called)."""

    calls: int
    attended: int
    # Came within `response_days` (only with a promise set).
    within_promise: int
    # Came later than promised, or not come yet and already past the promise.
    breaches: int
    response_days_average: float | None
    response_days_longest: int | None


class UptimeRow(BaseModel):
    item: PlanningItem
    days_down: int
    availability_percent: float
    # Null when the contract promises no uptime.
    meets_promise: bool | None


class ContractPerformance(BaseModel):
    """The contract period so far (start to today, or to its end)."""

    period_start: date
    period_end: date
    period_days: int
    response: ResponseRecord
    uptime: list[UptimeRow]
    items_below_promise: int


class ContractDetail(ContractRead):
    items: list[PlanningItem]
    performance: ContractPerformance | None


class ItemContract(BaseModel):
    """A contract covering an item, as the item page shows it."""

    id: int
    vendor: str
    contract_type: ContractType
    reference: str | None
    start_date: date
    end_date: date
    status: ContractStatus
    response_days: int | None
    uptime_percent: Decimal | None
    pm_included: bool
