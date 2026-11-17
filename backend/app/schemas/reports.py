from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.models.enums import AlertType, ItemStatus
from app.schemas.alerts import ItemRef
from app.schemas.item import ItemSummary
from app.schemas.reference import CategoryBrief
from app.schemas.user import DepartmentRead


class CategoryCount(BaseModel):
    category: CategoryBrief
    count: int


class DepartmentCount(BaseModel):
    department: DepartmentRead
    count: int


class StatusCount(BaseModel):
    status: ItemStatus
    count: int


class ConditionBandCount(BaseModel):
    # Inclusive rating range, e.g. 7-9.
    min: int
    max: int
    count: int


class RatingCount(BaseModel):
    rating: int  # 1 (worst) to 10 (new)
    count: int


class ConditionDistribution(BaseModel):
    """Items in service (not condemned or disposed), by condition rating band."""

    bands: list[ConditionBandCount]  # best band first
    unrated: int
    # Every rating from 1 to 10, in that order, zero counts included.
    by_rating: list[RatingCount] = []
    # Mean rating of the rated items, to one decimal place. None when none are rated.
    average: float | None = None


class RepairMonth(BaseModel):
    month: str  # "2026-03"
    repairs: int
    cost: Decimal


class RepairLeader(BaseModel):
    item: ItemRef
    repairs: int
    cost: Decimal
    condition_rating: int | None = None


class RepairReport(BaseModel):
    """Repairs dated within the last `months` calendar months (this one included)."""

    months: list[RepairMonth]  # oldest first, every month present
    total_repairs: int
    total_cost: Decimal
    top_by_cost: list[RepairLeader]
    top_by_count: list[RepairLeader]


class DueCount(BaseModel):
    """Items in service with a date of this kind coming up. The `within_*`
    counts are cumulative (within_60 includes within_30) and start today."""

    alert_type: AlertType
    overdue: int
    within_30: int
    within_60: int
    within_90: int


class DueItem(BaseModel):
    item: ItemRef
    alert_type: AlertType
    due_date: date
    days_left: int  # negative = overdue


class ReplacementCandidate(BaseModel):
    item: ItemRef
    condition_rating: int | None
    # Repairs within the replacement window (REPLACEMENT_REPAIR_WINDOW_MONTHS).
    recent_repairs: int
    reasons: list[Literal["frequent_repairs", "low_condition"]]


class ReplacementReport(BaseModel):
    """Items in service that are repaired often (the same rule as
    `is_replacement_candidate`), in poor condition, or both - both first."""

    total: int
    repair_threshold: int
    repair_window_months: int
    condition_max: int
    items: list[ReplacementCandidate]


class MonthSnapshot(BaseModel):
    """The same scope as it stood when the current month began, for "change
    since last month". Rebuilt from registration dates and the status history."""

    as_of: date  # the last day of the previous month
    total_items: int
    in_use: int
    under_repair: int


class DashboardRead(BaseModel):
    """Everything on the administration dashboard, for the chosen department
    and/or category. Deleted items are never counted."""

    generated_at: datetime
    today: date
    total_items: int
    # Not condemned or disposed.
    in_service_items: int
    by_category: list[CategoryCount]  # largest first
    by_department: list[DepartmentCount]  # largest first
    by_status: list[StatusCount]  # every status, in lifecycle order
    condition: ConditionDistribution
    repairs: RepairReport
    due: list[DueCount]  # one per kind: warranty, calibration, AMC, service
    due_items: list[DueItem]  # the most urgent, soonest first
    replacement: ReplacementReport
    recent_items: list[ItemSummary]  # newest first
    # None when nothing was on record before this month began.
    previous_month: MonthSnapshot | None = None
