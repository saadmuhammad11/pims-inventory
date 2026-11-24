"""Preventive maintenance schedules.

- A task is set per category (`pm_tasks`: "Service every 6 months"); every
  item of the category in service gets it. An item may have its own interval
  or have the task switched off (`pm_item_settings`).
- Next due = the last time it was done + the interval. Never done: counted
  from the purchase date, else the day the item was registered - so an old
  machine with nothing recorded shows as overdue, not as fine.
- Doing it is a `pm_records` row, which keeps the day it was due: on time =
  done no later than PM_GRACE_DAYS after that.
- The daily check (`notify_due`, from the scheduler) tells the department's
  manager and the administrators how many tasks became due soon or overdue -
  counts only - once per task and due date (`pm_due_notices`).
"""

import calendar
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.config import get_settings
from app.core.permissions import department_scope
from app.models import Category, Item, PmDueNotice, PmItemSetting, PmRecord, PmTask, User
from app.models.enums import NotificationKind, Role
from app.schemas.pm import (
    ItemPmSetting,
    ItemPmTask,
    PmCompliance,
    PmComplianceRow,
    PmDue,
    PmRecordCreate,
    PmTaskCreate,
    PmTaskUpdate,
)
from app.services import lifecycle, notifications
from app.services.custom_fields import field_error
from app.services.downtime import plan_item
from app.services.due_dates import RETIRED
from app.services.errors import Conflict, ValidationFailed

log = structlog.get_logger(__name__)


def add_months(day: date, months: int) -> date:
    """31 January + 1 month = 28 (or 29) February."""
    year, month = divmod(day.month - 1 + months, 12)
    year += day.year
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _local_date(moment: datetime) -> date:
    return moment.astimezone(get_settings().timezone).date()


def _status(due: date, today: date) -> str:
    if due < today:
        return "overdue"
    if due <= today + timedelta(days=get_settings().pm_due_soon_days):
        return "due_soon"
    return "ok"


# --- tasks (administrators) ---------------------------------------------------------


def create_task(db: Session, category: Category, body: PmTaskCreate) -> PmTask:
    _check_name_free(db, category.id, body.name, None)
    task = PmTask(category_id=category.id, **body.model_dump())
    db.add(task)
    db.flush()
    return task


def update_task(db: Session, task: PmTask, body: PmTaskUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "interval_months", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "Cannot be null")])
    if "name" in changes:
        _check_name_free(db, task.category_id, changes["name"], task.id)
    for field, value in changes.items():
        setattr(task, field, value)


def _check_name_free(db: Session, category_id: int, name: str, task_id: int | None) -> None:
    taken = db.scalar(
        select(PmTask.id).where(
            PmTask.category_id == category_id,
            func.lower(PmTask.name) == name.lower(),
            PmTask.id != (task_id or 0),
        )
    )
    if taken is not None:
        raise Conflict("This category already has a task of that name")


def category_tasks(db: Session, category_id: int, include_inactive: bool) -> list[PmTask]:
    query = select(PmTask).where(PmTask.category_id == category_id).order_by(PmTask.name)
    if not include_inactive:
        query = query.where(PmTask.is_active)
    return list(db.scalars(query))


# --- where each item stands ---------------------------------------------------------


@dataclass
class _Entry:
    item: Item
    task: PmTask
    interval: int
    overridden: bool
    active: bool
    last_done: date | None

    def base(self) -> date:
        return self.last_done or self.item.purchase_date or _local_date(self.item.created_at)

    def next_due(self) -> date:
        return add_months(self.base(), self.interval)


def _entries(db: Session, items: list[Item], *, include_off: bool) -> list[_Entry]:
    if not items:
        return []
    category_ids = {item.category_id for item in items}
    tasks = list(
        db.scalars(
            select(PmTask)
            .where(PmTask.category_id.in_(category_ids), PmTask.is_active)
            .order_by(PmTask.name, PmTask.id)
        )
    )
    if not tasks:
        return []
    item_ids = [item.id for item in items]
    settings = {
        (s.item_id, s.task_id): s
        for s in db.scalars(select(PmItemSetting).where(PmItemSetting.item_id.in_(item_ids)))
    }
    last = dict(
        ((item_id, task_id), done)
        for item_id, task_id, done in db.execute(
            select(PmRecord.item_id, PmRecord.task_id, func.max(PmRecord.done_on))
            .where(PmRecord.item_id.in_(item_ids), PmRecord.deleted_at.is_(None))
            .group_by(PmRecord.item_id, PmRecord.task_id)
        ).all()
    )
    by_category: dict[int, list[PmTask]] = defaultdict(list)
    for task in tasks:
        by_category[task.category_id].append(task)
    entries = []
    for item in items:
        for task in by_category.get(item.category_id, []):
            own = settings.get((item.id, task.id))
            active = own.is_active if own else True
            if not active and not include_off:
                continue
            interval = own.interval_months if own and own.interval_months else task.interval_months
            entries.append(
                _Entry(
                    item=item,
                    task=task,
                    interval=interval,
                    overridden=bool(own and own.interval_months),
                    active=active,
                    last_done=last.get((item.id, task.id)),
                )
            )
    return entries


def item_schedule(db: Session, item: Item, today: date | None = None) -> list[ItemPmTask]:
    today = today or clock.today()
    in_service = item.deleted_at is None and item.status not in RETIRED
    out = []
    for entry in _entries(db, [item], include_off=True):
        due = entry.next_due() if entry.active and in_service else None
        out.append(
            ItemPmTask(
                task_id=entry.task.id,
                name=entry.task.name,
                description=entry.task.description,
                interval_months=entry.interval,
                interval_overridden=entry.overridden,
                is_active=entry.active,
                last_done_on=entry.last_done,
                next_due_on=due,
                status=_status(due, today) if due else None,  # type: ignore[arg-type]
                never_done=entry.last_done is None,
            )
        )
    return out


def _task_of(db: Session, item: Item, task_id: int) -> PmTask:
    task = db.get(PmTask, task_id)
    if task is None or task.category_id != item.category_id:
        raise ValidationFailed([field_error("task_id", "Not a maintenance task of this item")])
    return task


def set_item_task(db: Session, item: Item, task_id: int, body: ItemPmSetting, user: User) -> None:
    lifecycle.ensure_mutable(item, viewer=user)
    task = _task_of(db, item, task_id)
    own = db.scalar(
        select(PmItemSetting).where(
            PmItemSetting.item_id == item.id, PmItemSetting.task_id == task.id
        )
    )
    if own is None:
        own = PmItemSetting(item_id=item.id, task_id=task.id)
        db.add(own)
    own.interval_months = body.interval_months
    own.is_active = body.is_active


def record_done(
    db: Session, item: Item, task_id: int, body: PmRecordCreate, user: User
) -> PmRecord:
    """The task was done. Its due date at that moment is kept with it."""
    lifecycle.ensure_mutable(item, viewer=user)
    task = _task_of(db, item, task_id)
    if not task.is_active:
        raise Conflict("This maintenance task has been switched off")
    if body.done_on > clock.today():
        raise ValidationFailed([field_error("done_on", "Cannot be in the future")])
    entry = next((e for e in _entries(db, [item], include_off=True) if e.task.id == task.id), None)
    if entry is None or not entry.active:
        raise Conflict("This maintenance task is switched off for this item")
    if entry.last_done and body.done_on < entry.last_done:
        raise ValidationFailed(
            [field_error("done_on", "It was already recorded as done on a later day")]
        )
    record = PmRecord(
        item_id=item.id,
        task_id=task.id,
        due_on=entry.next_due(),
        done_by_id=user.id,
        **body.model_dump(),
    )
    db.add(record)
    db.flush()
    return record


def on_time(record: PmRecord) -> bool:
    return record.done_on <= record.due_on + timedelta(days=get_settings().pm_grace_days)


# --- lists across the inventory -------------------------------------------------------


def _scoped_items(
    db: Session,
    user: User | None,
    department_id: int | None = None,
    category_id: int | None = None,
) -> list[Item]:
    query = (
        select(Item)
        .where(
            Item.deleted_at.is_(None),
            Item.status.not_in(RETIRED),
            Item.category_id.in_(select(PmTask.category_id).where(PmTask.is_active)),
        )
        .options(
            selectinload(Item.category),
            selectinload(Item.department),
            selectinload(Item.location),
        )  # fmt: skip
    )
    scope = department_scope(user) if user is not None else None
    if scope is not None:
        query = query.where(Item.department_id == scope)
    elif department_id is not None:
        query = query.where(Item.department_id == department_id)
    if category_id is not None:
        query = query.where(Item.category_id == category_id)
    return list(db.scalars(query))


def due_list(
    db: Session,
    user: User | None,
    *,
    status: str | None = None,
    department_id: int | None = None,
    category_id: int | None = None,
    today: date | None = None,
) -> list[PmDue]:
    """Overdue and due-soon tasks (or one of the two), most overdue first."""
    today = today or clock.today()
    rows = []
    for entry in _entries(db, _scoped_items(db, user, department_id, category_id),
                          include_off=False):  # fmt: skip
        due = entry.next_due()
        state = _status(due, today)
        if state == "ok" or (status and state != status):
            continue
        rows.append(
            PmDue(
                item=plan_item(entry.item),
                task_id=entry.task.id,
                task_name=entry.task.name,
                interval_months=entry.interval,
                last_done_on=entry.last_done,
                next_due_on=due,
                status=state,  # type: ignore[arg-type]
                days_left=(due - today).days,
                never_done=entry.last_done is None,
            )
        )
    rows.sort(key=lambda row: (row.next_due_on, row.item.asset_id, row.task_name))
    return rows


def compliance(
    db: Session,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    department_id: int | None = None,
    category_id: int | None = None,
    today: date | None = None,
) -> PmCompliance:
    """Done on time / late in the period (default: the last 12 months), and
    what is overdue now."""
    today = today or clock.today()
    period_end = min(date_to or today, today)
    period_start = date_from or add_months(period_end, -12) + timedelta(days=1)
    query = (
        select(PmRecord, Item)
        .join(Item, Item.id == PmRecord.item_id)
        .where(
            PmRecord.deleted_at.is_(None),
            PmRecord.done_on >= period_start,
            PmRecord.done_on <= period_end,
            Item.deleted_at.is_(None),
        )
        .options(selectinload(Item.category), selectinload(Item.department))
    )
    if department_id is not None:
        query = query.where(Item.department_id == department_id)
    if category_id is not None:
        query = query.where(Item.category_id == category_id)
    done: dict[str, Counter] = {"category": Counter(), "department": Counter()}
    timely: dict[str, Counter] = {"category": Counter(), "department": Counter()}
    for record, item in db.execute(query).all():
        good = on_time(record)
        for kind, name in (("category", item.category.name), ("department", item.department.name)):
            done[kind][name] += 1
            timely[kind][name] += good
    overdue: dict[str, Counter] = {"category": Counter(), "department": Counter()}
    for row in due_list(db, None, status="overdue", department_id=department_id,
                        category_id=category_id, today=today):  # fmt: skip
        overdue["category"][row.item.category] += 1
        overdue["department"][row.item.department] += 1

    def row(name: str, d: int, t: int, o: int) -> PmComplianceRow:
        due = d + o
        return PmComplianceRow(
            name=name, done=d, on_time=t, late=d - t, overdue_now=o,
            compliance_percent=round(100 * t / due, 1) if due else None,
        )  # fmt: skip

    def rows(kind: str) -> list[PmComplianceRow]:
        names = sorted(set(done[kind]) | set(overdue[kind]))
        return [row(n, done[kind][n], timely[kind][n], overdue[kind][n]) for n in names]

    return PmCompliance(
        period_start=period_start,
        period_end=period_end,
        grace_days=get_settings().pm_grace_days,
        totals=row(
            "All",
            sum(done["category"].values()),
            sum(timely["category"].values()),
            sum(overdue["category"].values()),
        ),
        by_category=rows("category"),
        by_department=rows("department"),
    )


# --- the daily check ------------------------------------------------------------------


def notify_due(db: Session, today: date | None = None) -> int:
    """Records each task that has become due soon or overdue (once per due
    date and level) and tells the department's manager and the
    administrators how many - counts only, a link to the list. Commits.
    Returns how many were new."""
    today = today or clock.today()
    new: list[tuple[int, str]] = []  # (department id, level)
    for row in due_list(db, None, today=today):
        inserted = db.execute(
            insert(PmDueNotice)
            .values(
                item_id=row.item.id, task_id=row.task_id, due_on=row.next_due_on, level=row.status
            )  # fmt: skip
            .on_conflict_do_nothing()
            .returning(PmDueNotice.id)
        ).scalar()
        if inserted is not None:
            department_id = db.scalar(select(Item.department_id).where(Item.id == row.item.id))
            new.append((department_id or 0, row.status))
    db.commit()
    if not new:
        return 0
    _tell(db, new)
    return len(new)


def _tell(db: Session, new: list[tuple[int, str]]) -> None:
    def text(counts: Counter) -> str:
        parts = []
        if counts["overdue"]:
            parts.append(f"{counts['overdue']} overdue")
        if counts["due_soon"]:
            parts.append(f"{counts['due_soon']} due soon")
        return ", ".join(parts)

    admins = [
        user.id for user in db.scalars(select(User).where(User.is_active, User.role == Role.ADMIN))
    ]
    everything = Counter(level for _, level in new)
    if admins:
        notifications.send(
            db, admins, kind=NotificationKind.MAINTENANCE,
            title="Planned maintenance", body=text(everything), url="/maintenance/planned",
        )  # fmt: skip
    per_department: dict[int, Counter] = defaultdict(Counter)
    for department_id, level in new:
        per_department[department_id][level] += 1
    for department_id, counts in per_department.items():
        managers = [
            user.id
            for user in db.scalars(
                select(User).where(
                    User.is_active,
                    User.role == Role.MANAGER,
                    User.department_id == department_id,
                )
            )
        ]
        if managers:
            notifications.send(
                db, managers, kind=NotificationKind.MAINTENANCE,
                title="Planned maintenance", body=text(counts), url="/maintenance/planned",
            )  # fmt: skip
    log.info("pm_due_notified", new=len(new))
