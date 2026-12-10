from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession, run_service
from app.api.responses import errors
from app.core import security
from app.core.config import get_settings
from app.core.permissions import Permission, has_permission
from app.models.enums import Role
from app.models.org import Department
from app.models.user import User
from app.schemas.common import Page
from app.schemas.user import PasswordReset, UserCreate, UserRead, UserUpdate
from app.services import area_checks as area_checks_service
from app.services import auth as auth_service
from app.services import condition_ratings
from app.services.items import like_pattern

# For administrators (every account) and department managers (their own staff).
router = APIRouter(prefix="/users", tags=["users"])

DUPLICATE = HTTPException(status.HTTP_409_CONFLICT, detail="Username or email is already in use")
NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")


def _user_manager(user: CurrentUser) -> User:
    """Administrators manage every account. A department manager manages the
    staff accounts of their own department - see `_team_of`."""
    if not (
        has_permission(user, Permission.USERS_MANAGE)
        or has_permission(user, Permission.USERS_MANAGE_DEPARTMENT)
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail=f"Missing permission: {Permission.USERS_MANAGE}"
        )
    return user


Manager = Annotated[User, Depends(_user_manager)]


def _team_of(actor: User) -> int | None:
    """None for an administrator (everyone); otherwise the one department
    whose staff this manager looks after."""
    if has_permission(actor, Permission.USERS_MANAGE):
        return None
    if actor.department_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You have no department to manage")
    return actor.department_id


def _get_user_or_404(db: Session, user_id: int, actor: User) -> User:
    user = db.get(User, user_id)
    team = _team_of(actor)
    # A manager can open their own staff, and themselves - nobody else exists to them.
    outside = team is not None and (
        user is None
        or user.department_id != team
        or (user.role != Role.STAFF and user.id != actor.id)
    )
    if user is None or outside:
        raise NOT_FOUND
    return user


AREA_CHECK_FIELDS = (
    "location_id",
    "area_check_exempt",
    "area_check_exempt_until",
    "area_check_shift_ids",
)


def _check_department(db: Session, department_id: int | None) -> None:
    if department_id is not None and db.get(Department, department_id) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Department not found")


def _check_manager_seat(
    db: Session, role: Role, department_id: int | None, is_active: bool, user_id: int | None
) -> None:
    """A manager belongs to a department, and a department has one manager."""
    if role != Role.MANAGER or not is_active:
        return
    if department_id is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="An HOD (Head of Department) needs a department"
        )
    other = db.scalar(
        select(User).where(
            User.role == Role.MANAGER,
            User.is_active,
            User.department_id == department_id,
            User.id != (user_id or 0),
        )
    )
    if other is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"This department already has an HOD ({other.full_name}). "
            "Change their role or deactivate them first.",
        )


LAST_ADMIN = (
    "There must always be at least one active administrator. "
    "Make another user an administrator first."
)
# The same key as the users_keep_an_admin trigger (migration d1f8a3b5c602).
ADMINS_LOCK = "pims:active-admins"


def _keep_an_admin(db: Session, user: User, changes: dict) -> None:
    """Refuses a change that would leave no active administrator. Serialised
    on one advisory lock (held to the commit), so two administrators
    demoting or deactivating each other at the same moment cannot both pass:
    the second waits, then counts again and is refused. The database trigger
    makes the same check under the same lock for any other path."""
    was_admin = user.role == Role.ADMIN and user.is_active
    stays_admin = changes.get("role", user.role) == Role.ADMIN and changes.get(
        "is_active", user.is_active
    )
    if not was_admin or stays_admin:
        return
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": ADMINS_LOCK})
    others = db.scalar(
        select(func.count())
        .select_from(User)
        .where(User.role == Role.ADMIN, User.is_active, User.id != user.id)
    )
    if not others:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=LAST_ADMIN)


def _conflict(db: Session, exc: IntegrityError) -> HTTPException:
    db.rollback()
    if "active administrator" in str(exc.orig):
        return HTTPException(status.HTTP_409_CONFLICT, detail=LAST_ADMIN)
    return DUPLICATE


def _commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        raise _conflict(db, exc) from None


def _flush_or_conflict(db: Session) -> None:
    """Write the user's own changes before anything queries: a query would flush
    them anyway, and a duplicate username or email must still be a 409."""
    try:
        db.flush()
    except IntegrityError as exc:
        raise _conflict(db, exc) from None


@router.get("", summary="List users")
def list_users(
    actor: Manager,
    db: DbSession,
    q: Annotated[
        str | None, Query(max_length=100, description="Search in name and username")
    ] = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[UserRead]:
    """Administrators get every user. A department manager gets the people of
    their own department."""
    query = select(User)
    team = _team_of(actor)
    if team is not None:
        query = query.where(
            User.department_id == team, or_(User.role == Role.STAFF, User.id == actor.id)
        )
    if q:
        pattern = like_pattern(q.strip())
        query = query.where(or_(User.full_name.ilike(pattern), User.username.ilike(pattern)))
    if is_active is not None:
        query = query.where(User.is_active == is_active)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    users = db.scalars(query.order_by(User.full_name, User.id).limit(limit).offset(offset)).all()
    return Page(items=users, total=total, limit=limit, offset=offset)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a user",
    responses=errors({400: "Unknown department, or an HOD without a department"}),
)
def create_user(body: UserCreate, actor: Manager, db: DbSession) -> UserRead:
    """A department manager can only add staff, and only to their own
    department: `role` and `department_id` are set for them."""
    team = _team_of(actor)
    role, department_id = body.role, body.department_id
    if team is not None:
        if body.role != Role.STAFF or body.department_id not in (None, team):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail="You can only add staff to your own department",
            )
        role, department_id = Role.STAFF, team
    _check_department(db, department_id)
    _check_manager_seat(db, role, department_id, True, None)
    experts = body.expert_category_ids or []
    if experts:
        _may_choose_experts(actor)
        run_service(lambda: condition_ratings.check_expert_categories(db, role, experts))
    user = User(
        full_name=body.full_name,
        username=body.username,
        email=body.email,
        password_hash=security.hash_password(body.password),
        role=role,
        department_id=department_id,
        # The person who chose the first password must not keep knowing it:
        # in production the new user chooses their own at first sign-in, as
        # after a reset (services/auth.set_password).
        must_change_password=get_settings().app_env == "production",
    )
    db.add(user)
    if experts:
        _flush_or_conflict(db)  # also gives the user's id, for the assignments
        condition_ratings.set_expert_categories(db, actor, user, experts)
    _commit_or_conflict(db)
    return user


def _may_choose_experts(actor: User) -> None:
    if not has_permission(actor, Permission.REFERENCE_MANAGE):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="Only an administrator chooses category experts"
        )


@router.get("/{user_id}", summary="Get a user")
def get_user(user_id: int, actor: Manager, db: DbSession) -> UserRead:
    return _get_user_or_404(db, user_id, actor)


@router.patch(
    "/{user_id}",
    summary="Update, activate or deactivate a user",
    responses=errors(
        {
            400: "A required field set to null, an unknown department, an HOD without a "
            "department, or deactivating yourself / removing your own admin role"
        }
    ),
)
def update_user(user_id: int, body: UserUpdate, actor: Manager, db: DbSession) -> UserRead:
    """Users are never deleted; set `is_active` to false to deactivate.
    Deactivating a user signs them out everywhere. A department manager can
    rename and deactivate their staff, and reactivate the ones they
    deactivated themselves (one an administrator deactivated: 403), but not
    change anyone's role or department."""
    user = _get_user_or_404(db, user_id, actor)
    changes = body.model_dump(exclude_unset=True)
    # Not a column: applied after the user's own fields.
    experts: list[int] | None = changes.pop("expert_category_ids", None)
    if "expert_category_ids" in body.model_fields_set:
        _may_choose_experts(actor)
        experts = experts or []

    for required in ("full_name", "role", "is_active", "area_check_exempt"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"{required} cannot be null")

    reactivating = changes.get("is_active") is True and not user.is_active
    if reactivating and _team_of(actor) is not None and user.deactivated_by_id != actor.id:
        # The owner, 2026-11-24: an account an administrator switched off is
        # switched back on by an administrator.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Only an administrator can reactivate this account: "
            "you can reactivate only accounts you deactivated yourself",
        )

    if _team_of(actor) is not None:
        moved = {
            field
            for field in ("role", "department_id")
            if field in changes and changes[field] != getattr(user, field)
        }
        if moved or user.id == actor.id:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail="Only an administrator can change a role or department, "
                "or an HOD's own account",
            )
    elif user.id == actor.id and (
        changes.get("is_active") is False or changes.get("role", Role.ADMIN) != Role.ADMIN
    ):
        # Guarantees at least one active admin always exists.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate yourself or remove your own admin role",
        )
    if "department_id" in changes:
        _check_department(db, changes["department_id"])
    area_changes = {field for field in AREA_CHECK_FIELDS if field in changes}
    if area_changes:
        if _team_of(actor) is not None:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail="Only an administrator can change a person's area check settings",
            )
        run_service(lambda: area_checks_service.check_user_settings(db, changes))
    _check_manager_seat(
        db,
        changes.get("role", user.role),
        changes.get("department_id", user.department_id),
        changes.get("is_active", user.is_active),
        user.id,
    )

    new_role = changes.get("role", user.role)
    if experts:
        run_service(lambda: condition_ratings.check_expert_categories(db, new_role, experts))
    if new_role != Role.MANAGER and user.role == Role.MANAGER and experts is None:
        experts = []  # only a manager is an expert (an administrator rates everything)

    deactivating = changes.get("is_active") is False and user.is_active
    _keep_an_admin(db, user, changes)
    for field, value in changes.items():
        setattr(user, field, value)
    if deactivating:
        user.deactivated_by_id = actor.id
    elif reactivating:
        user.deactivated_by_id = None
    if changes.get("is_active") is False:
        auth_service.revoke_all_refresh_tokens(db, user.id)
    if experts is not None:
        _flush_or_conflict(db)
        condition_ratings.set_expert_categories(db, actor, user, experts)

    _commit_or_conflict(db)
    db.refresh(user)  # reload relationships (department) after the FK changed
    return user


@router.post(
    "/{user_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Set a new password for a user",
)
def reset_user_password(user_id: int, body: PasswordReset, actor: Manager, db: DbSession) -> None:
    """Signs the user out everywhere. A department manager can do this for
    their own staff. In production the person must then choose their own
    password at their next sign-in (`must_change_password`)."""
    user = _get_user_or_404(db, user_id, actor)
    if _team_of(actor) is not None and user.id == actor.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="Change your own password from your account page"
        )
    auth_service.set_password(db, user, body.new_password, by_owner=False)
    db.commit()
