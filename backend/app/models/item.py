from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import get_settings
from app.db.base import Base, CreatedAtMixin, SoftDeleteMixin, TimestampMixin, intpk
from app.models.category import Category
from app.models.enums import (
    AlertStatus,
    AlertType,
    ItemStatus,
    PhotoKind,
    RequestStatus,
    RequestType,
    str_enum,
)
from app.models.org import Department, Location
from app.models.user import User

Money = Numeric(14, 2)

# Core item columns the AI step may pre-fill from a photo. Category custom
# fields carry their own `ai_extractable` flag.
AI_EXTRACTABLE_CORE_FIELDS = ("name", "manufacturer", "model", "serial_number")


class AssetCounter(Base):
    """Last asset number issued per category code and year. Only touched by
    app.services.asset_id, with a single atomic upsert."""

    __tablename__ = "asset_counters"

    category_code: Mapped[str] = mapped_column(primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer)


class VoidedAssetNumber(CreatedAtMixin, Base):
    """An asset number that was issued but belongs to no item, with the reason.
    Auditors read the register for gaps: every one is explained here (or is a
    deleted item, which keeps its record). Append-only, audited. Written only
    by services.asset_id.void_gaps."""

    __tablename__ = "voided_asset_numbers"

    id: Mapped[intpk]
    asset_id: Mapped[str] = mapped_column(unique=True)
    category_code: Mapped[str]
    year: Mapped[int] = mapped_column(Integer)
    number: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str]
    import_batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id"), index=True)


class Item(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint("condition_rating BETWEEN 1 AND 10", name="condition_rating_range"),
        CheckConstraint("purchase_cost >= 0", name="purchase_cost_non_negative"),
        CheckConstraint(
            "num_nonnulls(custodian_user_id, custodian_name) <= 1", name="single_custodian"
        ),
    )

    id: Mapped[intpk]
    asset_id: Mapped[str] = mapped_column(unique=True)  # PIMS-MED-2026-000123, immutable
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    name: Mapped[str]
    description: Mapped[str | None]

    manufacturer: Mapped[str | None]
    model: Mapped[str | None]
    serial_number: Mapped[str | None]
    condition_rating: Mapped[int | None] = mapped_column(SmallInteger)

    manufacture_date: Mapped[date | None]  # as printed on the label; day 1 if only a month
    purchase_date: Mapped[date | None]
    purchase_cost: Mapped[Decimal | None] = mapped_column(Money)
    supplier: Mapped[str | None]
    po_invoice_number: Mapped[str | None]
    funding_source: Mapped[str | None]
    warranty_expiry: Mapped[date | None] = mapped_column(index=True)

    # Owning department; location is where the item physically is.
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)
    custodian_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    custodian_name: Mapped[str | None]

    status: Mapped[ItemStatus] = mapped_column(
        str_enum(ItemStatus, "status"),
        server_default=ItemStatus.IN_USE.value,
        default=ItemStatus.IN_USE,
        index=True,
    )

    # {<category_fields.key>: value}
    custom_fields: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), default=dict
    )
    # What AI suggested and whether the user kept it, per field:
    # {"manufacturer": {"value": "Dell", "confidence": 0.93, "user_changed": false},
    #  "custom.screen_size": {...}}. Written once, at registration.
    ai_extraction_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_extractions.id"), index=True
    )
    ai_filled_fields: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), default=dict
    )
    notes: Mapped[str | None]

    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # Set when the item came from a bulk import (an old register) rather than
    # being registered by hand: such items start without photos.
    import_batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id"), index=True)
    # Once an admin locks a record, staff can no longer edit it.
    locked_at: Mapped[datetime | None]
    locked_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    # Repairs within the replacement-candidate window. Not a column: filled in
    # per request by services.items.annotate_repair_stats.
    recent_repair_count = 0

    category: Mapped[Category] = relationship()
    department: Mapped[Department] = relationship()
    location: Mapped[Location | None] = relationship()
    custodian_user: Mapped[User | None] = relationship(foreign_keys=[custodian_user_id])
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    # Live photos only, oldest first. Read-only: attach a photo by setting its item_id.
    photos: Mapped[list["ItemPhoto"]] = relationship(
        primaryjoin="and_(ItemPhoto.item_id == Item.id, ItemPhoto.deleted_at.is_(None))",
        order_by="ItemPhoto.id",
        viewonly=True,
    )

    @property
    def is_imported(self) -> bool:
        return self.import_batch_id is not None

    @property
    def is_locked(self) -> bool:
        return self.locked_at is not None

    @property
    def is_replacement_candidate(self) -> bool:
        """Repaired so often it may be cheaper to replace. Items already
        condemned or disposed are past that question."""
        return (
            self.status not in (ItemStatus.CONDEMNED, ItemStatus.DISPOSED)
            and self.recent_repair_count >= get_settings().replacement_repair_threshold
        )

    @property
    def primary_photo_id(self) -> int | None:
        return next((photo.id for photo in self.photos if photo.is_primary), None)


# Supports the duplicate check (same manufacturer + serial, case-insensitive).
# Deliberately NOT unique: duplicates produce a warning, not an error.
Index(
    "ix_items_manufacturer_serial_lower",
    func.lower(func.coalesce(Item.manufacturer, "")),
    func.lower(Item.serial_number),
    postgresql_where=text("serial_number IS NOT NULL AND deleted_at IS NULL"),
)
# A scanned manufacturer barcode matched against serial numbers (the Scan
# screen): compared in capitals, as services.scan writes the condition.
Index(
    "ix_items_serial_number_upper",
    func.upper(Item.serial_number),
    postgresql_where=text("serial_number IS NOT NULL AND deleted_at IS NULL"),
)
# The inventory list's default order, and the dashboard's "recent items".
Index("ix_items_created_at", Item.created_at)
# Trigram indexes make substring search (ILIKE '%abc%') indexable.
for _column in ("asset_id", "name", "manufacturer", "model", "serial_number"):
    Index(
        f"ix_items_{_column}_trgm",
        getattr(Item, _column),
        postgresql_using="gin",
        postgresql_ops={_column: "gin_trgm_ops"},
    )


class ItemPhoto(CreatedAtMixin, SoftDeleteMixin, Base):
    __tablename__ = "item_photos"

    id: Mapped[intpk]
    # NULL while the photo is uploaded but its item has not been saved yet
    # (photos are uploaded first so the AI step can read them).
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"), index=True)
    storage_key: Mapped[str] = mapped_column(unique=True)  # key for app.storage, not a path
    thumbnail_key: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[PhotoKind] = mapped_column(
        str_enum(PhotoKind, "kind"), server_default=PhotoKind.PRODUCT.value
    )
    content_type: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    is_primary: Mapped[bool] = mapped_column(server_default=false(), default=False)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


Index(
    "uq_item_photos_primary_per_item",
    ItemPhoto.item_id,
    unique=True,
    postgresql_where=text("is_primary AND deleted_at IS NULL"),
)


class RepairLog(TimestampMixin, SoftDeleteMixin, Base):
    """Repair count for an item is COUNT(*) over this table - never stored."""

    __tablename__ = "repair_logs"
    __table_args__ = (
        CheckConstraint("cost >= 0", name="cost_non_negative"),
        CheckConstraint("downtime_days >= 0", name="downtime_days_non_negative"),
        CheckConstraint(
            "vendor_attended_on >= vendor_called_on", name="vendor_attended_after_called"
        ),
        Index("ix_repair_logs_item_id_repair_date", "item_id", "repair_date"),
    )

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    repair_date: Mapped[date]
    issue: Mapped[str]
    action_taken: Mapped[str | None]
    technician: Mapped[str | None]  # who did the work: vendor or person
    # The company responsible for the repair, and when it was called and
    # came: the downtime report's vendor turnaround (response and fix time).
    vendor: Mapped[str | None]
    vendor_called_on: Mapped[date | None]
    vendor_attended_on: Mapped[date | None]
    cost: Mapped[Decimal | None] = mapped_column(Money)
    downtime_days: Mapped[int | None]
    logged_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # NULL while the repair is still open.
    closed_at: Mapped[datetime | None]
    closed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Set when logging this repair moved the item to under_repair: the status
    # to put it back to when the repair is closed.
    previous_status: Mapped[ItemStatus | None] = mapped_column(
        str_enum(ItemStatus, "previous_status")
    )

    logged_by: Mapped[User] = relationship(foreign_keys=[logged_by_id])
    closed_by: Mapped[User | None] = relationship(foreign_keys=[closed_by_id])

    @property
    def is_open(self) -> bool:
        return self.closed_at is None


class Transfer(Base):
    """Append-only movement history."""

    __tablename__ = "transfers"
    __table_args__ = (Index("ix_transfers_item_id_transferred_at", "item_id", "transferred_at"),)

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    from_department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    from_location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)
    to_department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    to_location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)
    reason: Mapped[str | None]
    transferred_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    transferred_at: Mapped[datetime] = mapped_column(server_default=func.now())
    change_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("change_requests.id"), index=True
    )

    from_department: Mapped[Department] = relationship(foreign_keys=[from_department_id])
    from_location: Mapped[Location | None] = relationship(foreign_keys=[from_location_id])
    to_department: Mapped[Department] = relationship(foreign_keys=[to_department_id])
    to_location: Mapped[Location | None] = relationship(foreign_keys=[to_location_id])
    transferred_by: Mapped[User] = relationship()
    change_request: Mapped["ChangeRequest | None"] = relationship()


class StatusHistory(Base):
    """Append-only status history. old_status is NULL for the creation row."""

    __tablename__ = "status_history"
    __table_args__ = (Index("ix_status_history_item_id_changed_at", "item_id", "changed_at"),)

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    old_status: Mapped[ItemStatus | None] = mapped_column(str_enum(ItemStatus, "old_status"))
    new_status: Mapped[ItemStatus] = mapped_column(str_enum(ItemStatus, "new_status"))
    reason: Mapped[str | None]
    changed_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(server_default=func.now())
    change_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("change_requests.id"), index=True
    )

    changed_by: Mapped[User] = relationship()
    change_request: Mapped["ChangeRequest | None"] = relationship()


class ChangeRequest(Base):
    """A status change or transfer that was asked for. Every one goes through
    here: those that need no approval are recorded as approved immediately,
    the rest wait as `pending` for an admin. Never deleted."""

    __tablename__ = "change_requests"
    __table_args__ = (Index("ix_change_requests_status_requested_at", "status", "requested_at"),)

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    request_type: Mapped[RequestType] = mapped_column(str_enum(RequestType, "request_type"))
    status: Mapped[RequestStatus] = mapped_column(
        str_enum(RequestStatus, "status"), default=RequestStatus.PENDING
    )
    reason: Mapped[str]
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    requested_at: Mapped[datetime] = mapped_column(server_default=func.now())

    # Where the item was when the request was made (for display).
    from_status: Mapped[ItemStatus | None] = mapped_column(str_enum(ItemStatus, "from_status"))
    from_department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    from_location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)
    # What is being asked for: target_status for a status change, to_* for a transfer.
    target_status: Mapped[ItemStatus | None] = mapped_column(str_enum(ItemStatus, "target_status"))
    to_department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    to_location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)

    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None]
    decision_remarks: Mapped[str | None]

    item: Mapped[Item] = relationship()
    requested_by: Mapped[User] = relationship(foreign_keys=[requested_by_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])
    from_department: Mapped[Department | None] = relationship(foreign_keys=[from_department_id])
    from_location: Mapped[Location | None] = relationship(foreign_keys=[from_location_id])
    to_department: Mapped[Department | None] = relationship(foreign_keys=[to_department_id])
    to_location: Mapped[Location | None] = relationship(foreign_keys=[to_location_id])


# At most one open request of each kind per item.
Index(
    "uq_change_requests_one_pending_per_item_type",
    ChangeRequest.item_id,
    ChangeRequest.request_type,
    unique=True,
    postgresql_where=text("status = 'pending'"),
)


class Alert(CreatedAtMixin, Base):
    """Something about an item that is coming due (see app.services.alerts).
    Created by the daily check; closed by a person (resolved) or by the check
    itself when it no longer applies (dismissed). Never deleted."""

    __tablename__ = "alerts"
    __table_args__ = (
        # Lets the alert generator re-run without creating duplicates.
        UniqueConstraint("item_id", "alert_type", "due_date", name="uq_alerts_item_type_due"),
        Index("ix_alerts_status_due_date", "status", "due_date"),
    )

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    alert_type: Mapped[AlertType] = mapped_column(str_enum(AlertType, "alert_type"))
    due_date: Mapped[date]
    status: Mapped[AlertStatus] = mapped_column(
        str_enum(AlertStatus, "status"),
        server_default=AlertStatus.OPEN.value,
        default=AlertStatus.OPEN,
    )
    acknowledged_at: Mapped[datetime | None]
    acknowledged_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # When the alert was closed (resolved or dismissed). resolved_by_id is NULL
    # when the daily check closed it.
    resolved_at: Mapped[datetime | None]
    resolved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # The user's remark on resolving, or the check's reason for dismissing.
    note: Mapped[str | None]

    item: Mapped[Item] = relationship()
    acknowledged_by: Mapped[User | None] = relationship(foreign_keys=[acknowledged_by_id])
    resolved_by: Mapped[User | None] = relationship(foreign_keys=[resolved_by_id])


class ItemRestoration(Base):
    """Append-only: a deleted item brought back by an administrator, with the
    reason and when it had been deleted (the item's own `deleted_at` is
    cleared, so this is where that is kept)."""

    __tablename__ = "item_restorations"

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    deleted_at: Mapped[datetime]
    reason: Mapped[str]
    restored_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    restored_at: Mapped[datetime] = mapped_column(server_default=func.now())

    restored_by: Mapped[User] = relationship()
