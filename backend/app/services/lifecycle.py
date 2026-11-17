"""Item lifecycle: repairs, status changes, transfers and their approvals.

The only code allowed to change items.status / department_id / location_id
after registration. Every change writes its history row here, in the same
transaction. Callers commit.
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.permissions import can_approve_status, can_approve_transfer
from app.models import (
    ChangeRequest,
    Department,
    Item,
    Location,
    RepairLog,
    StatusHistory,
    Transfer,
    User,
)
from app.models.enums import ItemStatus, RequestStatus, RequestType
from app.schemas.lifecycle import RepairClose, RepairCreate
from app.services.custom_fields import field_error
from app.services.errors import Conflict, Forbidden, ValidationFailed

# Entering or leaving these needs an administrator.
RESTRICTED_STATUSES = {ItemStatus.CONDEMNED, ItemStatus.DISPOSED}


def ensure_mutable(item: Item) -> None:
    """Deleted and disposed items are read-only, for everyone."""
    if item.deleted_at is not None:
        raise Conflict("This item has been deleted")
    if item.status == ItemStatus.DISPOSED:
        raise Conflict("This item has been disposed and is read-only")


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
        others = db.scalars(
            select(ChangeRequest).where(
                ChangeRequest.item_id == item.id, ChangeRequest.status == RequestStatus.PENDING
            )
        )
        for other in others:
            if other is not request:
                other.status = RequestStatus.CANCELLED
                other.decided_at = datetime.now(UTC)
                other.decision_remarks = "Cancelled automatically: the item was disposed"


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
    if not apply_now:
        already_pending = db.scalar(
            select(ChangeRequest.id).where(
                ChangeRequest.item_id == item.id,
                ChangeRequest.request_type == request_type,
                ChangeRequest.status == RequestStatus.PENDING,
            )
        )
        if already_pending:
            kind = "status change" if request_type == RequestType.STATUS_CHANGE else "transfer"
            raise Conflict(f"A {kind} request for this item is already waiting for approval")
    request = ChangeRequest(
        item_id=item.id,
        requested_by_id=user.id,
        from_status=item.status,
        from_department_id=item.department_id,
        from_location_id=item.location_id,
        **values,
    )
    db.add(request)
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
    ensure_mutable(item)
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
    ensure_mutable(item)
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
    _check_can_decide(request, user)
    item = request.item
    ensure_mutable(item)
    if request.request_type == RequestType.STATUS_CHANGE:
        assert request.target_status is not None
        if item.status == request.target_status:
            raise Conflict("The item already has the requested status; reject the request instead")
        _apply_status(db, item, request.target_status, request.reason, user, request)
    else:
        assert request.to_department_id is not None
        _apply_transfer(
            db, item, request.to_department_id, request.to_location_id, request.reason, user,
            request,
        )  # fmt: skip
    _mark_approved(request, user, remarks)


def reject_request(db: Session, request: ChangeRequest, user: User, remarks: str | None) -> None:
    _check_can_decide(request, user)
    if not remarks:
        raise ValidationFailed([field_error("remarks", "Say why the request is rejected")])
    request.status = RequestStatus.REJECTED
    request.decided_by_id = user.id
    request.decided_at = datetime.now(UTC)
    request.decision_remarks = remarks


def cancel_request(db: Session, request: ChangeRequest, user: User) -> None:
    """The person who made a request can withdraw it while it is pending."""
    if request.requested_by_id != user.id:
        raise Forbidden("Only the person who made the request can cancel it")
    if request.status != RequestStatus.PENDING:
        raise Conflict(f"This request has already been {request.status.value}")
    request.status = RequestStatus.CANCELLED
    request.decided_at = datetime.now(UTC)


# --- repairs ------------------------------------------------------------------------------


def log_repair(db: Session, item: Item, body: RepairCreate, user: User) -> RepairLog:
    ensure_mutable(item)
    repair = RepairLog(
        item_id=item.id,
        logged_by_id=user.id,
        **body.model_dump(exclude={"set_under_repair", "completed"}),
    )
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
    if repair.deleted_at is not None or not repair.is_open:
        raise Conflict("This repair is already closed")
    item = db.get(Item, repair.item_id)
    assert item is not None
    ensure_mutable(item)

    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(repair, field, value)
    repair.closed_at = datetime.now(UTC)
    repair.closed_by_id = user.id
    if repair.downtime_days is None:
        repair.downtime_days = max((clock.today() - repair.repair_date).days, 0)

    other_open = db.scalar(
        select(func.count())
        .select_from(RepairLog)
        .where(
            RepairLog.item_id == item.id,
            RepairLog.id != repair.id,
            RepairLog.closed_at.is_(None),
            RepairLog.deleted_at.is_(None),
        )
    )
    if repair.previous_status and item.status == ItemStatus.UNDER_REPAIR and not other_open:
        _apply_status(db, item, repair.previous_status, "Repair completed", user)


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
