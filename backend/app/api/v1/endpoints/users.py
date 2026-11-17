from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require
from app.core import security
from app.core.permissions import Permission
from app.models.enums import Role
from app.models.org import Department
from app.models.user import User
from app.schemas.common import Page
from app.schemas.user import PasswordReset, UserCreate, UserRead, UserUpdate
from app.services import auth as auth_service
from app.services.items import like_pattern

# Every route here is admin-only.
Manager = Annotated[User, Depends(require(Permission.USERS_MANAGE))]
router = APIRouter(prefix="/users", tags=["users"])

DUPLICATE = HTTPException(status.HTTP_409_CONFLICT, detail="Username or email is already in use")


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


def _check_department(db: Session, department_id: int | None) -> None:
    if department_id is not None and db.get(Department, department_id) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Department not found")


def _commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise DUPLICATE from None


@router.get("", summary="List users")
def list_users(
    _: Manager,
    db: DbSession,
    q: Annotated[
        str | None, Query(max_length=100, description="Search in name and username")
    ] = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[UserRead]:
    query = select(User)
    if q:
        pattern = like_pattern(q.strip())
        query = query.where(or_(User.full_name.ilike(pattern), User.username.ilike(pattern)))
    if is_active is not None:
        query = query.where(User.is_active == is_active)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    users = db.scalars(query.order_by(User.full_name, User.id).limit(limit).offset(offset)).all()
    return Page(items=users, total=total, limit=limit, offset=offset)


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a user")
def create_user(body: UserCreate, _: Manager, db: DbSession) -> UserRead:
    _check_department(db, body.department_id)
    user = User(
        full_name=body.full_name,
        username=body.username,
        email=body.email,
        password_hash=security.hash_password(body.password),
        role=body.role,
        department_id=body.department_id,
    )
    db.add(user)
    _commit_or_conflict(db)
    return user


@router.get("/{user_id}", summary="Get a user")
def get_user(user_id: int, _: Manager, db: DbSession) -> UserRead:
    return _get_user_or_404(db, user_id)


@router.patch("/{user_id}", summary="Update, activate or deactivate a user")
def update_user(user_id: int, body: UserUpdate, actor: Manager, db: DbSession) -> UserRead:
    """Users are never deleted; set `is_active` to false to deactivate.
    Deactivating a user signs them out everywhere."""
    user = _get_user_or_404(db, user_id)
    changes = body.model_dump(exclude_unset=True)

    for required in ("full_name", "role", "is_active"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"{required} cannot be null")

    if user.id == actor.id and (
        changes.get("is_active") is False or changes.get("role", Role.ADMIN) != Role.ADMIN
    ):
        # Guarantees at least one active admin always exists.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate yourself or remove your own admin role",
        )
    if "department_id" in changes:
        _check_department(db, changes["department_id"])

    for field, value in changes.items():
        setattr(user, field, value)
    if changes.get("is_active") is False:
        auth_service.revoke_all_refresh_tokens(db, user.id)

    _commit_or_conflict(db)
    db.refresh(user)  # reload relationships (department) after the FK changed
    return user


@router.post(
    "/{user_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Set a new password for a user",
)
def reset_user_password(user_id: int, body: PasswordReset, _: Manager, db: DbSession) -> None:
    """Signs the user out everywhere."""
    user = _get_user_or_404(db, user_id)
    user.password_hash = security.hash_password(body.new_password)
    auth_service.revoke_all_refresh_tokens(db, user.id)
    db.commit()
