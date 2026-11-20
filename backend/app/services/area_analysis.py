"""Area checks, the analysis side: the job queue and what a worker does with
one job.

The queue is the `area_check_submissions` table. A worker claims the oldest
queued row with FOR UPDATE SKIP LOCKED, so any number of workers (threads or
containers) can run without ever taking the same job. `locked_at` doubles as
a lease: a job whose worker died is picked up again once the lease is old.

One job = one submission = one model call per photo. Results are written in
a single transaction at the end: a job is either fully analysed or not at all.
"""

import io
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from PIL import Image
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.ai.area_pipeline import AnalysisFailed, PhotoAnalysis, analyse_photo
from app.ai.area_prompt import ChecklistEntry
from app.ai.base import ExtractionTimeout, ProviderError, VisionExtractor
from app.core.config import get_settings
from app.core.permissions import Permission
from app.models import (
    AreaCheckFlag,
    AreaCheckPhoto,
    AreaCheckSubmission,
    AreaIssue,
    ChecklistItem,
    Location,
    Notification,
)
from app.models.enums import (
    AnalysisStatus,
    NotificationKind,
    Severity,
    SubmissionOutcome,
    SubmissionPurpose,
)
from app.services import area_capture, area_checks, notifications
from app.services.errors import Conflict
from app.storage import Storage, StorageError

log = structlog.get_logger(__name__)

REVIEW_URL = "/area-checks/review"
AI_OFF = "The vision model is not configured (AI_VLM_* in .env), so photos cannot be analysed."
RETRY_DELAY_SECONDS = 60


def _now() -> datetime:
    return datetime.now(UTC)


_model_slots: threading.BoundedSemaphore | None = None
_model_slots_guard = threading.Lock()


def _model_calls() -> threading.BoundedSemaphore:
    """At most AREA_CHECK_WORKER_CONCURRENCY photos are with the model at once,
    in this process, however many jobs they belong to."""
    global _model_slots
    with _model_slots_guard:
        if _model_slots is None:
            _model_slots = threading.BoundedSemaphore(get_settings().area_check_worker_concurrency)
        return _model_slots


# --- the queue --------------------------------------------------------------------


def claim_next(db: Session, now: datetime | None = None) -> int | None:
    """Takes the next job and marks it running. Commits. Returns its id."""
    settings = get_settings()
    now = now or _now()
    lease = now - timedelta(minutes=settings.area_check_job_lease_minutes)
    retry_after = now - timedelta(seconds=RETRY_DELAY_SECONDS)
    job = db.scalar(
        select(AreaCheckSubmission)
        .where(
            or_(
                # Waiting - and, if it was put back after the model server
                # failed, not until a minute has passed.
                (AreaCheckSubmission.analysis_status == AnalysisStatus.QUEUED)
                & or_(
                    AreaCheckSubmission.locked_at.is_(None),
                    AreaCheckSubmission.locked_at < retry_after,
                ),
                # Taken by a worker that has since died.
                (AreaCheckSubmission.analysis_status == AnalysisStatus.RUNNING)
                & (AreaCheckSubmission.locked_at < lease),
            )
        )
        .order_by(AreaCheckSubmission.created_at, AreaCheckSubmission.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        db.rollback()
        return None
    job.analysis_status = AnalysisStatus.RUNNING
    job.locked_at = now
    job.attempts += 1
    db.commit()
    return job.id


@dataclass(frozen=True)
class QueueStats:
    queued: int
    running: int
    failed: int
    oldest_queued_at: datetime | None
    analysed_last_hour: int
    average_seconds: float | None
    model: str | None
    ai_enabled: bool
    workers: int


def queue_stats(db: Session) -> QueueStats:
    settings = get_settings()
    counts = dict(
        db.execute(
            select(AreaCheckSubmission.analysis_status, func.count())
            .where(AreaCheckSubmission.analysis_status != AnalysisStatus.COMPLETED)
            .group_by(AreaCheckSubmission.analysis_status)
        ).all()
    )
    oldest = db.scalar(
        select(func.min(AreaCheckSubmission.created_at)).where(
            AreaCheckSubmission.analysis_status == AnalysisStatus.QUEUED
        )
    )
    recent, average = db.execute(
        select(func.count(), func.avg(AreaCheckSubmission.duration_ms)).where(
            AreaCheckSubmission.analysis_status == AnalysisStatus.COMPLETED,
            AreaCheckSubmission.analysed_at >= _now() - timedelta(hours=1),
        )
    ).one()
    return QueueStats(
        queued=counts.get(AnalysisStatus.QUEUED, 0),
        running=counts.get(AnalysisStatus.RUNNING, 0),
        failed=counts.get(AnalysisStatus.FAILED, 0),
        oldest_queued_at=oldest,
        analysed_last_hour=recent,
        average_seconds=round(float(average) / 1000, 1) if average is not None else None,
        model=settings.ai_vlm_model if settings.ai_enabled else None,
        ai_enabled=settings.ai_enabled,
        workers=settings.area_check_worker_concurrency,
    )


def failed(db: Session, limit: int = 50) -> list[AreaCheckSubmission]:
    return list(
        db.scalars(
            select(AreaCheckSubmission)
            .where(AreaCheckSubmission.analysis_status == AnalysisStatus.FAILED)
            .order_by(AreaCheckSubmission.created_at.desc())
            .limit(limit)
        )
    )


def requeue(db: Session, submission: AreaCheckSubmission) -> None:
    """An administrator asks for a failed analysis to be run again."""
    if submission.analysis_status != AnalysisStatus.FAILED:
        raise Conflict("Only a failed analysis can be run again")
    location = db.get(Location, submission.location_id)
    if submission.area_type is None:
        if location is None or location.area_type is None:
            raise Conflict(area_capture.NO_AREA_TYPE)
        submission.area_type = location.area_type
    submission.analysis_status = AnalysisStatus.QUEUED
    submission.attempts = 0
    submission.locked_at = None
    submission.error = None


def requeue_for_location(db: Session, location: Location) -> int:
    """A location has just been given its area type: the checks sent from
    there that could not be analysed for want of one go on the queue."""
    if location.area_type is None:
        return 0
    waiting = db.scalars(
        select(AreaCheckSubmission).where(
            AreaCheckSubmission.location_id == location.id,
            AreaCheckSubmission.analysis_status == AnalysisStatus.FAILED,
            AreaCheckSubmission.area_type.is_(None),
            AreaCheckSubmission.purpose == SubmissionPurpose.CHECK,
        )
    ).all()
    for submission in waiting:
        requeue(db, submission)
    if waiting:
        log.info("area_analysis_requeued", location_id=location.id, submissions=len(waiting))
    return len(waiting)


def locations_without_area_type(db: Session) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Location)
            .where(Location.is_active, Location.area_type.is_(None))
        )
        or 0
    )


# --- one job ----------------------------------------------------------------------


def checklist_for(db: Session, submission: AreaCheckSubmission) -> list[ChecklistItem]:
    """A routine check: every active item for that kind of area. An "after"
    photo: only the item its issue is about (even one since deactivated)."""
    if submission.purpose == SubmissionPurpose.AFTER:
        issue = db.get(AreaIssue, submission.issue_id) if submission.issue_id else None
        return [issue.checklist_item] if issue else []
    if submission.area_type is None:
        return []
    return area_checks.list_checklist(db, area_type=submission.area_type)


def _model_image(storage: Storage, photo: AreaCheckPhoto) -> bytes:
    """The stored (blurred) photo, no larger than the model needs."""
    with storage.open(photo.storage_key) as file:
        data = file.read()
    limit = get_settings().area_check_analysis_max_dimension
    if max(photo.width, photo.height) <= limit:
        return data
    image = Image.open(io.BytesIO(data))
    image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue()


def _fail(db: Session, submission_id: int, message: str) -> None:
    db.rollback()
    submission = db.get(AreaCheckSubmission, submission_id)
    if submission is None:
        return
    submission.analysis_status = AnalysisStatus.FAILED
    submission.error = message[:500]
    submission.locked_at = None
    db.commit()
    log.warning("area_analysis_failed", submission_id=submission_id, error=message[:200])


def _put_back(db: Session, submission_id: int, message: str) -> None:
    """The model server could not be reached: try again in a minute, a few times."""
    db.rollback()
    submission = db.get(AreaCheckSubmission, submission_id)
    if submission is None:
        return
    if submission.attempts >= get_settings().area_check_job_max_attempts:
        _fail(db, submission_id, f"The vision model could not be reached: {message}")
        return
    submission.analysis_status = AnalysisStatus.QUEUED
    submission.locked_at = _now()  # read by claim_next as "not before a minute from now"
    submission.error = message[:500]
    db.commit()
    log.warning(
        "area_analysis_put_back",
        submission_id=submission_id,
        attempts=submission.attempts,
        error=message[:200],
    )


def process(
    db: Session,
    storage: Storage,
    submission_id: int,
    vision: VisionExtractor | None,
    channels: object = None,
) -> AnalysisStatus | None:
    """Analyses one claimed job. Never raises: every way this can go wrong
    ends in a status an administrator can see. Returns the job's new status."""
    try:
        return _process(db, storage, submission_id, vision, channels)
    except Exception as exc:
        log.exception("area_analysis_crashed", submission_id=submission_id)
        _fail(db, submission_id, f"Unexpected error: {type(exc).__name__}")
        return AnalysisStatus.FAILED


def _process(
    db: Session,
    storage: Storage,
    submission_id: int,
    vision: VisionExtractor | None,
    channels: object,
) -> AnalysisStatus | None:
    settings = get_settings()
    submission = db.get(AreaCheckSubmission, submission_id)
    if submission is None or submission.analysis_status != AnalysisStatus.RUNNING:
        return None
    if vision is None:
        _fail(db, submission_id, AI_OFF)
        return AnalysisStatus.FAILED
    items = checklist_for(db, submission)
    if submission.area_type is None and submission.purpose == SubmissionPurpose.CHECK:
        _fail(db, submission_id, area_capture.NO_AREA_TYPE)
        return AnalysisStatus.FAILED
    photos = [photo for photo in submission.photos if photo.purged_at is None]
    if not photos:
        _fail(db, submission_id, "The photos of this check have been deleted.")
        return AnalysisStatus.FAILED

    entries = [ChecklistEntry(item.code, item.title, item.visual_cues) for item in items]
    by_code = {item.code: item for item in items}
    label = (
        area_checks.AREA_TYPE_LABELS[submission.area_type]
        if submission.area_type
        else "Hospital area"
    )
    threshold = area_checks.get_settings_row(db).confidence_threshold
    location = db.get(Location, submission.location_id)
    started = time.monotonic()

    # The photos of one check go to the model side by side: each is a separate
    # call, and one after another a four-photo check took four times as long.
    # `_model_calls` keeps the total across all jobs at the worker's
    # concurrency, so a busy queue does not swamp the model server - and the
    # wait for a turn is not counted against the photo's time limit.
    def analyse(image: bytes) -> PhotoAnalysis:
        with _model_calls():
            return analyse_photo(
                image=image,
                area_type_label=label,
                items=entries,
                vision=vision,
                timeout=settings.area_check_analysis_timeout_seconds,
            )

    try:
        # Files are read here, not in the threads: the session is not theirs.
        images = [_model_image(storage, photo) for photo in photos]
        with ThreadPoolExecutor(max_workers=len(photos), thread_name_prefix="area-photo") as pool:
            analysed = list(zip(photos, pool.map(analyse, images), strict=True))
    except (ProviderError, ExtractionTimeout) as exc:
        _put_back(db, submission_id, str(exc))
        return AnalysisStatus.QUEUED
    except AnalysisFailed as exc:
        _fail(db, submission_id, str(exc))
        return AnalysisStatus.FAILED
    except StorageError:
        _fail(db, submission_id, "A photo file is missing.")
        return AnalysisStatus.FAILED

    # Everything from here is one transaction: all results, or none.
    flags: list[AreaCheckFlag] = []
    for photo, analysis in analysed:
        photo.results = {code: result.as_dict() for code, result in analysis.results.items()}
        if submission.purpose == SubmissionPurpose.AFTER:
            continue  # shown on the issue; an "after" photo raises no new flags
        for code, result in analysis.results.items():
            if result.status != "issue" or result.box is None:
                continue
            item = by_code[code]
            flags.append(
                AreaCheckFlag(
                    submission_id=submission.id,
                    photo_id=photo.id,
                    checklist_item_id=item.id,
                    location_id=submission.location_id,
                    department_id=location.department_id if location else 0,
                    round_id=submission.round_id,
                    severity=item.default_severity,
                    confidence=result.confidence,
                    low_confidence=result.confidence < threshold,
                    description=result.seen,
                    box=result.box.as_dict(),
                    model=vision.model,
                )
            )
    db.add_all(flags)
    submission.analysis_status = AnalysisStatus.COMPLETED
    submission.outcome = SubmissionOutcome.FLAGGED if flags else SubmissionOutcome.NO_ISSUES
    submission.analysed_at = _now()
    submission.model = vision.model
    submission.duration_ms = int((time.monotonic() - started) * 1000)
    submission.error = None
    submission.locked_at = None

    saved: list[Notification] = []
    critical = sum(1 for flag in flags if flag.severity == Severity.CRITICAL)
    if critical and submission.purpose == SubmissionPurpose.CHECK:
        # Counts only - no place, no description (hard rule 2: push leaves the machine).
        saved = notifications.notify(
            db,
            notifications.users_with(db, Permission.AREA_CHECKS_REVIEW),
            kind=NotificationKind.AREA_ISSUE,
            title="Critical area check flag",
            body=(
                f"{critical} critical issue{'' if critical == 1 else 's'} flagged in an area "
                "check. Review needed."
            ),
            url=REVIEW_URL,
        )
    db.commit()
    log.info(
        "area_analysis_done",
        submission_id=submission.id,
        photos=len(photos),
        items=len(items),
        flags=len(flags),
        critical=critical,
        duration_ms=submission.duration_ms,
    )
    if saved:
        notifications.deliver(db, saved, channels)
    return AnalysisStatus.COMPLETED
