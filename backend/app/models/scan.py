"""Scanning an item's sticker: "this item is here", problem reports, and the
physical verification (stock-take) of a location. Rules are in
app.services.scan; every row here is audited."""

from datetime import datetime

from sqlalchemy import ForeignKey, Index, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, intpk
from app.models.enums import ProblemType, VerificationOutcome, VerificationStatus, str_enum
from app.models.item import Item, ItemPhoto, RepairLog
from app.models.org import Department, Location
from app.models.user import User


class ItemSighting(CreatedAtMixin, Base):
    """Somebody stood beside the item and said "this item is here". Append-only.
    It records where the item was seen; it never moves the item (a transfer does)."""

    __tablename__ = "item_sightings"
    __table_args__ = (Index("ix_item_sightings_item_id_created_at", "item_id", "created_at"),)

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    # Was it where the inventory says it is, at that moment?
    matches_registered: Mapped[bool]
    seen_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    location: Mapped[Location] = relationship()


class ProblemReport(CreatedAtMixin, Base):
    """A problem reported from the Scan screen. It opens a repair (the "repair
    request" the department and the administration see) and keeps what was
    chosen on screen. Append-only."""

    __tablename__ = "problem_reports"

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    problem_type: Mapped[ProblemType] = mapped_column(str_enum(ProblemType, "problem_type"))
    note: Mapped[str | None]
    photo_id: Mapped[int | None] = mapped_column(ForeignKey("item_photos.id"), index=True)
    repair_log_id: Mapped[int] = mapped_column(ForeignKey("repair_logs.id"), index=True)
    reported_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    photo: Mapped[ItemPhoto | None] = relationship()
    repair: Mapped[RepairLog] = relationship()


class Verification(CreatedAtMixin, Base):
    """One physical verification (stock-take) of one location. `department_id`
    is the location's department when it started - what decides which manager
    may see it. Never deleted; a session given up is `cancelled`."""

    __tablename__ = "verifications"
    __table_args__ = (
        Index("ix_verifications_department_id_created_at", "department_id", "created_at"),
    )

    id: Mapped[intpk]
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus, "status"),
        server_default=VerificationStatus.OPEN.value,
        default=VerificationStatus.OPEN,
    )
    started_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    finished_at: Mapped[datetime | None]
    finished_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    location: Mapped[Location] = relationship()
    department: Mapped[Department] = relationship()
    started_by: Mapped[User] = relationship(foreign_keys=[started_by_id])
    finished_by: Mapped[User | None] = relationship(foreign_keys=[finished_by_id])


# One count of a room at a time: a second person joins the open session.
Index(
    "uq_verifications_one_open_per_location",
    Verification.location_id,
    unique=True,
    postgresql_where=text("status = 'open'"),
)


class VerificationEntry(CreatedAtMixin, Base):
    """One item in a verification: scanned (found / elsewhere), or - written
    when the session finishes - registered here and not scanned (missing)."""

    __tablename__ = "verification_entries"
    __table_args__ = (
        UniqueConstraint("verification_id", "item_id", name="uq_verification_entries_item"),
    )

    id: Mapped[intpk]
    verification_id: Mapped[int] = mapped_column(ForeignKey("verifications.id"))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    outcome: Mapped[VerificationOutcome] = mapped_column(str_enum(VerificationOutcome, "outcome"))
    # Where the inventory said the item was when it was scanned (or found missing).
    registered_location_id: Mapped[int | None] = mapped_column(
        ForeignKey("locations.id"), index=True
    )
    scanned_at: Mapped[datetime | None]
    scanned_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # "Look into this" - set from the results; the note says why.
    flagged: Mapped[bool] = mapped_column(server_default=false(), default=False)
    flag_note: Mapped[str | None]

    item: Mapped[Item] = relationship()
    registered_location: Mapped[Location | None] = relationship()
