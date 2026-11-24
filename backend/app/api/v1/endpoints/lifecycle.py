"""Repairs, status changes, transfers, approvals and the item timelines."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission, can_view_item, department_scope, has_permission
from app.models import AuditLog, ChangeRequest, Item, RepairLog, StatusHistory, Transfer, User
from app.models.enums import AuditAction, RequestStatus, RequestType
from app.schemas.common import Page
from app.schemas.lifecycle import (
    AuditChange,
    AuditEntryRead,
    ChangeRequestRead,
    Decision,
    RepairClose,
    RepairCreate,
    RepairRead,
    RepairUpdate,
    StatusChangeCreate,
    StatusHistoryRead,
    TransferCreate,
    TransferRead,
)
from app.services import items as item_service
from app.services import lifecycle

router = APIRouter()

Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]
TIMELINE_LIMIT = 200


def _item(db: Session, item_id: int, user: User) -> Item:
    item = item_service.get_item(
        db, item_id, include_deleted=has_permission(user, Permission.ITEMS_DELETE)
    )
    if item is None or not can_view_item(user, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    return item


def _repair(db: Session, repair_id: int, user: User) -> RepairLog:
    repair = db.get(RepairLog, repair_id)
    item = db.get(Item, repair.item_id) if repair is not None else None
    if (
        repair is None
        or repair.deleted_at is not None
        or item is None
        or not can_view_item(user, item)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Repair not found")
    return repair


def _request(db: Session, request_id: int, user: User) -> ChangeRequest:
    """A request is visible to whoever made it, and to approvers for items
    they may see (a manager: their own department's; an administrator: all)."""
    request = db.get(ChangeRequest, request_id)
    # Only while the item is still one this user may see (hard rule 8): once
    # it belongs to another department, so does its paperwork.
    # A deleted item is for administrators only, and so is its paperwork.
    visible = (
        request is not None
        and can_view_item(user, request.item)
        and (request.item.deleted_at is None or department_scope(user) is None)
    )
    mine = visible and request is not None and request.requested_by_id == user.id
    for_me_to_decide = visible and _is_approver(user)
    if request is None or not (mine or for_me_to_decide):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Request not found")
    return request


def _is_approver(user: User) -> bool:
    return has_permission(user, Permission.STATUS_APPROVE) or has_permission(
        user, Permission.TRANSFERS_APPROVE
    )


# --- repairs ----------------------------------------------------------------------------


@router.get("/items/{item_id}/repairs", tags=["repairs"], summary="Repair history of an item")
def list_item_repairs(item_id: int, user: Viewer, db: DbSession) -> list[RepairRead]:
    """Newest first."""
    _item(db, item_id, user)
    return db.scalars(
        select(RepairLog)
        .where(RepairLog.item_id == item_id, RepairLog.deleted_at.is_(None))
        .order_by(RepairLog.repair_date.desc(), RepairLog.id.desc())
        .limit(TIMELINE_LIMIT)
    ).all()


@router.post(
    "/items/{item_id}/repairs",
    tags=["repairs"],
    status_code=status.HTTP_201_CREATED,
    summary="Log a repair",
)
def log_repair(
    item_id: int,
    body: RepairCreate,
    user: Annotated[User, Depends(require(Permission.REPAIRS_LOG))],
    db: DbSession,
) -> RepairRead:
    """With `set_under_repair` the item also moves to `under_repair` and
    returns to its earlier status when the repair is closed. With `completed`
    the repair is recorded as already finished."""
    item = _item(db, item_id, user)
    repair = run_service(lambda: lifecycle.log_repair(db, item, body, user))
    db.commit()
    db.refresh(repair)  # database-formatted values (e.g. cost to 2 decimals)
    return repair


@router.post("/repairs/{repair_id}/close", tags=["repairs"], summary="Close a repair")
def close_repair(
    repair_id: int,
    body: RepairClose,
    user: Annotated[User, Depends(require(Permission.REPAIRS_LOG))],
    db: DbSession,
) -> RepairRead:
    """Marks the work done. If logging this repair put the item under repair,
    the item goes back to its earlier status (unless another repair is still
    open). `downtime_days` defaults to the days since the repair date."""
    repair = _repair(db, repair_id, user)
    run_service(lambda: lifecycle.close_repair(db, repair, body, user))
    db.commit()
    db.refresh(repair)  # database-formatted values (e.g. cost to 2 decimals)
    return repair


@router.patch("/repairs/{repair_id}", tags=["repairs"], summary="Update a repair's vendor details")
def update_repair(
    repair_id: int,
    body: RepairUpdate,
    user: Annotated[User, Depends(require(Permission.REPAIRS_LOG))],
    db: DbSession,
) -> RepairRead:
    """The vendor responsible and the days it was called and came - the
    downtime report's turnaround. Open or closed repairs; only the fields
    sent change (null clears one). Not on a disposed or deleted item (409)."""
    repair = _repair(db, repair_id, user)
    run_service(lambda: lifecycle.update_repair(db, repair, body, user))
    db.commit()
    db.refresh(repair)
    return repair


@router.delete(
    "/repairs/{repair_id}",
    tags=["repairs"],
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a repair entry (soft delete)",
)
def delete_repair(
    repair_id: int,
    user: Annotated[User, Depends(require(Permission.ITEMS_DELETE))],
    db: DbSession,
) -> None:
    """For entries logged by mistake. The row is kept; it stops counting
    towards the item's repair count and cost. Removing the open repair that
    put the item under repair returns the item to its earlier status. Not
    possible on a disposed item (409)."""
    repair = _repair(db, repair_id, user)
    run_service(lambda: lifecycle.delete_repair(db, repair, user))
    db.commit()


# --- status changes and transfers -----------------------------------------------------------


@router.post(
    "/items/{item_id}/status-changes", tags=["lifecycle"], summary="Change an item's status"
)
def change_item_status(
    item_id: int,
    body: StatusChangeCreate,
    user: Annotated[User, Depends(require(Permission.STATUS_REQUEST))],
    db: DbSession,
) -> ChangeRequestRead:
    """Check `status` in the response:

    - `approved` - done. Moves between `in_use`, `in_store` and `under_repair`
      are applied immediately, as is anything an administrator does.
    - `pending` - `condemned` and `disposed` (and bringing a condemned item
      back) need an administrator; the item is unchanged until they approve.

    A disposed item is read-only: nothing about it can be changed afterwards."""
    item = _item(db, item_id, user)
    request = run_service(
        lambda: lifecycle.request_status_change(db, item, body.status, body.reason, user)
    )
    db.commit()
    return request


@router.post(
    "/items/{item_id}/transfers",
    tags=["lifecycle"],
    summary="Transfer an item to another department or location",
)
def transfer_item(
    item_id: int,
    body: TransferCreate,
    user: Annotated[User, Depends(require(Permission.TRANSFERS_REQUEST))],
    db: DbSession,
) -> ChangeRequestRead:
    """Check `status` in the response: `approved` means the item has moved;
    `pending` means it waits for an administrator. Whether staff transfers
    need approval is a server setting (`TRANSFER_APPROVAL_REQUIRED`)."""
    item = _item(db, item_id, user)
    request = run_service(
        lambda: lifecycle.request_transfer(
            db, item, body.to_department_id, body.to_location_id, body.reason, user
        )
    )
    db.commit()
    return request


@router.get(
    "/change-requests", tags=["lifecycle"], summary="List status-change and transfer requests"
)
def list_change_requests(
    user: Viewer,
    db: DbSession,
    status: Annotated[RequestStatus | None, Query()] = None,
    request_type: RequestType | None = None,
    item_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ChangeRequestRead]:
    """Administrators see every request (`status=pending` is the approvals
    queue, oldest first). A department manager sees the requests for their
    department's items. Staff see only the requests they made."""
    query = select(ChangeRequest)
    scope = department_scope(user)
    if scope is not None:
        # Only requests for items this user may see today (hard rule 8).
        query = query.where(
            ChangeRequest.item_id.in_(
                select(Item.id).where(Item.department_id == scope, Item.deleted_at.is_(None))
            )
        )
    if not _is_approver(user):
        query = query.where(ChangeRequest.requested_by_id == user.id)
    if status is not None:
        query = query.where(ChangeRequest.status == status)
    if request_type is not None:
        query = query.where(ChangeRequest.request_type == request_type)
    if item_id is not None:
        query = query.where(ChangeRequest.item_id == item_id)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    # The queue is worked oldest first; history reads newest first.
    order = ChangeRequest.id.asc() if status == RequestStatus.PENDING else ChangeRequest.id.desc()
    requests = db.scalars(
        query.options(
            # Everything ChangeRequestRead shows, in a handful of queries
            # instead of several per row.
            selectinload(ChangeRequest.item),
            selectinload(ChangeRequest.requested_by),
            selectinload(ChangeRequest.decided_by),
            selectinload(ChangeRequest.from_department),
            selectinload(ChangeRequest.to_department),
            selectinload(ChangeRequest.from_location),
            selectinload(ChangeRequest.to_location),
        )
        .order_by(order)
        .limit(limit)
        .offset(offset)
    ).all()
    return Page(items=requests, total=total, limit=limit, offset=offset)


@router.post(
    "/change-requests/{request_id}/approve", tags=["lifecycle"], summary="Approve a request"
)
def approve_change_request(
    request_id: int, body: Decision, user: Viewer, db: DbSession
) -> ChangeRequestRead:
    """Applies the change to the item and records it in its history."""
    request = _request(db, request_id, user)
    run_service(lambda: lifecycle.approve_request(db, request, user, body.remarks))
    db.commit()
    return request


@router.post("/change-requests/{request_id}/reject", tags=["lifecycle"], summary="Reject a request")
def reject_change_request(
    request_id: int, body: Decision, user: Viewer, db: DbSession
) -> ChangeRequestRead:
    """`remarks` is required. The item is not changed."""
    request = _request(db, request_id, user)
    run_service(lambda: lifecycle.reject_request(db, request, user, body.remarks))
    db.commit()
    return request


@router.post(
    "/change-requests/{request_id}/cancel", tags=["lifecycle"], summary="Withdraw your own request"
)
def cancel_change_request(request_id: int, user: Viewer, db: DbSession) -> ChangeRequestRead:
    request = _request(db, request_id, user)
    run_service(lambda: lifecycle.cancel_request(db, request, user))
    db.commit()
    return request


# --- timelines -----------------------------------------------------------------------------


def _requester(row: Transfer | StatusHistory) -> User | None:
    """Who asked, when it was not the person who carried the change out."""
    request = row.change_request
    actor_id = row.transferred_by_id if isinstance(row, Transfer) else row.changed_by_id
    return request.requested_by if request and request.requested_by_id != actor_id else None


@router.get("/items/{item_id}/transfers", tags=["lifecycle"], summary="Transfer history of an item")
def list_item_transfers(item_id: int, user: Viewer, db: DbSession) -> list[TransferRead]:
    """Completed moves, newest first."""
    _item(db, item_id, user)
    rows = db.scalars(
        select(Transfer)
        .where(Transfer.item_id == item_id)
        .options(selectinload(Transfer.change_request))
        .order_by(Transfer.id.desc())
        .limit(TIMELINE_LIMIT)
    ).all()
    return [
        TransferRead.model_validate(
            {
                **{f: getattr(row, f) for f in TransferRead.model_fields if f != "requested_by"},
                "requested_by": _requester(row),
            }
        )
        for row in rows
    ]


@router.get(
    "/items/{item_id}/status-history", tags=["lifecycle"], summary="Status history of an item"
)
def list_item_status_history(item_id: int, user: Viewer, db: DbSession) -> list[StatusHistoryRead]:
    """Newest first. The entry with `old_status: null` is the registration."""
    _item(db, item_id, user)
    rows = db.scalars(
        select(StatusHistory)
        .where(StatusHistory.item_id == item_id)
        .options(selectinload(StatusHistory.change_request))
        .order_by(StatusHistory.id.desc())
        .limit(TIMELINE_LIMIT)
    ).all()
    return [
        StatusHistoryRead.model_validate(
            {
                **{
                    f: getattr(row, f)
                    for f in StatusHistoryRead.model_fields
                    if f != "requested_by"
                },
                "requested_by": _requester(row),
            }
        )
        for row in rows
    ]


@router.get("/items/{item_id}/audit", tags=["lifecycle"], summary="Audit trail of an item record")
def list_item_audit(
    item_id: int,
    user: Annotated[User, Depends(require(Permission.AUDIT_VIEW))],
    db: DbSession,
) -> list[AuditEntryRead]:
    """Every create / update / delete of the item record itself, newest first,
    with the fields that changed. Administrators only."""
    _item(db, item_id, user)
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.entity_type == "items", AuditLog.entity_id == item_id)
        .order_by(AuditLog.id.desc())
        .limit(TIMELINE_LIMIT)
    ).all()
    users = {
        u.id: u
        for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))
    }
    entries = []
    for row in rows:
        before, after = row.before or {}, row.after or {}
        # A create lists every value; hide the bookkeeping ones.
        fields = sorted(set(before) | set(after))
        if row.action == AuditAction.CREATE:
            fields = [f for f in fields if f not in ("id", "created_at", "updated_at")]
        entries.append(
            AuditEntryRead(
                id=row.id,
                action=row.action,
                user=users.get(row.user_id) if row.user_id else None,
                created_at=row.created_at,
                changes=[
                    AuditChange(field=f, before=before.get(f), after=after.get(f)) for f in fields
                ],
            )
        )
    return entries
