"""Fault tickets."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.models.enums import ProblemType, TicketEventKind, TicketStatus
from app.schemas.common import PersonBrief
from app.schemas.planning import PlanningItem


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
OptionalText = Annotated[
    Annotated[str, StringConstraints(max_length=2000)] | None, BeforeValidator(_blank_to_none)
]


class TicketRead(BaseModel):
    id: int
    # "T-000012": what people say on the phone.
    number: str
    status: TicketStatus
    item: PlanningItem
    problem_type: ProblemType
    note: str | None
    photo_id: int | None
    repair_id: int
    reported_by: PersonBrief
    assignee: PersonBrief | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class TicketEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: TicketEventKind
    status: TicketStatus | None
    assignee: PersonBrief | None
    text: str | None
    actor: PersonBrief
    created_at: datetime


class TicketDetail(TicketRead):
    events: list[TicketEventRead]
    # What this user may do with it (the API checks again).
    can_manage: bool  # assign, cancel
    can_work: bool  # change status, resolve


class TicketAssign(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"assignee_id": 17}})

    # Someone of the item's department, or an administrator.
    assignee_id: int


class TicketStatusChange(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"status": "waiting_vendor", "note": "Siemens called"}}
    )

    status: Literal["in_progress", "waiting_vendor"]
    note: OptionalText = None


class TicketResolve(BaseModel):
    """Closes the ticket and its repair."""

    model_config = ConfigDict(
        json_schema_extra={"example": {"action_taken": "Power supply replaced", "cost": "12000"}}
    )

    action_taken: OptionalText = None
    cost: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)] | None = None
    note: OptionalText = None


class TicketCancel(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"reason": "Reported twice - see T-000011"}}
    )

    reason: Text


class TicketComment(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"text": "Still not working at 2pm"}})

    text: Text


class TicketSummary(BaseModel):
    # Not yet assigned, in the department(s) this user manages.
    unassigned: int
    # Assigned to this user and not closed.
    assigned_to_me: int
