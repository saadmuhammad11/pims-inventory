from sqlalchemy import ForeignKey, Index, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, intpk
from app.models.enums import PriceControl, str_enum
from app.models.org import Department


class StoreMaterial(TimestampMixin, Base):
    """One kind of material a store keeps - a consumable, a spare part, a
    stationery item - as the store's catalogue lists it (the hospital's SAP
    material-master sheets). Not an asset: no asset id, no sticker, no
    quantity. Written only by services.stores; never deleted, retired with
    is_active. Audited."""

    __tablename__ = "store_materials"

    id: Mapped[intpk]
    # The store that keeps it (a department).
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    name: Mapped[str]
    # The store's own (or SAP) material code, if it has one.
    code: Mapped[str | None]
    # SAP material type: Trading Goods, Spare Part, Surgical Items, ...
    material_type: Mapped[str | None]
    # The store's grouping: Stationery, HVAC Items, Furniture Items, ...
    material_group: Mapped[str | None]
    # Unit of issue: pcs, box, kg, Doz, Liter, ...
    unit: Mapped[str | None]
    price_control: Mapped[PriceControl | None] = mapped_column(
        str_enum(PriceControl, "price_control")
    )
    notes: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    department: Mapped[Department] = relationship()


# One entry per name in a store, whatever the capitals.
Index(
    "uq_store_materials_department_name",
    StoreMaterial.department_id,
    func.lower(StoreMaterial.name),
    unique=True,
)
