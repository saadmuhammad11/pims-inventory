"""The inventory filters, as one dependency.

`GET /items` and the Excel export take exactly the same query parameters, so
"export what I am looking at" is the list's query string sent to the export.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Query
from sqlalchemy import Select
from sqlalchemy.orm import Session

from app.api.deps import require
from app.core.permissions import Permission, department_scope, has_permission
from app.models import Category, Department, Item, Location, User
from app.models.enums import ItemStatus
from app.services import exports
from app.services import items as item_service

Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]


@dataclass(frozen=True)
class ItemFilter:
    q: str | None
    category_id: int | None
    department_id: int | None
    location_id: int | None
    unit: str | None
    has_location: bool | None
    statuses: list[ItemStatus] | None
    condition_min: int | None
    condition_max: int | None
    warranty_expiring_days: int | None
    created_by: User | None
    replacement_candidate: bool | None
    imported: bool | None
    import_batch_id: int | None
    has_photo: bool | None
    include_deleted: bool
    # The asking user's department scope (core.permissions.department_scope):
    # None = every department. Not a filter the client chooses.
    visible_department_id: int | None = None

    def select(self) -> Select[tuple[Item]]:
        query = self._filtered()
        if self.visible_department_id is not None:
            query = query.where(Item.department_id == self.visible_department_id)
        return query

    def _filtered(self) -> Select[tuple[Item]]:
        return item_service.filter_items(
            q=self.q,
            category_id=self.category_id,
            department_id=self.department_id,
            location_id=self.location_id,
            unit=self.unit,
            has_location=self.has_location,
            statuses=self.statuses,
            condition_min=self.condition_min,
            condition_max=self.condition_max,
            warranty_expiring_days=self.warranty_expiring_days,
            created_by_id=self.created_by.id if self.created_by else None,
            replacement_candidate=self.replacement_candidate,
            imported=self.imported,
            import_batch_id=self.import_batch_id,
            has_photo=self.has_photo,
            include_deleted=self.include_deleted,
        )

    def describe(self, db: Session) -> list[str]:
        """The filters in words, for the cover sheet of an export."""

        def name(model: type, object_id: int) -> str:
            found = db.get(model, object_id)
            return getattr(found, "name", None) or f"#{object_id}"

        lines = []
        if self.q:
            lines.append(f"Search: {self.q}")
        if self.category_id is not None:
            lines.append(f"Category: {name(Category, self.category_id)}")
        if self.department_id is not None:
            lines.append(f"Department: {name(Department, self.department_id)}")
        if self.location_id is not None:
            location = db.get(Location, self.location_id)
            where = exports.place_label(location) if location else f"#{self.location_id}"
            lines.append(f"Location: {where}")
        if self.unit:
            lines.append(f"Unit: {self.unit}")
        if self.has_location is not None:
            lines.append("With a location" if self.has_location else "Location not defined")
        if self.statuses:
            labels = ", ".join(s.value.replace("_", " ") for s in self.statuses)
            lines.append(f"Status: {labels}")
        if self.condition_min is not None or self.condition_max is not None:
            lines.append(f"Condition: {self.condition_min or 1} to {self.condition_max or 10}")
        if self.warranty_expiring_days is not None:
            lines.append(f"Warranty expiring within {self.warranty_expiring_days} days")
        if self.created_by is not None:
            lines.append(f"Registered by: {self.created_by.full_name}")
        if self.replacement_candidate is not None:
            lines.append(
                "Replacement candidates only"
                if self.replacement_candidate
                else "Excluding replacement candidates"
            )
        if self.imported is not None:
            lines.append("Imported items only" if self.imported else "Excluding imported items")
        if self.import_batch_id is not None:
            lines.append(f"Import #{self.import_batch_id}")
        if self.has_photo is not None:
            lines.append("With a photo" if self.has_photo else "Without a photo")
        if self.include_deleted:
            lines.append("Including deleted items")
        return lines


def item_filter(
    user: Viewer,
    q: Annotated[
        str | None,
        Query(
            max_length=200,
            description="Words to find in asset id, serial number, manufacturer, model or name",
        ),
    ] = None,
    category_id: int | None = None,
    department_id: int | None = None,
    location_id: int | None = None,
    unit: Annotated[
        str | None,
        Query(max_length=120, description="Only items at places of this unit (any capitals)"),
    ] = None,
    has_location: Annotated[
        bool | None, Query(description="false = items whose location is not defined")
    ] = None,
    status: Annotated[list[ItemStatus] | None, Query(description="Repeat for several")] = None,
    condition_min: Annotated[int | None, Query(ge=1, le=10)] = None,
    condition_max: Annotated[int | None, Query(ge=1, le=10)] = None,
    warranty_expiring_days: Annotated[
        int | None,
        Query(ge=0, le=3650, description="Warranty ends between today and this many days ahead"),
    ] = None,
    created_by_me: bool = False,
    replacement_candidate: Annotated[
        bool | None,
        Query(description="true = only items flagged for frequent repairs; false = the rest"),
    ] = None,
    imported: Annotated[
        bool | None,
        Query(description="true = only items that came from a bulk import; false = the rest"),
    ] = None,
    import_batch_id: Annotated[
        int | None, Query(description="Only the items created by this import")
    ] = None,
    has_photo: Annotated[
        bool | None,
        Query(description="false = items still waiting for a photo (e.g. after an import)"),
    ] = None,
    include_deleted: Annotated[bool, Query(description="Admins only")] = False,
) -> ItemFilter:
    if include_deleted and not has_permission(user, Permission.ITEMS_DELETE):
        raise HTTPException(status_code=403, detail="Only administrators can list deleted items")
    return ItemFilter(
        q=q,
        category_id=category_id,
        department_id=department_id,
        location_id=location_id,
        unit=unit,
        has_location=has_location,
        statuses=status,
        condition_min=condition_min,
        condition_max=condition_max,
        warranty_expiring_days=warranty_expiring_days,
        created_by=user if created_by_me else None,
        replacement_candidate=replacement_candidate,
        imported=imported,
        import_batch_id=import_batch_id,
        has_photo=has_photo,
        include_deleted=include_deleted,
        visible_department_id=department_scope(user),
    )


ItemFilterDep = Annotated[ItemFilter, Depends(item_filter)]
