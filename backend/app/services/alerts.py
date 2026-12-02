"""Alerts: the daily check that raises them, and what people do with them.

An alert is one (item, kind, due date). The check is safe to run any number
of times: it only adds alerts that do not exist yet, and never reopens one
that was closed.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import structlog
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, object_session, selectinload

from app.core import clock
from app.core.config import get_settings
from app.core.permissions import Permission
from app.models import Alert, Category, Item, User
from app.models.enums import AlertStatus, NotificationKind
from app.notifications import AlertMessage, AlertSender, get_alert_senders
from app.notifications.base import ALERT_TITLES
from app.services import notifications
from app.services.due_dates import ALERT_SOURCES, SOURCE_BY_TYPE, current_due_date, due_dates
from app.services.errors import Conflict

log = structlog.get_logger(__name__)

ACTIVE = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)
# Serialises concurrent checks (the scheduler and "Check now" at the same moment).
_CHECK_LOCK = 7_316_001
_PAIRS_PER_QUERY = 5_000

ALERT_LOAD_OPTIONS = (
    selectinload(Alert.item).selectinload(Item.category).selectinload(Category.fields),
    selectinload(Alert.item).selectinload(Item.department),
    selectinload(Alert.item).selectinload(Item.location),
    selectinload(Alert.acknowledged_by),
    selectinload(Alert.resolved_by),
)


@dataclass
class CheckResult:
    created: list[Alert] = field(default_factory=list)
    dismissed: int = 0


def check(db: Session, today: date | None = None) -> CheckResult:
    """Raises alerts for dates that have come within their lead time, and
    dismisses active alerts that no longer apply. The caller commits."""
    today = today or clock.today()
    settings = get_settings()
    result = CheckResult()
    db.execute(select(func.pg_advisory_xact_lock(_CHECK_LOCK)))

    # 1. Active alerts whose reason has gone: the date was changed (calibration
    #    done, warranty extended...), the field was removed, or the item was
    #    condemned, disposed or deleted.
    #    Locked: a person resolving an alert while this runs either finishes
    #    first (the row then no longer matches and is skipped) or waits.
    active = db.scalars(
        select(Alert)
        .where(Alert.status.in_(ACTIVE))
        .options(*ALERT_LOAD_OPTIONS)
        .with_for_update(of=Alert)
    )
    for alert in active:
        if SOURCE_BY_TYPE[alert.alert_type] not in ALERT_SOURCES:
            _retire(alert)
            result.dismissed += 1
            continue
        current = current_due_date(alert.item, SOURCE_BY_TYPE[alert.alert_type])
        if current == alert.due_date:
            continue
        _dismiss(alert, current)
        result.dismissed += 1

    # 2. New alerts.
    for source in ALERT_SOURCES:
        due = due_dates(
            db,
            source,
            until=today + timedelta(days=source.lead_days(settings)),
            since=today - timedelta(days=source.overdue_days) if source.overdue_days else None,
        )
        if not due:
            continue
        pairs = list(due.items())
        existing: set[tuple[int, date]] = set()
        # In pieces: two parameters a pair, and a statement takes 65,535.
        for start in range(0, len(pairs), _PAIRS_PER_QUERY):
            existing.update(
                (item_id, due_date)
                for item_id, due_date in db.execute(
                    select(Alert.item_id, Alert.due_date).where(
                        Alert.alert_type == source.alert_type,
                        tuple_(Alert.item_id, Alert.due_date).in_(
                            pairs[start : start + _PAIRS_PER_QUERY]
                        ),
                    )
                )
            )
        for item_id, due_date in pairs:
            if (item_id, due_date) not in existing:
                alert = Alert(item_id=item_id, alert_type=source.alert_type, due_date=due_date)
                db.add(alert)
                result.created.append(alert)

    db.flush()
    return result


def _dismiss(alert: Alert, current: date | None) -> None:
    alert.status = AlertStatus.DISMISSED
    alert.resolved_at = datetime.now(UTC)
    alert.note = (
        f"Closed automatically: the date is now {current.isoformat()}."
        if current
        else "Closed automatically: the item no longer has this date, or has left service."
    )


def _retire(alert: Alert) -> None:
    alert.status = AlertStatus.DISMISSED
    alert.resolved_at = datetime.now(UTC)
    alert.note = (
        "Closed automatically: calibration, service and AMC are followed in Planned maintenance."
    )


def check_item(db: Session, item: Item, today: date | None = None) -> CheckResult:
    """`check`, for one item: what to run after that item's dates changed
    (maintenance recorded). The same rules - an active alert whose date is no
    longer the item's is dismissed, a date now inside its lead time gets its
    alert - without reading the whole inventory. The caller commits."""
    today = today or clock.today()
    settings = get_settings()
    result = CheckResult()
    # The same lock as the full check, so the two can never raise one alert twice.
    db.execute(select(func.pg_advisory_xact_lock(_CHECK_LOCK)))
    known: set[tuple[object, date]] = set()
    for alert in db.scalars(select(Alert).where(Alert.item_id == item.id).with_for_update()):
        known.add((alert.alert_type, alert.due_date))
        if alert.status not in ACTIVE:
            continue
        if SOURCE_BY_TYPE[alert.alert_type] not in ALERT_SOURCES:
            _retire(alert)
            result.dismissed += 1
            continue
        current = current_due_date(item, SOURCE_BY_TYPE[alert.alert_type])
        if current != alert.due_date:
            _dismiss(alert, current)
            result.dismissed += 1
    for source in ALERT_SOURCES:
        due_date = current_due_date(item, source)
        if due_date is None or due_date > today + timedelta(days=source.lead_days(settings)):
            continue
        if source.overdue_days and due_date < today - timedelta(days=source.overdue_days):
            continue
        if (source.alert_type, due_date) not in known:
            alert = Alert(item_id=item.id, alert_type=source.alert_type, due_date=due_date)
            db.add(alert)
            result.created.append(alert)
    db.flush()
    return result


def _messages(db: Session, alerts: list[Alert], today: date) -> list[AlertMessage]:
    loaded = db.scalars(
        select(Alert)
        .where(Alert.id.in_([alert.id for alert in alerts]))
        .options(*ALERT_LOAD_OPTIONS)
        .order_by(Alert.due_date, Alert.id)
    )
    return [
        AlertMessage(
            alert_id=alert.id,
            alert_type=alert.alert_type,
            due_date=alert.due_date,
            days_left=(alert.due_date - today).days,
            item_id=alert.item.id,
            asset_id=alert.item.asset_id,
            item_name=alert.item.name,
            department_id=alert.item.department.id,
            department_name=alert.item.department.name,
        )
        for alert in loaded
    ]


def run_check(
    db: Session, *, today: date | None = None, senders: list[AlertSender] | None = None
) -> CheckResult:
    """The whole job: check, commit, tell the people who look after alerts,
    then hand the new alerts to every extra channel. A channel that fails is
    logged and does not affect the others - the alerts are already saved and
    showing in the app."""
    today = today or clock.today()
    result = check(db, today)
    db.commit()
    log.info("alert_check_done", created=len(result.created), dismissed=result.dismissed)

    if result.created:
        try:
            _notify_people(db, result.created)
        except Exception:
            db.rollback()
            log.exception("alert_notification_failed")

    senders = get_alert_senders() if senders is None else senders
    if result.created and senders:
        messages = _messages(db, result.created, today)
        for sender in senders:
            try:
                sender.send(messages)
            except Exception:
                log.exception("alert_channel_failed", channel=sender.name)
    return result


def _notify_people(db: Session, created: list[Alert]) -> None:
    """One notification per check (not one per alert) for everyone who manages
    alerts: how many of each kind, and a link to the alerts page. No item
    names - a push message leaves the building."""
    counts: dict[str, int] = {}
    for alert in created:
        title = ALERT_TITLES[alert.alert_type]
        counts[title] = counts.get(title, 0) + 1
    total = len(created)
    notifications.send(
        db,
        notifications.users_with(db, Permission.ALERTS_MANAGE),
        kind=NotificationKind.ALERTS,
        title="1 new alert" if total == 1 else f"{total} new alerts",
        body=", ".join(f"{title}: {count}" for title, count in sorted(counts.items())),
        url="/alerts",
    )


# --- what people do with an alert -----------------------------------------------------


def _lock(alert: Alert) -> None:
    """Re-reads the alert under a row lock, so a decision is made on its
    current status - not on one the daily check has since changed."""
    session = object_session(alert)
    if session is not None:
        session.refresh(alert, with_for_update=True)


def acknowledge(alert: Alert, user: User) -> None:
    """ "I have seen this." The alert stays on the list until it is resolved."""
    _lock(alert)
    if alert.status == AlertStatus.ACKNOWLEDGED:
        return
    if alert.status != AlertStatus.OPEN:
        raise Conflict(f"This alert is already {alert.status.value}")
    alert.status = AlertStatus.ACKNOWLEDGED
    alert.acknowledged_at = datetime.now(UTC)
    alert.acknowledged_by_id = user.id
    alert.acknowledged_by = user


def resolve(alert: Alert, user: User, note: str | None) -> None:
    """ "This has been dealt with." Final."""
    _lock(alert)
    if alert.status not in ACTIVE:
        raise Conflict(f"This alert is already {alert.status.value}")
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = datetime.now(UTC)
    alert.resolved_by_id = user.id
    alert.resolved_by = user
    alert.note = note
