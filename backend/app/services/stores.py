"""The store catalogue: the materials each store keeps (consumables, spare
parts, stationery), one entry per material per store. A store belongs to a
department (stores are not departments - the hospital, 2026-12-02).

Not assets - no asset id, sticker, quantity or condition. Scoped like the
inventory: managers and staff see their own department's stores, administrators
every store; another department's store or material is a 404. Changing a catalogue needs
`stores:manage` - a manager for their own department, an administrator for
any. Nothing is deleted (`is_active`); every change is in the activity log
through the ORM (db/audit.py).
"""

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import Permission, department_scope, has_permission
from app.models import Department, Store, StoreMaterial, User
from app.schemas.stores import (
    StoreCreate,
    StoreMaterialCreate,
    StoreMaterialRead,
    StoreMaterialUpdate,
    StoreRead,
    StoreSummary,
    StoreUpdate,
)
from app.services.custom_fields import field_error
from app.services.errors import Forbidden, NotFound, ValidationFailed

DUPLICATE = "This store already has a material with that name"
DUPLICATE_STORE = "A store with that code or name already exists"


def can_view(user: User, department_id: int) -> bool:
    scope = department_scope(user)
    return has_permission(user, Permission.STORES_VIEW) and (
        scope is None or scope == department_id
    )


def can_manage(user: User, department_id: int) -> bool:
    scope = department_scope(user)
    return has_permission(user, Permission.STORES_MANAGE) and (
        scope is None or scope == department_id
    )


# --- stores -------------------------------------------------------------------------


def read_store(store: Store) -> StoreRead:
    return StoreRead(
        id=store.id,
        code=store.code,
        name=store.name,
        department_id=store.department_id,
        department_name=store.department.name,
        is_active=store.is_active,
    )


def list_stores(db: Session, user: User, *, include_inactive: bool = False) -> list[StoreRead]:
    query = select(Store).options(joinedload(Store.department))
    scope = department_scope(user)
    if scope is not None:
        query = query.where(Store.department_id == scope)
    if not include_inactive:
        query = query.where(Store.is_active)
    return [read_store(s) for s in db.scalars(query.order_by(func.lower(Store.name)))]


def get_store(db: Session, user: User, store_id: int, *, lock: bool = False) -> Store:
    query = select(Store).where(Store.id == store_id)
    if lock:
        query = query.with_for_update()
    store = db.scalar(query)
    if store is None or not can_view(user, store.department_id):
        raise NotFound("Store not found")
    return store


def _active_department(db: Session, department_id: int) -> Department:
    department = db.get(Department, department_id)
    if department is None or not department.is_active:
        raise ValidationFailed([field_error("department_id", "No such active department")])
    return department


def create_store(db: Session, body: StoreCreate) -> Store:
    _active_department(db, body.department_id)
    store = Store(**body.model_dump())
    db.add(store)  # committed by the endpoint (a duplicate code or name is a 409 there)
    return store


def update_store(db: Session, store: Store, body: StoreUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    for required in ("code", "name", "department_id", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "This field cannot be empty")])
    if "department_id" in changes:
        _active_department(db, changes["department_id"])
    for key, value in changes.items():
        setattr(store, key, value)


# --- materials ----------------------------------------------------------------------


def read(material: StoreMaterial, user: User) -> StoreMaterialRead:
    store = material.store
    return StoreMaterialRead(
        id=material.id,
        store_id=store.id,
        store_name=store.name,
        department_id=store.department_id,
        department_name=store.department.name,
        name=material.name,
        code=material.code,
        material_type=material.material_type,
        material_group=material.material_group,
        unit=material.unit,
        price_control=material.price_control,
        notes=material.notes,
        is_active=material.is_active,
        can_edit=can_manage(user, store.department_id),
    )


def _like(text: str) -> str:
    literal = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{literal}%"


def list_materials(
    db: Session,
    user: User,
    *,
    store_id: int | None = None,
    department_id: int | None = None,
    q: str | None = None,
    material_group: str | None = None,
    material_type: str | None = None,
    ungrouped: bool = False,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[StoreMaterialRead], int]:
    query = select(StoreMaterial).join(Store, Store.id == StoreMaterial.store_id)
    scope = department_scope(user)
    if scope is not None:
        query = query.where(Store.department_id == scope)
    if store_id is not None:
        query = query.where(StoreMaterial.store_id == store_id)
    if department_id is not None:
        query = query.where(Store.department_id == department_id)
    if not include_inactive:
        query = query.where(StoreMaterial.is_active)
    if q and q.strip():
        pattern = _like(q)
        query = query.where(
            StoreMaterial.name.ilike(pattern, escape="\\")
            | StoreMaterial.code.ilike(pattern, escape="\\")
        )
    if material_group:
        query = query.where(func.lower(StoreMaterial.material_group) == material_group.lower())
    if material_type:
        query = query.where(func.lower(StoreMaterial.material_type) == material_type.lower())
    if ungrouped:
        query = query.where(StoreMaterial.material_group.is_(None))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.options(joinedload(StoreMaterial.store).joinedload(Store.department))
        .order_by(func.lower(StoreMaterial.name), StoreMaterial.id)
        .limit(limit)
        .offset(offset)
    )
    return [read(m, user) for m in rows], total


def summary(db: Session, user: User) -> list[StoreSummary]:
    """Stores with active materials, and how many per group."""
    query = (
        select(
            Store.id,
            Store.name,
            Department.id,
            Department.name,
            StoreMaterial.material_group,
            func.count(),
        )
        .select_from(StoreMaterial)
        .join(Store, Store.id == StoreMaterial.store_id)
        .join(Department, Department.id == Store.department_id)
        .where(StoreMaterial.is_active)
        .group_by(
            Store.id, Store.name, Department.id, Department.name, StoreMaterial.material_group
        )
    )
    scope = department_scope(user)
    if scope is not None:
        query = query.where(Store.department_id == scope)
    stores: dict[int, dict[str, Any]] = {}
    groups: dict[int, dict[str, int]] = defaultdict(dict)
    for store_id, name, department_id, department_name, group, count in db.execute(query):
        info = stores.setdefault(
            store_id,
            {"name": name, "department_id": department_id, "department": department_name,
             "total": 0},
        )  # fmt: skip
        info["total"] += count
        groups[store_id][group or "Not grouped"] = count
    return sorted(
        (
            StoreSummary(
                store_id=store_id,
                store_name=info["name"],
                department_id=info["department_id"],
                department_name=info["department"],
                materials=info["total"],
                groups=dict(sorted(groups[store_id].items())),
            )
            for store_id, info in stores.items()
        ),
        key=lambda s: s.store_name.lower(),
    )


def get(db: Session, user: User, material_id: int, *, lock: bool = False) -> StoreMaterial:
    query = select(StoreMaterial).where(StoreMaterial.id == material_id)
    if lock:
        query = query.with_for_update()
    material = db.scalar(query)
    if material is None or not can_view(user, material.store.department_id):
        raise NotFound("Store material not found")
    return material


def _store_for(db: Session, body: StoreMaterialCreate) -> Store:
    """`store_id`, or (the older form) a department with exactly one store."""
    if body.store_id is not None:
        store = db.get(Store, body.store_id)
        if store is None or not store.is_active:
            raise ValidationFailed([field_error("store_id", "No such active store")])
        return store
    if body.department_id is None:
        raise ValidationFailed([field_error("store_id", "Choose the store")])
    stores = db.scalars(
        select(Store).where(Store.department_id == body.department_id, Store.is_active)
    ).all()
    if len(stores) != 1:
        raise ValidationFailed(
            [field_error("store_id", "Choose the store: the department has no store or several")]
        )
    return stores[0]


def create(db: Session, user: User, body: StoreMaterialCreate) -> StoreMaterial:
    store = _store_for(db, body)
    if not can_manage(user, store.department_id):
        raise Forbidden("You can only change your own department's store catalogue")
    fields = body.model_dump(exclude={"store_id", "department_id"})
    material = StoreMaterial(**fields, store_id=store.id, created_by_id=user.id)
    db.add(material)  # committed by the endpoint (a duplicate name is a 409 there)
    return material


def update(db: Session, user: User, material: StoreMaterial, body: StoreMaterialUpdate) -> None:
    if not can_manage(user, material.store.department_id):
        raise Forbidden("You can only change your own department's store catalogue")
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "This field cannot be empty")])
    for key, value in changes.items():
        setattr(material, key, value)
