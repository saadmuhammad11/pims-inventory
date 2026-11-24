from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings, is_weak_password
from app.models.user import RefreshToken, User
from app.schemas.auth import TokenPair

log = structlog.get_logger(__name__)

# Verified when the username is unknown, so that response time does not reveal
# whether an account exists.
_DUMMY_HASH = security.hash_password("not-a-real-password")


# Two tabs of one browser share a refresh token and can both present it at the
# same moment; the loser of that race is not a thief.
REUSE_GRACE = timedelta(seconds=60)


class InvalidRefreshToken(Exception):
    pass


def normalize_username(username: str) -> str:
    return username.strip().lower()


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(func.lower(User.username) == normalize_username(username)))
    if user is None:
        security.verify_password(password, _DUMMY_HASH)
        return None
    if not security.verify_password(password, user.password_hash) or not user.is_active:
        return None
    return user


def must_change_at_login(password: str) -> bool:
    """In production, somebody who has just signed in with a default or weak
    password (a seed password never changed, "1234", ...) has to choose a real
    one before doing anything else. Development and test never ask."""
    return get_settings().app_env == "production" and is_weak_password(password)


def new_password_problem(current: str, new: str) -> str | None:
    """Why a person may not choose `new` as their password, or None. The same
    password again, never; in production, nothing weak either (the test
    `must_change_at_login` applies at sign-in)."""
    if new == current:
        return "Choose a password different from the current one"
    if get_settings().app_env == "production" and is_weak_password(new):
        return "Choose a stronger password: at least 8 characters, not a default one"
    return None


def set_password(db: Session, user: User, new_password: str, *, by_owner: bool) -> None:
    """The one place a password changes after the account exists. Signs the
    user out everywhere, and dates the change: access tokens issued before it
    stop working at once (`api/deps.get_current_user`).

    `by_owner=False` is somebody else setting it (an administrator's or a
    manager's reset): in production the person must then choose their own."""
    user.password_hash = security.hash_password(new_password)
    # Whole seconds, like a token's `iat`: a token issued in this same second
    # (the one this very request hands back) is still good.
    user.password_changed_at = datetime.now(UTC).replace(microsecond=0)
    user.must_change_password = not by_owner and get_settings().app_env == "production"
    revoke_all_refresh_tokens(db, user.id)


def issue_tokens(
    db: Session, user: User, user_agent: str | None = None, *, issued_at: datetime | None = None
) -> TokenPair:
    """Adds the refresh-token row to the session; the caller commits.
    `issued_at` is given by a rotation, so the new row carries the very moment
    the old one was revoked (see `_was_rotated`)."""
    access_token, expires_in = security.create_access_token(user.id, user.role.value)
    refresh_token, claims = security.create_refresh_token(user.id)
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=claims.jti,
            expires_at=claims.expires_at,
            user_agent=user_agent[:255] if user_agent else None,
            **({"created_at": issued_at} if issued_at else {}),
        )
    )
    return TokenPair(access_token=access_token, refresh_token=refresh_token, expires_in=expires_in)


def _live_refresh_row(db: Session, token: str) -> RefreshToken:
    try:
        claims = security.decode_token(token, "refresh")
    except security.TokenError as exc:
        raise InvalidRefreshToken(str(exc)) from exc
    row = db.scalar(select(RefreshToken).where(RefreshToken.jti == claims.jti).with_for_update())
    if row is None or row.revoked_at is not None:
        raise InvalidRefreshToken("token revoked")
    # Every refresh issues a new row, so `created_at` is when the session was
    # last used. Not revoked: an idle token is simply no longer accepted (a
    # revoked one presented later would look like a stolen copy).
    idle = get_settings().refresh_token_idle_hours
    if idle and datetime.now(UTC) - row.created_at > timedelta(hours=idle):
        raise InvalidRefreshToken("session idle")
    return row


def _was_rotated(db: Session, row: RefreshToken) -> bool:
    """Whether this revoked token was exchanged for a new one (as opposed to
    signed out, or revoked with a password change): a rotation gives the new
    row the same moment as the old row's `revoked_at`."""
    return (
        db.scalar(
            select(RefreshToken.id).where(
                RefreshToken.user_id == row.user_id,
                RefreshToken.id != row.id,
                RefreshToken.created_at == row.revoked_at,
            )
        )
        is not None
    )


def reused_token_owner(db: Session, token: str) -> int | None:
    """If `token` is a refresh token that was already exchanged for a new one
    some time ago, the id of its user - somebody is replaying it, so either the
    thief or the owner holds the newer one and nobody can tell which. Tabs of
    one browser racing each other within `REUSE_GRACE` are not that."""
    try:
        claims = security.decode_token(token, "refresh")
    except security.TokenError:
        return None
    row = db.scalar(select(RefreshToken).where(RefreshToken.jti == claims.jti))
    if row is None or row.revoked_at is None:
        return None
    if datetime.now(UTC) - row.revoked_at < REUSE_GRACE or not _was_rotated(db, row):
        return None
    return row.user_id


def _lock_user(db: Session, user_id: int) -> None:
    """Holds the user's row until the transaction ends. Taken first by both a
    refresh and a password change, so the two never interleave: otherwise a
    refresh at the very moment of a reset could insert a new refresh token
    that the reset's "revoke all" (already running) does not see - and a
    stolen session would survive the reset."""
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def rotate_refresh_token(db: Session, token: str, user_agent: str | None = None) -> TokenPair:
    """Refresh tokens are single-use: the presented one is revoked and a new
    pair is issued."""
    try:
        _lock_user(db, security.decode_token(token, "refresh").user_id)
    except security.TokenError as exc:
        raise InvalidRefreshToken(str(exc)) from exc
    row = _live_refresh_row(db, token)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise InvalidRefreshToken("user inactive")
    now = datetime.now(UTC)
    row.revoked_at = now
    return issue_tokens(db, user, user_agent, issued_at=now)


def revoke_refresh_token(db: Session, token: str) -> int | None:
    """Returns the id of the user who signed out, or None if the token was
    already invalid."""
    try:
        row = _live_refresh_row(db, token)
    except InvalidRefreshToken:
        return None  # logout is idempotent
    row.revoked_at = datetime.now(UTC)
    return row.user_id


def revoke_all_refresh_tokens(db: Session, user_id: int) -> None:
    """Signs the user out everywhere (password change/reset, deactivation).
    Takes the user's row lock first - the same order as a refresh, see
    `_lock_user`."""
    _lock_user(db, user_id)
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
