"""The contract for delivering alerts somewhere other than the app itself."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from app.models.enums import AlertType


@dataclass(frozen=True)
class AlertMessage:
    """One new alert, with everything a channel needs to word and route it.
    Deliberately small: a channel that leaves the building (SMS, push) should
    not need more than this."""

    alert_id: int
    alert_type: AlertType
    due_date: date
    days_left: int  # negative = overdue
    item_id: int
    asset_id: str
    item_name: str
    department_id: int
    department_name: str

    @property
    def title(self) -> str:
        return ALERT_TITLES[self.alert_type]

    @property
    def text(self) -> str:
        if self.days_left < 0:
            when = f"{-self.days_left} day(s) overdue"
        elif self.days_left == 0:
            when = "today"
        else:
            when = f"in {self.days_left} day(s)"
        return (
            f"{self.title}: {self.item_name} ({self.asset_id}), {self.department_name} - "
            f"{self.due_date.isoformat()}, {when}"
        )


ALERT_TITLES: dict[AlertType, str] = {
    AlertType.WARRANTY_EXPIRY: "Warranty expiring",
    AlertType.CALIBRATION_DUE: "Calibration due",
    AlertType.AMC_EXPIRY: "AMC expiring",
    AlertType.SERVICE_DUE: "Service due",
}


class AlertSender(Protocol):
    """A delivery channel. Implementations do transport only: who is told, and
    how, for the alerts they are handed. They never touch the database rows.

    `send` is called once per check with the alerts that check created. It may
    raise: the failure is logged and the other channels still run. The alerts
    themselves are already saved and visible in the app by then.
    """

    name: str

    def send(self, messages: list[AlertMessage]) -> None: ...
