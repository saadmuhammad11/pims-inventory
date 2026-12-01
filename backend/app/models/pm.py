"""Preventive maintenance schedules (the owner, 2026-11-24): tasks set per
category ("Service every 6 months"), which every item of the category gets;
an item may change a task's interval or switch it off; doing a task is a
record, and the next due date follows from the last one."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, intpk
from app.models.category import Category
from app.models.user import User


class PmTask(TimestampMixin, Base):
    """A task every item of the category is due every `interval_months`.
    Never deleted: switched off with `is_active` (its records stay)."""

    __tablename__ = "pm_tasks"
    __table_args__ = (
        CheckConstraint("interval_months BETWEEN 1 AND 120", name="interval_months_range"),
    )

    id: Mapped[intpk]
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    name: Mapped[str]
    description: Mapped[str | None]
    interval_months: Mapped[int] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)

    category: Mapped[Category] = relationship()


# One task of a name per category.
Index("uq_pm_tasks_category_name", PmTask.category_id, func.lower(PmTask.name), unique=True)


class PmItemSetting(TimestampMixin, Base):
    """One item's own version of a task: another interval, or switched off."""

    __tablename__ = "pm_item_settings"
    __table_args__ = (
        UniqueConstraint("item_id", "task_id"),
        CheckConstraint(
            "interval_months IS NULL OR interval_months BETWEEN 1 AND 120",
            name="interval_months_range",
        ),
    )

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("pm_tasks.id"), index=True)
    # NULL = the task's own interval.
    interval_months: Mapped[int | None] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)


class PmRecord(CreatedAtMixin, Base):
    """A task done on an item. Never changed; one entered by mistake is
    removed with `deleted_at` (it then stops counting)."""

    __tablename__ = "pm_records"
    __table_args__ = (
        CheckConstraint("cost >= 0", name="cost_non_negative"),
        Index("ix_pm_records_item_task_done_on", "item_id", "task_id", "done_on"),
    )

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    task_id: Mapped[int] = mapped_column(ForeignKey("pm_tasks.id"), index=True)
    done_on: Mapped[date]
    # The day it was due when it was done: what on time / late is judged by.
    due_on: Mapped[date]
    notes: Mapped[str | None]
    vendor: Mapped[str | None]
    cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    done_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None]

    task: Mapped[PmTask] = relationship()
    done_by: Mapped[User] = relationship()


class PmDueNotice(CreatedAtMixin, Base):
    """That a task falling due (or overdue) on a date has been notified, so
    the daily check never tells anyone twice. Operational, unaudited."""

    __tablename__ = "pm_due_notices"
    __table_args__ = (UniqueConstraint("item_id", "task_id", "due_on", "level"),)

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    task_id: Mapped[int] = mapped_column(ForeignKey("pm_tasks.id"), index=True)
    due_on: Mapped[date]
    level: Mapped[str]  # "due_soon" | "overdue"
