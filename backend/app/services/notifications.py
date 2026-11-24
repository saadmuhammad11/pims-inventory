"""Telling people things: the one way to notify a user.

    notifications.send(db, user_ids, kind=..., title=..., body=..., url=...)

Every notification is saved to the person's in-app inbox first (the
`notifications` table - bell and Notifications page). Push is *in addition*:
after the rows are committed, each of the user's registered devices is sent
the same message through its channel (app.notifications.push). A user with
no device simply reads it in the app; a push that fails changes nothing about
the saved notification.

What goes in a notification leaves the building when it is pushed (encrypted,
via the browser vendor's push service): say what kind of thing happened and
where to look, not the record itself.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import structlog
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import ROLE_PERMISSIONS, Permission
from app.models import Notification, PushSubscription, User
from app.models.enums import NotificationKind, PushChannelName
from app.notifications.push import (
    PushChannel,
    PushFailed,
    PushMessage,
    SubscriptionGone,
    push_channels,
)
from app.notifications.webpush import valid_keys
from app.services.custom_fields import field_error
from app.services.errors import ValidationFailed

log = structlog.get_logger(__name__)

# A person rarely has more than a phone and a PC or two; the cap only stops a
# runaway client from filling the table. The oldest device makes room.
MAX_DEVICES_PER_USER = 20


@dataclass
class DeliveryReport:
    """What happened to the push side of a batch of notifications."""

    devices: int = 0  # registered devices the batch was meant for
    delivered: int = 0  # accepted by the push service
    failed: int = 0  # refused or unreachable this time
    removed: int = 0  # subscriptions that no longer exist, now forgotten


# --- sending ----------------------------------------------------------------------------


def users_with(db: Session, permission: Permission) -> list[int]:
    """Ids of the active users whose role holds `permission`."""
    roles = [role for role, granted in ROLE_PERMISSIONS.items() if permission in granted]
    return list(db.scalars(select(User.id).where(User.role.in_(roles), User.is_active)))


def notify(
    db: Session,
    user_ids: Iterable[int],
    *,
    kind: NotificationKind,
    title: str,
    body: str,
    url: str,
) -> list[Notification]:
    """Saves one in-app notification per user. The caller commits, then calls
    `deliver` (or use `send`, which does all three)."""
    if not url.startswith("/") or url.startswith("//"):
        raise ValueError("a notification links to a path inside the app, e.g. /alerts")
    rows = [
        Notification(user_id=user_id, kind=kind, title=title, body=body, url=url)
        for user_id in dict.fromkeys(user_ids)
    ]
    db.add_all(rows)
    db.flush()
    return rows


def _copy(subscription: PushSubscription) -> PushSubscription:
    """What a channel needs to know about a device, apart from the session:
    the sending threads must never touch an object the session owns."""
    return PushSubscription(
        id=subscription.id,
        user_id=subscription.user_id,
        channel=subscription.channel,
        endpoint=subscription.endpoint,
        p256dh=subscription.p256dh,
        auth=subscription.auth,
        device_label=subscription.device_label,
    )


def _attempt(
    channel: PushChannel, subscription: PushSubscription, message: PushMessage
) -> Exception | None:
    try:
        channel.send(subscription, message)
    except Exception as exc:
        return exc
    return None


def _push_all(
    channels: Mapping[PushChannelName, PushChannel],
    jobs: list[tuple[PushSubscription, PushMessage]],
) -> list[Exception | None | type[TimeoutError]]:
    """Sends every (device, message) side by side and gives back, in the same
    order, what happened to each: None = accepted, an exception = it failed,
    `TimeoutError` (the class) = not sent before the batch's deadline.

    Bounded twice over: a few at once, and the whole batch against a deadline.
    One device at a time with a fresh connection each, a round for 200 people
    held the scheduler's tick for minutes - half an hour with the internet down."""
    settings = get_settings()
    opened = []
    for channel in channels.values():
        if hasattr(channel, "open"):
            channel.open()
            opened.append(channel)
    pool = ThreadPoolExecutor(
        max_workers=min(settings.push_concurrency, len(jobs)), thread_name_prefix="push"
    )
    try:
        futures = [
            pool.submit(_attempt, channels[subscription.channel], subscription, message)
            for subscription, message in jobs
        ]
        wait(futures, timeout=settings.push_delivery_deadline_seconds)
        outcomes: list[Exception | None | type[TimeoutError]] = []
        for future in futures:
            if future.done() and not future.cancelled():
                outcomes.append(future.result())
            else:
                future.cancel()
                outcomes.append(TimeoutError)
        return outcomes
    finally:
        # Do not wait for what is still on the wire: closing the connections
        # ends those requests, and each attempt swallows its own error.
        pool.shutdown(wait=False, cancel_futures=True)
        for channel in opened:
            channel.close()


def deliver(
    db: Session,
    notifications: list[Notification],
    channels: Mapping[PushChannelName, PushChannel] | None = None,
) -> DeliveryReport:
    """Pushes saved notifications to their users' devices and commits what it
    learned about each device. Never raises: the notifications are already in
    the app, and a push that fails must not undo or block anything. It also
    never takes long: see `_push_all`."""
    report = DeliveryReport()
    try:
        channels = push_channels() if channels is None else channels
        if not channels or not notifications:
            return report
        devices: dict[int, list[PushSubscription]] = defaultdict(list)
        for subscription in db.scalars(
            select(PushSubscription)
            .join(User, User.id == PushSubscription.user_id)
            .where(
                PushSubscription.user_id.in_({n.user_id for n in notifications}),
                PushSubscription.channel.in_(list(channels)),
                User.is_active,
            )
            .order_by(PushSubscription.id)
        ):
            devices[subscription.user_id].append(subscription)
        report.devices = sum(len(found) for found in devices.values())

        targets: list[PushSubscription] = []
        jobs: list[tuple[PushSubscription, PushMessage]] = []
        for notification in notifications:
            message = PushMessage(
                notification_id=notification.id,
                kind=notification.kind.value,
                title=notification.title,
                body=notification.body,
                url=notification.url,
            )
            for subscription in devices[notification.user_id]:
                targets.append(subscription)
                jobs.append((_copy(subscription), message))
        if not jobs:
            return report
        # Nothing of this session is in use while the pushes are out.
        db.commit()
        outcomes = _push_all(channels, jobs)

        # Back on this thread: record what was learned about each device.
        now = datetime.now(UTC)
        gone: set[int] = set()
        dropped = 0
        for subscription, outcome in zip(targets, outcomes, strict=True):
            if subscription.id in gone:
                continue
            if outcome is None:
                subscription.failure_count = 0
                subscription.last_success_at = now
                report.delivered += 1
            elif outcome is TimeoutError:
                # Not tried in time: says nothing about the device.
                dropped += 1
                report.failed += 1
            elif isinstance(outcome, SubscriptionGone):
                # Uninstalled, permission withdrawn or expired: forget it.
                gone.add(subscription.id)
                db.delete(subscription)
                report.removed += 1
            else:
                if not isinstance(outcome, PushFailed):
                    log.error(
                        "push_send_crashed", subscription_id=subscription.id, exc_info=outcome
                    )
                subscription.failure_count += 1
                subscription.last_failure_at = now
                report.failed += 1
        db.commit()
        # The device address is a secret: only counts are logged.
        log.info(
            "push_delivered",
            notifications=len(notifications),
            devices=report.devices,
            delivered=report.delivered,
            failed=report.failed,
            removed=report.removed,
            dropped_at_deadline=dropped,
        )
    except Exception:
        db.rollback()
        log.exception("push_delivery_failed")
    return report


def send(
    db: Session,
    user_ids: Iterable[int],
    *,
    kind: NotificationKind,
    title: str,
    body: str,
    url: str,
    channels: Mapping[PushChannelName, PushChannel] | None = None,
) -> tuple[list[Notification], DeliveryReport]:
    """Notify these users: in-app always, push as well where they have a
    device. Commits (also whatever else the session holds)."""
    rows = notify(db, user_ids, kind=kind, title=title, body=body, url=url)
    db.commit()
    return rows, deliver(db, rows, channels)


# --- the inbox --------------------------------------------------------------------------


def unread_count(db: Session, user: User) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
        or 0
    )


def mark_all_read(db: Session, user: User) -> None:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )


def prune(db: Session) -> int:
    """Removes notifications too old to matter. Called by the scheduler."""
    cutoff = datetime.now(UTC) - timedelta(days=get_settings().notification_keep_days)
    return db.execute(delete(Notification).where(Notification.created_at < cutoff)).rowcount or 0


# --- devices ----------------------------------------------------------------------------


def _allowed_endpoint(endpoint: str) -> bool:
    """Only the browsers' own push services. The server posts to this address,
    so an arbitrary one would let a user aim requests at any host."""
    try:
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
        return False
    return any(
        host == allowed or host.endswith("." + allowed)
        for allowed in get_settings().push_allowed_hosts
    )


def subscribe(
    db: Session,
    user: User,
    *,
    channel: PushChannelName,
    endpoint: str,
    p256dh: str,
    auth: str,
    device_label: str | None,
) -> tuple[PushSubscription, bool]:
    """Registers a device for `user`; returns (subscription, created).
    Registering the same device again updates it - and moves it to whoever is
    signed in on it now. The caller commits."""
    errors = []
    if not _allowed_endpoint(endpoint):
        errors.append(field_error("endpoint", "Not the address of a known push service"))
    if not valid_keys(p256dh, auth):
        errors.append(field_error("keys", "Not the keys of a browser push subscription"))
    if errors:
        raise ValidationFailed(errors)

    subscription = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    created = subscription is None
    if subscription is None:
        subscription = PushSubscription(endpoint=endpoint)
        db.add(subscription)
    subscription.user_id = user.id
    subscription.channel = channel
    subscription.p256dh = p256dh
    subscription.auth = auth
    subscription.device_label = device_label
    subscription.failure_count = 0
    db.flush()

    extra = db.scalars(
        select(PushSubscription)
        .where(PushSubscription.user_id == user.id)
        .order_by(PushSubscription.id.desc())
        .offset(MAX_DEVICES_PER_USER)
    ).all()
    for old in extra:
        db.delete(old)
    return subscription, created
