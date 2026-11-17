"""Alerts: warranty, calibration, AMC and service dates coming due.

Raised by the daily check (the `scheduler` service). This is what the in-app
notification panel and the alerts page read; a mobile app can poll
`GET /alerts/summary` the same way.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.core import clock
from app.core.permissions import Permission
from app.models import Alert, Item, User
from app.models.enums import AlertStatus, AlertType
from app.schemas.alerts import AlertCheckResult, AlertRead, AlertResolve, AlertSummary
from app.schemas.common import Page
from app.services import alerts as alert_service

router = APIRouter(prefix="/alerts", tags=["alerts"])

Manager = Annotated[User, Depends(require(Permission.ALERTS_MANAGE))]


def _load(db: Session, alert_id: int) -> Alert:
    alert = db.scalar(
        select(Alert).where(Alert.id == alert_id).options(*alert_service.ALERT_LOAD_OPTIONS)
    )
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Alert not found")
    return alert


@router.get("", summary="List alerts")
def list_alerts(
    _: Manager,
    db: DbSession,
    status: Annotated[
        list[AlertStatus] | None,
        Query(description="Repeat for several. Default: open and acknowledged"),
    ] = None,
    alert_type: AlertType | None = None,
    department_id: int | None = None,
    category_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AlertRead]:
    """Unacknowledged first, then by due date (most urgent first)."""
    query = select(Alert).join(Alert.item).where(Alert.status.in_(status or alert_service.ACTIVE))
    if alert_type is not None:
        query = query.where(Alert.alert_type == alert_type)
    if department_id is not None:
        query = query.where(Item.department_id == department_id)
    if category_id is not None:
        query = query.where(Item.category_id == category_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    unacknowledged_first = case((Alert.status == AlertStatus.OPEN, 0), else_=1)
    alerts = db.scalars(
        query.options(*alert_service.ALERT_LOAD_OPTIONS)
        .order_by(unacknowledged_first, Alert.due_date, Alert.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return Page(items=alerts, total=total, limit=limit, offset=offset)


@router.get("/summary", summary="Alert counts for the notification badge")
def get_alert_summary(_: Manager, db: DbSession) -> AlertSummary:
    counts = dict(
        db.execute(
            select(Alert.status, func.count())
            .where(Alert.status.in_(alert_service.ACTIVE))
            .group_by(Alert.status)
        ).all()
    )
    overdue = db.scalar(
        select(func.count())
        .select_from(Alert)
        .where(Alert.status.in_(alert_service.ACTIVE), Alert.due_date < clock.today())
    )
    return AlertSummary(
        open=counts.get(AlertStatus.OPEN, 0),
        acknowledged=counts.get(AlertStatus.ACKNOWLEDGED, 0),
        overdue=overdue or 0,
    )


@router.post("/check", summary="Run the alert check now")
def run_alert_check(_: Manager, db: DbSession) -> AlertCheckResult:
    """The same check the scheduler runs every day. Safe to call at any time:
    it never creates an alert twice."""
    result = alert_service.run_check(db)
    return AlertCheckResult(created=len(result.created), dismissed=result.dismissed)


@router.post("/{alert_id}/acknowledge", summary="Acknowledge an alert")
def acknowledge_alert(alert_id: int, user: Manager, db: DbSession) -> AlertRead:
    """Marks the alert as seen. It stays listed until it is resolved."""
    alert = _load(db, alert_id)
    run_service(lambda: alert_service.acknowledge(alert, user))
    db.commit()
    return _load(db, alert_id)


@router.post("/{alert_id}/resolve", summary="Resolve an alert")
def resolve_alert(alert_id: int, body: AlertResolve, user: Manager, db: DbSession) -> AlertRead:
    """Closes the alert as dealt with. Update the item's date itself (new
    warranty end, next calibration...) on the item; the next check then
    raises a fresh alert when that date comes near."""
    alert = _load(db, alert_id)
    run_service(lambda: alert_service.resolve(alert, user, body.note))
    db.commit()
    return _load(db, alert_id)
