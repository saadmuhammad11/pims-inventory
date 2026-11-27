"""Category experts and condition ratings."""

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.models.enums import ConditionRatingStatus
from app.schemas.common import PersonBrief
from app.schemas.planning import PlanningItem
from app.schemas.reference import CategoryBrief


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


OptionalNote = Annotated[
    Annotated[str, StringConstraints(max_length=2000)] | None, BeforeValidator(_blank_to_none)
]


# --- experts ----------------------------------------------------------------------


class CategoryExpertRead(BaseModel):
    id: int
    user: PersonBrief
    username: str
    # The expert's own department (an expert rates every department's items).
    department: str | None
    is_active: bool  # false = the account is deactivated: not asked to rate
    category: CategoryBrief
    assigned_at: datetime


class CategoryExpertCreate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"user_id": 17, "category_id": 3}})

    # An active manager - only managers can be experts.
    user_id: int
    category_id: int


# --- ratings ----------------------------------------------------------------------


class ConditionAssessment(BaseModel):
    """On the item itself: who rated its condition, and whether a rating is awaited."""

    # An expert of its category has been asked and has not rated it yet.
    pending: bool
    rated_by: PersonBrief | None
    rated_at: datetime | None
    note: str | None
    # Whether the calling user may rate this item (an expert of its category,
    # or an administrator). Clients show the "Rate condition" action from this.
    can_rate: bool


class ConditionRatingRead(BaseModel):
    id: int
    status: ConditionRatingStatus
    # Read-only facts about the item - an expert may rate an item of another
    # department without being able to open it.
    item: PlanningItem
    category_id: int
    requested_by: PersonBrief | None
    requested_at: datetime
    previous_rating: int | None
    rating: int | None
    note: str | None
    rated_by: PersonBrief | None
    rated_at: datetime | None
    # Whether this user may rate it now (the API checks again).
    can_rate: bool
    # Whether this user may open the item itself (its own department, or an administrator).
    can_open_item: bool


class RateableItem(BaseModel):
    """An item an expert may rate (their categories, every department)."""

    item: PlanningItem
    condition_rating: int | None
    rated_by: PersonBrief | None
    rated_at: datetime | None
    # A rating request is waiting for it.
    pending: bool
    can_open_item: bool


class ConditionRatingCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"condition_rating": 7, "note": "Minor scratches, works"}}
    )

    condition_rating: Annotated[int, Field(ge=1, le=10)]
    note: OptionalNote = None


class ConditionRatingSummary(BaseModel):
    # Rating requests this user may fulfil.
    pending: int
