"""Replacement and budget planning: a ranked "replace next year" list with
estimated costs, for the annual budget request.

An item in service is listed when at least one of these holds:

- past_useful_life: by 31 December of the budget year it will be at least
  its category's useful life (`useful_life_years`) old - age counted from
  the purchase date, or the manufacture date when there is none;
- poor_condition: condition rating at or below REPLACEMENT_CONDITION_MAX;
- frequent_repairs: REPLACEMENT_REPAIR_THRESHOLD repairs or more within
  REPLACEMENT_REPAIR_WINDOW_MONTHS (the dashboard's replacement candidate);
- costly_repairs: repairs in the last three years cost half its purchase
  cost or more.

The list is ranked by a score of 0-100, a weighted sum of: share of useful
life used (reaching 1 at 1.5 times it), how poor the condition is, repair
cost against purchase cost, how often it was repaired, and whether it is
critical equipment. A part that cannot be worked out (no dates, no rating,
no purchase cost) adds nothing - no evidence is not evidence of need - and
the row says what was missing, so the data can be filled in.

Estimated cost (the owner, 2026-11-24): the category's `replacement_cost`
when set (what one new unit costs today); otherwise the item's purchase
cost raised by the inflation rate for every year from purchase to the
budget year; otherwise unknown ("needs an estimate").
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.config import get_settings
from app.models import Category, Item, RepairLog
from app.schemas.planning import ReplacementPlan, ReplacementRow, ReplacementTotals
from app.services.downtime import plan_item
from app.services.due_dates import RETIRED

WEIGHTS = {"useful_life": 35, "condition": 30, "repair_cost": 15, "repair_frequency": 10,
           "critical": 10}  # fmt: skip
REPAIR_YEARS = 3
COSTLY_SHARE = Decimal("0.5")


def _repair_stats(db: Session, since: date) -> dict[int, tuple[int, Decimal]]:
    rows = db.execute(
        select(RepairLog.item_id, func.count(), func.coalesce(func.sum(RepairLog.cost), 0))
        .where(RepairLog.deleted_at.is_(None), RepairLog.repair_date >= since)
        .group_by(RepairLog.item_id)
    ).all()
    return {item_id: (count, Decimal(cost)) for item_id, count, cost in rows}


def _months_ago(today: date, months: int) -> date:
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    return date(year, month + 1, min(today.day, 28))


def replacement_plan(
    db: Session,
    *,
    budget_year: int | None = None,
    inflation_percent: float | None = None,
    department_id: int | None = None,
    category_id: int | None = None,
    critical_only: bool = False,
    today: date | None = None,
) -> ReplacementPlan:
    settings = get_settings()
    today = today or clock.today()
    budget_year = budget_year or today.year + 1
    rate = settings.budget_inflation_percent if inflation_percent is None else inflation_percent
    year_end = date(budget_year, 12, 31)

    query = (
        select(Item)
        .join(Category, Category.id == Item.category_id)
        .where(Item.deleted_at.is_(None), Item.status.not_in(RETIRED))
        .options(
            selectinload(Item.category),
            selectinload(Item.department),
            selectinload(Item.location),
        )  # fmt: skip
    )
    if department_id is not None:
        query = query.where(Item.department_id == department_id)
    if category_id is not None:
        query = query.where(Item.category_id == category_id)
    if critical_only:
        query = query.where(Category.is_critical)

    last_3y = _repair_stats(db, today - timedelta(days=round(365.25 * REPAIR_YEARS)))
    window = _repair_stats(db, _months_ago(today, settings.replacement_repair_window_months))

    rows: list[ReplacementRow] = []
    for item in db.scalars(query):
        category = item.category
        repairs_3y, cost_3y = last_3y.get(item.id, (0, Decimal(0)))
        repairs_window = window.get(item.id, (0, Decimal(0)))[0]
        start = item.purchase_date or item.manufacture_date
        age = (year_end - start).days / 365.25 if start else None
        life = category.useful_life_years
        price = item.purchase_cost

        reasons = []
        if age is not None and life and age >= life:
            reasons.append("past_useful_life")
        if item.condition_rating is not None and (
            item.condition_rating <= settings.replacement_condition_max
        ):
            reasons.append("poor_condition")
        if repairs_window >= settings.replacement_repair_threshold:
            reasons.append("frequent_repairs")
        if price and cost_3y >= price * COSTLY_SHARE:
            reasons.append("costly_repairs")
        if not reasons:
            continue

        parts: dict[str, float] = {
            "repair_frequency": min(repairs_window / settings.replacement_repair_threshold, 1.0),
            "critical": 1.0 if category.is_critical else 0.0,
        }
        missing = []
        if age is not None and life:
            parts["useful_life"] = min(age / (life * 1.5), 1.0)
        if start is None:
            missing.append("purchase date")
        if not life:
            missing.append("useful life")
        if item.condition_rating is not None:
            parts["condition"] = (10 - item.condition_rating) / 9
        else:
            missing.append("condition")
        if price:
            parts["repair_cost"] = min(float(cost_3y / price), 1.0)
        else:
            missing.append("purchase cost")
        score = round(sum(WEIGHTS[name] * value for name, value in parts.items()), 1)

        if category.replacement_cost is not None:
            estimate, basis = category.replacement_cost, "category_estimate"
        elif price:
            years = max(budget_year - start.year, 0) if start else 0
            grown = price * Decimal(str((1 + rate / 100) ** years))
            estimate = grown.quantize(Decimal("0.01"), ROUND_HALF_UP)
            basis = "purchase_cost_inflated"
        else:
            estimate, basis = None, "unknown"

        rows.append(
            ReplacementRow(
                rank=0,
                item=plan_item(item),
                critical=category.is_critical,
                score=score,
                reasons=reasons,  # type: ignore[arg-type]
                age_years=round(age, 1) if age is not None else None,
                useful_life_years=life,
                condition_rating=item.condition_rating,
                purchase_cost=price,
                repairs_3y=repairs_3y,
                repair_cost_3y=cost_3y,
                estimated_cost=estimate,
                cost_basis=basis,  # type: ignore[arg-type]
                missing=missing,
            )
        )

    rows.sort(key=lambda r: (-r.score, not r.critical, -(r.estimated_cost or 0), r.item.asset_id))
    for rank, row in enumerate(rows, start=1):
        row.rank = rank
    return ReplacementPlan(
        budget_year=budget_year,
        inflation_percent=rate,
        weights=WEIGHTS,
        totals=ReplacementTotals(
            items=len(rows),
            critical_items=sum(row.critical for row in rows),
            estimated_cost=sum((row.estimated_cost or Decimal(0) for row in rows), Decimal(0)),
            without_estimate=sum(row.estimated_cost is None for row in rows),
        ),
        rows=rows,
    )
