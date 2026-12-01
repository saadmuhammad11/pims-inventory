"""Preventive maintenance schedules: tasks per category, each item's schedule,
recording work done, the due list and the compliance report."""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission, can_view_item, department_scope, has_permission
from app.models import Category, Item, PmRecord, PmTask, User
from app.schemas.common import Page
from app.schemas.pm import (
    ItemPmSetting,
    ItemPmTask,
    PmCompliance,
    PmDue,
    PmRecordCreate,
    PmRecordRead,
    PmSummary,
    PmTaskCreate,
    PmTaskRead,
    PmTaskUpdate,
)
from app.services import items as item_service
from app.services import lifecycle, pm

router = APIRouter(tags=["planned maintenance"])

Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]
Manager = Annotated[User, Depends(require(Permission.REFERENCE_MANAGE))]
DepartmentId = Annotated[int | None, Query(description="Only this department (administrators)")]
CategoryId = Annotated[int | None, Query(description="Only this category")]


def _category(db: Session, category_id: int) -> Category:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Category not found")
    return category


def _item(db: Session, item_id: int, user: User) -> Item:
    """Another department's item is a 404 (hard rule 8); a deleted one too,
    except for administrators."""
    item = item_service.get_item(
        db, item_id, include_deleted=has_permission(user, Permission.ITEMS_DELETE)
    )
    if item is None or not can_view_item(user, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    return item


def _record_read(record: PmRecord) -> PmRecordRead:
    return PmRecordRead.model_validate(
        {
            **{key: getattr(record, key) for key in PmRecordRead.model_fields
               if key not in ("task_name", "on_time")},
            "task_name": record.task.name,
            "on_time": pm.on_time(record),
        }
    )  # fmt: skip


# --- tasks of a category -----------------------------------------------------------------


@router.get("/categories/{category_id}/pm-tasks", summary="Maintenance tasks of a category")
def list_pm_tasks(
    category_id: int,
    _: Viewer,
    db: DbSession,
    include_inactive: Annotated[bool, Query(description="Also tasks switched off")] = False,
) -> list[PmTaskRead]:
    """What every item of the category is due, and how often."""
    _category(db, category_id)
    return pm.category_tasks(db, category_id, include_inactive)  # type: ignore[return-value]


@router.post(
    "/categories/{category_id}/pm-tasks",
    status_code=status.HTTP_201_CREATED,
    summary="Add a maintenance task to a category",
)
def create_pm_task(category_id: int, body: PmTaskCreate, _: Manager, db: DbSession) -> PmTaskRead:
    """Every item of the category in service is due it every
    `interval_months`, counted from when it was last done (never done: from
    its purchase or registration date). 409 if the name is taken."""
    category = _category(db, category_id)
    task = run_service(lambda: pm.create_task(db, category, body))
    db.commit()
    return task  # type: ignore[return-value]


@router.patch("/pm-tasks/{task_id}", summary="Change or switch off a maintenance task")
def update_pm_task(task_id: int, body: PmTaskUpdate, _: Manager, db: DbSession) -> PmTaskRead:
    task = db.get(PmTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Task not found")
    run_service(lambda: pm.update_task(db, task, body))
    db.commit()
    return task  # type: ignore[return-value]


# --- one item ---------------------------------------------------------------------------


@router.get("/items/{item_id}/pm", summary="An item's planned maintenance")
def get_item_pm(item_id: int, user: Viewer, db: DbSession) -> list[ItemPmTask]:
    """Each task of its category as it applies to this item: interval, when
    last done, when next due, and whether that is overdue or due soon."""
    return pm.item_schedule(db, _item(db, item_id, user))


@router.put("/items/{item_id}/pm/{task_id}", summary="Set an item's own maintenance interval")
def set_item_pm(
    item_id: int,
    task_id: int,
    body: ItemPmSetting,
    user: Annotated[User, Depends(require(Permission.ITEMS_EDIT_ANY))],
    db: DbSession,
) -> list[ItemPmTask]:
    """Administrators: another interval for this item (`interval_months`,
    null = the category's), or the task switched off (`is_active: false`)."""
    item = _item(db, item_id, user)
    run_service(lambda: pm.set_item_task(db, item, task_id, body, user))
    db.commit()
    return pm.item_schedule(db, item)


@router.post(
    "/items/{item_id}/pm/{task_id}/records",
    status_code=status.HTTP_201_CREATED,
    summary="Record that planned maintenance was done",
)
def record_item_pm(
    item_id: int,
    task_id: int,
    body: PmRecordCreate,
    user: Annotated[User, Depends(require(Permission.REPAIRS_LOG))],
    db: DbSession,
) -> PmRecordRead:
    """The next due date then counts from `done_on`. The date it was due is
    kept with the record (on time = done within PM_GRACE_DAYS of it)."""
    item = _item(db, item_id, user)
    record = run_service(lambda: pm.record_done(db, item, task_id, body, user))
    db.commit()
    db.refresh(record)
    return _record_read(record)


@router.get("/items/{item_id}/pm/records", summary="An item's maintenance done")
def list_item_pm_records(item_id: int, user: Viewer, db: DbSession) -> list[PmRecordRead]:
    """Newest first."""
    item = _item(db, item_id, user)
    records = db.scalars(
        select(PmRecord)
        .where(PmRecord.item_id == item.id, PmRecord.deleted_at.is_(None))
        .order_by(PmRecord.done_on.desc(), PmRecord.id.desc())
    )
    return [_record_read(record) for record in records]


@router.delete(
    "/pm-records/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a maintenance record entered by mistake",
)
def delete_pm_record(
    record_id: int,
    user: Annotated[User, Depends(require(Permission.ITEMS_DELETE))],
    db: DbSession,
) -> None:
    """Soft delete: the row is kept but stops counting; the next due date
    goes back to the previous record."""
    record = db.get(PmRecord, record_id)
    if record is None or record.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Record not found")
    item = _item(db, record.item_id, user)
    # Disposed and deleted items are read-only, admins included; this also
    # locks the item, so the removal is serialised with its other changes.
    run_service(lambda: lifecycle.ensure_mutable(item, viewer=user))
    db.refresh(record, with_for_update=True)
    if record.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Record not found")
    record.deleted_at = datetime.now(UTC)
    db.commit()


# --- across the inventory ---------------------------------------------------------------


def _department(user: User, asked: int | None) -> int | None:
    scope = department_scope(user)
    return scope if scope is not None else asked


@router.get("/pm/due", summary="Planned maintenance overdue or due soon")
def list_pm_due(
    user: Viewer,
    db: DbSession,
    status_: Annotated[
        Literal["overdue", "due_soon"] | None, Query(alias="status", description="Only these")
    ] = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[PmDue]:
    """Most overdue first. Due soon = within PM_DUE_SOON_DAYS. Managers and
    staff see their own department only."""
    rows = pm.due_list(
        db, user, status=status_, department_id=_department(user, department_id),
        category_id=category_id,
    )  # fmt: skip
    return Page(items=rows[offset : offset + limit], total=len(rows), limit=limit, offset=offset)


@router.get("/pm/summary", summary="How much planned maintenance is overdue and due soon")
def get_pm_summary(user: Viewer, db: DbSession) -> PmSummary:
    """For a badge: counts for what the user may see."""
    rows = pm.due_list(db, user)
    return PmSummary(
        overdue=sum(row.status == "overdue" for row in rows),
        due_soon=sum(row.status == "due_soon" for row in rows),
    )


@router.get("/reports/pm-compliance", tags=["reports"], summary="Planned maintenance compliance")
def get_pm_compliance(
    _: Annotated[User, Depends(require(Permission.REPORTS_VIEW))],
    db: DbSession,
    date_from: Annotated[date | None, Query(description="Default: 12 months ago")] = None,
    date_to: Annotated[date | None, Query(description="Default: today")] = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
) -> PmCompliance:
    """Tasks done on time and late in the period, and overdue now, in all,
    per category and per department."""
    return pm.compliance(
        db, date_from=date_from, date_to=date_to, department_id=department_id,
        category_id=category_id,
    )  # fmt: skip
