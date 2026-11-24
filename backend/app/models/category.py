from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    SmallInteger,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, intpk
from app.models.enums import FieldType, str_enum


class Category(TimestampMixin, Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("useful_life_years BETWEEN 1 AND 50", name="useful_life_years_range"),
        CheckConstraint("replacement_cost >= 0", name="replacement_cost_non_negative"),
    )

    id: Mapped[intpk]
    name: Mapped[str] = mapped_column(unique=True)
    code: Mapped[str] = mapped_column(unique=True)  # used in asset ids: PIMS-<code>-000123
    description: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)
    # Critical medical equipment (MRI, CT, ventilators, dialysis...): its
    # items are tracked in the downtime report.
    is_critical: Mapped[bool] = mapped_column(server_default=false(), default=False)
    # Expected years of service, for replacement planning. NULL = not set.
    useful_life_years: Mapped[int | None] = mapped_column(SmallInteger)
    # What one new unit costs today (PKR). Set = used as the replacement
    # estimate; NULL = purchase price raised by inflation.
    replacement_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    fields: Mapped[list["CategoryField"]] = relationship(
        back_populates="category", order_by="CategoryField.display_order"
    )


class CategoryField(TimestampMixin, Base):
    """Admin-defined custom field. `key` is the key inside items.custom_fields
    and must never change once items use it; retire a field with is_active."""

    __tablename__ = "category_fields"
    __table_args__ = (
        UniqueConstraint("category_id", "key", name="uq_category_fields_category_key"),
        CheckConstraint(
            "(field_type = 'select') = (options IS NOT NULL)", name="options_only_for_select"
        ),
    )

    id: Mapped[intpk]
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    key: Mapped[str]
    label: Mapped[str]
    field_type: Mapped[FieldType] = mapped_column(str_enum(FieldType, "field_type"))
    options: Mapped[list[Any] | None] = mapped_column(
        JSONB(none_as_null=True)
    )  # list of strings, select only
    is_required: Mapped[bool] = mapped_column(server_default=false(), default=False)
    ai_extractable: Mapped[bool] = mapped_column(server_default=false(), default=False)
    help_text: Mapped[str | None]  # shown under the input in forms
    display_order: Mapped[int] = mapped_column(server_default="0", default=0)
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)

    category: Mapped[Category] = relationship(back_populates="fields")
