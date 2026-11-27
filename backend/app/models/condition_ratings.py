"""Category experts and condition ratings (the user, 2026-11-27 - provisional
until the client confirms the hierarchy).

Condition is rated by **category experts only** - managers (only managers
can be experts) an administrator assigns to one or more categories (not a
fourth role: hard rule 5) - and by administrators. Staff and managers register items
without a rating; each new item becomes a rating request for the experts of
its category. Experts may also rate any item of their categories at any time."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, SmallInteger, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, intpk
from app.models.category import Category
from app.models.enums import ConditionRatingStatus, str_enum
from app.models.item import Item
from app.models.user import User


class CategoryExpert(CreatedAtMixin, Base):
    """One person, one category. Taken off with `removed_at`, never deleted,
    so who was an expert when a rating was given stays on record."""

    __tablename__ = "category_experts"

    id: Mapped[intpk]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    assigned_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    removed_at: Mapped[datetime | None]
    removed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    category: Mapped[Category] = relationship()


# One current assignment per person and category.
Index(
    "uq_category_experts_current",
    CategoryExpert.user_id,
    CategoryExpert.category_id,
    unique=True,
    postgresql_where=text("removed_at IS NULL"),
)


class ConditionRating(TimestampMixin, Base):
    """A rating request (`pending`) that an expert fulfils (`rated`), or a
    rating an expert gave of their own accord (created `rated`). Every rating
    an item was ever given is one row: its condition history."""

    __tablename__ = "condition_ratings"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 10", name="rating_range"),
        CheckConstraint(
            "(status = 'rated') = (rating IS NOT NULL AND rated_by_id IS NOT NULL "
            "AND rated_at IS NOT NULL)",
            name="rated_has_rating",
        ),
        Index("ix_condition_ratings_status_created_at", "status", "created_at"),
    )

    id: Mapped[intpk]
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    # The item's category: whose experts are asked (kept in step while pending).
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    status: Mapped[ConditionRatingStatus] = mapped_column(str_enum(ConditionRatingStatus, "status"))
    # Who registered the item (a request); NULL for a rating given unasked.
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    previous_rating: Mapped[int | None] = mapped_column(SmallInteger)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    note: Mapped[str | None]
    rated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    rated_at: Mapped[datetime | None]

    item: Mapped[Item] = relationship()
    category: Mapped[Category] = relationship()
    requested_by: Mapped[User | None] = relationship(foreign_keys=[requested_by_id])
    rated_by: Mapped[User | None] = relationship(foreign_keys=[rated_by_id])


# At most one open request per item.
Index(
    "uq_condition_ratings_one_pending",
    ConditionRating.item_id,
    unique=True,
    postgresql_where=text("status = 'pending'"),
)
