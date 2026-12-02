"""Fault tickets (the owner, 2026-11-24): a problem reported from a scan
becomes a ticket the item's department manager and the administrators
assign and follow to the end. The ticket and its repair stay in step:
resolving the ticket closes the repair, closing the repair resolves it."""

from datetime import datetime

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, intpk
from app.models.enums import ProblemType, TicketEventKind, TicketStatus, str_enum
from app.models.item import Item, ItemPhoto, RepairLog
from app.models.user import User


class Ticket(TimestampMixin, Base):
    """One reported problem (from the Scan screen) and its repair. What was
    chosen on screen - problem type, note, photo - is kept here as reported."""

    __tablename__ = "tickets"
    __table_args__ = (Index("ix_tickets_status_created_at", "status", "created_at"),)

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    problem_type: Mapped[ProblemType] = mapped_column(str_enum(ProblemType, "problem_type"))
    note: Mapped[str | None]
    photo_id: Mapped[int | None] = mapped_column(ForeignKey("item_photos.id"), index=True)
    repair_log_id: Mapped[int] = mapped_column(ForeignKey("repair_logs.id"), unique=True)
    status: Mapped[TicketStatus] = mapped_column(str_enum(TicketStatus, "status"))
    reported_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    closed_at: Mapped[datetime | None]

    item: Mapped[Item] = relationship()
    photo: Mapped[ItemPhoto | None] = relationship()
    repair: Mapped[RepairLog] = relationship()
    reported_by: Mapped[User] = relationship(foreign_keys=[reported_by_id])
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])
    events: Mapped[list["TicketEvent"]] = relationship(
        back_populates="ticket", order_by="TicketEvent.id"
    )


class TicketEvent(CreatedAtMixin, Base):
    """Append-only: everything that happened to a ticket, in order."""

    __tablename__ = "ticket_events"

    id: Mapped[intpk]
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    kind: Mapped[TicketEventKind] = mapped_column(str_enum(TicketEventKind, "kind"))
    # The status it moved to (status changes, resolve, cancel).
    status: Mapped[TicketStatus | None] = mapped_column(str_enum(TicketStatus, "status"))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    text: Mapped[str | None]
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)

    ticket: Mapped[Ticket] = relationship(back_populates="events")
    actor: Mapped[User] = relationship(foreign_keys=[actor_id])
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])
