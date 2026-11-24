"""Equipment downtime and replacement planning (administration reports)."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

# --- downtime ---------------------------------------------------------------------


class PlanningItem(BaseModel):
    """Which item a row is about - enough to find it and open it."""

    id: int
    asset_id: str
    name: str
    category: str
    department: str
    location: str | None
    status: str


class DowntimeItem(BaseModel):
    item: PlanningItem
    # Days out of service within the period: each repair from the day it was
    # logged to the day it was fixed (an open one: to today); repairs that
    # overlap are counted once.
    days_down: int
    # Share of the period it was in service, in per cent (0-100).
    availability_percent: float
    # Repairs that overlapped the period.
    repairs: int
    repair_cost: Decimal
    # Out of service right now, and since when.
    down_now: bool
    down_since: date | None
    vendors: list[str]


class VendorTurnaround(BaseModel):
    """How a vendor responded, over the repairs in the period."""

    vendor: str
    repairs: int
    # Repairs with the day the vendor was called recorded.
    calls: int
    # Days from being called to coming (calls where both are known).
    response_days_average: float | None
    response_days_longest: int | None
    # Days from being called to the repair being finished (closed repairs).
    fix_days_average: float | None
    fix_days_longest: int | None
    # Called, not yet come, repair still open.
    awaiting_visit: int


class DowntimeTotals(BaseModel):
    items: int
    items_with_downtime: int
    days_down: int
    down_now: int
    # Mean of the items' availability, in per cent.
    availability_percent: float | None


class DowntimeReport(BaseModel):
    """Out-of-service days of (by default) critical equipment over a period,
    worst first, and each vendor's turnaround."""

    period_start: date
    period_end: date
    period_days: int
    critical_only: bool
    totals: DowntimeTotals
    items: list[DowntimeItem]
    vendors: list[VendorTurnaround]


# --- replacement plan -------------------------------------------------------------

Reason = Literal[
    "past_useful_life",  # will have reached its useful life by the end of the budget year
    "poor_condition",  # condition at or below REPLACEMENT_CONDITION_MAX
    "frequent_repairs",  # REPLACEMENT_REPAIR_THRESHOLD repairs within the window
    "costly_repairs",  # repairs in the last 3 years >= half the purchase price
]
CostBasis = Literal["category_estimate", "purchase_price_inflated", "unknown"]


class ReplacementRow(BaseModel):
    rank: int
    item: PlanningItem
    critical: bool
    # 0-100: how strongly it needs replacing (see ReplacementPlan.weights).
    score: float
    reasons: list[Reason]
    # Age at the end of the budget year, in years (one decimal); null = no
    # purchase or manufacture date.
    age_years: float | None
    useful_life_years: int | None
    condition_rating: int | None
    purchase_price: Decimal | None
    repairs_3y: int
    repair_cost_3y: Decimal
    estimated_cost: Decimal | None
    cost_basis: CostBasis
    # What the score and the estimate could not use (so the list says why an
    # item may rank lower than it should): "purchase date", "useful life", ...
    missing: list[str]


class ReplacementTotals(BaseModel):
    items: int
    critical_items: int
    estimated_cost: Decimal
    # Items on the list with no estimate (no category cost, no purchase price).
    without_estimate: int


class ReplacementPlan(BaseModel):
    """Equipment to replace in the budget year, most urgent first, with an
    estimated cost - for the annual budget request."""

    budget_year: int
    inflation_percent: float
    # The weight of each part of the score (they add up to 100).
    weights: dict[str, int]
    totals: ReplacementTotals
    rows: list[ReplacementRow]
