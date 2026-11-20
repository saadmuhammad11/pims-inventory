"""Background scheduler - the `scheduler` service in docker compose.

    python -m app.scheduler

Runs the alert check once a day at ALERT_CHECK_TIME (APP_TIMEZONE), and once
at start-up so a machine that was switched off at that hour catches up. The
check is idempotent, so extra runs are harmless.

It is a separate process on purpose: the API may run several workers (or
reload on every file save in development), and the job must run exactly once.
"""

from datetime import datetime

import structlog
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.services import (
    alerts,
    area_capture,
    area_reports,
    area_schedule,
    idempotency,
    login_throttle,
    notifications,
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


def housekeeping() -> None:
    """Drops what has served its purpose: old failed sign-ins, expired
    idempotency keys, old notifications, and photos uploaded for a form that
    was never saved. Never touches inventory records."""
    try:
        with get_sessionmaker()() as db:
            attempts = login_throttle.prune(db)
            keys = idempotency.prune(db)
            old_notifications = notifications.prune(db)
            photos = photo_service.prune_unattached(db, get_storage())
            area_photos = area_capture.prune_unsubmitted(db, get_storage())
            retired_area_photos = area_reports.apply_retention(db, get_storage())
            db.commit()
        log.info(
            "housekeeping_done",
            login_attempts=attempts,
            idempotency_keys=keys,
            notifications=old_notifications,
            abandoned_photos=photos,
            abandoned_area_photos=area_photos,
            retired_area_photos=retired_area_photos,
        )
    except Exception:
        log.exception("housekeeping_failed")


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
    return scheduler


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    log.info(
        "scheduler_started",
        alert_check_time=settings.alert_check_time,
        timezone=settings.app_timezone,
    )
    build_scheduler().start()


if __name__ == "__main__":
    main()
