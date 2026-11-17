from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.models.enums import AlertStatus, AlertType
from app.schemas.common import PersonBrief
from app.schemas.reference import CategoryBrief, LocationRead
from app.schemas.user import DepartmentRead


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


class ItemRef(BaseModel):
    """Enough of an item to show a row and link to it."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: str
    name: str
    category: CategoryBrief
    department: DepartmentRead
    location: LocationRead | None


class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alert_type: AlertType
    # The date the alert is about (warranty end, calibration due...). Compare
    # with today for "in N days" / "N days overdue".
    due_date: date
    status: AlertStatus
    item: ItemRef
    created_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by: PersonBrief | None
    # Set when the alert was closed: `resolved` by a person (resolved_by), or
    # `dismissed` by the daily check because it no longer applied (no person).
    resolved_at: datetime | None
    resolved_by: PersonBrief | None
    note: str | None


class AlertResolve(BaseModel):
    # What was done about it, e.g. "Calibrated by PNAC on 3 March".
    note: Annotated[
        Annotated[str, StringConstraints(max_length=1000)] | None, BeforeValidator(_blank_to_none)
    ] = None


class AlertSummary(BaseModel):
    """Counts for the notification badge."""

    open: int  # new, nobody has acknowledged them yet
    acknowledged: int  # seen, not yet resolved
    overdue: int  # of those two, how many are past their date


class AlertCheckResult(BaseModel):
    created: int
    dismissed: int
