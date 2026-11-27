from sqlalchemy import ForeignKey, Index, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, intpk
from app.models.category import Category
from app.models.enums import ListKind, str_enum


class ListValue(TimestampMixin, Base):
    """One value of a managed list (an item name, a manufacturer, a supplier,
    a funding source, a hospital component). Written only by services.lists.
    Never deleted: retired with is_active. Items hold the text itself, not a
    link here, so renaming or retiring a value never changes a record."""

    __tablename__ = "list_values"

    id: Mapped[intpk]
    kind: Mapped[ListKind] = mapped_column(str_enum(ListKind, "kind"))
    value: Mapped[str]
    # The hospital's own code for it (e.g. MFR-01, ITM-AC-01), if it has one.
    code: Mapped[str | None]
    # Item names only: the category the name belongs to. NULL = any category.
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), index=True)
    # Other names the same thing goes by ("Split AC, Wall Type"); matched too.
    aliases: Mapped[str | None]
    # Free description: scope, country, specialty, what it covers.
    details: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)

    category: Mapped[Category | None] = relationship()


# One spelling per list, whatever the capitals or spaces ("HP" and "Hp" are one make).
Index(
    "uq_list_values_kind_value",
    ListValue.kind,
    func.lower(ListValue.value),
    unique=True,
)
