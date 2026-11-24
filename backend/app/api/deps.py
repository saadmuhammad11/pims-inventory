"""Shared FastAPI dependencies: database session, current user, permissions.

Protecting a route:

    # only needs a signed-in user
    def get_me(user: CurrentUser): ...

    # needs a permission, and wants the user object
    def create_item(user: Annotated[User, Depends(require(Permission.ITEMS_CREATE))]): ...

    # needs a permission, user object not used (works on a whole router too)
    @router.get("", dependencies=[Depends(require(Permission.USERS_MANAGE))])
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core import security
from app.core.permissions import Permission, has_permission
from app.db.session import get_db
from app.models.user import User
from app.services.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.storage import Storage, get_storage

DbSession = Annotated[Session, Depends(get_db)]

_bearer = HTTPBearer(auto_error=False, description="Access token from POST /api/v1/auth/login")

# What somebody who must change their password can still reach: who they are,
# and the way to change it. (Login, refresh and logout take no access token.)
PASSWORD_CHANGE_ROUTES = ("/auth/me", "/auth/change-password")
MUST_CHANGE_PASSWORD = "Change your password to continue."


def get_current_user(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        claims = security.decode_token(credentials.credentials, "access")
    except security.TokenError:
        raise unauthorized from None

    # Loaded on every request so deactivation and role changes apply immediately.
    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise unauthorized
    # A token from before the password changed belongs to whoever knew the old one.
    if (
        user.password_changed_at is not None
        and claims.issued_at is not None
        and claims.issued_at < user.password_changed_at
    ):
        raise unauthorized
    if user.must_change_password and not request.url.path.endswith(PASSWORD_CHANGE_ROUTES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=MUST_CHANGE_PASSWORD)

    db.info["actor_id"] = user.id  # attributes audit_log rows (see app.db.audit)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require(*permissions: Permission) -> Callable[[User], User]:
    """Dependency factory: the caller must hold every listed permission."""

    def dependency(user: CurrentUser) -> User:
        missing = [p for p in permissions if not has_permission(user, p)]
        if missing:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail=f"Missing permission: {', '.join(missing)}",
            )
        return user

    return dependency


StorageDep = Annotated[Storage, Depends(get_storage)]


def run_service[T](action: Callable[[], T]) -> T:
    """Runs a service call, turning service exceptions into HTTP errors."""
    try:
        return action()
    except ValidationFailed as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=exc.errors) from None
    except Forbidden as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc)) from None
    except Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from None
    except NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from None
