"""The Scan screen (every role) and physical verification (stock-take)."""

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.api.responses import errors
from app.core import clock
from app.core.permissions import Permission, can_verify_location, can_view_item
from app.db.audit import record_event
from app.models import Item, Location, User, Verification, VerificationEntry
from app.models.enums import AuditAction, VerificationStatus
from app.schemas.common import Page
from app.schemas.scan import (
    FlagCreate,
    ProblemReportCreate,
    ProblemReportRead,
    ScanRequest,
    ScanResult,
    ScanSuggestion,
    SightingCreate,
    SightingRead,
    VerificationCreate,
    VerificationDetail,
    VerificationEntryRead,
    VerificationRead,
    VerificationScanRead,
)
from app.services import exports as export_service
from app.services import items as item_service
from app.services import pdf_reports
from app.services import scan as scan_service

log = structlog.get_logger(__name__)
router = APIRouter()

Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]
Verifier = Annotated[User, Depends(require(Permission.VERIFICATIONS_MANAGE))]
XLSX = {
    200: {
        "content": {export_service.XLSX_MEDIA_TYPE: {}},
        "description": "Excel workbook (.xlsx)",
    }
}
PDF = {200: {"content": {"application/pdf": {}}, "description": "PDF report (A4 landscape)"}}


def _item(db: Session, item_id: int, user: User) -> Item:
    item = item_service.get_item(db, item_id)
    if item is None or not can_view_item(user, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    return item


def _verification(db: Session, verification_id: int, user: User) -> Verification:
    verification = db.scalar(
        scan_service.visible_verifications(user).where(Verification.id == verification_id)
    )
    if verification is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Verification not found")
    return verification


def _too_many() -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            "Too many other departments' items looked up in the last hour. "
            "Try again later, or ask an administrator."
        ),
        headers={"Retry-After": "3600"},
    )


# --- scanning ------------------------------------------------------------------------


@router.post(
    "/scan",
    tags=["scan"],
    summary="Look up a scanned QR code or barcode",
    responses=errors({429: "Too many other-department items shown this hour (`Retry-After`)"}),
)
def scan_code(body: ScanRequest, user: Viewer, db: DbSession) -> ScanResult:
    """What a camera read: a PIMS sticker (the asset id) or a maker's barcode
    (matched against serial numbers - several items can share one). Case and
    surrounding spaces are ignored. Every call is written to the activity log,
    so call it once per read, not per camera frame.

    An item another department owns comes back with `access: read_only`:
    what is on its sticker and where it belongs, nothing else, no actions.
    No match = `matched_by: null` and no items (200, not 404: "not found" is
    an answer the screen shows)."""
    matched_by, items = scan_service.find(db, body.code, user)
    try:
        scan_service.ensure_may_reveal(db, user, items)
    except scan_service.TooManyReveals:
        raise _too_many() from None
    item_service.annotate_repair_stats(db, items)
    scan_service.log_scan(db, user, body.code, matched_by, items)
    db.commit()
    return ScanResult(
        code=body.code,
        matched_by=matched_by,
        items=[scan_service.scan_item(db, user, item) for item in items],
    )


@router.get("/scan/search", tags=["scan"], summary="Find an item by typing part of its asset id")
def search_scan_codes(
    user: Viewer,
    db: DbSession,
    q: Annotated[
        str,
        Query(min_length=2, max_length=64, description="Part of an asset id or serial number"),
    ],
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> list[ScanSuggestion]:
    """For a sticker too damaged to scan: your own department's items whose
    asset id or serial number contains `q`. Pick one, then `POST /scan` with
    its asset id (that is the read that gets logged)."""
    return scan_service.search(db, user, q, limit)  # type: ignore[return-value]


@router.post(
    "/items/{item_id}/problems",
    tags=["scan"],
    status_code=status.HTTP_201_CREATED,
    summary="Report a problem with an item",
)
def report_problem(
    item_id: int,
    body: ProblemReportCreate,
    user: Annotated[User, Depends(require(Permission.REPAIRS_LOG))],
    db: DbSession,
) -> ProblemReportRead:
    """Opens a repair for the item (its status does not change) and tells the
    department's manager and the administrators. To add a photo, upload it
    first with `POST /photos` (no `item_id`, `kind=other`) and pass its id."""
    item = _item(db, item_id, user)
    ticket = run_service(lambda: scan_service.report_problem(db, user, item, body))
    db.commit()
    db.refresh(ticket)
    scan_service.notify_problem(db, item, user, ticket.id)
    # The report is the ticket: `id` and `ticket_id` are the same number.
    return ProblemReportRead.model_validate(ticket).model_copy(update={"ticket_id": ticket.id})


@router.post(
    "/items/{item_id}/sightings",
    tags=["scan"],
    status_code=status.HTTP_201_CREATED,
    summary='Confirm "this item is here"',
)
def confirm_item_here(
    item_id: int, body: SightingCreate, user: Viewer, db: DbSession
) -> SightingRead:
    """Records that the item was seen. Without `location_id`: at its
    registered location. Seen anywhere else, `matches_registered` is false -
    move it with `POST /items/{id}/transfers`; a sighting never moves it."""
    item = _item(db, item_id, user)
    location = None
    if body.location_id is not None:
        location = db.get(Location, body.location_id)
        if location is None or not location.is_active:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=[
                    {
                        "loc": ["body", "location_id"],
                        "msg": "Location not found",
                        "type": "value_error",
                    }
                ],
            )
    sighting = run_service(lambda: scan_service.confirm_here(db, user, item, location))
    db.commit()
    db.refresh(sighting)
    return sighting  # type: ignore[return-value]


# --- stock-take ------------------------------------------------------------------------


@router.get("/verifications", tags=["verifications"], summary="List stock-takes")
def list_verifications(
    user: Verifier,
    db: DbSession,
    status_: Annotated[
        VerificationStatus | None, Query(alias="status", description="Only this status")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[VerificationRead]:
    """Newest first. A manager sees their own department's."""
    query = scan_service.visible_verifications(user)
    if status_ is not None:
        query = query.where(Verification.status == status_)
    total = db.scalar(query.with_only_columns(func.count()).order_by(None)) or 0
    rows = db.scalars(
        query.order_by(Verification.created_at.desc(), Verification.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return Page(
        items=[scan_service.read(db, row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/verifications",
    tags=["verifications"],
    status_code=status.HTTP_201_CREATED,
    summary="Start a stock-take of a location",
)
def start_verification(body: VerificationCreate, user: Verifier, db: DbSession) -> VerificationRead:
    """A manager may count their own department's locations only. One open
    count per location (409 if one is running: continue that one)."""
    location = db.get(Location, body.location_id)
    if location is None or not can_verify_location(user, location):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[
                {"loc": ["body", "location_id"], "msg": "Location not found", "type": "value_error"}
            ],
        )
    verification = run_service(lambda: scan_service.start(db, user, location))
    db.commit()
    db.refresh(verification)
    return scan_service.read(db, verification)


@router.get(
    "/verifications/{verification_id}",
    tags=["verifications"],
    summary="A stock-take with its lists",
)
def get_verification(verification_id: int, user: Verifier, db: DbSession) -> VerificationDetail:
    """`found`, `elsewhere` (scanned here, registered elsewhere) and `missing`
    (registered here, not scanned). While the count is open, `missing` is what
    has not been scanned yet, and its rows have no `id`."""
    return scan_service.detail(db, user, _verification(db, verification_id, user))


@router.post(
    "/verifications/{verification_id}/scans",
    tags=["verifications"],
    summary="Add a scanned code to a stock-take",
    responses=errors({429: "Too many other-department items shown this hour (`Retry-After`)"}),
)
def scan_into_verification(
    verification_id: int, body: ScanRequest, user: Verifier, db: DbSession
) -> VerificationScanRead:
    """Scanning the same item again changes nothing (`already_scanned`).
    Every call is written to the activity log with the location."""
    verification = _verification(db, verification_id, user)
    try:
        outcome, item = run_service(
            lambda: scan_service.scan_into(db, user, verification, body.code)
        )
    except scan_service.TooManyReveals:
        raise _too_many() from None
    db.commit()
    return VerificationScanRead(
        outcome=outcome,
        item=scan_service.scan_item(db, user, item) if item is not None else None,
        counts=scan_service.counts(db, verification),
    )


@router.post(
    "/verifications/{verification_id}/finish",
    tags=["verifications"],
    summary="Finish a stock-take",
)
def finish_verification(verification_id: int, user: Verifier, db: DbSession) -> VerificationDetail:
    """Everything registered here and not scanned is recorded as missing; the
    lists are final from then on."""
    verification = _verification(db, verification_id, user)
    run_service(lambda: scan_service.finish(db, user, verification))
    db.commit()
    return scan_service.detail(db, user, verification)


@router.post(
    "/verifications/{verification_id}/cancel",
    tags=["verifications"],
    summary="Cancel a stock-take",
)
def cancel_verification(verification_id: int, user: Verifier, db: DbSession) -> VerificationRead:
    """Kept (nothing is deleted) but counts for nothing."""
    verification = _verification(db, verification_id, user)
    run_service(lambda: scan_service.cancel(db, user, verification))
    db.commit()
    return scan_service.read(db, verification)


@router.post(
    "/verifications/{verification_id}/entries/{entry_id}/flag",
    tags=["verifications"],
    summary="Flag a stock-take entry for follow-up",
)
def flag_verification_entry(
    verification_id: int,
    entry_id: int,
    body: FlagCreate,
    user: Verifier,
    db: DbSession,
) -> VerificationEntryRead:
    """For an item found in the wrong place that should not simply be moved,
    or a missing one. Flagging again replaces the note."""
    verification = _verification(db, verification_id, user)
    entry = db.get(VerificationEntry, entry_id)
    if entry is None or entry.verification_id != verification.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Entry not found")
    run_service(lambda: scan_service.flag(verification, entry, body.note))
    db.commit()
    return scan_service.read_entry(db, user, entry)


def _report_file(
    db: Session, user: User, verification: Verification, content: bytes, kind: str
) -> Response:
    record_event(
        db,
        AuditAction.DOWNLOAD,
        entity_type="verifications",
        entity_id=verification.id,
        details={"report": "verification", "format": kind, "verification_id": verification.id},
    )
    db.commit()
    log.info("report_generated", report="verification", user_id=user.id, bytes=len(content))
    filename = f"pims-verification-{verification.id}-{clock.today().isoformat()}.{kind}"
    media_type = "application/pdf" if kind == "pdf" else export_service.XLSX_MEDIA_TYPE
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/exports/verifications/{verification_id}/pdf",
    tags=["exports"],
    summary="PDF: physical verification report",
    response_class=Response,
    responses=PDF,
)
def export_verification_pdf(verification_id: int, user: Verifier, db: DbSession) -> Response:
    """The stock-take for audits: header on every page, the three lists, the
    counts and the signature block."""
    verification = _verification(db, verification_id, user)
    report = pdf_reports.verification_report(scan_service.detail(db, user, verification))
    return _report_file(db, user, verification, pdf_reports.render(report, user), "pdf")


@router.get(
    "/exports/verifications/{verification_id}/xlsx",
    tags=["exports"],
    summary="Excel: physical verification report",
    response_class=Response,
    responses=XLSX,
)
def export_verification_xlsx(verification_id: int, user: Verifier, db: DbSession) -> Response:
    """One sheet per list, and one saying where, when and by whom."""
    verification = _verification(db, verification_id, user)
    content = export_service.verification_workbook(
        scan_service.detail(db, user, verification), user
    )
    return _report_file(db, user, verification, content, "xlsx")
