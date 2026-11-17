"""Figures for the administration dashboard. Read-only."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.config import get_settings
from app.models import Category, Department, Item, RepairLog
from app.models.enums import ItemStatus
from app.schemas.reports import (
    CategoryCount,
    ConditionBandCount,
    ConditionDistribution,
    DashboardRead,
    DepartmentCount,
    DueCount,
    DueItem,
    RepairLeader,
    RepairMonth,
    RepairReport,
    ReplacementCandidate,
    ReplacementReport,
    StatusCount,
)
from app.services import items as item_service
from app.services.due_dates import RETIRED, SOURCES, due_dates

# Same bands as the condition rubric shown when rating an item. Best first.
CONDITION_BANDS: tuple[tuple[int, int], ...] = ((10, 10), (7, 9), (4, 6), (1, 3))
DUE_HORIZON_DAYS = 90
LIST_SIZE = 10

REF_OPTIONS = (
    selectinload(Item.category),
    selectinload(Item.department),
    selectinload(Item.location),
)


def _scope(department_id: int | None, category_id: int | None) -> list[Any]:
    conditions: list[Any] = [Item.deleted_at.is_(None)]
    if department_id is not None:
        conditions.append(Item.department_id == department_id)
    if category_id is not None:
        conditions.append(Item.category_id == category_id)
    return conditions


def _items_by_id(db: Session, ids: list[int]) -> dict[int, Item]:
    if not ids:
        return {}
    return {
        item.id: item
        for item in db.scalars(select(Item).where(Item.id.in_(ids)).options(*REF_OPTIONS))
    }


def _months_back(today: date, months: int) -> list[date]:
    """First day of each of the last `months` calendar months, oldest first."""
    index = today.year * 12 + today.month - 1
    return [date(i // 12, i % 12 + 1, 1) for i in range(index - months + 1, index + 1)]


def _totals(db: Session, scope: list[Any]) -> dict[str, Any]:
    by_status = dict(
        db.execute(select(Item.status, func.count()).where(*scope).group_by(Item.status)).all()
    )
    categories = db.execute(
        select(Category, func.count())
        .join(Item, Item.category_id == Category.id)
        .where(*scope)
        .group_by(Category.id)
        .order_by(func.count().desc(), Category.name)
    ).all()
    departments = db.execute(
        select(Department, func.count())
        .join(Item, Item.department_id == Department.id)
        .where(*scope)
        .group_by(Department.id)
        .order_by(func.count().desc(), Department.name)
    ).all()
    total = sum(by_status.values())
    return {
        "total_items": total,
        "in_service_items": total - sum(by_status.get(status, 0) for status in RETIRED),
        "by_status": [StatusCount(status=s, count=by_status.get(s, 0)) for s in ItemStatus],
        "by_category": [CategoryCount(category=c, count=n) for c, n in categories],
        "by_department": [DepartmentCount(department=d, count=n) for d, n in departments],
    }


def _condition(db: Session, scope: list[Any]) -> ConditionDistribution:
    counts = dict(
        db.execute(
            select(Item.condition_rating, func.count())
            .where(*scope, Item.status.not_in(RETIRED))
            .group_by(Item.condition_rating)
        ).all()
    )
    return ConditionDistribution(
        bands=[
            ConditionBandCount(
                min=low, max=high, count=sum(counts.get(r, 0) for r in range(low, high + 1))
            )
            for low, high in CONDITION_BANDS
        ],
        unrated=counts.get(None, 0),
    )


def _repairs(db: Session, scope: list[Any], today: date, months: int) -> RepairReport:
    starts = _months_back(today, months)
    in_window = [
        *scope,
        RepairLog.deleted_at.is_(None),
        RepairLog.repair_date >= starts[0],
        RepairLog.repair_date <= today,
    ]
    cost = func.coalesce(func.sum(RepairLog.cost), 0)
    month = func.to_char(RepairLog.repair_date, "YYYY-MM")
    by_month = {
        key: (count, total)
        for key, count, total in db.execute(
            select(month, func.count(), cost)
            .join(Item, Item.id == RepairLog.item_id)
            .where(*in_window)
            .group_by(month)
        )
    }
    series = [
        RepairMonth(
            month=f"{start:%Y-%m}",
            repairs=by_month.get(f"{start:%Y-%m}", (0, 0))[0],
            cost=Decimal(by_month.get(f"{start:%Y-%m}", (0, 0))[1]),
        )
        for start in starts
    ]

    per_item = (
        select(RepairLog.item_id, func.count().label("repairs"), cost.label("cost"))
        .join(Item, Item.id == RepairLog.item_id)
        .where(*in_window)
        .group_by(RepairLog.item_id)
    )
    by_cost = db.execute(
        per_item.having(cost > 0).order_by(cost.desc(), RepairLog.item_id).limit(LIST_SIZE)
    ).all()
    by_count = db.execute(
        per_item.order_by(func.count().desc(), cost.desc(), RepairLog.item_id).limit(LIST_SIZE)
    ).all()
    items = _items_by_id(db, [row.item_id for row in (*by_cost, *by_count)])

    def leaders(rows: Any) -> list[RepairLeader]:
        return [
            RepairLeader(item=items[row.item_id], repairs=row.repairs, cost=Decimal(row.cost))
            for row in rows
        ]

    return RepairReport(
        months=series,
        total_repairs=sum(m.repairs for m in series),
        total_cost=sum((m.cost for m in series), Decimal(0)),
        top_by_cost=leaders(by_cost),
        top_by_count=leaders(by_count),
    )


def _due(
    db: Session, today: date, department_id: int | None, category_id: int | None
) -> tuple[list[DueCount], list[DueItem]]:
    counts: list[DueCount] = []
    upcoming: list[tuple[date, int, Any]] = []
    for source in SOURCES:
        found = due_dates(
            db,
            source,
            until=today + timedelta(days=DUE_HORIZON_DAYS),
            since=today - timedelta(days=source.overdue_days) if source.overdue_days else None,
            department_id=department_id,
            category_id=category_id,
        )
        days = [(due - today).days for due in found.values()]
        counts.append(
            DueCount(
                alert_type=source.alert_type,
                overdue=sum(d < 0 for d in days),
                within_30=sum(0 <= d <= 30 for d in days),
                within_60=sum(0 <= d <= 60 for d in days),
                within_90=sum(0 <= d <= 90 for d in days),
            )
        )
        upcoming += [(due, item_id, source.alert_type) for item_id, due in found.items()]

    upcoming.sort(key=lambda row: (row[0], row[1]))
    upcoming = upcoming[: LIST_SIZE * 2]
    items = _items_by_id(db, [item_id for _, item_id, _ in upcoming])
    return counts, [
        DueItem(
            item=items[item_id], alert_type=alert_type, due_date=due, days_left=(due - today).days
        )
        for due, item_id, alert_type in upcoming
    ]


def _replacement(db: Session, scope: list[Any]) -> ReplacementReport:
    settings = get_settings()
    recent = item_service.recent_repairs_subquery()
    frequent = recent >= settings.replacement_repair_threshold
    low = Item.condition_rating <= settings.replacement_condition_max
    candidates = [*scope, Item.status.not_in(RETIRED), or_(frequent, low)]

    total = db.scalar(select(func.count()).select_from(Item).where(*candidates)) or 0
    rows = db.execute(
        select(Item, recent.label("recent"))
        .where(*candidates)
        .options(*REF_OPTIONS)
        .order_by(
            case((and_(frequent, low), 0), else_=1),
            recent.desc(),
            Item.condition_rating.asc().nulls_last(),
            Item.id,
        )
        .limit(LIST_SIZE)
    ).all()

    def reasons(item: Item, repairs: int) -> list[str]:
        found = []
        if repairs >= settings.replacement_repair_threshold:
            found.append("frequent_repairs")
        if item.condition_rating is not None and (
            item.condition_rating <= settings.replacement_condition_max
        ):
            found.append("low_condition")
        return found

    return ReplacementReport(
        total=total,
        repair_threshold=settings.replacement_repair_threshold,
        repair_window_months=settings.replacement_repair_window_months,
        condition_max=settings.replacement_condition_max,
        items=[
            ReplacementCandidate(
                item=item,
                condition_rating=item.condition_rating,
                recent_repairs=repairs,
                reasons=reasons(item, repairs),
            )
            for item, repairs in rows
        ],
    )


def dashboard(
    db: Session,
    *,
    department_id: int | None = None,
    category_id: int | None = None,
    months: int = 12,
    today: date | None = None,
) -> DashboardRead:
    today = today or clock.today()
    scope = _scope(department_id, category_id)
    due, due_items = _due(db, today, department_id, category_id)
    recent = list(
        db.scalars(
            select(Item)
            .where(*scope)
            .options(*item_service.ITEM_LOAD_OPTIONS)
            .order_by(Item.created_at.desc(), Item.id.desc())
            .limit(LIST_SIZE)
        )
    )
    return DashboardRead(
        generated_at=clock.now(),
        today=today,
        **_totals(db, scope),
        condition=_condition(db, scope),
        repairs=_repairs(db, scope, today, months),
        due=due,
        due_items=due_items,
        replacement=_replacement(db, scope),
        recent_items=item_service.annotate_repair_stats(db, recent),
    )
