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
from sqlalchemy.exc import IntegrityError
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
# One flag per (check, photo, checklist item): the constraint that says so.
FLAG_ONCE = "uq_area_check_flags_submission_photo_item"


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
    while True:
        job = _next_job(db, lease, retry_after)
        if job is None:
            db.rollback()
            return None
        if (
            job.analysis_status == AnalysisStatus.RUNNING
            and job.attempts >= settings.area_check_job_max_attempts
        ):
            # Its worker stopped mid-analysis every time (killed for memory, a
            # crash in native code): another try would only stop it again.
            job.analysis_status = AnalysisStatus.FAILED
            job.error = "The analysis stopped part-way several times. Run it again to retry."
            job.locked_at = None
            db.commit()
            log.warning("area_analysis_abandoned", submission_id=job.id, attempts=job.attempts)
            continue
        job.analysis_status = AnalysisStatus.RUNNING
        job.locked_at = now
        job.attempts += 1
        db.commit()
        return job.id


def _next_job(db: Session, lease: datetime, retry_after: datetime) -> AreaCheckSubmission | None:
    return db.scalar(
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


_UNSET = object()


def _still_mine(db: Session, submission_id: int, claimed_at: object) -> AreaCheckSubmission | None:
    """The job, locked, if this worker's claim on it still stands - or None.
    A run that outlived its lease has been claimed again by another worker,
    which may already have written results: a late failure must not undo
    them. `claimed_at=_UNSET` = no claim to check (an unclaimed job)."""
    db.rollback()
    submission = db.get(AreaCheckSubmission, submission_id, with_for_update=True)
    if submission is None:
        db.rollback()
        return None
    if claimed_at is not _UNSET and (
        submission.analysis_status != AnalysisStatus.RUNNING or submission.locked_at != claimed_at
    ):
        db.rollback()
        log.warning("area_analysis_claim_lost", submission_id=submission_id)
        return None
    return submission


def _fail(db: Session, submission_id: int, message: str, claimed_at: object = _UNSET) -> None:
    submission = _still_mine(db, submission_id, claimed_at)
    if submission is None:
        return
    submission.analysis_status = AnalysisStatus.FAILED
    submission.error = message[:500]
    submission.locked_at = None
    db.commit()
    log.warning("area_analysis_failed", submission_id=submission_id, error=message[:200])


def _put_back(db: Session, submission_id: int, message: str, claimed_at: object) -> None:
    """The model server could not be reached: try again in a minute, a few times."""
    submission = _still_mine(db, submission_id, claimed_at)
    if submission is None:
        return
    if submission.attempts >= get_settings().area_check_job_max_attempts:
        submission.analysis_status = AnalysisStatus.FAILED
        submission.error = f"The vision model could not be reached: {message}"[:500]
        submission.locked_at = None
        db.commit()
        log.warning("area_analysis_failed", submission_id=submission_id, error=message[:200])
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
    claimed_at = db.scalar(
        select(AreaCheckSubmission.locked_at).where(
            AreaCheckSubmission.id == submission_id,
            AreaCheckSubmission.analysis_status == AnalysisStatus.RUNNING,
        )
    )
    if claimed_at is None:
        db.rollback()
        return None
    try:
        return _process(db, storage, submission_id, vision, channels, claimed_at)
    except Exception as exc:
        log.exception("area_analysis_crashed", submission_id=submission_id)
        _fail(db, submission_id, f"Unexpected error: {type(exc).__name__}", claimed_at)
        return AnalysisStatus.FAILED


def _process(
    db: Session,
    storage: Storage,
    submission_id: int,
    vision: VisionExtractor | None,
    channels: object,
    claimed_at: datetime,
) -> AnalysisStatus | None:
    settings = get_settings()
    submission = db.get(AreaCheckSubmission, submission_id)
    if (
        submission is None
        or submission.analysis_status != AnalysisStatus.RUNNING
        or submission.locked_at != claimed_at
    ):
        return None
    if vision is None:
        _fail(db, submission_id, AI_OFF, claimed_at)
        return AnalysisStatus.FAILED
    items = checklist_for(db, submission)
    if submission.area_type is None and submission.purpose == SubmissionPurpose.CHECK:
        _fail(db, submission_id, area_capture.NO_AREA_TYPE, claimed_at)
        return AnalysisStatus.FAILED
    photos = [photo for photo in submission.photos if photo.purged_at is None]
    if not photos:
        _fail(db, submission_id, "The photos of this check have been deleted.", claimed_at)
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
        # The model call takes seconds to minutes: end the transaction so the
        # connection is not held "idle in transaction" meanwhile (objects keep
        # their values - expire_on_commit is off). The claim is re-checked
        # under a row lock before anything is written.
        db.commit()
        with ThreadPoolExecutor(max_workers=len(photos), thread_name_prefix="area-photo") as pool:
            analysed = list(zip(photos, pool.map(analyse, images), strict=True))
    except (ProviderError, ExtractionTimeout) as exc:
        _put_back(db, submission_id, str(exc), claimed_at)
        return AnalysisStatus.QUEUED
    except AnalysisFailed as exc:
        _fail(db, submission_id, str(exc), claimed_at)
        return AnalysisStatus.FAILED
    except StorageError:
        _fail(db, submission_id, "A photo file is missing.", claimed_at)
        return AnalysisStatus.FAILED

    # Everything from here is one transaction: all results, or none. First
    # make sure the job is still this worker's: if the model took longer than
    # the lease, another worker has claimed it and will write (or has written)
    # the results - two sets of flags for one photo must not happen.
    db.refresh(submission, with_for_update=True)
    if submission.analysis_status != AnalysisStatus.RUNNING or submission.locked_at != claimed_at:
        db.rollback()
        log.warning("area_analysis_claim_lost", submission_id=submission_id)
        return None
    flags: list[AreaCheckFlag] = []
    # A check analysed again (its location was corrected to another kind of
    # area) keeps everything from before: flags already raised stay as they
    # are and are not raised twice, and earlier verdicts are merged, not lost.
    already_flagged = set(
        db.execute(
            select(AreaCheckFlag.photo_id, AreaCheckFlag.checklist_item_id).where(
                AreaCheckFlag.submission_id == submission.id
            )
        ).all()
    )
    for photo, analysis in analysed:
        photo.results = {
            **(photo.results or {}),
            **{code: result.as_dict() for code, result in analysis.results.items()},
        }
        if submission.purpose == SubmissionPurpose.AFTER:
            continue  # shown on the issue; an "after" photo raises no new flags
        for code, result in analysis.results.items():
            if result.status != "issue" or result.box is None:
                continue
            item = by_code[code]
            if (photo.id, item.id) in already_flagged:
                continue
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
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if FLAG_ONCE not in str(exc.orig):
            raise
        # The flags of this photo are already there: another run of the same
        # job finished first. Its results stand; nothing is written twice.
        log.warning("area_analysis_already_written", submission_id=submission_id)
        return db.scalar(
            select(AreaCheckSubmission.analysis_status).where(
                AreaCheckSubmission.id == submission_id
            )
        )
    submission.analysis_status = AnalysisStatus.COMPLETED
    submission.outcome = (
        SubmissionOutcome.FLAGGED if flags or already_flagged else SubmissionOutcome.NO_ISSUES
    )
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
