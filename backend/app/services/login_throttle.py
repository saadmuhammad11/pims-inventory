"""Rate limiting for sign-in: slows password guessing.

Failures are counted in the database (so every API worker sees the same
numbers) over a sliding window:

- the same username from the same address: LOGIN_MAX_FAILURES, then blocked;
- one address, any usernames: LOGIN_IP_MAX_FAILURES (someone trying many accounts);
- one username, any addresses: the same higher limit (many machines, one account).

The first rule is deliberately the tight one: a stranger hammering "admin"
from their own machine locks out themselves, not the real administrator
signing in from another. A successful sign-in clears that pair's failures.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.ops import LoginAttempt


@dataclass
class TooManyAttempts(Exception):
    retry_after_seconds: int


def _oldest_if_over(
    db: Session, since: datetime, limit: int, *conditions: object
) -> datetime | None:
    """When `limit` or more failures match, the time of the limit-th most
    recent one: the block lifts when that one leaves the window."""
    recent = db.scalars(
        select(LoginAttempt.created_at)
        .where(LoginAttempt.created_at > since, *conditions)
        .order_by(LoginAttempt.created_at.desc())
        .limit(limit)
    ).all()
    return recent[-1] if len(recent) >= limit else None


def lock(db: Session, username: str, ip: str) -> None:
    """One sign-in attempt per username, and per address, at a time, until
    the transaction ends. Without it a burst of parallel attempts would all be
    counted against the same number of earlier failures and all be let through
    - one username guessed in parallel, or many usernames tried in parallel
    from one address. Always username first, then address: no deadlock."""
    for key in (f"login:{username}", f"login-ip:{ip}"):
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": key})


def check(db: Session, username: str, ip: str) -> None:
    """Raises TooManyAttempts if this sign-in may not even be tried."""
    settings = get_settings()
    window = timedelta(minutes=settings.login_window_minutes)
    now = datetime.now(UTC)
    since = now - window
    blocking = [
        _oldest_if_over(
            db,
            since,
            settings.login_max_failures,
            LoginAttempt.username == username,
            LoginAttempt.ip == ip,
        ),
        _oldest_if_over(db, since, settings.login_ip_max_failures, LoginAttempt.ip == ip),
        _oldest_if_over(
            db, since, settings.login_ip_max_failures, LoginAttempt.username == username
        ),
    ]
    until = max((oldest + window for oldest in blocking if oldest), default=None)
    if until is not None:
        raise TooManyAttempts(max(1, int((until - now).total_seconds()) + 1))


def record_failure(db: Session, username: str, ip: str) -> None:
    db.add(LoginAttempt(username=username[:200], ip=ip[:64]))


def record_success(db: Session, username: str, ip: str) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.username == username, LoginAttempt.ip == ip))


def prune(db: Session) -> int:
    """Removes failures too old to matter. Called by the scheduler."""
    cutoff = datetime.now(UTC) - timedelta(days=1)
    removed = db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < cutoff)).rowcount
    return removed or 0


def failures(db: Session, username: str) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(LoginAttempt).where(LoginAttempt.username == username)
        )
        or 0
    )
