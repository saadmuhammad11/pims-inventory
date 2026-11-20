"""Push channels: how a notification reaches a device that is not looking at
the app.

A channel does transport only: one message to one registered device. It
raises `SubscriptionGone` when the device can never be reached again (the
caller then forgets it) and `PushFailed` for anything that may pass.

Adding the mobile app's channel later (FCM / APNs):
  1. a member in `PushChannelName` (+ a migration for the CHECK);
  2. a class with `name` and `send(subscription, message)` - the device token
     goes in `push_subscriptions.endpoint`;
  3. one line in `push_channels()` below;
  4. the app registers its token with `POST /push/subscriptions` and
     `"channel": "<name>"`.
Nothing in services/notifications changes.
"""

from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings
from app.models.enums import PushChannelName
from app.models.notifications import PushSubscription


@dataclass(frozen=True)
class PushMessage:
    """What a device is sent. It leaves the building (encrypted, through the
    browser vendor's push service): keep it to what the lock screen needs."""

    notification_id: int
    kind: str
    title: str
    body: str
    url: str  # path inside the app to open on tap

    def payload(self) -> dict[str, object]:
        return {
            "id": self.notification_id,
            "kind": self.kind,
            "title": self.title,
            "body": self.body,
            "url": self.url,
        }


class SubscriptionGone(Exception):
    """The device will never receive on this subscription again."""


class PushFailed(Exception):
    """This attempt failed; a later one may work."""


class PushChannel(Protocol):
    name: str

    def send(self, subscription: PushSubscription, message: PushMessage) -> None: ...


def push_channels() -> dict[PushChannelName, PushChannel]:
    """The channels that are configured. Empty = push is off; notifications
    still appear in the app."""
    settings = get_settings()
    channels: dict[PushChannelName, PushChannel] = {}
    if settings.push_enabled:
        from app.notifications.webpush import WebPushChannel

        channels[PushChannelName.WEBPUSH] = WebPushChannel(
            public_key=settings.vapid_public_key,
            private_key=settings.vapid_private_key,
            subject=settings.vapid_subject,
            timeout=settings.push_timeout_seconds,
            ttl_seconds=settings.push_ttl_hours * 3600,
        )
    return channels
