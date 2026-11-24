"""Telling the administrators when the nightly backup fails.

The backup runs in its own container (`scripts/backup.sh`) and leaves two
small files in the backups folder, which the scheduler can read:

    last-success   epoch seconds of the last backup that completed and was
                   read back
    last-failure   "<epoch seconds> <one-line reason>", removed by the next
                   success

`check` runs every few minutes. A problem is announced once: what has been
announced is a row (`backup_notices`), not memory, so a restarted scheduler
does not repeat it. The notification says only that a backup failed - never
the reason line, which is the server's business, not the push service's.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import clock
from app.core.permissions import Permission
from app.models import BackupNotice
from app.models.enums import NotificationKind
from app.services import notifications

log = structlog.get_logger(__name__)

# The backup container calls itself unhealthy at the same age.
STALE_AFTER = timedelta(hours=26)
URL = "/notifications"

FAILED_TITLE = "Backup failed"
FAILED_BODY = "The last backup did not complete. Open the server and run ./run.sh backup."
STALE_TITLE = "No backup for over a day"
STALE_BODY = "No backup has completed in the last 26 hours. Check the backup service on the server."


def _epoch(path: Path) -> int | None:
    """The epoch seconds a state file starts with; None if there is no such
    file or it does not start with a number."""
    try:
        first = path.read_text(encoding="utf-8", errors="replace").split(maxsplit=1)[0]
        return int(first)
    except (OSError, IndexError, ValueError):
        return None


def problem(state_dir: Path, now: datetime) -> tuple[str, str, str] | None:
    """(key, title, body) of what is wrong with the backups, or None. A
    failure is named by its moment; "no backup for a day" by the day, so it
    is said again each day it stays true."""
    failed_at = _epoch(state_dir / "last-failure")
    if failed_at is not None:
        return f"failure:{failed_at}", FAILED_TITLE, FAILED_BODY
    succeeded_at = _epoch(state_dir / "last-success")
    if succeeded_at is None:
        return None  # nothing has run yet: the first backup is not late
    if now - datetime.fromtimestamp(succeeded_at, UTC) > STALE_AFTER:
        return f"stale:{clock.today().isoformat()}", STALE_TITLE, STALE_BODY
    return None


def check(
    db: Session, state_dir: str, now: datetime | None = None, channels: object = None
) -> str | None:
    """Notifies everyone who manages alerts about a backup problem nobody has
    been told about yet. Returns the problem's key when it notified. Commits."""
    if not state_dir:
        return None
    found = problem(Path(state_dir), now or datetime.now(UTC))
    if found is None:
        return None
    key, title, body = found
    # Two schedulers at once: only the one whose row goes in sends.
    fresh = db.execute(
        insert(BackupNotice)
        .values(key=key)
        .on_conflict_do_nothing(index_elements=["key"])
        .returning(BackupNotice.id)
    ).scalar()
    if fresh is None:
        db.rollback()
        return None
    notifications.send(
        db,
        notifications.users_with(db, Permission.ALERTS_MANAGE),
        kind=NotificationKind.BACKUP,
        title=title,
        body=body,
        url=URL,
        channels=channels,
    )
    log.warning("backup_problem_notified", key=key)
    return key
