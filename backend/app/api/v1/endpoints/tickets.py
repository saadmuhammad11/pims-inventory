"""Fault tickets: problems reported from a scan, assigned and followed to
the end. See services/tickets.py for who may do what."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission, has_permission
from app.models import Ticket, User
from app.schemas.common import Page, PersonBrief
from app.schemas.tickets import (
    TicketAssign,
    TicketCancel,
    TicketComment,
    TicketDetail,
    TicketRead,
    TicketResolve,
    TicketStatusChange,
    TicketSummary,
)
from app.services import tickets as service

router = APIRouter(tags=["tickets"])

Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]


def _ticket(db: Session, ticket_id: int, user: User, *, lock: bool = False) -> Ticket:
    ticket = service.load(db, ticket_id, user, lock=lock)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket


@router.get("/tickets", summary="List fault tickets")
def list_tickets(
    user: Viewer,
    db: DbSession,
    view: Annotated[
        Literal["reported", "assigned", "queue"] | None,
        Query(
            description="reported = by me; assigned = to me; queue = all I manage "
            "(default: queue for managers and administrators, else reported)"
        ),
    ] = None,
    status_: Annotated[
        str | None,
        Query(
            alias="status",
            pattern="^(active|closed|open|assigned|in_progress|waiting_vendor|resolved|cancelled)$",
            description="active = not closed",
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[TicketRead]:
    """Newest first. Managers see their own department's tickets; staff
    the ones they reported or were assigned."""
    chosen = view or ("queue" if has_permission(user, Permission.TICKETS_MANAGE) else "reported")
    rows, total = run_service(lambda: service.page(db, user, chosen, status_, limit, offset))
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.get("/tickets/summary", summary="Tickets waiting for this user")
def get_ticket_summary(user: Viewer, db: DbSession) -> TicketSummary:
    """For a badge: tickets not yet assigned (managers, administrators) and
    tickets assigned to this user that are not closed."""
    unassigned, mine = service.summary(db, user)
    return TicketSummary(unassigned=unassigned, assigned_to_me=mine)


@router.get("/tickets/{ticket_id}", summary="A fault ticket and its history")
def get_ticket(ticket_id: int, user: Viewer, db: DbSession) -> TicketDetail:
    return service.detail(db, _ticket(db, ticket_id, user), user)


@router.get("/tickets/{ticket_id}/assignees", summary="Who a ticket can be assigned to")
def list_ticket_assignees(ticket_id: int, user: Viewer, db: DbSession) -> list[PersonBrief]:
    """Active people of the item's department, and the administrators."""
    ticket = _ticket(db, ticket_id, user)
    if not service.can_manage(user, ticket):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only a manager assigns tickets")
    return service.assignable(db, ticket)  # type: ignore[return-value]


@router.post("/tickets/{ticket_id}/assign", summary="Assign a fault ticket")
def assign_ticket(ticket_id: int, body: TicketAssign, user: Viewer, db: DbSession) -> TicketDetail:
    """The department's manager or an administrator. The assignee is told."""
    ticket = _ticket(db, ticket_id, user, lock=True)
    assignee = run_service(lambda: service.assign(db, ticket, user, body.assignee_id))
    db.commit()
    service.notify_assigned(db, ticket, assignee, user)
    return service.detail(db, ticket, user)


@router.post("/tickets/{ticket_id}/status", summary="Mark a ticket in progress or waiting")
def change_ticket_status(
    ticket_id: int, body: TicketStatusChange, user: Viewer, db: DbSession
) -> TicketDetail:
    """The assignee, the manager or an administrator."""
    ticket = _ticket(db, ticket_id, user, lock=True)
    run_service(lambda: service.change_status(db, ticket, user, body.status, body.note))
    db.commit()
    service.notify_updated(db, ticket, user)
    return service.detail(db, ticket, user)


@router.post("/tickets/{ticket_id}/resolve", summary="Resolve a fault ticket")
def resolve_ticket(
    ticket_id: int,
    body: TicketResolve,
    user: Annotated[User, Depends(require(Permission.REPAIRS_LOG))],
    db: DbSession,
) -> TicketDetail:
    """Fixed: the ticket is resolved and its repair closed (with what was
    done and the cost, if given)."""
    ticket = _ticket(db, ticket_id, user, lock=True)
    run_service(
        lambda: service.resolve(
            db, ticket, user, action_taken=body.action_taken, cost=body.cost, note=body.note
        )
    )
    db.commit()
    service.notify_updated(db, ticket, user)
    return service.detail(db, ticket, user)


@router.post("/tickets/{ticket_id}/cancel", summary="Cancel a fault ticket")
def cancel_ticket(ticket_id: int, body: TicketCancel, user: Viewer, db: DbSession) -> TicketDetail:
    """Not a fault, or reported twice: the manager or an administrator, with
    a reason. Its repair entry is removed (kept, no longer counted)."""
    ticket = _ticket(db, ticket_id, user, lock=True)
    run_service(lambda: service.cancel(db, ticket, user, body.reason))
    db.commit()
    service.notify_updated(db, ticket, user)
    return service.detail(db, ticket, user)


@router.post("/tickets/{ticket_id}/comments", summary="Comment on a fault ticket")
def comment_on_ticket(
    ticket_id: int, body: TicketComment, user: Viewer, db: DbSession
) -> TicketDetail:
    """Anyone who can see the ticket (the reporter, the assignee, the
    manager, administrators)."""
    ticket = _ticket(db, ticket_id, user)
    service.comment(db, ticket, user, body.text)
    db.commit()
    service.notify_updated(db, ticket, user)
    return service.detail(db, ticket, user)
