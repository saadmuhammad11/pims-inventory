from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ExtractionStatus


class ExtractionRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"photo_ids": [41, 42], "category_id": 2}}
    )

    photo_ids: list[int] = Field(min_length=1, max_length=20)
    # Omit to have the model suggest a category as well (core fields only).
    category_id: int | None = None


class ExtractedField(BaseModel):
    value: Any
    confidence: float = Field(ge=0, le=1)


class SuggestedCategory(BaseModel):
    category_id: int
    code: str
    name: str
    confidence: float


class ExtractionRead(BaseModel):
    """Poll `GET /ai/extractions/{id}` until `status` is no longer `pending`
    or `running`.

    - `completed`: `fields` holds the suggestions. Fields the model could not
      read are simply absent - leave them for the user.
    - `failed` / `timed_out` / `unavailable`: no suggestions; show `message`
      and let the user fill the form in by hand.
    """

    id: int
    status: ExtractionStatus
    stage: str | None  # "ocr" or "vision" while running
    category_id: int | None
    # Keys: a core item field ("manufacturer") or "custom.<category field key>".
    fields: dict[str, ExtractedField]
    suggested_category: SuggestedCategory | None
    message: str | None
    # Highlight suggestions below this confidence for the user to double-check.
    low_confidence_threshold: float
    # Stop polling and fall back to manual entry after this long.
    timeout_seconds: int
    duration_ms: int | None
    created_at: datetime
