"""Notifications: each person's in-app inbox, and the devices that also get a
push message.

Neither table holds inventory records. They are not audited, and old rows are
removed (see services/notifications.prune): a notification says "look at
this" - the thing to look at lives in its own, audited, table.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, intpk
from app.models.enums import NotificationKind, PushChannelName, str_enum


class Notification(CreatedAtMixin, Base):
    """One message for one person. This row *is* the in-app notification;
    push is a nudge on top of it for people who switched that on."""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_id_created_at", "user_id", "created_at"),
        # The unread count is asked for on every screen.
        Index("ix_notifications_unread", "user_id", postgresql_where=text("read_at IS NULL")),
    )

    id: Mapped[intpk]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[NotificationKind] = mapped_column(str_enum(NotificationKind, "kind"))
    title: Mapped[str]
    body: Mapped[str]
    # Where tapping it leads: a path inside the app ("/alerts"), never a full URL.
    url: Mapped[str]
    read_at: Mapped[datetime | None]


class PushSubscription(CreatedAtMixin, Base):
    """One device (a browser, an installed web app; later a phone app) that a
    user asked to be notified on. A user can have several."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        CheckConstraint(
            "channel <> 'webpush' OR (p256dh IS NOT NULL AND auth IS NOT NULL)",
            name="webpush_has_keys",
        ),
    )

    id: Mapped[intpk]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    channel: Mapped[PushChannelName] = mapped_column(
        str_enum(PushChannelName, "channel"),
        server_default=PushChannelName.WEBPUSH.value,
        default=PushChannelName.WEBPUSH,
    )
    # The device's address on its channel: for web push the URL the browser's
    # push service gave it; for a mobile channel the device token. A device
    # belongs to whoever signed in on it last, hence unique.
    endpoint: Mapped[str] = mapped_column(unique=True)
    # Web push only: the browser's public key and shared secret (base64url),
    # which encrypt each message so the push service cannot read it.
    p256dh: Mapped[str | None]
    auth: Mapped[str | None]
    # "Chrome on Android" - worked out by the client, shown in the settings page.
    device_label: Mapped[str | None]
    last_success_at: Mapped[datetime | None]
    last_failure_at: Mapped[datetime | None]
    failure_count: Mapped[int] = mapped_column(server_default=text("0"), default=0)
