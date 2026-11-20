from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.enums import NotificationKind, PushChannelName


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: NotificationKind
    title: str
    body: str
    # A path inside the app to open when the notification is tapped, e.g.
    # "/alerts". A mobile app maps it to its own screen.
    url: str
    # null = not read yet.
    read_at: datetime | None
    created_at: datetime


class NotificationSummary(BaseModel):
    """For the badge on the bell."""

    unread: int


class PushConfig(BaseModel):
    """What a client needs before it can register a device."""

    # false: the server has no push keys - notifications are in-app only.
    enabled: bool
    # The `applicationServerKey` for the browser's `pushManager.subscribe()`.
    vapid_public_key: str | None


Base64Url = Annotated[
    str, StringConstraints(min_length=16, max_length=200, pattern=r"^[A-Za-z0-9_-]+=*$")
]


class PushKeys(BaseModel):
    p256dh: Base64Url
    auth: Base64Url


class PushSubscriptionCreate(BaseModel):
    """A device to notify. For a browser this is `PushSubscription.toJSON()`
    as it stands, plus `device_label`; unknown properties (expirationTime)
    are ignored."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "endpoint": "https://fcm.googleapis.com/fcm/send/dQw4...",
                "keys": {
                    "p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u...",
                    "auth": "tBHItJI5svbpez7KI4CCXg",
                },
                "device_label": "Chrome on Android",
            }
        }
    )

    channel: PushChannelName = PushChannelName.WEBPUSH
    endpoint: Annotated[str, StringConstraints(min_length=10, max_length=2000)]
    keys: PushKeys
    # Shown in the user's device list, e.g. "Chrome on Android".
    device_label: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None
    ) = None


class PushSubscriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel: PushChannelName
    # The device's own address: a client compares it with its current
    # subscription to tell which entry is "this device".
    endpoint: str
    device_label: str | None
    created_at: datetime
    # The last time a push service accepted / refused a message for it.
    last_success_at: datetime | None
    last_failure_at: datetime | None


class TestNotificationRequest(BaseModel):
    # Whom to send it to. Leave out to send it to yourself; another user
    # needs the `notifications:test` permission.
    user_id: int | None = Field(default=None, examples=[12])


class TestNotificationResult(BaseModel):
    """The notification is always saved to the user's inbox; the counts say
    what happened on the push side."""

    notification: NotificationRead
    # false: the server has no push keys, nothing was pushed.
    push_enabled: bool
    devices: int  # devices the user has registered
    delivered: int  # accepted by the push service
    failed: int  # refused or unreachable (may work later)
    removed: int  # subscriptions that had expired and were forgotten
