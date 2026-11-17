from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select

from app.ai import get_ocr_engine, get_vision_extractor
from app.ai.base import OcrEngine, VisionExtractor
from app.api.deps import DbSession, StorageDep, require
from app.core.permissions import Permission
from app.db.session import get_session_factory
from app.models import AiExtraction, Category, ItemPhoto, User
from app.schemas.ai import ExtractionRead, ExtractionRequest
from app.services import ai_extraction as extraction_service

router = APIRouter(prefix="/ai", tags=["ai"])

Creator = Annotated[User, Depends(require(Permission.ITEMS_CREATE))]


@router.post(
    "/extractions",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start reading item details from photos",
)
def start_extraction(
    body: ExtractionRequest,
    user: Creator,
    db: DbSession,
    storage: StorageDep,
    background: BackgroundTasks,
    vision: Annotated[VisionExtractor | None, Depends(get_vision_extractor)],
    ocr: Annotated[OcrEngine | None, Depends(get_ocr_engine)],
    session_factory: Annotated[extraction_service.SessionFactory, Depends(get_session_factory)],
) -> ExtractionRead:
    """Returns immediately; the models run in the background on this server.
    Poll `GET /ai/extractions/{id}` (about once a second) for the result.

    Upload the photos first with `POST /photos`. Pass `category_id` to get the
    category's AI-readable custom fields too; omit it to get a category
    suggestion instead. When registering the item, pass this extraction's id as
    `ai_extraction_id` to `POST /items`.

    If AI is not configured the status is `unavailable` straight away."""
    if body.category_id is not None and db.get(Category, body.category_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Category not found")
    found = db.scalars(
        select(ItemPhoto.id).where(
            ItemPhoto.id.in_(body.photo_ids),
            ItemPhoto.deleted_at.is_(None),
            ItemPhoto.uploaded_by_id == user.id,
        )
    ).all()
    if len(found) != len(set(body.photo_ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="One or more photos were not found")

    extraction = extraction_service.create_extraction(
        db, user, body.photo_ids, body.category_id, enabled=vision is not None
    )
    db.commit()
    if vision is not None:
        background.add_task(
            extraction_service.run_extraction_job,
            extraction.id,
            session_factory,
            storage,
            vision,
            ocr,
        )
    return extraction_service.to_read(db, extraction)


@router.get("/extractions/{extraction_id}", summary="Status and result of an extraction")
def get_extraction(extraction_id: int, user: Creator, db: DbSession) -> ExtractionRead:
    extraction = db.get(AiExtraction, extraction_id)
    if extraction is None or extraction.requested_by_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Extraction not found")
    db.refresh(extraction)  # the background job writes from another session
    extraction_service.expire_if_stale(db, extraction)
    return extraction_service.to_read(db, extraction)
