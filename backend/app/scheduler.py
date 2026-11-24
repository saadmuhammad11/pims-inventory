"""Background scheduler - the `scheduler` service in docker compose.

    python -m app.scheduler

Runs the alert check once a day at ALERT_CHECK_TIME (APP_TIMEZONE), and once
at start-up so a machine that was switched off at that hour catches up. The
check is idempotent, so extra runs are harmless.

It is a separate process on purpose: the API may run several workers (or
reload on every file save in development), and the job must run exactly once.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import structlog
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import RefreshToken
from app.services import (
    alerts,
    area_capture,
    area_reports,
    area_schedule,
    backup_watch,
    contracts,
    idempotency,
    login_throttle,
    notifications,
    pm,
)
from app.services import photos as photo_service
from app.storage import get_storage

log = structlog.get_logger(__name__)


def alert_check() -> None:
    """Never raises: a failed run is logged and tomorrow's run still happens."""
    try:
        with get_sessionmaker()() as db:
            alerts.run_check(db)
    except Exception:
        log.exception("alert_check_failed")
    # Planned maintenance falling due: the same daily moment, its own session.
    try:
        with get_sessionmaker()() as db:
            pm.notify_due(db)
    except Exception:
        log.exception("pm_check_failed")
    try:
        with get_sessionmaker()() as db:
            contracts.notify_expiring(db)
    except Exception:
        log.exception("contract_check_failed")


def housekeeping() -> None:
    """Drops what has served its purpose: old failed sign-ins, expired
    idempotency keys and sign-in tokens, old notifications, and photos
    uploaded for a form that was never saved. Never touches inventory records.

    Each step has its own session and commit, so one that fails is logged and
    the others still run."""
    storage = get_storage()
    steps: dict[str, Callable[[Session], int]] = {
        "login_attempts": login_throttle.prune,
        "idempotency_keys": idempotency.prune,
        "refresh_tokens": prune_refresh_tokens,
        "notifications": notifications.prune,
        "abandoned_photos": lambda db: photo_service.prune_unattached(db, storage),
        "abandoned_area_photos": lambda db: area_capture.prune_unsubmitted(db, storage),
        "retired_area_photos": lambda db: area_reports.apply_retention(db, storage),
    }
    done: dict[str, int | None] = {}
    for name, step in steps.items():
        try:
            with get_sessionmaker()() as db:
                done[name] = step(db)
                db.commit()
        except Exception:
            done[name] = None
            log.exception("housekeeping_step_failed", step=name)
    log.info("housekeeping_done", **done)


def prune_refresh_tokens(db: Session) -> int:
    """Forgets sign-in tokens that expired some time ago. They can never be
    used again; kept, the table grows by a row per person every 15 minutes."""
    cutoff = datetime.now(UTC) - timedelta(days=get_settings().refresh_token_keep_days)
    return db.execute(delete(RefreshToken).where(RefreshToken.expires_at < cutoff)).rowcount or 0


def area_check_tick() -> None:
    """Opens area-check rounds, notifies, reminds and records missed checks.
    All state is in the database (see services/area_schedule), so a restart
    in the middle of a round repeats nothing."""
    try:
        with get_sessionmaker()() as db:
            report = area_schedule.tick(db)
        if report:
            log.info(
                "area_check_tick",
                rounds_opened=report.rounds_opened,
                notified=report.notified,
                reminded=report.reminded,
                missed=report.missed,
            )
    except Exception:
        log.exception("area_check_tick_failed")


def backup_check() -> None:
    """Tells the administrators, once, when the backup fails or stops."""
    try:
        with get_sessionmaker()() as db:
            backup_watch.check(db, get_settings().backup_state_dir)
    except Exception:
        log.exception("backup_check_failed")


def build_scheduler() -> BlockingScheduler:
    settings = get_settings()
    hour, minute = map(int, settings.alert_check_time.split(":"))
    scheduler = BlockingScheduler(timezone=settings.timezone)
    scheduler.add_job(
        alert_check,
        CronTrigger(hour=hour, minute=minute, timezone=settings.timezone),
        id="alert_check",
        coalesce=True,
        max_instances=1,
        misfire_grace_time=6 * 3600,
    )
    scheduler.add_job(alert_check, DateTrigger(timezone=settings.timezone), id="alert_check_now")
    scheduler.add_job(
        housekeeping,
        CronTrigger(hour=3, minute=30, timezone=settings.timezone),
        id="housekeeping",
        coalesce=True,
        max_instances=1,
        misfire_grace_time=6 * 3600,
    )
    scheduler.add_job(
        area_check_tick,
        IntervalTrigger(minutes=1, timezone=settings.timezone),
        id="area_check_tick",
        coalesce=True,
        max_instances=1,
        next_run_time=datetime.now(settings.timezone),
    )
    if settings.backup_state_dir:
        scheduler.add_job(
            backup_check,
            IntervalTrigger(minutes=10, timezone=settings.timezone),
            id="backup_check",
            coalesce=True,
            max_instances=1,
            next_run_time=datetime.now(settings.timezone) + timedelta(minutes=1),
        )
    return scheduler


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    # APScheduler reports every run of the every-minute job at INFO.
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    log.info(
        "scheduler_started",
        alert_check_time=settings.alert_check_time,
        timezone=settings.app_timezone,
    )
    build_scheduler().start()


if __name__ == "__main__":
    main()
