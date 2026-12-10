from typing import Annotated

import structlog
from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession
from app.api.responses import errors
from app.core import security
from app.core.config import get_settings
from app.core.permissions import permissions_for
from app.db.audit import record_event
from app.models import User
from app.models.enums import AuditAction
from app.schemas.auth import ChangePasswordRequest, LoginRequest, RefreshRequest, TokenPair
from app.schemas.common import ErrorResponse
from app.schemas.user import CurrentUserRead, UserRead
from app.services import auth as auth_service
from app.services import condition_ratings, login_throttle

router = APIRouter(prefix="/auth", tags=["auth"])
log = structlog.get_logger(__name__)

UserAgent = Annotated[str | None, Header(include_in_schema=False)]


def client_address(request: Request) -> str:
    """Who is calling, for the rate limiter. Behind the reverse proxy the
    socket address is the proxy's, so its X-Forwarded-For is used instead -
    only when TRUST_PROXY_HEADERS says there is such a proxy."""
    if get_settings().trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        # The right-most entry is the one our own proxy appended.
        if last := forwarded.split(",")[-1].strip():
            return last
    return request.client.host if request.client else "unknown"


def _record_failed_login(db: Session, username: str, address: str, *, blocked: bool) -> None:
    """In the activity log, against the account if the username exists."""
    known = db.scalar(select(User.id).where(func.lower(User.username) == username))
    record_event(
        db,
        AuditAction.LOGIN_FAILED,
        entity_type="users",
        entity_id=known or 0,
        details={"username": username[:80], "address": address, "blocked": blocked},
    )


@router.post(
    "/login",
    summary="Sign in with username and password",
    responses={
        429: {
            "model": ErrorResponse,
            "description": "Too many failed attempts. Wait `Retry-After` seconds.",
        }
    },
)
def login(
    body: LoginRequest, request: Request, db: DbSession, user_agent: UserAgent = None
) -> TokenPair:
    """Returns a short-lived access token and a long-lived refresh token.
    Send the access token as `Authorization: Bearer <token>` on every request.

    Then read `GET /auth/me`: when `must_change_password` is true (in
    production, after signing in with a default or weak password, or after
    somebody else set the password) every other request is answered 403
    "Change your password to continue." until `POST /auth/change-password`.

    After several failed attempts the username is blocked from that address
    for a few minutes (429 with a `Retry-After` header, in seconds)."""
    username = auth_service.normalize_username(body.username)
    address = client_address(request)
    # Held until this request commits: the failure it records is seen by the
    # next attempt on the same username before that one is checked.
    login_throttle.lock(db, username, address)
    try:
        login_throttle.check(db, username, address)
    except login_throttle.TooManyAttempts as blocked:
        log.warning("login_blocked", username=username, address=address)
        _record_failed_login(db, username, address, blocked=True)
        db.commit()
        minutes = -(-blocked.retry_after_seconds // 60)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed sign-in attempts. Try again in {minutes} minute(s).",
            headers={"Retry-After": str(blocked.retry_after_seconds)},
        ) from None

    user = auth_service.authenticate(db, body.username, body.password)
    if user is None:
        login_throttle.record_failure(db, username, address)
        _record_failed_login(db, username, address, blocked=False)
        db.commit()
        log.warning("login_failed", username=username, address=address)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password")
    login_throttle.record_success(db, username, address)
    if auth_service.must_change_at_login(body.password) and not user.must_change_password:
        user.must_change_password = True
    tokens = auth_service.issue_tokens(db, user, user_agent)
    record_event(
        db,
        AuditAction.LOGIN,
        entity_type="users",
        entity_id=user.id,
        actor_id=user.id,
        details={"address": address},
    )
    db.commit()
    log.info("login_succeeded", user_id=user.id)
    return tokens


@router.post("/refresh", summary="Exchange a refresh token for a new token pair")
def refresh_tokens(body: RefreshRequest, db: DbSession, user_agent: UserAgent = None) -> TokenPair:
    """Refresh tokens are single-use: store the new one and discard the old."""
    try:
        tokens = auth_service.rotate_refresh_token(db, body.refresh_token, user_agent)
    except auth_service.InvalidRefreshToken:
        # A token that was exchanged long ago and is presented again has been
        # copied: whoever holds the newer one, it is no longer safe. Everyone
        # signs in again.
        owner = auth_service.reused_token_owner(db, body.refresh_token)
        if owner is not None:
            auth_service.revoke_all_refresh_tokens(db, owner)
            db.commit()
            log.warning("refresh_token_reused", user_id=owner)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token"
        ) from None
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke a refresh token")
def logout(body: RefreshRequest, db: DbSession) -> None:
    """Always succeeds, even if the token is already invalid."""
    user_id = auth_service.revoke_refresh_token(db, body.refresh_token)
    if user_id is not None:
        record_event(
            db, AuditAction.LOGOUT, entity_type="users", entity_id=user_id, actor_id=user_id
        )
    db.commit()


@router.get("/me", summary="The signed-in user and their permissions")
def get_me(user: CurrentUser, db: DbSession) -> CurrentUserRead:
    """`expert_category_ids`: the categories whose items this person rates the
    condition of (category expert). Empty for most people; administrators
    rate every category (`conditions:rate_all`)."""
    return CurrentUserRead(
        **UserRead.model_validate(user).model_dump(),
        permissions=sorted(permissions_for(user.role)),
        expert_category_ids=condition_ratings.expert_category_ids(db, user),
    )


@router.post(
    "/change-password",
    summary="Change your own password",
    responses=errors({400: "Current password is incorrect"}),
)
def change_password(
    body: ChangePasswordRequest, user: CurrentUser, db: DbSession, user_agent: UserAgent = None
) -> TokenPair:
    """Signs out every other session and returns a fresh token pair for this
    one (the access token used for this request stops working too). Clears
    `must_change_password`."""
    if not security.verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    # Otherwise "you must change your password" could be answered with the
    # same weak one, and the account would carry on as before.
    problem = auth_service.new_password_problem(body.current_password, body.new_password)
    if problem:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[{"loc": ["body", "new_password"], "msg": problem, "type": "value_error"}],
        )
    auth_service.set_password(db, user, body.new_password, by_owner=True)
    tokens = auth_service.issue_tokens(db, user, user_agent)
    db.commit()
    return tokens
