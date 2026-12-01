"""The store catalogue: materials each store keeps (consumables, spare parts,
stationery). Not assets - see services/stores.py.

Read: `stores:view` (every role; managers and staff their own department's
store, administrators every store). Change: `stores:manage` (a manager their
own department's, administrators any). Nothing is deleted.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission
from app.models import User
from app.schemas.common import Page
from app.schemas.stores import (
    StoreMaterialCreate,
    StoreMaterialRead,
    StoreMaterialUpdate,
    StoreSummary,
)
from app.services import stores as service
from app.services.reference import commit_or_conflict

router = APIRouter(prefix="/store-materials", tags=["stores"])

Viewer = Annotated[User, Depends(require(Permission.STORES_VIEW))]
Manager = Annotated[User, Depends(require(Permission.STORES_MANAGE))]


@router.get("", summary="List store materials")
def list_store_materials(
    user: Viewer,
    db: DbSession,
    department_id: Annotated[int | None, Query(description="Only this store")] = None,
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
    """Alphabetical. Managers and staff get their own department's store
    whatever `department_id` says. Retired materials only with
    `include_inactive=true`."""
    rows, total = service.list_materials(
        db,
        user,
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
    """409 if the store already has a material of that name (capitals and
    spaces aside); 403 for another department's store."""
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
