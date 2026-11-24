"""The scheduler tells the administrators when the nightly backup fails or
stops, once per problem. The backup container's state files are faked in a
temporary folder."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BackupNotice, Notification, User
from app.models.enums import NotificationKind
from app.services import backup_watch

NOW = datetime(2026, 11, 23, 4, 0, tzinfo=UTC)


def stamp(moment: datetime) -> str:
    return str(int(moment.timestamp()))


def inbox(db: Session, user: User) -> list[Notification]:
    return list(
        db.scalars(
            select(Notification).where(Notification.user_id == user.id).order_by(Notification.id)
        )
    )


def test_nothing_is_said_while_backups_are_fine_or_not_watched(
    db: Session, admin: User, tmp_path: Path
) -> None:
    # Not configured; nothing has ever run; a backup an hour ago.
    assert backup_watch.check(db, "", NOW) is None
    assert backup_watch.check(db, str(tmp_path), NOW) is None
    assert backup_watch.check(db, str(tmp_path / "missing"), NOW) is None
    (tmp_path / "last-success").write_text(stamp(NOW - timedelta(hours=1)) + "\n")
    assert backup_watch.check(db, str(tmp_path), NOW) is None
    assert inbox(db, admin) == []


def test_a_failed_backup_is_announced_once_to_administrators_only(
    db: Session, admin: User, staff: User, manager: User, tmp_path: Path
) -> None:
    failed_at = NOW - timedelta(minutes=5)
    (tmp_path / "last-success").write_text(stamp(NOW - timedelta(hours=20)))
    (tmp_path / "last-failure").write_text(
        f"{stamp(failed_at)} pg_dump failed: connection refused by db\n"
    )
    assert backup_watch.check(db, str(tmp_path), NOW) == f"failure:{stamp(failed_at)}"

    (note,) = inbox(db, admin)
    assert note.kind == NotificationKind.BACKUP and note.url == "/notifications"
    assert note.title == "Backup failed"
    # The server's reason stays on the server.
    assert "pg_dump" not in note.body and "connection" not in note.body
    assert inbox(db, staff) == [] and inbox(db, manager) == []

    # Ten minutes later, and after a restart: the same failure says nothing more.
    assert backup_watch.check(db, str(tmp_path), NOW + timedelta(minutes=10)) is None
    assert len(inbox(db, admin)) == 1
    assert db.scalars(select(BackupNotice.key)).all() == [f"failure:{stamp(failed_at)}"]

    # The next night fails as well: that is a new failure.
    later = NOW + timedelta(days=1)
    (tmp_path / "last-failure").write_text(f"{stamp(later)} disk full")
    assert backup_watch.check(db, str(tmp_path), later) == f"failure:{stamp(later)}"
    assert len(inbox(db, admin)) == 2

    # Fixed: the failure file is gone and there is a fresh success.
    (tmp_path / "last-failure").unlink()
    (tmp_path / "last-success").write_text(stamp(later))
    assert backup_watch.check(db, str(tmp_path), later + timedelta(minutes=10)) is None


def test_no_backup_for_over_a_day_is_announced_once_a_day(
    db: Session, admin: User, tmp_path: Path
) -> None:
    (tmp_path / "last-success").write_text(stamp(NOW - timedelta(hours=25)))
    assert backup_watch.check(db, str(tmp_path), NOW) is None  # late, not yet stale
    (tmp_path / "last-success").write_text(stamp(NOW - timedelta(hours=27)))
    key = backup_watch.check(db, str(tmp_path), NOW)
    assert key is not None and key.startswith("stale:")
    assert backup_watch.check(db, str(tmp_path), NOW + timedelta(minutes=10)) is None
    (note,) = inbox(db, admin)
    assert note.title == "No backup for over a day" and note.kind == NotificationKind.BACKUP

    # A file that is not what the backup writes is not a reason to cry wolf.
    (tmp_path / "last-success").write_text("not a number")
    assert backup_watch.problem(tmp_path, NOW) is None
