"""Equipment downtime: how many days each item (by default: critical
equipment) was out of service in a period, and how each vendor turned its
repairs around.

Days out of service come from the repair log, the record staff already keep
(the owner, 2026-11-24): a repair counts from the day it was logged
(`repair_date`) to the day it was fixed - `repair_date + downtime_days` once
closed (closing fills `downtime_days` in, and staff may correct it), the day
it was closed if that is missing, today while it is open. Days are whole
calendar days from start to end (fixed the day it broke = 0). Repairs of one
item that overlap are counted once. Only what falls inside the period counts.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Date, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.config import get_settings
from app.models import Category, Item, RepairLog
from app.schemas.planning import (
    DowntimeItem,
    DowntimeReport,
    DowntimeTotals,
    PlanningItem,
    VendorTurnaround,
)
from app.services.due_dates import RETIRED


def _local_date(moment: datetime) -> date:
    return moment.astimezone(get_settings().timezone).date()


def repair_span(repair: RepairLog, today: date) -> tuple[date, date]:
    """[start, end) of the time the item was out of service for this repair."""
    start = repair.repair_date
    if repair.closed_at is None:
        end = today
    elif repair.downtime_days is not None:
        end = start + timedelta(days=repair.downtime_days)
    else:
        end = _local_date(repair.closed_at)
    return start, max(start, end)


def merged_days(spans: list[tuple[date, date]], start: date, end: date) -> int:
    """Days covered by the spans within [start, end), overlaps counted once."""
    clipped = sorted((max(a, start), min(b, end)) for a, b in spans if b > start and a < end)
    total, current_end = 0, start
    for a, b in clipped:
        a = max(a, current_end)
        if b > a:
            total += (b - a).days
            current_end = b
    return total


def plan_item(item: Item) -> PlanningItem:
    location = item.location
    return PlanningItem(
        id=item.id,
        asset_id=item.asset_id,
        name=item.name,
        category=item.category.name,
        department=item.department.name,
        location=", ".join(filter(None, [location.block, f"Floor {location.floor}", location.room]))
        if location
        else None,
        status=item.status.value,
    )


@dataclass
class _Vendor:
    name: str
    repairs: int = 0
    calls: int = 0
    awaiting: int = 0

    def __post_init__(self) -> None:
        self.response: list[int] = []
        self.fix: list[int] = []


def _average(values: list[int]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def downtime_report(
    db: Session,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    department_id: int | None = None,
    category_id: int | None = None,
    critical_only: bool = True,
    today: date | None = None,
) -> DowntimeReport:
    """`date_from` defaults to 1 January of this year, `date_to` to today
    (a later day is cut back to today: the future has no downtime yet)."""
    today = today or clock.today()
    period_start = date_from or date(today.year, 1, 1)
    period_end = min(date_to or today, today)
    if period_end < period_start:
        period_end = period_start
    end_exclusive = period_end + timedelta(days=1)
    period_days = (end_exclusive - period_start).days

    conditions = [Item.deleted_at.is_(None)]
    if critical_only:
        conditions.append(Item.category_id.in_(select(Category.id).where(Category.is_critical)))
    if department_id is not None:
        conditions.append(Item.department_id == department_id)
    if category_id is not None:
        conditions.append(Item.category_id == category_id)

    # Repairs that may reach into the period (a coarse filter; the exact
    # overlap is worked out below).
    repairs = list(
        db.scalars(
            select(RepairLog)
            .join(Item, Item.id == RepairLog.item_id)
            .where(
                *conditions,
                RepairLog.deleted_at.is_(None),
                RepairLog.repair_date <= period_end,
                or_(
                    RepairLog.closed_at.is_(None),
                    cast(RepairLog.closed_at, Date) >= period_start - timedelta(days=1),
                    RepairLog.repair_date + func.coalesce(RepairLog.downtime_days, 0)
                    >= period_start,
                ),
            )
            .order_by(RepairLog.repair_date, RepairLog.id)
        )
    )
    by_item: dict[int, list[RepairLog]] = defaultdict(list)
    for repair in repairs:
        start, end = repair_span(repair, today)
        # Inside the period: overlaps it, or was logged in it (a same-day fix
        # has no length but is still a repair of that period).
        if (end > period_start and start < end_exclusive) or (period_start <= start <= period_end):
            by_item[repair.item_id].append(repair)

    # Items in service, plus retired ones that were repaired in the period.
    items = list(
        db.scalars(
            select(Item)
            .where(
                *conditions,
                or_(Item.status.not_in(RETIRED), Item.id.in_(list(by_item) or [0])),
            )
            .options(
                selectinload(Item.category),
                selectinload(Item.department),
                selectinload(Item.location),
            )  # fmt: skip
        )
    )

    rows: list[DowntimeItem] = []
    vendors: dict[str, _Vendor] = {}
    for item in items:
        own = by_item.get(item.id, [])
        spans = [repair_span(repair, today) for repair in own]
        days = merged_days(spans, period_start, end_exclusive)
        open_repairs = [repair for repair in own if repair.closed_at is None]
        names: list[str] = []
        for repair in own:
            if repair.vendor and repair.vendor.strip().lower() not in {n.lower() for n in names}:
                names.append(repair.vendor.strip())
            _count_vendor(vendors, repair, today)
        rows.append(
            DowntimeItem(
                item=plan_item(item),
                days_down=days,
                availability_percent=round(100 * (period_days - days) / period_days, 1),
                repairs=len(own),
                repair_cost=sum(
                    (r.cost or Decimal(0) for r in own if r.repair_date >= period_start),
                    Decimal(0),
                ),
                down_now=bool(open_repairs),
                down_since=min((r.repair_date for r in open_repairs), default=None),
                vendors=names,
            )
        )
    rows.sort(key=lambda row: (-row.days_down, row.item.asset_id))

    availability = [row.availability_percent for row in rows]
    return DowntimeReport(
        period_start=period_start,
        period_end=period_end,
        period_days=period_days,
        critical_only=critical_only,
        totals=DowntimeTotals(
            items=len(rows),
            items_with_downtime=sum(row.days_down > 0 for row in rows),
            days_down=sum(row.days_down for row in rows),
            down_now=sum(row.down_now for row in rows),
            availability_percent=round(sum(availability) / len(availability), 1)
            if availability
            else None,
        ),
        items=rows,
        vendors=[
            VendorTurnaround(
                vendor=v.name,
                repairs=v.repairs,
                calls=v.calls,
                response_days_average=_average(v.response),
                response_days_longest=max(v.response, default=None),
                fix_days_average=_average(v.fix),
                fix_days_longest=max(v.fix, default=None),
                awaiting_visit=v.awaiting,
            )
            for v in sorted(vendors.values(), key=lambda v: (-v.repairs, v.name.lower()))
        ],
    )


def _count_vendor(vendors: dict[str, _Vendor], repair: RepairLog, today: date) -> None:
    if not repair.vendor or not repair.vendor.strip():
        return
    name = repair.vendor.strip()
    vendor = vendors.setdefault(name.lower(), _Vendor(name))
    vendor.repairs += 1
    called = repair.vendor_called_on
    if called is None:
        return
    vendor.calls += 1
    if repair.vendor_attended_on is not None:
        vendor.response.append((repair.vendor_attended_on - called).days)
    elif repair.closed_at is None:
        vendor.awaiting += 1
    if repair.closed_at is not None:
        _, fixed = repair_span(repair, today)
        vendor.fix.append(max((fixed - called).days, 0))
