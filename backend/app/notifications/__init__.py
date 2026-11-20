"""Delivery beyond the screen someone is looking at.

Two different things live here:

**Notifications to people** - `services/notifications.py` is the one way to
tell a user something. Every notification is a row in `notifications` (the
in-app inbox: bell, Notifications page) and, for users who switched it on, a
push message to each of their devices through a channel in `push.py`
(`webpush.py` today; FCM / APNs for the mobile app later).

**Alert senders** (below) - operator-level sinks that are handed every batch
of new alerts, whoever is or is not signed in. Only `log` exists. Adding one:
  1. a class with `name` and `send(messages)` (see base.AlertSender, log.LogSender);
  2. one line in SENDERS below;
  3. its name in ALERT_CHANNELS in .env.

Mind hard rule 2 (no hospital data leaves the machine). Web push was allowed
by the owner on 2026-11-19: messages are encrypted for the receiving browser
and go only to the push services in PUSH_ALLOWED_HOSTS. Any further channel
that leaves the building (email, SMS) is again the hospital's decision, and
should send the least it can.
"""

from collections.abc import Callable

from app.notifications.base import AlertMessage, AlertSender
from app.notifications.log import LogSender

SENDERS: dict[str, Callable[[], AlertSender]] = {
    "log": LogSender,
}


def get_alert_senders() -> list[AlertSender]:
    """The channels switched on in ALERT_CHANNELS."""
    from app.core.config import get_settings

    return [SENDERS[name]() for name in get_settings().alert_channels]


__all__ = ["SENDERS", "AlertMessage", "AlertSender", "get_alert_senders"]
