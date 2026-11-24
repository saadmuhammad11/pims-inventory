"""Scanning: what a scanned code is, what the person may do with the item, and
the physical verification (stock-take) of a location.

Every read of a code is written to the activity log (`record_event`, action
`scan`): who, what was read, what it matched, and - in a stock-take - where.

Department scope: an item another department owns is still *identified* by
a scan (the owner asked for it: the person is holding it and can read the
sticker anyway), but only as `read_only` - what is printed on the sticker
plus where it belongs; no photo, no requests, no actions. Every other route
keeps hard rule 8 (another department's item is a 404).
"""

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import Integer, Select, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.config import get_settings
from app.core.permissions import (
    Permission,
    can_approve_status,
    can_approve_transfer,
    can_view_item,
    department_scope,
    has_permission,
)
from app.db.audit import record_event
from app.models import (
    AuditLog,
    ChangeRequest,
    Item,
    ItemPhoto,
    ItemSighting,
    Location,
    ProblemReport,
    User,
    Verification,
    VerificationEntry,
)
from app.models.enums import (
    AuditAction,
    ItemStatus,
    NotificationKind,
    ProblemType,
    RequestStatus,
    RequestType,
    Role,
    VerificationOutcome,
    VerificationStatus,
)
from app.schemas.lifecycle import RepairCreate
from app.schemas.scan import (
    ProblemReportCreate,
    ScanItem,
    VerificationCounts,
    VerificationDetail,
    VerificationEntryRead,
    VerificationRead,
)
from app.services import lifecycle, notifications
from app.services.custom_fields import field_error
from app.services.errors import Conflict, ValidationFailed
from app.services.items import ITEM_LOAD_OPTIONS, like_pattern

MatchedBy = Literal["asset_id", "serial"]
# Items one serial number may resolve to (duplicates are allowed, so a few).
MAX_SERIAL_MATCHES = 20
# What of a scanned code goes into the activity log.
LOGGED_CODE_LENGTH = 64

PROBLEM_LABELS = {
    ProblemType.BROKEN: "Broken",
    ProblemType.NOT_WORKING: "Not working",
    ProblemType.DAMAGED: "Damaged",
    ProblemType.MISSING_PARTS: "Missing parts",
    ProblemType.OTHER: "Other problem",
}


# --- what a code is ----------------------------------------------------------------


def _sees_deleted(user: User) -> bool:
    return has_permission(user, Permission.ITEMS_DELETE)


def find(db: Session, code: str, user: User) -> tuple[MatchedBy | None, list[Item]]:
    """An asset id first (a PIMS sticker), then a serial number (the maker's
    barcode). Both compare in capitals - the way the indexes hold them:
    `uq_items_asset_id` (asset ids are stored in capitals) and
    `ix_items_serial_number_upper`. Deleted items are found only by those who
    may open them (administrators)."""
    wanted = code.strip().upper()
    item = db.scalar(select(Item).where(Item.asset_id == wanted).options(*ITEM_LOAD_OPTIONS))
    if item is not None and (item.deleted_at is None or _sees_deleted(user)):
        return "asset_id", [item]
    by_serial = list(
        db.scalars(
            select(Item)
            .where(
                func.upper(Item.serial_number) == wanted,
                Item.serial_number.is_not(None),
                Item.deleted_at.is_(None),
            )
            .options(*ITEM_LOAD_OPTIONS)
            .order_by(Item.id)
            .limit(MAX_SERIAL_MATCHES)
        )
    )
    return ("serial", by_serial) if by_serial else (None, [])


def search(db: Session, user: User, text: str, limit: int) -> list[Item]:
    """For typing an asset id off a damaged sticker: asset ids and serial
    numbers containing the text (trigram indexes), the user's own items only."""
    pattern = like_pattern(text.strip())
    query = (
        select(Item)
        .where(
            Item.deleted_at.is_(None),
            or_(Item.asset_id.ilike(pattern), Item.serial_number.ilike(pattern)),
        )
        .order_by(Item.asset_id)
        .limit(limit)
    )
    scope = department_scope(user)
    if scope is not None:
        query = query.where(Item.department_id == scope)
    return list(db.scalars(query))


class TooManyReveals(Exception):
    """This user has been shown as many other departments' items as an hour
    allows (SCAN_OTHER_DEPARTMENT_PER_HOUR)."""


def ensure_may_reveal(db: Session, user: User, items: list[Item]) -> None:
    """The read-only exception exists for an item the person is holding. A
    script typing asset ids one after another is not holding anything: past a
    handful an hour, another department's items are no longer shown. Counted
    from the activity log - the number of other departments' items each scan
    row showed (`revealed`; older rows, from before it was recorded, count 1).

    One check per person at a time until the transaction ends (the caller
    commits the scan row in the same transaction): without the lock, a burst
    of parallel scans would all count the same earlier rows and all pass."""
    revealing = sum(1 for item in items if not can_view_item(user, item))
    if not revealing:
        return
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": f"scan-reveal:{user.id}"}
    )
    since = datetime.now(UTC) - timedelta(hours=1)
    shown = (
        db.scalar(
            select(
                func.sum(func.coalesce(AuditLog.after["revealed"].astext.cast(Integer), 1))
            ).where(
                AuditLog.user_id == user.id,
                AuditLog.action == AuditAction.SCAN,
                AuditLog.created_at >= since,
                AuditLog.after["read_only"].astext == "true",
            )
        )
        or 0
    )
    if shown + revealing > get_settings().scan_other_department_per_hour:
        raise TooManyReveals


def log_scan(
    db: Session,
    user: User,
    code: str,
    matched_by: MatchedBy | None,
    items: list[Item],
    *,
    verification: Verification | None = None,
    outcome: str | None = None,
) -> None:
    """One activity-log row per read. `item_id` (when the code meant one item)
    is what puts the scan in that item's activity."""
    revealed = sum(1 for item in items if not can_view_item(user, item))
    details: dict[str, Any] = {
        "code": code.strip()[:LOGGED_CODE_LENGTH],
        "matched_by": matched_by,
        "matches": len(items),
        "item_id": items[0].id if len(items) == 1 else None,
        "verification_id": verification.id if verification else None,
        "location_id": verification.location_id if verification else None,
        "outcome": outcome,
        # Another department's item was shown (see ensure_may_reveal).
        "read_only": True if revealed else None,
        "revealed": revealed or None,
    }
    record_event(
        db,
        AuditAction.SCAN,
        entity_type="scans",
        entity_id=items[0].id if len(items) == 1 else 0,
        actor_id=user.id,
        details={key: value for key, value in details.items() if value is not None},
    )


def _mutable(item: Item) -> bool:
    return item.deleted_at is None and item.status != ItemStatus.DISPOSED


def _approvable(db: Session, user: User, item: Item) -> list[ChangeRequest]:
    pending = db.scalars(
        select(ChangeRequest)
        .where(ChangeRequest.item_id == item.id, ChangeRequest.status == RequestStatus.PENDING)
        .order_by(ChangeRequest.id)
    ).all()
    return [
        request
        for request in pending
        if (
            request.request_type == RequestType.STATUS_CHANGE
            and request.target_status is not None
            and can_approve_status(user, item, request.target_status)
        )
        or (request.request_type == RequestType.TRANSFER and can_approve_transfer(user, item))
    ]


def scan_item(db: Session, user: User, item: Item) -> ScanItem:
    full = can_view_item(user, item)
    mutable = full and _mutable(item)
    return ScanItem.model_validate(
        {
            "id": item.id,
            "asset_id": item.asset_id,
            "name": item.name,
            "category": item.category,
            "department": item.department,
            "location": item.location,
            "status": item.status,
            # Read-only: what is on the sticker and where it belongs, nothing more.
            "condition_rating": item.condition_rating if full else None,
            "primary_photo_id": item.primary_photo_id if full else None,
            "is_deleted": full and item.deleted_at is not None,
            "access": "full" if full else "read_only",
            "can_open_detail": full,
            "can_report_problem": mutable and has_permission(user, Permission.REPAIRS_LOG),
            "can_confirm_here": mutable,
            "pending_requests": _approvable(db, user, item) if mutable else [],
        },
        from_attributes=True,
    )


# --- at the item ---------------------------------------------------------------------


def report_problem(db: Session, user: User, item: Item, body: ProblemReportCreate) -> ProblemReport:
    """Opens a repair for the item (the item keeps its status: whoever looks
    after it decides whether it goes under repair) and attaches the photo.
    The caller commits, then calls `notify_problem`."""
    lifecycle.ensure_mutable(item, viewer=user)
    photo = None
    if body.photo_id is not None:
        photo = db.get(ItemPhoto, body.photo_id, with_for_update=True)
        # The same rule as claiming photos for a new item: fresh, own, unused.
        if (
            photo is None
            or photo.deleted_at is not None
            or photo.item_id is not None
            or photo.uploaded_by_id != user.id
        ):
            raise ValidationFailed([field_error("photo_id", "Photo not found or already used")])
        photo.item_id = item.id
    label = PROBLEM_LABELS[body.problem_type]
    issue = f"{label}: {body.note}" if body.note else f"{label} (reported from Scan)"
    repair = lifecycle.log_repair(
        db, item, RepairCreate(repair_date=clock.today(), issue=issue), user
    )
    report = ProblemReport(
        item_id=item.id,
        problem_type=body.problem_type,
        note=body.note,
        photo=photo,
        repair=repair,
        reported_by_id=user.id,
    )
    db.add(report)
    db.flush()
    from app.services import tickets

    tickets.create_for(db, report, user)
    return report


def notify_problem(db: Session, item: Item, reporter: User, ticket_id: int | None = None) -> None:
    """The department's manager and the administrators hear of it. Counts and
    a link only (hard rule 2): never the item's name or asset id."""
    managers = db.scalars(
        select(User.id).where(
            User.role == Role.MANAGER,
            User.department_id == item.department_id,
            User.is_active,
        )
    )
    admins = notifications.users_with(db, Permission.ITEMS_EDIT_ANY)
    recipients = ({*managers, *admins}) - {reporter.id}
    if recipients:
        notifications.send(
            db,
            recipients,
            kind=NotificationKind.PROBLEM_REPORT,
            title="Problem reported",
            body="1 item has a new problem report. Open it to see what was reported.",
            url=f"/tickets/{ticket_id}" if ticket_id else f"/inventory/{item.id}",
        )


def confirm_here(db: Session, user: User, item: Item, location: Location | None) -> ItemSighting:
    """ "This item is here". Without a location: where the inventory says it is."""
    lifecycle.ensure_mutable(item, viewer=user)
    if location is None:
        if item.location is None:
            raise ValidationFailed(
                [field_error("location_id", "This item has no location on record: say where it is")]
            )
        location = item.location
    sighting = ItemSighting(
        item_id=item.id,
        location=location,
        location_id=location.id,
        matches_registered=item.location_id == location.id,
        seen_by_id=user.id,
    )
    db.add(sighting)
    db.flush()
    return sighting


# --- stock-take ------------------------------------------------------------------------


def visible_verifications(user: User) -> Select[tuple[Verification]]:
    query = select(Verification)
    scope = department_scope(user)
    if scope is not None:
        query = query.where(Verification.department_id == scope)
    return query


def start(db: Session, user: User, location: Location) -> Verification:
    """The caller has checked `can_verify_location`. One open count per location."""
    if not location.is_active:
        raise ValidationFailed([field_error("location_id", "This location is switched off")])
    already = Conflict("This location is already being counted: open that count to continue it")
    if db.scalar(
        select(Verification.id).where(
            Verification.location_id == location.id,
            Verification.status == VerificationStatus.OPEN,
        )
    ):
        raise already
    verification = Verification(
        location_id=location.id,
        department_id=location.department_id,
        started_by_id=user.id,
    )
    db.add(verification)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        if "uq_verifications_one_open_per_location" not in str(exc.orig):
            raise
        db.expunge(verification)
        raise already from None
    return verification


def _expected(location_id: int) -> Select[tuple[Item]]:
    """What the inventory says is at the location: not deleted, not disposed,
    whichever department owns it."""
    return select(Item).where(
        Item.location_id == location_id,
        Item.deleted_at.is_(None),
        Item.status != ItemStatus.DISPOSED,
    )


def _ensure_open(db: Session, verification: Verification) -> None:
    """Locks the count's row until the commit and re-reads it: a scan must not
    land after `finish` has written the missing list (or after a cancel), and
    two finishes must not both run - each waits for the other and then sees
    its result."""
    db.refresh(verification, with_for_update=True)
    if verification.status != VerificationStatus.OPEN:
        raise Conflict(f"This count has been {verification.status.value}")


def scan_into(
    db: Session, user: User, verification: Verification, code: str
) -> tuple[Literal["found", "elsewhere", "already_scanned", "not_found"], Item | None]:
    _ensure_open(db, verification)
    matched_by, items = find(db, code, user)
    items = [item for item in items if item.deleted_at is None]
    # A serial number shared by several items cannot say which one this is.
    item = items[0] if len(items) == 1 else None
    if item is None:
        log_scan(db, user, code, matched_by, items, verification=verification, outcome="not_found")
        return "not_found", None
    ensure_may_reveal(db, user, [item])
    exists = db.scalar(
        select(VerificationEntry.id).where(
            VerificationEntry.verification_id == verification.id,
            VerificationEntry.item_id == item.id,
        )
    )
    outcome: Literal["found", "elsewhere", "already_scanned"]
    if exists:
        outcome = "already_scanned"
    else:
        outcome = "found" if item.location_id == verification.location_id else "elsewhere"
        entry = VerificationEntry(
            verification_id=verification.id,
            item_id=item.id,
            outcome=VerificationOutcome(outcome),
            registered_location_id=item.location_id,
            scanned_at=datetime.now(UTC),
            scanned_by_id=user.id,
        )
        db.add(entry)
        try:
            with db.begin_nested():
                db.flush()
        except IntegrityError as exc:
            # Two phones read the same sticker in the same moment.
            if "uq_verification_entries_item" not in str(exc.orig):
                raise
            db.expunge(entry)
            outcome = "already_scanned"
    log_scan(db, user, code, matched_by, [item], verification=verification, outcome=outcome)
    return outcome, item


def finish(db: Session, user: User, verification: Verification) -> None:
    """Writes a `missing` row for everything registered here and not scanned;
    from then on the lists do not change."""
    _ensure_open(db, verification)
    scanned = select(VerificationEntry.item_id).where(
        VerificationEntry.verification_id == verification.id
    )
    for item_id in db.scalars(
        _expected(verification.location_id)
        .where(Item.id.not_in(scanned))
        .with_only_columns(Item.id)
        .order_by(Item.id)
    ):
        db.add(
            VerificationEntry(
                verification_id=verification.id,
                item_id=item_id,
                outcome=VerificationOutcome.MISSING,
                registered_location_id=verification.location_id,
            )
        )
    verification.status = VerificationStatus.FINISHED
    verification.finished_at = datetime.now(UTC)
    verification.finished_by_id = user.id


def cancel(db: Session, user: User, verification: Verification) -> None:
    _ensure_open(db, verification)
    verification.status = VerificationStatus.CANCELLED
    verification.finished_at = datetime.now(UTC)
    verification.finished_by_id = user.id


def flag(verification: Verification, entry: VerificationEntry, note: str | None) -> None:
    if verification.status == VerificationStatus.CANCELLED:
        raise Conflict("This count was cancelled")
    entry.flagged = True
    entry.flag_note = note


# --- reading a verification -------------------------------------------------------------

ENTRY_OPTIONS = (
    selectinload(VerificationEntry.item).selectinload(Item.category),
    selectinload(VerificationEntry.item).selectinload(Item.department),
    selectinload(VerificationEntry.registered_location),
)


def _entries(db: Session, verification: Verification) -> list[VerificationEntry]:
    return list(
        db.scalars(
            select(VerificationEntry)
            .where(VerificationEntry.verification_id == verification.id)
            .options(*ENTRY_OPTIONS)
            .order_by(VerificationEntry.scanned_at.desc().nulls_last(), VerificationEntry.id)
        )
    )


def _live_missing(db: Session, verification: Verification) -> list[Item]:
    """While a count is open: registered here and not scanned yet."""
    scanned = select(VerificationEntry.item_id).where(
        VerificationEntry.verification_id == verification.id
    )
    return list(
        db.scalars(
            _expected(verification.location_id)
            .where(Item.id.not_in(scanned))
            .options(selectinload(Item.category), selectinload(Item.department))
            .order_by(Item.asset_id)
        )
    )


def counts(db: Session, verification: Verification) -> VerificationCounts:
    by_outcome = dict(
        db.execute(
            select(VerificationEntry.outcome, func.count())
            .where(VerificationEntry.verification_id == verification.id)
            .group_by(VerificationEntry.outcome)
        ).all()
    )
    found = by_outcome.get(VerificationOutcome.FOUND, 0)
    elsewhere = by_outcome.get(VerificationOutcome.ELSEWHERE, 0)
    if verification.status == VerificationStatus.OPEN:
        scanned = select(VerificationEntry.item_id).where(
            VerificationEntry.verification_id == verification.id
        )
        missing = (
            db.scalar(
                _expected(verification.location_id)
                .where(Item.id.not_in(scanned))
                .with_only_columns(func.count())
                .order_by(None)
            )
            or 0
        )
    else:
        missing = by_outcome.get(VerificationOutcome.MISSING, 0)
    return VerificationCounts(
        expected=found + missing, found=found, elsewhere=elsewhere, missing=missing
    )


def read(db: Session, verification: Verification) -> VerificationRead:
    return VerificationRead.model_validate(
        {
            "id": verification.id,
            "location": verification.location,
            "department": verification.department,
            "status": verification.status,
            "started_by": verification.started_by,
            "started_at": verification.created_at,
            "finished_at": verification.finished_at,
            "counts": counts(db, verification),
        },
        from_attributes=True,
    )


def _can_transfer(user: User, verification: Verification, item: Item) -> bool:
    return (
        verification.status != VerificationStatus.CANCELLED
        and has_permission(user, Permission.TRANSFERS_REQUEST)
        and can_view_item(user, item)
        and _mutable(item)
        and item.location_id != verification.location_id
    )


def _entry(
    user: User, verification: Verification, entry: VerificationEntry
) -> VerificationEntryRead:
    return VerificationEntryRead.model_validate(
        {
            "id": entry.id,
            "outcome": entry.outcome,
            "item": entry.item,
            "registered_location": entry.registered_location,
            "scanned_at": entry.scanned_at,
            "flagged": entry.flagged,
            "flag_note": entry.flag_note,
            "can_transfer": entry.outcome == VerificationOutcome.ELSEWHERE
            and _can_transfer(user, verification, entry.item),
        },
        from_attributes=True,
    )


def read_entry(db: Session, user: User, entry: VerificationEntry) -> VerificationEntryRead:
    verification = db.get(Verification, entry.verification_id)
    assert verification is not None
    return _entry(user, verification, entry)


def detail(db: Session, user: User, verification: Verification) -> VerificationDetail:
    entries = _entries(db, verification)
    lists: dict[VerificationOutcome, list[VerificationEntryRead]] = {
        outcome: [] for outcome in VerificationOutcome
    }
    for entry in entries:
        lists[entry.outcome].append(_entry(user, verification, entry))
    if verification.status == VerificationStatus.OPEN:
        lists[VerificationOutcome.MISSING] = [
            VerificationEntryRead.model_validate(
                {
                    "id": None,
                    "outcome": VerificationOutcome.MISSING,
                    "item": item,
                    "registered_location": verification.location,
                    "scanned_at": None,
                    "flagged": False,
                    "flag_note": None,
                    "can_transfer": False,
                },
                from_attributes=True,
            )
            for item in _live_missing(db, verification)
        ]
    else:
        lists[VerificationOutcome.MISSING].sort(key=lambda row: row.item.asset_id)
    return VerificationDetail(
        **read(db, verification).model_dump(),
        found=lists[VerificationOutcome.FOUND],
        elsewhere=lists[VerificationOutcome.ELSEWHERE],
        missing=lists[VerificationOutcome.MISSING],
    )
