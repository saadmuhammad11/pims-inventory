"""Categories, custom fields, departments and locations.

Reading is open to every signed-in user (the item form needs it). Changing
anything needs the `reference:manage` permission (administrators).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import CurrentUser, DbSession, require, run_service
from app.core.permissions import Permission, has_permission
from app.models import Category, CategoryField, Department, Location, User
from app.models.enums import ListKind
from app.schemas.reference import (
    CategoryCreate,
    CategoryFieldCreate,
    CategoryFieldRead,
    CategoryFieldUpdate,
    CategoryRead,
    CategoryUpdate,
    DepartmentCreate,
    DepartmentUpdate,
    FieldOrder,
    FieldUsage,
    LocationCreate,
    LocationRead,
    LocationUpdate,
)
from app.schemas.user import DepartmentRead
from app.services import area_analysis
from app.services import lists as list_service
from app.services import reference as reference_service
from app.services.custom_fields import field_error

router = APIRouter()

Manager = Annotated[User, Depends(require(Permission.REFERENCE_MANAGE))]


def _get[T](db: Session, model: type[T], object_id: int, name: str) -> T:
    found = db.get(model, object_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{name} not found")
    return found


def _category_read(
    category: Category, items: int, *, active_fields_only: bool, show_count: bool = True
) -> CategoryRead:
    fields = [f for f in category.fields if f.is_active or not active_fields_only]
    return CategoryRead.model_validate(category).model_copy(
        update={
            "fields": [CategoryFieldRead.model_validate(f) for f in fields],
            "item_count": items if show_count else 0,
            "code_locked": items > 0,
        }
    )


def _one_category(db: Session, category: Category) -> CategoryRead:
    db.refresh(category)
    items = reference_service.item_counts(db).get(category.id, 0)
    return _category_read(category, items, active_fields_only=False)


# --- categories -------------------------------------------------------------------------


@router.get("/categories", tags=["categories"], summary="List categories with their custom fields")
def list_categories(
    user: CurrentUser, db: DbSession, include_inactive: bool = False
) -> list[CategoryRead]:
    """`fields` are the category's custom fields in display order. Render the
    item form from them; values go in the item's `custom_fields` under `key`.
    By default only active categories and active fields are returned;
    `include_inactive=true` returns everything (for the admin screens).
    `item_count` is hospital-wide, so it is filled in only for those who manage
    reference data; everyone else gets 0 (`code_locked` is always right)."""
    query = select(Category).options(selectinload(Category.fields)).order_by(Category.name)
    if not include_inactive:
        query = query.where(Category.is_active)
    counts = reference_service.item_counts(db)
    show_counts = has_permission(user, Permission.REFERENCE_MANAGE)
    return [
        _category_read(
            c,
            counts.get(c.id, 0),
            active_fields_only=not include_inactive,
            show_count=show_counts,
        )
        for c in db.scalars(query)
    ]


@router.post(
    "/categories",
    tags=["categories"],
    status_code=status.HTTP_201_CREATED,
    summary="Create a category",
)
def create_category(body: CategoryCreate, _: Manager, db: DbSession) -> CategoryRead:
    """The code becomes part of asset ids (`PIMS-<code>-2026-000123`)."""
    category = Category(**body.model_dump())
    db.add(category)
    run_service(
        lambda: reference_service.commit_or_conflict(
            db, "A category with this name or code already exists"
        )
    )
    return _one_category(db, category)


@router.patch("/categories/{category_id}", tags=["categories"], summary="Update a category")
def update_category(
    category_id: int, body: CategoryUpdate, _: Manager, db: DbSession
) -> CategoryRead:
    category = _get(db, Category, category_id, "Category")
    run_service(lambda: reference_service.update_category(db, category, body))
    run_service(
        lambda: reference_service.commit_or_conflict(
            db, "A category with this name or code already exists"
        )
    )
    return _one_category(db, category)


# --- custom fields ------------------------------------------------------------------------


@router.post(
    "/categories/{category_id}/fields",
    tags=["categories"],
    status_code=status.HTTP_201_CREATED,
    summary="Add a custom field to a category",
)
def create_category_field(
    category_id: int, body: CategoryFieldCreate, _: Manager, db: DbSession
) -> CategoryFieldRead:
    """The field is added at the end. Its `key` is generated from the label
    unless given, and is permanent."""
    category = _get(db, Category, category_id, "Category")
    field = run_service(lambda: reference_service.create_field(db, category, body))
    db.commit()
    return field


@router.put(
    "/categories/{category_id}/fields/order",
    tags=["categories"],
    summary="Set the display order of a category's fields",
)
def reorder_category_fields(
    category_id: int, body: FieldOrder, _: Manager, db: DbSession
) -> list[CategoryFieldRead]:
    category = _get(db, Category, category_id, "Category")
    run_service(lambda: reference_service.reorder_fields(db, category, body.field_ids))
    db.commit()
    db.refresh(category)
    return category.fields


@router.get(
    "/category-fields/{field_id}/usage",
    tags=["categories"],
    summary="How many items hold a value for a field",
)
def get_category_field_usage(field_id: int, _: Manager, db: DbSession) -> FieldUsage:
    """Check this before changing a field's type or removing select options."""
    return reference_service.field_usage(db, _get(db, CategoryField, field_id, "Field"))


@router.patch("/category-fields/{field_id}", tags=["categories"], summary="Update a custom field")
def update_category_field(
    field_id: int, body: CategoryFieldUpdate, _: Manager, db: DbSession
) -> CategoryFieldRead:
    field = _get(db, CategoryField, field_id, "Field")
    run_service(lambda: reference_service.update_field(db, field, body))
    db.commit()
    return field


# --- departments ----------------------------------------------------------------------------


@router.post(
    "/departments",
    tags=["departments"],
    status_code=status.HTTP_201_CREATED,
    summary="Create a department",
)
def create_department(body: DepartmentCreate, _: Manager, db: DbSession) -> DepartmentRead:
    """`hospital_component` is matched to the spelling on the
    hospital_component list; a value not on the list is kept as given."""
    department = Department(**body.model_dump())
    department.hospital_component = list_service.canonical(
        db, ListKind.HOSPITAL_COMPONENT, department.hospital_component
    )
    db.add(department)
    run_service(
        lambda: reference_service.commit_or_conflict(
            db, "A department with this name or code already exists"
        )
    )
    return department


@router.patch("/departments/{department_id}", tags=["departments"], summary="Update a department")
def update_department(
    department_id: int, body: DepartmentUpdate, _: Manager, db: DbSession
) -> DepartmentRead:
    """Set `is_active` to false to retire a department: it can no longer be
    chosen, while items and users already in it are left as they are."""
    department = _get(db, Department, department_id, "Department")
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if field == "hospital_component":
            value = list_service.canonical(db, ListKind.HOSPITAL_COMPONENT, value)
        elif value is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, detail=[field_error(field, "Cannot be null")]
            )
        setattr(department, field, value)
    run_service(
        lambda: reference_service.commit_or_conflict(
            db, "A department with this name or code already exists"
        )
    )
    return department


# --- locations -------------------------------------------------------------------------------

DUPLICATE_LOCATION = "This department already has a location with that block, unit, floor and room"


@router.get("/locations", tags=["locations"], summary="List locations")
def list_locations(
    _: CurrentUser,
    db: DbSession,
    department_id: int | None = None,
    include_inactive: bool = False,
) -> list[LocationRead]:
    query = select(Location).order_by(
        Location.block, Location.unit.nulls_first(), Location.floor, Location.room
    )
    if department_id is not None:
        query = query.where(Location.department_id == department_id)
    if not include_inactive:
        query = query.where(Location.is_active)
    return db.scalars(query).all()


@router.post(
    "/locations",
    tags=["locations"],
    status_code=status.HTTP_201_CREATED,
    summary="Create a location",
)
def create_location(body: LocationCreate, _: Manager, db: DbSession) -> LocationRead:
    _get(db, Department, body.department_id, "Department")
    location = Location(**body.model_dump())
    db.add(location)
    run_service(lambda: reference_service.commit_or_conflict(db, DUPLICATE_LOCATION))
    return location


@router.patch("/locations/{location_id}", tags=["locations"], summary="Update a location")
def update_location(
    location_id: int, body: LocationUpdate, _: Manager, db: DbSession
) -> LocationRead:
    """A location stays in its department. Set `is_active` to false to retire it."""
    location = _get(db, Location, location_id, "Location")
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is None and field not in ("room", "unit", "area_type"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, detail=[field_error(field, "Cannot be null")]
            )
        setattr(location, field, value)
    if changes.get("area_type") is not None:
        # Checks sent from here before it had an area type can be analysed now.
        area_analysis.requeue_for_location(db, location)
    run_service(lambda: reference_service.commit_or_conflict(db, DUPLICATE_LOCATION))
    return location
