import structlog

from app.notifications.base import AlertMessage

log = structlog.get_logger(__name__)


class LogSender:
    """Writes each new alert to the application log. Useful on its own for
    operators tailing the logs, and as the pattern to copy for a real channel."""

    name = "log"

    def send(self, messages: list[AlertMessage]) -> None:
        for message in messages:
            log.info(
                "alert_raised",
                alert_id=message.alert_id,
                alert_type=message.alert_type.value,
                asset_id=message.asset_id,
                due_date=message.due_date.isoformat(),
                days_left=message.days_left,
            )
