"""Service contracts with vendors (the owner, 2026-11-24: the full SLA): AMC,
CMC or warranty, the items it covers, the response time and uptime the
vendor promised, and whether planned maintenance visits are included."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    false,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, intpk
from app.models.enums import ContractType, str_enum
from app.models.item import Item
from app.models.user import User


class Contract(TimestampMixin, Base):
    """Never deleted: one entered by mistake or cancelled is switched off
    (`is_active`)."""

    __tablename__ = "contracts"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="end_after_start"),
        CheckConstraint("cost >= 0", name="cost_non_negative"),
        CheckConstraint("response_days >= 0", name="response_days_non_negative"),
        CheckConstraint("uptime_percent BETWEEN 0 AND 100", name="uptime_percent_range"),
    )

    id: Mapped[intpk]
    vendor: Mapped[str]
    contract_type: Mapped[ContractType] = mapped_column(str_enum(ContractType, "contract_type"))
    reference: Mapped[str | None]  # the contract or purchase-order number
    start_date: Mapped[date]
    end_date: Mapped[date] = mapped_column(index=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # Promised: the vendor comes within this many days of being called ...
    response_days: Mapped[int | None] = mapped_column(SmallInteger)
    # ... and each covered machine is in service at least this share of the time.
    uptime_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    # The vendor's planned maintenance visits are part of the contract.
    pm_included: Mapped[bool] = mapped_column(server_default=false(), default=False)
    notes: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    created_by: Mapped[User] = relationship()


class ContractItem(CreatedAtMixin, Base):
    """An item a contract covers. Taken off with `removed_at` (kept)."""

    __tablename__ = "contract_items"

    id: Mapped[intpk]
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    removed_at: Mapped[datetime | None]

    contract: Mapped[Contract] = relationship()
    item: Mapped[Item] = relationship()


# An item is on a contract at most once at a time.
Index(
    "uq_contract_items_current",
    ContractItem.contract_id,
    ContractItem.item_id,
    unique=True,
    postgresql_where=text("removed_at IS NULL"),
)


class ContractNotice(CreatedAtMixin, Base):
    """That a contract's coming expiry (or its expiry) has been notified, so
    the daily check tells nobody twice. Operational, unaudited."""

    __tablename__ = "contract_notices"

    id: Mapped[intpk]
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"))
    end_date: Mapped[date]
    level: Mapped[str]  # "60" | "30" | "expired"


Index(
    "uq_contract_notices_once",
    ContractNotice.contract_id,
    ContractNotice.end_date,
    ContractNotice.level,
    unique=True,
)
