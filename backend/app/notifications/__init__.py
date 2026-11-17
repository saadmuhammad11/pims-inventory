"""Alert delivery channels.

Every alert is a row in `alerts`, which is what the web and mobile apps show
(notification panel, alerts page) - that needs no sender. A sender is an
*additional* channel: email, SMS, mobile push.

Adding one:
  1. a class with `name` and `send(messages)` (see base.AlertSender, log.LogSender);
  2. one line in SENDERS below;
  3. its name in ALERT_CHANNELS in .env.

Mind hard rule 2 (no hospital data leaves the machine): an SMS gateway or a
push service is an outbound request to the internet. Adding such a channel is
the hospital's decision to make, not a default - and it should send the least
it can (AlertMessage is already limited to asset id, name, department, date).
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
