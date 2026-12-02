from sqlalchemy import ForeignKey, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, intpk
from app.models.enums import AreaType, str_enum


class Department(TimestampMixin, Base):
    __tablename__ = "departments"

    id: Mapped[intpk]
    name: Mapped[str] = mapped_column(unique=True)
    code: Mapped[str] = mapped_column(unique=True)
    # The hospital it belongs to (Islamabad Hospital, Children Hospital, ...):
    # a value of the hospital_component list. NULL = not set.
    hospital_component: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)

    locations: Mapped[list["Location"]] = relationship(back_populates="department")


class Location(TimestampMixin, Base):
    """A physical place. Belongs to a department, but an item owned by another
    department may sit here (items.department_id is ownership, not position)."""

    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint(
            "department_id",
            "block",
            "unit",
            "floor",
            "room",
            name="uq_locations_department_block_unit_floor_room",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[intpk]
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    block: Mapped[str]
    # The ward or unit it is part of (Pharmacy, Medical Ward 3, ENT Clinic, ...)
    # - these were departments until 2026-12-02. NULL = none.
    unit: Mapped[str | None]
    floor: Mapped[str]
    room: Mapped[str | None]
    # What kind of place this is; decides which area-check items apply here.
    area_type: Mapped[AreaType | None] = mapped_column(str_enum(AreaType, "area_type"))
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)

    department: Mapped[Department] = relationship(back_populates="locations")
