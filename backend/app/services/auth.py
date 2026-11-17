from datetime import UTC, datetime

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import security
from app.models.user import RefreshToken, User
from app.schemas.auth import TokenPair

log = structlog.get_logger(__name__)

# Verified when the username is unknown, so that response time does not reveal
# whether an account exists.
_DUMMY_HASH = security.hash_password("not-a-real-password")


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


def issue_tokens(db: Session, user: User, user_agent: str | None = None) -> TokenPair:
    """Adds the refresh-token row to the session; the caller commits."""
    access_token, expires_in = security.create_access_token(user.id, user.role.value)
    refresh_token, claims = security.create_refresh_token(user.id)
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=claims.jti,
            expires_at=claims.expires_at,
            user_agent=user_agent[:255] if user_agent else None,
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
    return row


def rotate_refresh_token(db: Session, token: str, user_agent: str | None = None) -> TokenPair:
    """Refresh tokens are single-use: the presented one is revoked and a new
    pair is issued."""
    row = _live_refresh_row(db, token)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise InvalidRefreshToken("user inactive")
    row.revoked_at = datetime.now(UTC)
    return issue_tokens(db, user, user_agent)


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
    """Signs the user out everywhere (password change/reset, deactivation)."""
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
