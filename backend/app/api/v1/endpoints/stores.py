"""Stores and their catalogues: the materials each store keeps (consumables,
spare parts, stationery). Not assets - see services/stores.py. A store
belongs to a department.

Read: `stores:view` (every role; managers and staff their own department's
stores, administrators every store). Change a catalogue: `stores:manage` (a
manager their own department's, administrators any). Add, move or retire a
store: `reference:manage`. Nothing is deleted.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission
from app.models import User
from app.schemas.common import Page
from app.schemas.stores import (
    StoreCreate,
    StoreMaterialCreate,
    StoreMaterialRead,
    StoreMaterialUpdate,
    StoreRead,
    StoreSummary,
    StoreUpdate,
)
from app.services import stores as service
from app.services.reference import commit_or_conflict

router = APIRouter(prefix="/store-materials", tags=["stores"])
stores_router = APIRouter(prefix="/stores", tags=["stores"])

Viewer = Annotated[User, Depends(require(Permission.STORES_VIEW))]
Manager = Annotated[User, Depends(require(Permission.STORES_MANAGE))]
Admin = Annotated[User, Depends(require(Permission.REFERENCE_MANAGE))]


@stores_router.get("", summary="List stores")
def list_stores(user: Viewer, db: DbSession, include_inactive: bool = False) -> list[StoreRead]:
    """Alphabetical. Managers and staff get their own department's stores;
    administrators every store. Retired stores only with
    `include_inactive=true`."""
    return service.list_stores(db, user, include_inactive=include_inactive)


@stores_router.post("", status_code=status.HTTP_201_CREATED, summary="Add a store")
def create_store(body: StoreCreate, user: Admin, db: DbSession) -> StoreRead:
    """409 if the code or name is taken."""
    store = run_service(lambda: service.create_store(db, body))
    run_service(lambda: commit_or_conflict(db, service.DUPLICATE_STORE))
    db.refresh(store)
    return service.read_store(store)


@stores_router.patch("/{store_id}", summary="Rename, move or retire a store")
def update_store(store_id: int, body: StoreUpdate, user: Admin, db: DbSession) -> StoreRead:
    """A new `department_id` moves the store, its catalogue with it.
    `is_active: false` retires it; nothing is deleted."""
    store = run_service(lambda: service.get_store(db, user, store_id, lock=True))
    run_service(lambda: service.update_store(db, store, body))
    run_service(lambda: commit_or_conflict(db, service.DUPLICATE_STORE))
    db.refresh(store)
    return service.read_store(store)


@router.get("", summary="List store materials")
def list_store_materials(
    user: Viewer,
    db: DbSession,
    store_id: Annotated[int | None, Query(description="Only this store")] = None,
    department_id: Annotated[
        int | None, Query(description="Only the stores of this department")
    ] = None,
    q: Annotated[str | None, Query(max_length=100, description="Search name or code")] = None,
    material_group: Annotated[str | None, Query(max_length=100)] = None,
    material_type: Annotated[str | None, Query(max_length=100)] = None,
    ungrouped: Annotated[
        bool, Query(description="Only materials with no group (the summary's 'Not grouped')")
    ] = False,
    include_inactive: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[StoreMaterialRead]:
    """Alphabetical. Managers and staff get their own department's stores
    whatever `store_id` / `department_id` say. Retired materials only with
    `include_inactive=true`."""
    rows, total = service.list_materials(
        db,
        user,
        store_id=store_id,
        department_id=department_id,
        q=q,
        material_group=material_group,
        material_type=material_type,
        ungrouped=ungrouped,
        include_inactive=include_inactive,
        limit=limit,
        offset=offset,
    )
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.get("/summary", summary="Stores and their material groups")
def get_store_summary(user: Viewer, db: DbSession) -> list[StoreSummary]:
    """Every store this user may see that has active materials, with the
    count per material group."""
    return service.summary(db, user)


@router.get("/{material_id}", summary="One store material")
def get_store_material(material_id: int, user: Viewer, db: DbSession) -> StoreMaterialRead:
    """404 for a material of another department's store."""
    return service.read(run_service(lambda: service.get(db, user, material_id)), user)


@router.post("", status_code=status.HTTP_201_CREATED, summary="Add a material to a store")
def create_store_material(
    body: StoreMaterialCreate, user: Manager, db: DbSession
) -> StoreMaterialRead:
    """Give `store_id` (`department_id` alone is still accepted when that
    department has exactly one store). 409 if the store already has a
    material of that name (capitals and spaces aside); 403 for another
    department's store."""
    material = run_service(lambda: service.create(db, user, body))
    run_service(lambda: commit_or_conflict(db, service.DUPLICATE))
    db.refresh(material)
    return service.read(material, user)


@router.patch("/{material_id}", summary="Change or retire a store material")
def update_store_material(
    material_id: int, body: StoreMaterialUpdate, user: Manager, db: DbSession
) -> StoreMaterialRead:
    """`is_active: false` retires it; nothing is deleted."""
    material = run_service(lambda: service.get(db, user, material_id, lock=True))
    run_service(lambda: service.update(db, user, material, body))
    run_service(lambda: commit_or_conflict(db, service.DUPLICATE))
    db.refresh(material)
    return service.read(material, user)
