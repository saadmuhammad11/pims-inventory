"""Preventive maintenance schedules."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.schemas.common import PersonBrief
from app.schemas.planning import PlanningItem


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


TaskName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
OptionalText = Annotated[
    Annotated[str, StringConstraints(max_length=2000)] | None, BeforeValidator(_blank_to_none)
]
Months = Annotated[int, Field(ge=1, le=120)]
PmStatus = Literal["overdue", "due_soon", "ok"]


class PmTaskCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Preventive service",
                "interval_months": 6,
                "description": "Filters, battery check, electrical safety test",
            }
        }
    )

    name: TaskName
    interval_months: Months
    description: OptionalText = None


class PmTaskUpdate(BaseModel):
    """Partial update. Switch a task off with `is_active: false`; its records stay."""

    model_config = ConfigDict(extra="forbid")

    name: TaskName | None = None
    interval_months: Months | None = None
    description: OptionalText = None
    is_active: bool | None = None


class PmTaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    name: str
    description: str | None
    interval_months: int
    is_active: bool


class ItemPmSetting(BaseModel):
    """This item's own version of a task (administrators)."""

    model_config = ConfigDict(
        extra="forbid", json_schema_extra={"example": {"interval_months": 3, "is_active": True}}
    )

    # null = the category's interval.
    interval_months: Months | None = None
    is_active: bool = True


class ItemPmTask(BaseModel):
    """One task as it applies to one item, and where it stands."""

    task_id: int
    name: str
    description: str | None
    interval_months: int
    # True when the item has its own interval instead of the category's.
    interval_overridden: bool
    # False = switched off for this item (no due date).
    is_active: bool
    last_done_on: date | None
    # Null when switched off.
    next_due_on: date | None
    status: PmStatus | None
    # Never recorded for this item: due counted from the purchase (or
    # registration) date.
    never_done: bool


class PmRecordCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "done_on": "2026-11-20",
                "notes": "Filters replaced; safety test passed",
                "vendor": "Siemens Healthineers",
                "cost": "15000.00",
            }
        }
    )

    done_on: date
    notes: OptionalText = None
    vendor: Annotated[
        Annotated[str, StringConstraints(max_length=200)] | None, BeforeValidator(_blank_to_none)
    ] = None
    cost: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)] | None = None


class PmRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    task_id: int
    task_name: str
    done_on: date
    due_on: date
    on_time: bool
    notes: str | None
    vendor: str | None
    cost: Decimal | None
    done_by: PersonBrief
    created_at: datetime


class PmDue(BaseModel):
    """One task due on one item: what the maintenance list shows."""

    item: PlanningItem
    task_id: int
    task_name: str
    interval_months: int
    last_done_on: date | None
    next_due_on: date
    status: PmStatus
    # Negative = overdue by that many days.
    days_left: int
    never_done: bool


class PmSummary(BaseModel):
    overdue: int
    due_soon: int


class PmComplianceRow(BaseModel):
    """One category or department: how its maintenance went in the period."""

    name: str
    done: int
    on_time: int
    late: int
    overdue_now: int
    # on time / (done + overdue now), per cent; null when nothing was due.
    compliance_percent: float | None


class PmCompliance(BaseModel):
    """Done on time, done late and overdue now, for a period: the figures an
    audit asks for. A task done within PM_GRACE_DAYS of its due date is on time."""

    period_start: date
    period_end: date
    grace_days: int
    totals: PmComplianceRow
    by_category: list[PmComplianceRow]
    by_department: list[PmComplianceRow]
