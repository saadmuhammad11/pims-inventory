from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission, can_view_item, department_scope
from app.models import User
from app.schemas.common import Page
from app.schemas.maintenance import (
    MaintenanceDue,
    MaintenanceKind,
    MaintenanceRecord,
    MaintenanceRepair,
    MaintenanceSummary,
    RepairState,
)
from app.services import alerts as alert_service
from app.services import items as item_service
from app.services import maintenance

router = APIRouter(tags=["maintenance"])

Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]


def _department(user: User, asked: int | None) -> int | None:
    """Managers and staff always get their own department; an administrator
    gets all of them, or the one asked for."""
    scope = department_scope(user)
    return scope if scope is not None else asked


@router.get("/maintenance", summary="Maintenance that is overdue or coming due")
def list_maintenance(
    user: Viewer,
    db: DbSession,
    kind: MaintenanceKind | None = None,
    department_id: Annotated[
        int | None, Query(description="Only this department (administrators)")
    ] = None,
    within_days: Annotated[int, Query(ge=0, le=365, description="How far ahead to look")] = 90,
    overdue_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[MaintenanceDue]:
    """Calibrations, services and maintenance contracts (AMC) for items in
    service: everything already overdue, then what falls due within
    `within_days`, most urgent first. The dates are category date fields
    (`next_calibration_due`, `next_service_due`, `amc_expiry`).

    Managers and staff see their own department only."""
    rows, total = maintenance.due_page(
        db,
        department_id=_department(user, department_id),
        kind=kind,
        within_days=within_days,
        overdue_only=overdue_only,
        limit=limit,
        offset=offset,
    )
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.get("/maintenance/repairs", summary="Repairs: open ones first")
def list_maintenance_repairs(
    user: Viewer,
    db: DbSession,
    state: RepairState = "open",
    department_id: Annotated[
        int | None, Query(description="Only this department (administrators)")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[MaintenanceRepair]:
    """Repairs are part of maintenance: every repair logged on an item
    (`POST /items/{id}/repairs`), with the item. `state`: `open` (default,
    the longest-open first), `closed` (latest first) or `all`. Close one with
    `POST /repairs/{id}/close`. Managers and staff see their own department."""
    rows, total = maintenance.repairs_page(
        db,
        department_id=_department(user, department_id),
        state=state,
        limit=limit,
        offset=offset,
    )
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.get("/maintenance/summary", summary="How much maintenance is overdue and coming due")
def get_maintenance_summary(user: Viewer, db: DbSession) -> MaintenanceSummary:
    """For a badge: counts for what the user may see."""
    return maintenance.summary(db, department_id=department_scope(user))


@router.post("/items/{item_id}/maintenance", summary="Record that maintenance was done")
def record_maintenance(
    item_id: int,
    body: MaintenanceRecord,
    user: Annotated[User, Depends(require(Permission.REPAIRS_LOG))],
    db: DbSession,
) -> MaintenanceDue | None:
    """Sets when the work was done and when it is next due, which takes the
    item off the overdue list. For `amc`, `next_due` is the new contract end.
    Returns the item's new entry, or null when the next date is beyond the
    list's 90-day window.

    409 if the item's category has no date for that kind of maintenance."""
    item = item_service.get_item(db, item_id)
    if item is None or not can_view_item(user, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    run_service(lambda: maintenance.record(db, item, body, viewer=user))
    db.flush()
    # Closes the alert the old date had raised (and raises the new date's, if
    # it is already inside its lead time) - for this item only, not the whole
    # daily check.
    alert_service.check_item(db, item)
    db.commit()
    return maintenance.entry_for(item, body.kind)
