"""Fault tickets: a problem reported from a scan, followed to the end.

- Every problem report opens a repair and a ticket (`open`). The item's
  department manager and the administrators (`tickets:manage`, a manager for
  their own department only) assign it to someone of that department or an
  administrator, and may cancel it ("not a fault", "reported twice": its
  repair is removed).
- The assignee (or a manager / administrator) moves it to `in_progress` or
  `waiting_vendor`, and resolves it - which closes its repair.
- Ticket and repair stay in step: closing the repair from the item page
  resolves the ticket; removing the repair cancels it (`on_repair_closed`,
  `on_repair_removed`, called by `lifecycle`).
- Everyone who can see it may comment. Every step is a `ticket_events` row.
- Notifications carry no item name (hard rule 2): the assignee hears it was
  assigned; the reporter and the assignee hear it was updated.
"""

from datetime import UTC, datetime

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.permissions import (
    Permission,
    can_view_item,
    department_scope,
    has_permission,
)
from app.models import Item, RepairLog, Ticket, TicketEvent, User
from app.models.enums import NotificationKind, ProblemType, Role, TicketEventKind, TicketStatus
from app.schemas.lifecycle import RepairClose
from app.schemas.tickets import TicketDetail, TicketEventRead, TicketRead
from app.services import lifecycle, notifications
from app.services.custom_fields import field_error
from app.services.downtime import plan_item
from app.services.errors import Conflict, Forbidden, ValidationFailed

CLOSED = (TicketStatus.RESOLVED, TicketStatus.CANCELLED)
LOAD = (
    selectinload(Ticket.item).selectinload(Item.category),
    selectinload(Ticket.item).selectinload(Item.department),
    selectinload(Ticket.item).selectinload(Item.location),
    selectinload(Ticket.reported_by),
    selectinload(Ticket.assignee),
)


def number(ticket_id: int) -> str:
    return f"T-{ticket_id:06d}"


# --- who may do what ---------------------------------------------------------------


def can_manage(user: User, ticket: Ticket) -> bool:
    return has_permission(user, Permission.TICKETS_MANAGE) and can_view_item(user, ticket.item)


def can_see(user: User, ticket: Ticket) -> bool:
    """Another department's ticket does not exist for this user (a 404)."""
    if not can_view_item(user, ticket.item):
        return False
    return can_manage(user, ticket) or user.id in (ticket.reported_by_id, ticket.assignee_id)


def can_work(user: User, ticket: Ticket) -> bool:
    return can_manage(user, ticket) or user.id == ticket.assignee_id


def assignable(db: Session, ticket: Ticket) -> list[User]:
    """Active people of the item's department, and the administrators."""
    return list(
        db.scalars(
            select(User)
            .where(
                User.is_active,
                or_(User.role == Role.ADMIN, User.department_id == ticket.item.department_id),
            )
            .order_by(User.full_name)
        )
    )


# --- reading -----------------------------------------------------------------------


def read(ticket: Ticket) -> TicketRead:
    return TicketRead(
        id=ticket.id,
        number=number(ticket.id),
        status=ticket.status,
        item=plan_item(ticket.item),
        problem_type=ticket.problem_type,
        note=ticket.note,
        photo_id=ticket.photo_id,
        repair_id=ticket.repair_log_id,
        reported_by=ticket.reported_by,  # type: ignore[arg-type]
        assignee=ticket.assignee,  # type: ignore[arg-type]
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        closed_at=ticket.closed_at,
    )


def detail(db: Session, ticket: Ticket, user: User) -> TicketDetail:
    events = db.scalars(
        select(TicketEvent)
        .where(TicketEvent.ticket_id == ticket.id)
        .options(selectinload(TicketEvent.actor), selectinload(TicketEvent.assignee))
        .order_by(TicketEvent.id)
    )
    return TicketDetail(
        **read(ticket).model_dump(),
        events=[TicketEventRead.model_validate(event) for event in events],
        can_manage=can_manage(user, ticket),
        can_work=can_work(user, ticket),
    )


def load(db: Session, ticket_id: int, user: User, *, lock: bool = False) -> Ticket | None:
    """`lock`: for a change. The item's row is locked first, then the ticket's -
    the order closing or removing a repair takes (item, repair, then the
    ticket in `_for_repair`). Locking the ticket first deadlocked against it."""
    query = select(Ticket).where(Ticket.id == ticket_id).options(*LOAD)
    if lock:
        item_id = db.scalar(select(Ticket.item_id).where(Ticket.id == ticket_id))
        if item_id is None:
            return None
        db.execute(select(Item.id).where(Item.id == item_id).with_for_update())
        query = query.with_for_update(of=Ticket).execution_options(populate_existing=True)
    ticket = db.scalar(query)
    if ticket is None or ticket.item.deleted_at is not None or not can_see(user, ticket):
        return None
    return ticket


def query(user: User, view: str, status: str | None) -> Select[tuple[Ticket]]:
    """`view`: reported (by me), assigned (to me), queue (what I manage)."""
    stmt = select(Ticket).join(Item, Item.id == Ticket.item_id).where(Item.deleted_at.is_(None))
    scope = department_scope(user)
    if scope is not None:
        stmt = stmt.where(Item.department_id == scope)
    if view == "reported":
        stmt = stmt.where(Ticket.reported_by_id == user.id)
    elif view == "assigned":
        stmt = stmt.where(Ticket.assignee_id == user.id)
    elif not has_permission(user, Permission.TICKETS_MANAGE):
        raise Forbidden("Only a manager or an administrator sees the queue")
    if status == "active":
        stmt = stmt.where(Ticket.status.not_in(CLOSED))
    elif status == "closed":
        stmt = stmt.where(Ticket.status.in_(CLOSED))
    elif status:
        stmt = stmt.where(Ticket.status == TicketStatus(status))
    return stmt


def page(
    db: Session, user: User, view: str, status: str | None, limit: int, offset: int
) -> tuple[list[TicketRead], int]:
    stmt = query(user, view, status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.options(*LOAD).order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(limit).offset(offset)
    )  # fmt: skip
    return [read(ticket) for ticket in rows], total


def summary(db: Session, user: User) -> tuple[int, int]:
    unassigned = 0
    if has_permission(user, Permission.TICKETS_MANAGE):
        unassigned = (
            db.scalar(
                select(func.count()).select_from(
                    query(user, "queue", TicketStatus.OPEN.value).subquery()
                )
            )
            or 0
        )
    mine = (
        db.scalar(select(func.count()).select_from(query(user, "assigned", "active").subquery()))
        or 0
    )
    return unassigned, mine


# --- changes -----------------------------------------------------------------------


def _event(
    db: Session,
    ticket: Ticket,
    user: User,
    kind: TicketEventKind,
    *,
    status: TicketStatus | None = None,
    assignee_id: int | None = None,
    text: str | None = None,
) -> None:
    db.add(
        TicketEvent(
            ticket_id=ticket.id, kind=kind, status=status, assignee_id=assignee_id,
            text=text, actor_id=user.id,
        )
    )  # fmt: skip


def _open(ticket: Ticket) -> None:
    if ticket.status in CLOSED:
        raise Conflict(f"This ticket is {ticket.status.value}")


def create_for(
    db: Session,
    user: User,
    *,
    item: Item,
    repair: RepairLog,
    problem_type: ProblemType,
    note: str | None,
    photo_id: int | None,
) -> Ticket:
    """From `scan.report_problem`, in its transaction."""
    ticket = Ticket(
        item_id=item.id,
        repair=repair,
        repair_log_id=repair.id,
        problem_type=problem_type,
        note=note,
        photo_id=photo_id,
        status=TicketStatus.OPEN,
        reported_by_id=user.id,
    )
    db.add(ticket)
    db.flush()
    _event(db, ticket, user, TicketEventKind.CREATED, status=TicketStatus.OPEN)
    return ticket


def assign(db: Session, ticket: Ticket, user: User, assignee_id: int) -> User:
    if not can_manage(user, ticket):
        raise Forbidden("Only the department's manager or an administrator assigns tickets")
    _open(ticket)
    assignee = next((u for u in assignable(db, ticket) if u.id == assignee_id), None)
    if assignee is None:
        raise ValidationFailed(
            [field_error("assignee_id", "Not an active user of the item's department")]
        )
    ticket.assignee = assignee  # the relationship, not only the id: read back at once
    if ticket.status == TicketStatus.OPEN:
        ticket.status = TicketStatus.ASSIGNED
    _event(db, ticket, user, TicketEventKind.ASSIGNED, status=ticket.status,
           assignee_id=assignee.id)  # fmt: skip
    return assignee


def change_status(db: Session, ticket: Ticket, user: User, status: str, note: str | None) -> None:
    if not can_work(user, ticket):
        raise Forbidden("Only the person it is assigned to, or a manager, updates this ticket")
    _open(ticket)
    ticket.status = TicketStatus(status)
    _event(db, ticket, user, TicketEventKind.STATUS, status=ticket.status, text=note)


def resolve(
    db: Session,
    ticket: Ticket,
    user: User,
    *,
    action_taken: str | None,
    cost: object,
    note: str | None,
) -> None:
    """Resolved first, then the repair closed - so the repair's own hook sees
    a ticket already resolved and does nothing more."""
    if not can_work(user, ticket):
        raise Forbidden("Only the person it is assigned to, or a manager, resolves this ticket")
    _open(ticket)
    ticket.status = TicketStatus.RESOLVED
    ticket.closed_at = datetime.now(UTC)
    _event(db, ticket, user, TicketEventKind.RESOLVED, status=ticket.status, text=note)
    repair = db.get(RepairLog, ticket.repair_log_id)
    if repair is not None and repair.deleted_at is None and repair.is_open:
        lifecycle.close_repair(
            db,
            repair,
            RepairClose(action_taken=action_taken, cost=cost),
            user,  # type: ignore[arg-type]
        )


def cancel(db: Session, ticket: Ticket, user: User, reason: str) -> None:
    if not can_manage(user, ticket):
        raise Forbidden("Only the department's manager or an administrator cancels tickets")
    _open(ticket)
    ticket.status = TicketStatus.CANCELLED
    ticket.closed_at = datetime.now(UTC)
    _event(db, ticket, user, TicketEventKind.CANCELLED, status=ticket.status, text=reason)
    repair = db.get(RepairLog, ticket.repair_log_id)
    if repair is not None and repair.deleted_at is None:
        lifecycle.delete_repair(db, repair, user)


def comment(db: Session, ticket: Ticket, user: User, text: str) -> None:
    _event(db, ticket, user, TicketEventKind.COMMENT, text=text)
    ticket.updated_at = datetime.now(UTC)


# --- kept in step with the repair (called by lifecycle) --------------------------------


def _for_repair(db: Session, repair: RepairLog) -> Ticket | None:
    return db.scalar(select(Ticket).where(Ticket.repair_log_id == repair.id).with_for_update())


def on_repair_closed(db: Session, repair: RepairLog, user: User) -> None:
    ticket = _for_repair(db, repair)
    if ticket is None or ticket.status in CLOSED:
        return
    ticket.status = TicketStatus.RESOLVED
    ticket.closed_at = datetime.now(UTC)
    _event(db, ticket, user, TicketEventKind.RESOLVED, status=ticket.status,
           text="The repair was closed")  # fmt: skip


def on_repair_removed(db: Session, repair: RepairLog, user: User) -> None:
    ticket = _for_repair(db, repair)
    if ticket is None or ticket.status in CLOSED:
        return
    ticket.status = TicketStatus.CANCELLED
    ticket.closed_at = datetime.now(UTC)
    _event(db, ticket, user, TicketEventKind.CANCELLED, status=ticket.status,
           text="The repair entry was removed")  # fmt: skip


def on_item_disposed(db: Session, repair: RepairLog, user: User) -> None:
    """The item was disposed with this repair open: the fault was not fixed,
    so the ticket is cancelled, not resolved."""
    ticket = _for_repair(db, repair)
    if ticket is None or ticket.status in CLOSED:
        return
    ticket.status = TicketStatus.CANCELLED
    ticket.closed_at = datetime.now(UTC)
    _event(db, ticket, user, TicketEventKind.CANCELLED, status=ticket.status,
           text="The item was disposed")  # fmt: skip


# --- telling people (after the commit) --------------------------------------------------


def notify_assigned(db: Session, ticket: Ticket, assignee: User, actor: User) -> None:
    if assignee.id != actor.id:
        notifications.send(
            db, [assignee.id], kind=NotificationKind.TICKET, title="Fault ticket",
            body="A fault ticket was assigned to you.", url=f"/tickets/{ticket.id}",
        )  # fmt: skip


def notify_updated(db: Session, ticket: Ticket, actor: User) -> None:
    people = {ticket.reported_by_id, ticket.assignee_id} - {actor.id, None}
    if people:
        notifications.send(
            db, people, kind=NotificationKind.TICKET, title="Fault ticket",  # type: ignore[arg-type]
            body="A fault ticket you follow was updated.", url=f"/tickets/{ticket.id}",
        )  # fmt: skip
