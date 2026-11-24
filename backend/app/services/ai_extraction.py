"""AI auto-fill jobs: create, run in the background, read back.

The model work itself is app.ai.pipeline. This module owns the database row
and guarantees a job always ends in a final status - it must never take the
Add Item form down with it.
"""

import io
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.base import ExtractionTimeout, ImageInput, OcrEngine, VisionExtractor
from app.ai.parsing import values_match
from app.ai.pipeline import ExtractionFailed, run_extraction
from app.ai.prompt import CUSTOM_PREFIX
from app.core.config import get_settings
from app.models import AiExtraction, Category, Item, ItemPhoto, User
from app.models.enums import ExtractionStatus, PhotoKind
from app.schemas.ai import ExtractionRead, SuggestedCategory
from app.storage import Storage

log = structlog.get_logger(__name__)

SessionFactory = Callable[[], AbstractContextManager[Session]]
ACTIVE = (ExtractionStatus.PENDING, ExtractionStatus.RUNNING)
# How long past the timeout a job may sit unfinished before it is declared dead
# (covers a server restart in the middle of a run).
STALE_GRACE_SECONDS = 15

MESSAGES = {
    ExtractionStatus.UNAVAILABLE: "AI auto-fill is not set up on this server.",
    ExtractionStatus.TIMED_OUT: "AI took too long to read the photos. Please fill in the details.",
    ExtractionStatus.FAILED: "AI could not read the photos. Please fill in the details.",
}


def create_extraction(
    db: Session, user: User, photo_ids: list[int], category_id: int | None, *, enabled: bool
) -> AiExtraction:
    """Adds the job row; the caller commits and schedules run_extraction_job."""
    status = ExtractionStatus.PENDING if enabled else ExtractionStatus.UNAVAILABLE
    extraction = AiExtraction(
        requested_by_id=user.id,
        category_id=category_id,
        photo_ids=photo_ids,
        status=status,
        message=MESSAGES.get(status),
    )
    db.add(extraction)
    return extraction


def prepare_image(data: bytes, kind: PhotoKind) -> ImageInput:
    """Downscales a stored photo for the models: they gain nothing from
    2000 px and every extra pixel costs time."""
    limit = get_settings().ai_image_max_dimension
    image = Image.open(io.BytesIO(data))
    if max(image.size) > limit:
        image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=88)
        data = buffer.getvalue()
    return ImageInput(data=data, kind=kind)


def _load_image(storage: Storage, photo: ItemPhoto) -> ImageInput:
    with storage.open(photo.storage_key) as file:
        return prepare_image(file.read(), PhotoKind(photo.kind))


def _finish(
    db: Session, extraction: AiExtraction, status: ExtractionStatus, started: float
) -> None:
    extraction.status = status
    extraction.stage = None
    extraction.message = MESSAGES.get(status)
    extraction.duration_ms = int((time.monotonic() - started) * 1000)
    extraction.completed_at = datetime.now(UTC)
    db.commit()


def run_extraction_job(
    extraction_id: int,
    session_factory: SessionFactory,
    storage: Storage,
    vision: VisionExtractor,
    ocr: OcrEngine | None,
) -> None:
    """Background task. Catches everything: whatever goes wrong, the job ends
    as failed / timed_out and the user carries on by hand."""
    started = time.monotonic()
    with session_factory() as db:
        extraction = db.get(AiExtraction, extraction_id)
        if extraction is None or extraction.status != ExtractionStatus.PENDING:
            return
        try:
            extraction.status = ExtractionStatus.RUNNING
            extraction.vlm_model = vision.model
            extraction.ocr_model = ocr.model if ocr else None
            db.commit()

            settings = get_settings()
            photos = list(
                db.scalars(select(ItemPhoto).where(ItemPhoto.id.in_(extraction.photo_ids)))
            )
            # Label photos first: if there are more photos than the model is
            # given, the serial plate must not be the one left out.
            photos.sort(key=lambda p: (p.kind != PhotoKind.LABEL, extraction.photo_ids.index(p.id)))
            images = [_load_image(storage, p) for p in photos[: settings.ai_max_images]]
            categories = list(
                db.scalars(select(Category).where(Category.is_active).order_by(Category.name))
            )
            category = db.get(Category, extraction.category_id) if extraction.category_id else None
            if category is not None:
                list(category.fields)  # read now: see the next lines
            # Hand the connection back before the model is called. Everything
            # the pipeline reads is loaded, so nothing reaches for the database
            # while it waits (up to the whole timeout); with the transaction
            # left open, thirty forms being filled at once emptied the pool.
            db.commit()

            def on_stage(stage: str) -> None:
                extraction.stage = stage
                db.commit()

            outcome = run_extraction(
                images=images,
                category=category,
                all_categories=categories,
                vision=vision,
                ocr=ocr,
                timeout=settings.ai_extraction_timeout_seconds,
                on_stage=on_stage,
            )
            extraction.ocr_text = outcome.ocr_text or None
            extraction.attempts = outcome.attempts
            extraction.result = {
                "fields": {
                    key: {"value": found.value, "confidence": found.confidence}
                    for key, found in outcome.fields.items()
                },
                "category": (
                    {"code": outcome.category_code, "confidence": outcome.category_confidence}
                    if outcome.category_code
                    else None
                ),
            }
            _finish(db, extraction, ExtractionStatus.COMPLETED, started)
            log.info(
                "ai_extraction_completed",
                extraction_id=extraction_id,
                fields=len(outcome.fields),
                duration_ms=extraction.duration_ms,
            )
        except ExtractionTimeout:
            db.rollback()
            log.warning("ai_extraction_timed_out", extraction_id=extraction_id)
            _finish(db, extraction, ExtractionStatus.TIMED_OUT, started)
        except ExtractionFailed as exc:
            db.rollback()
            log.warning("ai_extraction_failed", extraction_id=extraction_id, error=str(exc))
            _finish(db, extraction, ExtractionStatus.FAILED, started)
        except Exception:
            db.rollback()
            log.exception("ai_extraction_crashed", extraction_id=extraction_id)
            _finish(db, extraction, ExtractionStatus.FAILED, started)


def expire_if_stale(db: Session, extraction: AiExtraction) -> None:
    """A job still unfinished well past the timeout will never finish."""
    limit = timedelta(seconds=get_settings().ai_extraction_timeout_seconds + STALE_GRACE_SECONDS)
    if extraction.status in ACTIVE and datetime.now(UTC) - extraction.created_at > limit:
        extraction.status = ExtractionStatus.TIMED_OUT
        extraction.stage = None
        extraction.message = MESSAGES[ExtractionStatus.TIMED_OUT]
        extraction.completed_at = datetime.now(UTC)
        db.commit()


def to_read(db: Session, extraction: AiExtraction) -> ExtractionRead:
    settings = get_settings()
    result = extraction.result or {}
    suggested = None
    if result.get("category"):
        category = db.scalar(select(Category).where(Category.code == result["category"]["code"]))
        if category is not None:
            suggested = SuggestedCategory(
                category_id=category.id,
                code=category.code,
                name=category.name,
                confidence=result["category"]["confidence"],
            )
    return ExtractionRead(
        id=extraction.id,
        status=extraction.status,
        stage=extraction.stage,
        category_id=extraction.category_id,
        fields=result.get("fields", {}),
        suggested_category=suggested,
        message=extraction.message,
        low_confidence_threshold=settings.ai_low_confidence_threshold,
        timeout_seconds=settings.ai_extraction_timeout_seconds,
        duration_ms=extraction.duration_ms,
        created_at=extraction.created_at,
    )


def ai_filled_fields(extraction: AiExtraction, item: Item) -> dict[str, Any]:
    """What the AI suggested for each field, next to whether the saved item
    kept that value. `user_changed: true` means the user corrected or cleared
    it - the raw material for measuring model accuracy later."""
    recorded: dict[str, Any] = {}
    for key, suggestion in ((extraction.result or {}).get("fields") or {}).items():
        if key.startswith(CUSTOM_PREFIX):
            final = item.custom_fields.get(key.removeprefix(CUSTOM_PREFIX))
        else:
            final = getattr(item, key, None)
        recorded[key] = {
            "value": suggestion["value"],
            "confidence": suggestion["confidence"],
            "user_changed": not values_match(final, suggestion["value"]),
        }
    return recorded
