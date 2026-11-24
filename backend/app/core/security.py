"""Password hashing (Argon2id) and JWT encoding. No database access here."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

ALGORITHM = "HS256"
TokenType = Literal["access", "refresh"]

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


class TokenError(Exception):
    pass


@dataclass(frozen=True)
class TokenClaims:
    user_id: int
    jti: str
    expires_at: datetime
    # Whole seconds (that is all a JWT carries); None for a token without `iat`.
    issued_at: datetime | None = None


def _encode(
    user_id: int, token_type: TokenType, lifetime: timedelta, **extra: str
) -> tuple[TokenClaims, str]:
    now = datetime.now(UTC)
    claims = TokenClaims(user_id=user_id, jti=uuid.uuid4().hex, expires_at=now + lifetime)
    payload = {
        "sub": str(user_id),
        "type": token_type,
        "jti": claims.jti,
        "iat": now,
        "exp": claims.expires_at,
        **extra,
    }
    token = jwt.encode(payload, get_settings().jwt_secret, algorithm=ALGORITHM)
    return claims, token


def create_access_token(user_id: int, role: str) -> tuple[str, int]:
    """Returns (token, lifetime in seconds)."""
    lifetime = timedelta(minutes=get_settings().access_token_ttl_minutes)
    _, token = _encode(user_id, "access", lifetime, role=role)
    return token, int(lifetime.total_seconds())


def create_refresh_token(user_id: int) -> tuple[str, TokenClaims]:
    lifetime = timedelta(days=get_settings().refresh_token_ttl_days)
    claims, token = _encode(user_id, "refresh", lifetime)
    return token, claims


def decode_token(token: str, expected_type: TokenType) -> TokenClaims:
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "jti", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc
    # An access token must never be accepted as a refresh token or vice versa.
    if payload["type"] != expected_type:
        raise TokenError(f"expected a {expected_type} token")
    return TokenClaims(
        user_id=int(payload["sub"]),
        jti=payload["jti"],
        expires_at=datetime.fromtimestamp(payload["exp"], UTC),
        issued_at=datetime.fromtimestamp(payload["iat"], UTC) if "iat" in payload else None,
    )
