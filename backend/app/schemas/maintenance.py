from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.alerts import ItemRef
from app.schemas.lifecycle import RepairRead

MaintenanceKind = Literal["calibration", "service", "amc"]
RepairState = Literal["open", "closed", "all"]


class MaintenanceDue(BaseModel):
    """One piece of maintenance an item is due: a calibration, a service, or
    its maintenance contract (AMC) running out."""

    item: ItemRef
    kind: MaintenanceKind
    due_date: date
    days_left: int  # negative = overdue by that many days
    overdue: bool
    # When it was last done, where the item records that (not for AMC).
    last_done: date | None


class MaintenanceSummary(BaseModel):
    """Counts for what the user may see. `due_30` and `due_90` do not include `overdue`."""

    overdue: int
    due_30: int  # due today or within the next 30 days
    due_90: int  # due today or within the next 90 days
    # Repairs logged and not closed yet.
    open_repairs: int = 0


class MaintenanceRepair(RepairRead):
    """A repair with the item it is for: the repairs part of maintenance."""

    item: ItemRef
    # Days since the repair was logged (to today while open, to the day it
    # was closed once closed).
    days_open: int


class MaintenanceRecord(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {"kind": "calibration", "done_on": "2026-11-17", "next_due": "2027-11-17"}
        }
    )

    kind: MaintenanceKind
    # When the work was done. Not used for `amc` (a contract is renewed, not done).
    done_on: date | None = None
    # The new date: next calibration / next service / new contract end.
    next_due: date = Field(description="Must be after `done_on`")
