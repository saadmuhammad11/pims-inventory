"""Item lifecycle: repairs, status changes, transfers and their approvals.

The only code allowed to change items.status / department_id / location_id
after registration. Every change writes its history row here, in the same
transaction. Callers commit.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from app.core import clock
from app.core.config import get_settings
from app.core.permissions import can_approve_status, can_approve_transfer, can_view_item
from app.models import (
    ChangeRequest,
    Department,
    Item,
    ItemRestoration,
    Location,
    RepairLog,
    StatusHistory,
    Transfer,
    User,
)
from app.models.enums import ItemStatus, RequestStatus, RequestType
from app.schemas.lifecycle import RepairClose, RepairCreate, RepairUpdate
from app.services.custom_fields import field_error
from app.services.errors import Conflict, Forbidden, NotFound, ValidationFailed

# Entering or leaving these needs an administrator.
RESTRICTED_STATUSES = {ItemStatus.CONDEMNED, ItemStatus.DISPOSED}


def ensure_mutable(item: Item, viewer: User | None = None) -> None:
    """Deleted and disposed items are read-only, for everyone.

    `viewer`: the person acting. Their right to see the item was checked when
    it was loaded; it is checked again on the fresh copy, so an item that
    moved to another department in between is not changed by its old one
    (raises NotFound - another department's item is a 404).

    Also locks the item's row until the transaction ends, and reads it afresh
    first: every write path calls this before changing anything, so two
    changes to one item happen one after the other, each seeing the other's
    result - a status change saved at the moment of a disposal cannot write
    the item back to "in use". Call it before modifying the item."""
    session = object_session(item)
    if session is not None and inspect(item).persistent:
        session.refresh(item, with_for_update=True)
    if item.deleted_at is not None:
        raise Conflict("This item has been deleted")
    if item.status == ItemStatus.DISPOSED:
        raise Conflict("This item has been disposed and is read-only")
    if viewer is not None and not can_view_item(viewer, item):
        raise NotFound("Item not found")


# --- applying changes ------------------------------------------------------------


def _apply_status(
    db: Session,
    item: Item,
    new_status: ItemStatus,
    reason: str,
    user: User,
    request: ChangeRequest | None = None,
) -> None:
    db.add(
        StatusHistory(
            item_id=item.id,
            old_status=item.status,
            new_status=new_status,
            reason=reason,
            changed_by_id=user.id,
            change_request=request,
        )
    )
    item.status = new_status
    if new_status == ItemStatus.DISPOSED:
        # Nothing further can happen to a disposed item.
        _cancel_pending(db, item, "Cancelled automatically: the item was disposed", keep=request)
        _close_open_repairs(db, item, user)


def _close_open_repairs(db: Session, item: Item, user: User) -> None:
    """A disposed item is read-only, so a repair left open on it could never be
    closed, nor its fault ticket resolved or cancelled - and it would go on
    counting as downtime to today. Close each one now (the day of disposal
    ends its downtime) and cancel its ticket."""
    from app.services import tickets  # tickets -> lifecycle: import late

    repairs = db.scalars(
        select(RepairLog)
        .where(
            RepairLog.item_id == item.id,
            RepairLog.closed_at.is_(None),
            RepairLog.deleted_at.is_(None),
        )
        .order_by(RepairLog.id)
        .with_for_update()
    )
    for repair in repairs:
        repair.closed_at = datetime.now(UTC)
        repair.closed_by_id = user.id
        if repair.downtime_days is None:
            repair.downtime_days = max((clock.today() - repair.repair_date).days, 0)
        tickets.on_item_disposed(db, repair, user)


def _cancel_pending(
    db: Session, item: Item, remarks: str, keep: ChangeRequest | None = None
) -> None:
    others = db.scalars(
        select(ChangeRequest).where(
            ChangeRequest.item_id == item.id, ChangeRequest.status == RequestStatus.PENDING
        )
    )
    for other in others:
        if other is not keep:
            other.status = RequestStatus.CANCELLED
            other.decided_at = datetime.now(UTC)
            other.decision_remarks = remarks


def delete_item(db: Session, item: Item) -> None:
    """Soft-deletes an item. Like disposal, nothing can happen to it any more:
    its pending requests are cancelled (they could never be approved) and its
    active alerts closed. The caller commits."""
    from app.services import alerts  # alerts -> notifications -> ...: import late

    ensure_mutable(item)
    item.deleted_at = datetime.now(UTC)
    _cancel_pending(db, item, "Cancelled automatically: the item was deleted")
    alerts.check_item(db, item)


def restore_item(db: Session, item: Item, user: User, reason: str) -> None:
    """Brings a deleted item back as it was (status, department, location,
    photos, history untouched). Requests and alerts cancelled by the deletion
    stay as they are; due dates raise alerts again from the next check (this
    one runs for the item now). The deletion and the reason are kept in
    `item_restorations`. The caller commits."""
    from app.services import alerts

    session = object_session(item)
    if session is not None:
        session.refresh(item, with_for_update=True)
    if item.deleted_at is None:
        raise Conflict("This item is not deleted")
    db.add(
        ItemRestoration(
            item_id=item.id, deleted_at=item.deleted_at, reason=reason, restored_by_id=user.id
        )
    )
    item.deleted_at = None
    alerts.check_item(db, item)


def _apply_transfer(
    db: Session,
    item: Item,
    department_id: int,
    location_id: int | None,
    reason: str,
    user: User,
    request: ChangeRequest | None = None,
) -> None:
    db.add(
        Transfer(
            item_id=item.id,
            from_department_id=item.department_id,
            from_location_id=item.location_id,
            to_department_id=department_id,
            to_location_id=location_id,
            reason=reason,
            transferred_by_id=user.id,
            change_request=request,
        )
    )
    item.department_id = department_id
    item.location_id = location_id


def _new_request(
    db: Session, item: Item, user: User, *, apply_now: bool, **values: object
) -> ChangeRequest:
    """`apply_now` requests are recorded as approved by the caller in the same
    flush. Only a request that will actually wait is refused when one of the
    same kind is already waiting."""
    request_type = values["request_type"]
    kind = "status change" if request_type == RequestType.STATUS_CHANGE else "transfer"
    waiting = Conflict(f"A {kind} request for this item is already waiting for approval")
    if not apply_now:
        already_pending = db.scalar(
            select(ChangeRequest.id).where(
                ChangeRequest.item_id == item.id,
                ChangeRequest.request_type == request_type,
                ChangeRequest.status == RequestStatus.PENDING,
            )
        )
        if already_pending:
            raise waiting
    request = ChangeRequest(
        item_id=item.id,
        requested_by_id=user.id,
        from_status=item.status,
        from_department_id=item.department_id,
        from_location_id=item.location_id,
        **values,
    )
    db.add(request)
    if not apply_now:
        # Two people asking at the same moment both pass the check above; the
        # unique index lets one through. The other is told the same thing.
        try:
            with db.begin_nested():
                db.flush()
        except IntegrityError as exc:
            if "uq_change_requests_one_pending_per_item_type" not in str(exc.orig):
                raise
            db.expunge(request)
            raise waiting from None
    return request


def _mark_approved(request: ChangeRequest, user: User, remarks: str | None) -> None:
    request.status = RequestStatus.APPROVED
    request.decided_by_id = user.id
    request.decided_at = datetime.now(UTC)
    request.decision_remarks = remarks


# --- status changes ---------------------------------------------------------------


def request_status_change(
    db: Session, item: Item, target: ItemStatus, reason: str, user: User
) -> ChangeRequest:
    """Applied at once when the user may make this change themselves (the
    request is then recorded as approved); otherwise left pending."""
    ensure_mutable(item, viewer=user)
    if target == item.status:
        raise Conflict(f"The item is already {target.value.replace('_', ' ')}")

    needs_admin = target in RESTRICTED_STATUSES or item.status in RESTRICTED_STATUSES
    apply_now = not needs_admin or can_approve_status(user, item, target)
    request = _new_request(
        db,
        item,
        user,
        apply_now=apply_now,
        request_type=RequestType.STATUS_CHANGE,
        target_status=target,
        reason=reason,
    )
    if apply_now:
        _apply_status(db, item, target, reason, user, request)
        _mark_approved(request, user, None)
    return request


# --- transfers ------------------------------------------------------------------------


def request_transfer(
    db: Session,
    item: Item,
    department_id: int,
    location_id: int | None,
    reason: str,
    user: User,
) -> ChangeRequest:
    ensure_mutable(item, viewer=user)
    errors = []
    department = db.get(Department, department_id)
    if department is None or not department.is_active:
        errors.append(field_error("to_department_id", "Department not found"))
    if location_id is not None:
        location = db.get(Location, location_id)
        if location is None or not location.is_active:
            errors.append(field_error("to_location_id", "Location not found"))
    if errors:
        raise ValidationFailed(errors)
    if (department_id, location_id) == (item.department_id, item.location_id):
        raise Conflict("The item is already at that department and location")

    apply_now = not get_settings().transfer_approval_required or can_approve_transfer(user, item)
    request = _new_request(
        db,
        item,
        user,
        apply_now=apply_now,
        request_type=RequestType.TRANSFER,
        to_department_id=department_id,
        to_location_id=location_id,
        reason=reason,
    )
    if apply_now:
        _apply_transfer(db, item, department_id, location_id, reason, user, request)
        _mark_approved(request, user, None)
    return request


# --- decisions -------------------------------------------------------------------------


def _lock(db: Session, request: ChangeRequest) -> None:
    """The item and then the request, locked and read afresh: two people
    deciding (or one deciding while the requester cancels) go one after the
    other, and the second is told it has already been decided. Always the
    item first - the order every other write takes - so no two can deadlock
    (a disposal cancels the item's other requests while holding the item)."""
    db.refresh(request.item, with_for_update=True)
    db.refresh(request, with_for_update=True)


def _check_can_decide(request: ChangeRequest, user: User) -> None:
    item = request.item
    if request.request_type == RequestType.STATUS_CHANGE:
        assert request.target_status is not None
        allowed = can_approve_status(user, item, request.target_status)
    else:
        allowed = can_approve_transfer(user, item)
    if not allowed:
        raise Forbidden("You cannot decide this request: it needs an administrator")
    if request.status != RequestStatus.PENDING:
        raise Conflict(f"This request has already been {request.status.value}")


def approve_request(db: Session, request: ChangeRequest, user: User, remarks: str | None) -> None:
    _lock(db, request)
    _check_can_decide(request, user)
    item = request.item
    ensure_mutable(item, viewer=user)
    if request.request_type == RequestType.STATUS_CHANGE:
        assert request.target_status is not None
        if item.status == request.target_status:
            raise Conflict("The item already has the requested status; reject the request instead")
        _apply_status(db, item, request.target_status, request.reason, user, request)
    else:
        assert request.to_department_id is not None
        # Checked when the request was made; it may have waited weeks since.
        department = db.get(Department, request.to_department_id)
        if department is None or not department.is_active:
            raise Conflict("The department this transfer is to has been closed; reject it instead")
        if request.to_location_id is not None:
            location = db.get(Location, request.to_location_id)
            if location is None or not location.is_active:
                raise Conflict(
                    "The location this transfer is to has been closed; reject it instead"
                )
        _apply_transfer(
            db, item, request.to_department_id, request.to_location_id, request.reason, user,
            request,
        )  # fmt: skip
    _mark_approved(request, user, remarks)


def reject_request(db: Session, request: ChangeRequest, user: User, remarks: str | None) -> None:
    _lock(db, request)
    _check_can_decide(request, user)
    if not remarks:
        raise ValidationFailed([field_error("remarks", "Say why the request is rejected")])
    request.status = RequestStatus.REJECTED
    request.decided_by_id = user.id
    request.decided_at = datetime.now(UTC)
    request.decision_remarks = remarks


def cancel_request(db: Session, request: ChangeRequest, user: User) -> None:
    """The person who made a request can withdraw it while it is pending."""
    _lock(db, request)
    if request.requested_by_id != user.id:
        raise Forbidden("Only the person who made the request can cancel it")
    if request.status != RequestStatus.PENDING:
        raise Conflict(f"This request has already been {request.status.value}")
    request.status = RequestStatus.CANCELLED
    request.decided_at = datetime.now(UTC)


# --- repairs ------------------------------------------------------------------------------


def log_repair(db: Session, item: Item, body: RepairCreate, user: User) -> RepairLog:
    ensure_mutable(item, viewer=user)
    repair = RepairLog(
        item_id=item.id,
        logged_by_id=user.id,
        **body.model_dump(exclude={"set_under_repair", "completed"}),
    )
    _check_vendor_dates(repair)
    if body.completed:
        repair.closed_at = datetime.now(UTC)
        repair.closed_by_id = user.id
    elif body.set_under_repair and item.status != ItemStatus.UNDER_REPAIR:
        if item.status in RESTRICTED_STATUSES:
            raise Conflict(
                f"A {item.status.value} item cannot be moved to under repair without approval"
            )
        repair.previous_status = item.status
        _apply_status(db, item, ItemStatus.UNDER_REPAIR, f"Repair logged: {body.issue}", user)
    db.add(repair)
    return repair


def close_repair(db: Session, repair: RepairLog, body: RepairClose, user: User) -> None:
    """Closes the repair and, if this repair is what put the item under
    repair and no other repair is still open, returns the item to its
    earlier status."""
    item = db.get(Item, repair.item_id)
    assert item is not None
    ensure_mutable(item, viewer=user)
    # Re-read under the item's lock: a close or a removal that finished while
    # this one waited must be seen, not overwritten.
    db.refresh(repair, with_for_update=True)
    if repair.deleted_at is not None or not repair.is_open:
        raise Conflict("This repair is already closed")

    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    _check_vendor_dates(repair, changes)
    for field, value in changes.items():
        setattr(repair, field, value)
    repair.closed_at = datetime.now(UTC)
    repair.closed_by_id = user.id
    from app.services import tickets  # tickets -> lifecycle: import late

    tickets.on_repair_closed(db, repair, user)
    if repair.downtime_days is None:
        repair.downtime_days = max((clock.today() - repair.repair_date).days, 0)

    other_open = _other_open_repairs(db, item, repair)
    if repair.previous_status and item.status == ItemStatus.UNDER_REPAIR and not other_open:
        _apply_status(db, item, repair.previous_status, "Repair completed", user)


def _other_open_repairs(db: Session, item: Item, repair: RepairLog) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(RepairLog)
            .where(
                RepairLog.item_id == item.id,
                RepairLog.id != repair.id,
                RepairLog.closed_at.is_(None),
                RepairLog.deleted_at.is_(None),
            )
        )
        or 0
    )


def _check_vendor_dates(repair: RepairLog, changes: dict | None = None) -> None:
    """Before a (partial) change is applied: the vendor came on or after the
    day it was called, and neither date is in the future. Checked on the
    values the repair would have, so a refused change leaves it untouched."""
    changes = changes or {}

    def value(name: str) -> date | None:
        return changes[name] if name in changes else getattr(repair, name)

    today = clock.today()
    errors = [
        field_error(name, "Cannot be in the future")
        for name in ("vendor_called_on", "vendor_attended_on")
        if (value(name) or today) > today
    ]
    called, attended = value("vendor_called_on"), value("vendor_attended_on")
    if called and attended and attended < called:
        errors.append(field_error("vendor_attended_on", "Cannot be before the day it was called"))
    if errors:
        raise ValidationFailed(errors)


def update_repair(db: Session, repair: RepairLog, body: RepairUpdate, user: User) -> None:
    """The vendor's details of a repair, open or closed (only what was sent)."""
    item = db.get(Item, repair.item_id)
    assert item is not None
    ensure_mutable(item, viewer=user)
    db.refresh(repair, with_for_update=True)  # see close_repair
    if repair.deleted_at is not None:
        raise Conflict("This repair has been removed")
    changes = body.model_dump(exclude_unset=True)
    _check_vendor_dates(repair, changes)
    for field, value in changes.items():
        setattr(repair, field, value)


def delete_repair(db: Session, repair: RepairLog, user: User) -> None:
    """Removes a repair logged by mistake (soft delete). If it is the open
    repair that put the item under repair, the item goes back to its earlier
    status, exactly as when a repair is closed - otherwise nothing would ever
    bring it back."""
    item = db.get(Item, repair.item_id)
    assert item is not None
    ensure_mutable(item, viewer=user)
    db.refresh(repair, with_for_update=True)  # see close_repair
    if repair.deleted_at is not None:
        raise Conflict("This repair has already been removed")
    was_open = repair.is_open
    repair.deleted_at = datetime.now(UTC)
    from app.services import tickets

    tickets.on_repair_removed(db, repair, user)
    if (
        was_open
        and repair.previous_status
        and item.status == ItemStatus.UNDER_REPAIR
        and not _other_open_repairs(db, item, repair)
    ):
        _apply_status(db, item, repair.previous_status, "Repair entry removed", user)


def repair_totals(db: Session, item_id: int) -> tuple[int, int, Decimal]:
    """(all repairs, open repairs, total cost) - always derived, never stored."""
    row = db.execute(
        select(
            func.count(),
            func.count().filter(RepairLog.closed_at.is_(None)),
            func.coalesce(func.sum(RepairLog.cost), 0),
        ).where(RepairLog.item_id == item_id, RepairLog.deleted_at.is_(None))
    ).one()
    return row[0], row[1], Decimal(row[2]).quantize(Decimal("0.01"))
