"""The store catalogue: the materials each store keeps (consumables, spare
parts, stationery), one entry per material per store.

Not assets - no asset id, sticker, quantity or condition. Scoped like the
inventory: managers and staff see their own department's store, administrators
every store; another store's material is a 404. Changing a catalogue needs
`stores:manage` - a manager for their own department, an administrator for
any. Nothing is deleted (`is_active`); every change is in the activity log
through the ORM (db/audit.py).
"""

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import Permission, department_scope, has_permission
from app.models import Department, StoreMaterial, User
from app.schemas.stores import (
    StoreMaterialCreate,
    StoreMaterialRead,
    StoreMaterialUpdate,
    StoreSummary,
)
from app.services.custom_fields import field_error
from app.services.errors import Forbidden, NotFound, ValidationFailed

DUPLICATE = "This store already has a material with that name"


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


def read(material: StoreMaterial, user: User) -> StoreMaterialRead:
    return StoreMaterialRead(
        id=material.id,
        department_id=material.department_id,
        department_name=material.department.name,
        name=material.name,
        code=material.code,
        material_type=material.material_type,
        material_group=material.material_group,
        unit=material.unit,
        price_control=material.price_control,
        notes=material.notes,
        is_active=material.is_active,
        can_edit=can_manage(user, material.department_id),
    )


def _like(text: str) -> str:
    literal = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{literal}%"


def list_materials(
    db: Session,
    user: User,
    *,
    department_id: int | None = None,
    q: str | None = None,
    material_group: str | None = None,
    material_type: str | None = None,
    ungrouped: bool = False,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[StoreMaterialRead], int]:
    query = select(StoreMaterial)
    scope = department_scope(user)
    if scope is not None:
        query = query.where(StoreMaterial.department_id == scope)
    if department_id is not None:
        query = query.where(StoreMaterial.department_id == department_id)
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
        query.options(joinedload(StoreMaterial.department))
        .order_by(func.lower(StoreMaterial.name), StoreMaterial.id)
        .limit(limit)
        .offset(offset)
    )
    return [read(m, user) for m in rows], total


def summary(db: Session, user: User) -> list[StoreSummary]:
    """Stores with active materials, and how many per group."""
    query = (
        select(
            StoreMaterial.department_id, Department.name, StoreMaterial.material_group, func.count()
        )
        .join(Department, Department.id == StoreMaterial.department_id)
        .where(StoreMaterial.is_active)
        .group_by(StoreMaterial.department_id, Department.name, StoreMaterial.material_group)
    )
    scope = department_scope(user)
    if scope is not None:
        query = query.where(StoreMaterial.department_id == scope)
    stores: dict[int, dict[str, Any]] = {}
    groups: dict[int, dict[str, int]] = defaultdict(dict)
    for department_id, name, group, count in db.execute(query):
        stores.setdefault(department_id, {"name": name, "total": 0})
        stores[department_id]["total"] += count
        groups[department_id][group or "Not grouped"] = count
    return sorted(
        (
            StoreSummary(
                department_id=department_id,
                department_name=info["name"],
                materials=info["total"],
                groups=dict(sorted(groups[department_id].items())),
            )
            for department_id, info in stores.items()
        ),
        key=lambda s: s.department_name.lower(),
    )


def get(db: Session, user: User, material_id: int, *, lock: bool = False) -> StoreMaterial:
    query = select(StoreMaterial).where(StoreMaterial.id == material_id)
    if lock:
        query = query.with_for_update()
    material = db.scalar(query)
    if material is None or not can_view(user, material.department_id):
        raise NotFound("Store material not found")
    return material


def create(db: Session, user: User, body: StoreMaterialCreate) -> StoreMaterial:
    department = db.get(Department, body.department_id)
    if department is None or not department.is_active:
        raise ValidationFailed([field_error("department_id", "No such active department")])
    if not can_manage(user, department.id):
        raise Forbidden("You can only change your own department's store catalogue")
    material = StoreMaterial(**body.model_dump(), created_by_id=user.id)
    db.add(material)  # committed by the endpoint (a duplicate name is a 409 there)
    return material


def update(db: Session, user: User, material: StoreMaterial, body: StoreMaterialUpdate) -> None:
    if not can_manage(user, material.department_id):
        raise Forbidden("You can only change your own department's store catalogue")
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "This field cannot be empty")])
    for key, value in changes.items():
        setattr(material, key, value)
