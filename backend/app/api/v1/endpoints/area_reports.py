"""Area checks: compliance, area health and the dashboard figures."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.deps import DbSession, require
from app.api.responses import errors
from app.api.v1.endpoints.reports import PDF, XLSX, _file
from app.core import clock
from app.core.permissions import Permission
from app.models import User
from app.schemas.area_checks import AreaDashboardRead, ComplianceRead, LocationHealthRead
from app.services import area_reports as service
from app.services import exports as export_service
from app.services import pdf_reports

router = APIRouter(prefix="/area-checks", tags=["area-checks"])

Reviewer = Annotated[User, Depends(require(Permission.AREA_CHECKS_REVIEW))]
Exporter = Annotated[User, Depends(require(Permission.EXPORTS_CREATE))]
DayFrom = Annotated[
    date | None, Query(alias="from", description="First day (default: 30 days ago)")
]
DayTo = Annotated[date | None, Query(alias="to", description="Last day (default: today)")]
MAX_DAYS = 366


PERIOD_ERRORS = errors({400: "`from` is after `to`, or the period is longer than a year"})


def _period(day_from: date | None, day_to: date | None) -> tuple[date, date]:
    last = day_to or clock.today()
    first = day_from or last - timedelta(days=29)
    if first > last:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="`from` must not be after `to`")
    if (last - first).days >= MAX_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Ask for at most a year at a time")
    return first, last


@router.get(
    "/compliance",
    summary="Who sent their area checks, and who missed them",
    responses=PERIOD_ERRORS,
)
def get_area_check_compliance(
    _: Reviewer,
    db: DbSession,
    day_from: DayFrom = None,
    day_to: DayTo = None,
    department_id: int | None = None,
) -> ComplianceRead:
    """Submission rate per shift, department, person and day, and the list of
    missed checks, for a period (days are in APP_TIMEZONE)."""
    first, last = _period(day_from, day_to)
    return service.compliance(db, day_from=first, day_to=last, department_id=department_id)


@router.get(
    "/compliance/export",
    summary="Excel export of the compliance report",
    response_class=Response,
    responses={**XLSX, **PERIOD_ERRORS},
)
def export_area_check_compliance(
    _: Reviewer,
    user: Exporter,
    db: DbSession,
    day_from: DayFrom = None,
    day_to: DayTo = None,
    department_id: int | None = None,
) -> Response:
    """One sheet each: by person, department, shift and day, and every missed check."""
    first, last = _period(day_from, day_to)
    report = service.compliance(db, day_from=first, day_to=last, department_id=department_id)
    content = service.compliance_workbook(db, report, user)
    return _file(db, content, export_service.XLSX_MEDIA_TYPE, "area-check-compliance", user)


@router.get(
    "/compliance/report",
    summary="PDF of the compliance report",
    response_class=Response,
    responses={**PDF, **PERIOD_ERRORS},
)
def print_area_check_compliance(
    _: Reviewer,
    user: Exporter,
    db: DbSession,
    day_from: DayFrom = None,
    day_to: DayTo = None,
    department_id: int | None = None,
) -> Response:
    first, last = _period(day_from, day_to)
    report = service.compliance(db, day_from=first, day_to=last, department_id=department_id)
    content = pdf_reports.render(service.compliance_pdf(db, report), user)
    return _file(db, content, "application/pdf", "area-check-compliance", user)


@router.get("/area-health", summary="The state of each location")
def get_area_health(
    _: Reviewer, db: DbSession, department_id: int | None = None
) -> list[LocationHealthRead]:
    """Per location: open issues by severity, problems that keep coming back,
    and when it was last checked. Worst first."""
    return service.area_health(db, department_id=department_id)


@router.get("/dashboard", summary="Area check figures for the dashboard")
def get_area_check_dashboard(_: Reviewer, db: DbSession) -> AreaDashboardRead:
    return service.dashboard(db)
