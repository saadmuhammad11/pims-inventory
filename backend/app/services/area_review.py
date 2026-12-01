"""Area checks: the review queue - what the model flagged, and what an
administrator decided about each flag.

Every decision is kept on the flag (who, when, which way). That record is
what the accuracy report is built from: for each checklist item, how often a
flag turned out to be a real problem.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import (
    AreaCheckFlag,
    AreaCheckSubmission,
    AreaIssue,
    ChecklistItem,
    Notification,
    User,
)
from app.models.enums import ChecklistDomain, EvidenceKind, FlagDecision, Severity
from app.services import area_issues
from app.services.errors import Conflict

log = structlog.get_logger(__name__)

REAL = (FlagDecision.CONFIRMED, FlagDecision.ATTACHED)


def group_key(flag: AreaCheckFlag) -> str:
    """Flags with the same key are shown together: the same location in the
    same round - or, for checks sent outside a round, on the same day."""
    if flag.round_id is not None:
        return f"{flag.location_id}:r{flag.round_id}"
    day = flag.created_at.astimezone(get_settings().timezone).date().isoformat()
    return f"{flag.location_id}:d{day}"


def list_flags(
    db: Session,
    *,
    limit: int,
    offset: int,
    decision: FlagDecision | None = FlagDecision.PENDING,
    severity: Severity | None = None,
    department_id: int | None = None,
    domain: ChecklistDomain | None = None,
    location_id: int | None = None,
    low_confidence: bool | None = None,
) -> tuple[list[AreaCheckFlag], int]:
    where = []
    if decision is not None:
        where.append(AreaCheckFlag.decision == decision)
    if severity is not None:
        where.append(AreaCheckFlag.severity == severity)
    if department_id is not None:
        where.append(AreaCheckFlag.department_id == department_id)
    if location_id is not None:
        where.append(AreaCheckFlag.location_id == location_id)
    if low_confidence is not None:
        where.append(AreaCheckFlag.low_confidence.is_(low_confidence))
    if domain is not None:
        where.append(
            AreaCheckFlag.checklist_item_id.in_(
                select(ChecklistItem.id).where(ChecklistItem.domain == domain)
            )
        )
    total = db.scalar(select(func.count()).select_from(AreaCheckFlag).where(*where)) or 0
    rows = db.scalars(
        select(AreaCheckFlag)
        .where(*where)
        .options(
            selectinload(AreaCheckFlag.checklist_item),
            selectinload(AreaCheckFlag.photo),
            selectinload(AreaCheckFlag.location),
            selectinload(AreaCheckFlag.submission).selectinload(AreaCheckSubmission.user),
        )
        # Newest round first; inside it, one location's flags together.
        .order_by(
            func.coalesce(AreaCheckFlag.round_id, 0).desc(),
            func.date_trunc("day", AreaCheckFlag.created_at).desc(),
            AreaCheckFlag.location_id,
            AreaCheckFlag.photo_id,
            AreaCheckFlag.id,
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def open_issues_by_flag(db: Session, flags: list[AreaCheckFlag]) -> dict[int, int]:
    """For each pending flag: the id of the issue already open for the same
    problem at the same place, if there is one."""
    wanted = {(f.location_id, f.checklist_item_id) for f in flags}
    if not wanted:
        return {}
    issues = db.execute(
        select(AreaIssue.location_id, AreaIssue.checklist_item_id, AreaIssue.id).where(
            AreaIssue.status.in_(area_issues.NOT_CLOSED),
            AreaIssue.location_id.in_({w[0] for w in wanted}),
        )
    ).all()
    by_key = {(location, item): issue for location, item, issue in issues}
    return {
        f.id: by_key[(f.location_id, f.checklist_item_id)]
        for f in flags
        if (f.location_id, f.checklist_item_id) in by_key
    }


@dataclass(frozen=True)
class ReviewSummary:
    pending: int
    pending_critical: int


def summary(db: Session) -> ReviewSummary:
    pending, critical = db.execute(
        select(
            func.count(),
            func.count().filter(AreaCheckFlag.severity == Severity.CRITICAL),
        ).where(AreaCheckFlag.decision == FlagDecision.PENDING)
    ).one()
    return ReviewSummary(pending=pending, pending_critical=critical)


# --- deciding ---------------------------------------------------------------------


def _ensure_pending(db: Session, flag: AreaCheckFlag) -> None:
    """Takes the row lock first: of two reviewers deciding the same flag at
    the same moment, the second waits here and then sees it is decided."""
    db.refresh(flag, with_for_update=True)
    if flag.decision != FlagDecision.PENDING:
        raise Conflict("This flag has already been decided")


def _decide(flag: AreaCheckFlag, decision: FlagDecision, user: User, note: str | None) -> None:
    flag.decision = decision
    flag.decided_by_id = user.id
    flag.decided_at = datetime.now(UTC)
    flag.decision_note = note


def set_severity(db: Session, flag: AreaCheckFlag, severity: Severity) -> None:
    _ensure_pending(db, flag)
    flag.severity = severity


def confirm(
    db: Session,
    flag: AreaCheckFlag,
    user: User,
    *,
    severity: Severity | None = None,
    note: str | None = None,
    assignee_id: int | None = None,
    item_id: int | None = None,
    create_repair: bool = False,
) -> tuple[AreaIssue, list[Notification]]:
    """A real problem. Opens an issue - or, if this problem is already being
    tracked at this location, adds the photo to that issue as more evidence."""
    _ensure_pending(db, flag)
    if severity is not None:
        flag.severity = severity
    saved: list[Notification] = []
    issue = area_issues.open_issue_for(db, flag.location_id, flag.checklist_item_id, lock=True)
    if issue is not None:
        area_issues.add_evidence(db, issue, flag.photo_id, EvidenceKind.BEFORE, user, flag)
        _decide(flag, FlagDecision.ATTACHED, user, note)
    else:
        try:
            with db.begin_nested():
                issue = area_issues.open_from_flag(db, flag, user)
                db.flush()
        except IntegrityError as exc:
            # Another reviewer opened the issue for this problem at this
            # location a moment ago (the unique index allows one): this photo
            # joins that issue, as it would have a second later.
            if "uq_area_issues_one_open_per_location_item" not in str(exc.orig):
                raise
            issue = area_issues.open_issue_for(
                db, flag.location_id, flag.checklist_item_id, lock=True
            )
            if issue is None:
                raise Conflict("This problem is already being tracked. Try again.") from None
            area_issues.add_evidence(db, issue, flag.photo_id, EvidenceKind.BEFORE, user, flag)
            _decide(flag, FlagDecision.ATTACHED, user, note)
        else:
            _decide(flag, FlagDecision.CONFIRMED, user, note)
            if assignee_id is not None:
                saved = area_issues.assign(db, issue, assignee_id, user)
    flag.issue_id = issue.id
    if item_id is not None:
        area_issues.link_item(db, issue, item_id, user, create_repair=create_repair)
    db.flush()
    log.info(
        "area_flag_decided",
        flag_id=flag.id,
        decision=flag.decision.value,
        issue_id=issue.id,
        code=flag.checklist_item.code,
    )
    return issue, saved


def reject(db: Session, flag: AreaCheckFlag, user: User, note: str | None) -> None:
    """A false positive. Kept, with who said so: it counts against the item's precision."""
    _ensure_pending(db, flag)
    _decide(flag, FlagDecision.REJECTED, user, note)
    db.flush()
    log.info(
        "area_flag_decided", flag_id=flag.id, decision="rejected", code=flag.checklist_item.code
    )


# --- accuracy ---------------------------------------------------------------------


@dataclass(frozen=True)
class ItemAccuracy:
    checklist_item_id: int
    code: str
    title: str
    domain: ChecklistDomain
    flagged: int
    confirmed: int  # real problems (issue raised, or added to one)
    rejected: int  # false positives
    pending: int
    low_confidence: int
    low_confidence_rejected: int
    # confirmed / (confirmed + rejected); None until something has been decided.
    precision: float | None


def accuracy(
    db: Session,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    model: str | None = None,
) -> list[ItemAccuracy]:
    """Per checklist item: how many of the model's flags were real. Only flags
    are counted - what the model missed is not known here (the evaluation
    script measures that, on labelled photos)."""
    real = AreaCheckFlag.decision.in_(REAL)
    rejected = AreaCheckFlag.decision == FlagDecision.REJECTED
    query = (
        select(
            ChecklistItem.id,
            ChecklistItem.code,
            ChecklistItem.title,
            ChecklistItem.domain,
            func.count(AreaCheckFlag.id),
            func.count(AreaCheckFlag.id).filter(real),
            func.count(AreaCheckFlag.id).filter(rejected),
            func.count(AreaCheckFlag.id).filter(AreaCheckFlag.decision == FlagDecision.PENDING),
            func.count(AreaCheckFlag.id).filter(AreaCheckFlag.low_confidence),
            func.count(AreaCheckFlag.id).filter(AreaCheckFlag.low_confidence, rejected),
        )
        .join(AreaCheckFlag, AreaCheckFlag.checklist_item_id == ChecklistItem.id)
        .group_by(ChecklistItem.id)
        .order_by(ChecklistItem.domain, ChecklistItem.code)
    )
    if since is not None:
        query = query.where(AreaCheckFlag.created_at >= since)
    if until is not None:
        query = query.where(AreaCheckFlag.created_at < until)
    if model:
        query = query.where(AreaCheckFlag.model == model)
    rows = []
    for item_id, code, title, domain, flagged, good, bad, pending, low, low_bad in db.execute(
        query
    ):
        decided = good + bad
        rows.append(
            ItemAccuracy(
                checklist_item_id=item_id,
                code=code,
                title=title,
                domain=domain,
                flagged=flagged,
                confirmed=good,
                rejected=bad,
                pending=pending,
                low_confidence=low,
                low_confidence_rejected=low_bad,
                precision=round(good / decided, 3) if decided else None,
            )
        )
    return rows


def models_seen(db: Session) -> list[str]:
    return sorted(m for m in db.scalars(select(AreaCheckFlag.model).distinct()) if m is not None)
