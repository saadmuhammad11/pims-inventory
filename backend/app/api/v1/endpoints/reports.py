"""Reporting for the administration: the dashboard figures, the Excel export
and the PDF reports."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require
from app.api.item_filters import ItemFilterDep
from app.api.v1.endpoints.items import SORTS, Sort
from app.core import clock
from app.core.permissions import Permission, department_scope
from app.db.audit import record_event
from app.models import Item, User
from app.models.enums import AuditAction
from app.schemas.planning import DowntimeReport, ReplacementPlan
from app.schemas.reports import DashboardRead
from app.services import downtime as downtime_service
from app.services import exports as export_service
from app.services import pdf_reports
from app.services import replacement_plan as replacement_service
from app.services import reports as report_service

log = structlog.get_logger(__name__)
router = APIRouter()

Exporter = Annotated[User, Depends(require(Permission.EXPORTS_CREATE))]
DepartmentId = Annotated[int | None, Query(description="Only this department")]
CategoryId = Annotated[int | None, Query(description="Only this category")]

XLSX = {
    200: {
        "content": {export_service.XLSX_MEDIA_TYPE: {}},
        "description": "Excel workbook (.xlsx)",
    }
}
PDF = {200: {"content": {"application/pdf": {}}, "description": "PDF report (A4 landscape)"}}


@router.get("/reports/dashboard", tags=["reports"], summary="Figures for the dashboard")
def get_dashboard(
    user: Annotated[User, Depends(require(Permission.DASHBOARD_VIEW))],
    db: DbSession,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    months: Annotated[
        int, Query(ge=1, le=36, description="How many months of repairs to chart")
    ] = 12,
) -> DashboardRead:
    """Administrators get the whole hospital, or the department they ask for.
    Managers and staff always get their own department, whatever is asked."""
    scope = department_scope(user)
    if scope is not None:
        department_id = scope
    return report_service.dashboard(
        db, department_id=department_id, category_id=category_id, months=months
    )


Reporter = Annotated[User, Depends(require(Permission.REPORTS_VIEW))]
DateFrom = Annotated[
    date | None, Query(description="First day of the period (default: 1 January this year)")
]
DateTo = Annotated[date | None, Query(description="Last day of the period (default: today)")]
CriticalOnly = Annotated[
    bool, Query(description="Only categories marked as critical equipment (default true)")
]


@router.get(
    "/reports/downtime", tags=["reports"], summary="Equipment downtime and vendor turnaround"
)
def get_downtime_report(
    _: Reporter,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    critical_only: CriticalOnly = True,
) -> DowntimeReport:
    """Days each item was out of service in the period, worst first, with its
    availability, repairs and cost; then each vendor's turnaround (called ->
    came, called -> fixed). Counted from the repair log: a repair runs from the
    day it was logged to the day it was fixed (an open one: to today), and
    overlapping repairs of one item count once. By default only categories
    marked critical (`is_critical`)."""
    return downtime_service.downtime_report(
        db,
        date_from=date_from,
        date_to=date_to,
        department_id=department_id,
        category_id=category_id,
        critical_only=critical_only,
    )


BudgetYear = Annotated[
    int | None, Query(ge=2000, le=2100, description="The year to budget for (default: next year)")
]
Inflation = Annotated[
    float | None,
    Query(
        ge=0, le=100, description="Yearly inflation, per cent (default BUDGET_INFLATION_PERCENT)"
    ),
]


@router.get(
    "/reports/replacement-plan", tags=["reports"], summary="Ranked replacement list for the budget"
)
def get_replacement_plan(
    _: Reporter,
    db: DbSession,
    budget_year: BudgetYear = None,
    inflation_percent: Inflation = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    critical_only: Annotated[bool, Query(description="Only critical equipment")] = False,
) -> ReplacementPlan:
    """Equipment in service that should be replaced in the budget year -
    past its category's useful life by the end of that year, in poor
    condition, repaired often, or costly to keep repairing - ranked by a
    0-100 score (`weights` says how it is made), with an estimated cost: the
    category's replacement cost, else the purchase cost raised by inflation
    for each year since purchase. Rows say what data was missing."""
    return replacement_service.replacement_plan(
        db,
        budget_year=budget_year,
        inflation_percent=inflation_percent,
        department_id=department_id,
        category_id=category_id,
        critical_only=critical_only,
    )


@contextmanager
def _within_limits() -> Iterator[None]:
    """An export larger than the configured limit is a 422 that says so."""
    try:
        yield
    except export_service.TooManyRows as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=[{"loc": ["query", "filters"], "msg": exc.message, "type": "value_error"}],
        ) from exc


def _file(
    db: Session, content: bytes, media_type: str, name: str, user: User, **details: object
) -> Response:
    # Who took which report out of the system belongs in the activity log.
    record_event(
        db,
        AuditAction.DOWNLOAD,
        entity_type="reports",
        details={"report": name, "format": "pdf" if "pdf" in media_type else "xlsx", **details},
    )
    db.commit()
    filename = f"pims-{name}-{clock.today().isoformat()}.{'pdf' if 'pdf' in media_type else 'xlsx'}"
    log.info("report_generated", report=name, user_id=user.id, bytes=len(content), **details)
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/exports/items",
    tags=["exports"],
    summary="Excel export of the inventory list",
    response_class=Response,
    responses=XLSX,
)
def export_items(
    filters: ItemFilterDep, user: Exporter, db: DbSession, sort: Sort = "asset_id"
) -> Response:
    """Takes the same filters as `GET /items` and returns every matching item
    (no paging) as an .xlsx workbook: the standard fields, repair count and
    cost, then one column per custom field of the categories involved. A
    second sheet records who generated it, when, and with which filters."""
    with _within_limits():
        content, count = export_service.items_workbook(
            db,
            filters.select().order_by(SORTS[sort], Item.id.desc()),
            generated_by=user,
            filters=filters.describe(db),
        )
    return _file(db, content, export_service.XLSX_MEDIA_TYPE, "inventory", user, items=count)


def _pdf(db: Session, report: pdf_reports.Report, name: str, user: User) -> Response:
    return _file(db, pdf_reports.render(report, user), "application/pdf", name, user)


@router.get(
    "/exports/asset-register",
    tags=["exports"],
    summary="PDF: full asset register",
    response_class=Response,
    responses=PDF,
)
def export_asset_register(
    user: Exporter,
    db: DbSession,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
) -> Response:
    """Every item on record in asset id order, whatever its status. Each page
    is headed with the organisation, the generation date and who generated it."""
    with _within_limits():
        report = pdf_reports.asset_register(
            db, department_id=department_id, category_id=category_id
        )
    return _pdf(db, report, "asset-register", user)


@router.get(
    "/exports/department-inventory",
    tags=["exports"],
    summary="PDF: department-wise inventory",
    response_class=Response,
    responses=PDF,
)
def export_department_inventory(
    user: Exporter,
    db: DbSession,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
) -> Response:
    """What each department holds, one department per section starting on a
    new page, with a count and cost total. Disposed items are left out."""
    with _within_limits():
        report = pdf_reports.department_inventory(
            db, department_id=department_id, category_id=category_id
        )
    return _pdf(db, report, "department-inventory", user)


@router.get(
    "/exports/condemned-disposed-register",
    tags=["exports"],
    summary="PDF: condemned and disposed register",
    response_class=Response,
    responses=PDF,
)
def export_condemned_disposed_register(
    user: Exporter,
    db: DbSession,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
) -> Response:
    """Items written off, with the date, the reason and who authorised it."""
    with _within_limits():
        report = pdf_reports.condemned_disposed_register(
            db, department_id=department_id, category_id=category_id
        )
    return _pdf(db, report, "condemned-disposed-register", user)


@router.get(
    "/exports/repair-history",
    tags=["exports"],
    summary="PDF: repair history report",
    response_class=Response,
    responses=PDF,
)
def export_repair_history(
    user: Exporter,
    db: DbSession,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    date_from: Annotated[date | None, Query(description="Repairs on or after this date")] = None,
    date_to: Annotated[date | None, Query(description="Repairs on or before this date")] = None,
) -> Response:
    """Every repair in the period, oldest first, with cost and downtime totals."""
    with _within_limits():
        report = pdf_reports.repair_history(
            db,
            department_id=department_id,
            category_id=category_id,
            date_from=date_from,
            date_to=date_to,
        )
    return _pdf(db, report, "repair-history", user)


# --- downtime and replacement planning: PDF and Excel -------------------------------


def _planning_scope(
    db: Session, department_id: int | None, category_id: int | None, critical_only: bool
) -> list[str]:
    scope = pdf_reports.scope_words(db, department_id, category_id)
    if critical_only:
        scope.append("Critical equipment only")
    return scope


def _downtime_document(
    db: Session,
    date_from: date | None,
    date_to: date | None,
    department_id: int | None,
    category_id: int | None,
    critical_only: bool,
) -> pdf_reports.Report:
    report = downtime_service.downtime_report(
        db,
        date_from=date_from,
        date_to=date_to,
        department_id=department_id,
        category_id=category_id,
        critical_only=critical_only,
    )
    return pdf_reports.downtime(
        report, _planning_scope(db, department_id, category_id, critical_only)
    )


@router.get(
    "/exports/downtime/pdf",
    tags=["exports"],
    summary="PDF: equipment downtime report",
    response_class=Response,
    responses=PDF,
)
def export_downtime_pdf(
    user: Exporter,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    critical_only: CriticalOnly = True,
) -> Response:
    """`GET /reports/downtime` as a signed-off PDF: items worst first, then
    vendor turnaround."""
    report = _downtime_document(db, date_from, date_to, department_id, category_id, critical_only)
    return _pdf(db, report, "downtime", user)


@router.get(
    "/exports/downtime/xlsx",
    tags=["exports"],
    summary="Excel: equipment downtime report",
    response_class=Response,
    responses=XLSX,
)
def export_downtime_xlsx(
    user: Exporter,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    critical_only: CriticalOnly = True,
) -> Response:
    """The same as the PDF, one sheet per table."""
    report = _downtime_document(db, date_from, date_to, department_id, category_id, critical_only)
    content = export_service.report_workbook(report, user)
    return _file(db, content, export_service.XLSX_MEDIA_TYPE, "downtime", user)


def _replacement_document(
    db: Session,
    budget_year: int | None,
    inflation_percent: float | None,
    department_id: int | None,
    category_id: int | None,
    critical_only: bool,
) -> pdf_reports.Report:
    plan = replacement_service.replacement_plan(
        db,
        budget_year=budget_year,
        inflation_percent=inflation_percent,
        department_id=department_id,
        category_id=category_id,
        critical_only=critical_only,
    )
    return pdf_reports.replacement_plan(
        plan, _planning_scope(db, department_id, category_id, critical_only)
    )


@router.get(
    "/exports/replacement-plan/pdf",
    tags=["exports"],
    summary="PDF: equipment replacement plan for the budget",
    response_class=Response,
    responses=PDF,
)
def export_replacement_plan_pdf(
    user: Exporter,
    db: DbSession,
    budget_year: BudgetYear = None,
    inflation_percent: Inflation = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    critical_only: Annotated[bool, Query(description="Only critical equipment")] = False,
) -> Response:
    """`GET /reports/replacement-plan` as a PDF for the budget request: the
    ranked list, the estimated total, and how the estimate was made."""
    report = _replacement_document(
        db, budget_year, inflation_percent, department_id, category_id, critical_only
    )
    return _pdf(db, report, "replacement-plan", user)


@router.get(
    "/exports/replacement-plan/xlsx",
    tags=["exports"],
    summary="Excel: equipment replacement plan for the budget",
    response_class=Response,
    responses=XLSX,
)
def export_replacement_plan_xlsx(
    user: Exporter,
    db: DbSession,
    budget_year: BudgetYear = None,
    inflation_percent: Inflation = None,
    department_id: DepartmentId = None,
    category_id: CategoryId = None,
    critical_only: Annotated[bool, Query(description="Only critical equipment")] = False,
) -> Response:
    """The same as the PDF, as a workbook to adjust for the budget request."""
    report = _replacement_document(
        db, budget_year, inflation_percent, department_id, category_id, critical_only
    )
    content = export_service.report_workbook(report, user)
    return _file(db, content, export_service.XLSX_MEDIA_TYPE, "replacement-plan", user)
