from typing import Annotated

import structlog
from fastapi import APIRouter, Header, HTTPException, Request, status

from app.api.deps import CurrentUser, DbSession
from app.core import security
from app.core.config import get_settings
from app.core.permissions import permissions_for
from app.schemas.auth import ChangePasswordRequest, LoginRequest, RefreshRequest, TokenPair
from app.schemas.common import ErrorResponse
from app.schemas.user import CurrentUserRead, UserRead
from app.services import auth as auth_service
from app.services import login_throttle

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

    After several failed attempts the username is blocked from that address
    for a few minutes (429 with a `Retry-After` header, in seconds)."""
    username = auth_service.normalize_username(body.username)
    address = client_address(request)
    try:
        login_throttle.check(db, username, address)
    except login_throttle.TooManyAttempts as blocked:
        log.warning("login_blocked", username=username, address=address)
        minutes = -(-blocked.retry_after_seconds // 60)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed sign-in attempts. Try again in {minutes} minute(s).",
            headers={"Retry-After": str(blocked.retry_after_seconds)},
        ) from None

    user = auth_service.authenticate(db, body.username, body.password)
    if user is None:
        login_throttle.record_failure(db, username, address)
        db.commit()
        log.warning("login_failed", username=username, address=address)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password")
    login_throttle.record_success(db, username, address)
    tokens = auth_service.issue_tokens(db, user, user_agent)
    db.commit()
    log.info("login_succeeded", user_id=user.id)
    return tokens


@router.post("/refresh", summary="Exchange a refresh token for a new token pair")
def refresh_tokens(body: RefreshRequest, db: DbSession, user_agent: UserAgent = None) -> TokenPair:
    """Refresh tokens are single-use: store the new one and discard the old."""
    try:
        tokens = auth_service.rotate_refresh_token(db, body.refresh_token, user_agent)
    except auth_service.InvalidRefreshToken:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token"
        ) from None
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke a refresh token")
def logout(body: RefreshRequest, db: DbSession) -> None:
    """Always succeeds, even if the token is already invalid."""
    auth_service.revoke_refresh_token(db, body.refresh_token)
    db.commit()


@router.get("/me", summary="The signed-in user and their permissions")
def get_me(user: CurrentUser) -> CurrentUserRead:
    return CurrentUserRead(
        **UserRead.model_validate(user).model_dump(),
        permissions=sorted(permissions_for(user.role)),
    )


@router.post("/change-password", summary="Change your own password")
def change_password(
    body: ChangePasswordRequest, user: CurrentUser, db: DbSession, user_agent: UserAgent = None
) -> TokenPair:
    """Signs out every other session and returns a fresh token pair for this one."""
    if not security.verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    user.password_hash = security.hash_password(body.new_password)
    auth_service.revoke_all_refresh_tokens(db, user.id)
    tokens = auth_service.issue_tokens(db, user, user_agent)
    db.commit()
    return tokens
