from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, intpk
from app.models.enums import ExtractionStatus, str_enum


class AiExtraction(CreatedAtMixin, Base):
    """One run of AI auto-fill over a set of photos. Rows are kept: together
    with items.ai_filled_fields they are the record of what each model
    suggested and whether the user accepted it."""

    __tablename__ = "ai_extractions"

    id: Mapped[intpk]
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), index=True)
    photo_ids: Mapped[list[int]] = mapped_column(JSONB)
    status: Mapped[ExtractionStatus] = mapped_column(
        str_enum(ExtractionStatus, "status"), default=ExtractionStatus.PENDING
    )
    stage: Mapped[str | None]  # "ocr" | "vision" while running
    # {"fields": {key: {"value", "confidence"}}, "category": {"code", "confidence"} | null}
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    message: Mapped[str | None]  # shown to the user when not completed
    ocr_text: Mapped[str | None]
    vlm_model: Mapped[str | None]
    ocr_model: Mapped[str | None]
    attempts: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    completed_at: Mapped[datetime | None]
