"""Area checks: issues - confirmed problems, tracked from open to closed.

    open -> assigned -> in_progress -> resolved -> closed

An issue is resolved only by sending an "after" photo (the same capture flow,
faces blurred). The vision model looks at it for that one checklist item and
an administrator sees the result before closing. Every change is an entry in
`area_issue_events` - the issue's history - written here and nowhere else.
"""

from datetime import UTC, date, datetime, timedelta

import structlog
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.permissions import Permission, can_view_item, department_scope, has_permission
from app.models import (
    AreaCheckFlag,
    AreaCheckSubmission,
    AreaIssue,
    AreaIssueEvent,
    AreaIssueEvidence,
    ChecklistItem,
    Item,
    Notification,
    User,
)
from app.models.enums import (
    AnalysisStatus,
    ChecklistDomain,
    EvidenceKind,
    IssueEventKind,
    IssueStatus,
    NotificationKind,
    Severity,
    SubmissionPurpose,
)
from app.services import area_capture, area_checks, lifecycle, notifications
from app.services.custom_fields import field_error
from app.services.errors import Conflict, Forbidden, ValidationFailed

log = structlog.get_logger(__name__)

# What the person an issue is given to reads - on the lock screen too, and
# many of them read little English. Urdu first, then English, both short;
# never what or where (hard rule 2).
ASSIGNED_TITLE = "آپ کو ایک کام دیا گیا ہے / An issue was assigned to you"
ASSIGNED_BODY = "کھول کر دیکھیں کہ کیا ٹھیک کرنا ہے اور کہاں۔ / Open it to see what and where."
OVERDUE_TITLE = "کام کا وقت گزر گیا / Area check issue overdue"

ACTIVE = (IssueStatus.OPEN, IssueStatus.ASSIGNED, IssueStatus.IN_PROGRESS)
NOT_CLOSED = (*ACTIVE, IssueStatus.RESOLVED)


# Sorts critical first (the column is text, so not by its own value).
SEVERITY_RANK = case({s.value: n for n, s in enumerate(Severity)}, value=AreaIssue.severity)


def issue_url(issue_id: int) -> str:
    return f"/area-checks/issues/{issue_id}"


def _event(
    db: Session,
    issue: AreaIssue,
    kind: IssueEventKind,
    user: User | None,
    *,
    old: object = None,
    new: object = None,
    comment: str | None = None,
) -> None:
    db.add(
        AreaIssueEvent(
            issue_id=issue.id,
            user_id=user.id if user else None,
            kind=kind,
            from_value=None if old is None else str(old),
            to_value=None if new is None else str(new),
            comment=comment,
        )
    )


REPAIR_LOGGED = "Repair logged for "
HIDDEN_ITEM = "an item of another department"


def visible_item(db: Session, issue: AreaIssue, user: User) -> Item | None:
    """The inventory item the issue is tied to - if this person may see that
    item. An assignee sees the issue, not another department's inventory."""
    if issue.item_id is None:
        return None
    item = db.get(Item, issue.item_id)
    return item if item is not None and can_view_item(user, item) else None


def events_for(db: Session, issue: AreaIssue, user: User) -> list[dict]:
    """The issue's history as this person may read it: where an entry names
    an item of a department that is not theirs, the item is not named."""
    everything = department_scope(user) is None
    seen: dict[str, bool] = {}

    def hidden(reference: str | None) -> bool:
        if everything or not reference:
            return False
        if reference not in seen:
            by = Item.id == int(reference) if reference.isdigit() else Item.asset_id == reference
            item = db.scalar(select(Item).where(by))
            seen[reference] = item is None or not can_view_item(user, item)
        return seen[reference]

    rows = []
    for event in issue.events:
        old, new, text = event.from_value, event.to_value, event.comment
        if event.kind == IssueEventKind.ITEM_LINKED:
            old = HIDDEN_ITEM if hidden(old) else old
            new = HIDDEN_ITEM if hidden(new) else new
        elif text and text.startswith(REPAIR_LOGGED) and hidden(text[len(REPAIR_LOGGED) :]):
            text = f"{REPAIR_LOGGED}{HIDDEN_ITEM}"
        rows.append(
            {
                "id": event.id,
                "created_at": event.created_at,
                "kind": event.kind,
                "user": event.user,
                "from_value": old,
                "to_value": new,
                "comment": text,
            }
        )
    return rows


def evidence_counts(db: Session, issue_ids: list[int]) -> dict[int, int]:
    if not issue_ids:
        return {}
    return dict(
        db.execute(
            select(AreaIssueEvidence.issue_id, func.count())
            .where(AreaIssueEvidence.issue_id.in_(issue_ids))
            .group_by(AreaIssueEvidence.issue_id)
        ).all()
    )


def due_date_for(db: Session, severity: Severity, opened: date) -> date:
    days = area_checks.get_settings_row(db).due_days.get(severity.value, 7)
    return opened + timedelta(days=int(days))


# --- who may do what --------------------------------------------------------------


def can_review(user: User) -> bool:
    return has_permission(user, Permission.AREA_CHECKS_REVIEW)


def can_see(user: User, issue: AreaIssue) -> bool:
    """Reviewers see every issue; anyone else only the ones assigned to them."""
    return can_review(user) or issue.assignee_id == user.id


def is_evidence_for(db: Session, photo_id: int, user_id: int) -> bool:
    """Is this photo evidence in an issue assigned to this person?"""
    return (
        db.scalar(
            select(AreaIssueEvidence.id)
            .join(AreaIssue, AreaIssue.id == AreaIssueEvidence.issue_id)
            .where(AreaIssueEvidence.photo_id == photo_id, AreaIssue.assignee_id == user_id)
            .limit(1)
        )
        is not None
    )


# --- opening ----------------------------------------------------------------------


def open_issue_for(
    db: Session, location_id: int, checklist_item_id: int, *, lock: bool = False
) -> AreaIssue | None:
    """The issue already being tracked for this problem at this place, if any.

    `lock`: before attaching evidence to it. The row stays locked until the
    commit, and an issue closed while this waited is not returned (Postgres
    checks the condition again on the row it waited for) - so a flag is never
    attached to an issue that is closing."""
    query = select(AreaIssue).where(
        AreaIssue.location_id == location_id,
        AreaIssue.checklist_item_id == checklist_item_id,
        AreaIssue.status.in_(NOT_CLOSED),
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)


def add_evidence(
    db: Session,
    issue: AreaIssue,
    photo_id: int,
    kind: EvidenceKind,
    user: User | None,
    flag: AreaCheckFlag | None = None,
) -> None:
    exists = db.scalar(
        select(AreaIssueEvidence.id).where(
            AreaIssueEvidence.issue_id == issue.id, AreaIssueEvidence.photo_id == photo_id
        )
    )
    if exists is not None:
        return
    db.add(
        AreaIssueEvidence(
            issue_id=issue.id, photo_id=photo_id, kind=kind, flag_id=flag.id if flag else None
        )
    )
    if kind == EvidenceKind.BEFORE:
        _event(db, issue, IssueEventKind.EVIDENCE_ADDED, user, new=f"photo {photo_id}")


def open_from_flag(db: Session, flag: AreaCheckFlag, user: User) -> AreaIssue:
    issue = AreaIssue(
        checklist_item_id=flag.checklist_item_id,
        location_id=flag.location_id,
        department_id=flag.department_id,
        severity=flag.severity,
        status=IssueStatus.OPEN,
        description=flag.description,
        opened_by_id=user.id,
        due_date=due_date_for(db, flag.severity, clock.today()),
    )
    db.add(issue)
    db.flush()
    _event(db, issue, IssueEventKind.OPENED, user, new=flag.severity.value)
    db.add(
        AreaIssueEvidence(
            issue_id=issue.id, photo_id=flag.photo_id, kind=EvidenceKind.BEFORE, flag_id=flag.id
        )
    )
    return issue


# --- changing ---------------------------------------------------------------------


def _ensure_open(issue: AreaIssue) -> None:
    if issue.status == IssueStatus.CLOSED:
        raise Conflict("This issue is closed")


def assign(
    db: Session, issue: AreaIssue, assignee_id: int | None, user: User
) -> list[Notification]:
    """Returns the notification for the new assignee (deliver after commit)."""
    _ensure_open(issue)
    if assignee_id == issue.assignee_id:
        return []
    assignee = None
    if assignee_id is not None:
        assignee = db.get(User, assignee_id)
        if assignee is None or not assignee.is_active:
            raise ValidationFailed([field_error("assignee_id", "User not found")])
    old = issue.assignee.full_name if issue.assignee else None
    issue.assignee_id = assignee_id
    _event(
        db,
        issue,
        IssueEventKind.ASSIGNED,
        user,
        old=old,
        new=assignee.full_name if assignee else None,
    )
    if issue.status == IssueStatus.OPEN and assignee is not None:
        _set_status(db, issue, IssueStatus.ASSIGNED, user)
    elif issue.status == IssueStatus.ASSIGNED and assignee is None:
        _set_status(db, issue, IssueStatus.OPEN, user)
    if assignee is None or assignee.id == user.id:
        return []
    return notifications.notify(
        db,
        [assignee.id],
        kind=NotificationKind.AREA_ISSUE,
        title=ASSIGNED_TITLE,
        body=ASSIGNED_BODY,
        url=issue_url(issue.id),
    )


def _set_status(
    db: Session,
    issue: AreaIssue,
    status: IssueStatus,
    user: User | None,
    comment: str | None = None,
) -> None:
    if status == issue.status:
        return
    _event(
        db,
        issue,
        IssueEventKind.STATUS_CHANGED,
        user,
        old=issue.status.value,
        new=status.value,
        comment=comment,
    )
    issue.status = status
    now = datetime.now(UTC)
    if status == IssueStatus.RESOLVED:
        issue.resolved_at = now
    elif status == IssueStatus.CLOSED:
        issue.closed_at = now
    elif status in ACTIVE:
        issue.resolved_at = None


def change_status(
    db: Session, issue: AreaIssue, status: IssueStatus, user: User, comment: str | None
) -> None:
    """The moves a person makes by hand. Resolving is not one of them: that
    happens by sending an "after" photo (`resolve_with_photos`)."""
    _ensure_open(issue)
    current = issue.status
    reviewer = can_review(user)
    if status == IssueStatus.RESOLVED:
        raise Conflict('An issue is resolved by sending an "after" photo')
    if status == IssueStatus.IN_PROGRESS:
        if current == IssueStatus.RESOLVED:
            # "Not fixed": only whoever reviews may send it back, and must say why.
            if not reviewer:
                raise Forbidden("Only an administrator can reopen a resolved issue")
            if not comment:
                raise ValidationFailed([field_error("comment", "Say why it is being reopened")])
        elif current not in (IssueStatus.OPEN, IssueStatus.ASSIGNED):
            raise Conflict("This issue is already in progress")
    elif status == IssueStatus.CLOSED:
        if not reviewer:
            raise Forbidden("Only an administrator can close an issue")
        if current != IssueStatus.RESOLVED:
            raise Conflict('An issue can be closed once an "after" photo has resolved it')
        after = (
            db.get(AreaCheckSubmission, issue.after_submission_id)
            if issue.after_submission_id
            else None
        )
        if after is not None and after.analysis_status in (
            AnalysisStatus.QUEUED,
            AnalysisStatus.RUNNING,
        ):
            # The model's view of the "after" photo is to be read before closing.
            # (If that analysis failed, the administrator's own eyes decide.)
            raise Conflict(
                'The "after" photo is still being checked by the model. Try again in a moment.'
            )
    elif status in (IssueStatus.OPEN, IssueStatus.ASSIGNED):
        raise Conflict("That status is set by assigning the issue")
    _set_status(db, issue, status, user, comment)


def change_severity(db: Session, issue: AreaIssue, severity: Severity, user: User) -> None:
    _ensure_open(issue)
    if severity == issue.severity:
        return
    _event(
        db,
        issue,
        IssueEventKind.SEVERITY_CHANGED,
        user,
        old=issue.severity.value,
        new=severity.value,
    )
    issue.severity = severity
    # The time allowed follows the severity, counted from when it was opened.
    opened = issue.created_at.astimezone(clock.now().tzinfo).date()
    change_due_date(db, issue, due_date_for(db, severity, opened), user)


def change_due_date(db: Session, issue: AreaIssue, due: date, user: User) -> None:
    _ensure_open(issue)
    if due == issue.due_date:
        return
    _event(db, issue, IssueEventKind.DUE_CHANGED, user, old=issue.due_date, new=due)
    issue.due_date = due
    issue.overdue_notified_at = None


def link_item(
    db: Session,
    issue: AreaIssue,
    item_id: int | None,
    user: User,
    *,
    create_repair: bool = False,
) -> None:
    """Ties an equipment issue to the inventory item concerned, and optionally
    logs a repair for it (through services.lifecycle, like any other repair)."""
    _ensure_open(issue)
    if item_id is None:
        if issue.item_id is not None:
            _event(db, issue, IssueEventKind.ITEM_LINKED, user, old=issue.item_id)
            issue.item_id = None
        return
    item = db.get(Item, item_id)
    if item is None or item.deleted_at is not None:
        raise ValidationFailed([field_error("item_id", "Item not found")])
    if issue.item_id != item.id:
        _event(db, issue, IssueEventKind.ITEM_LINKED, user, old=issue.item_id, new=item.asset_id)
        issue.item_id = item.id
    if create_repair and issue.repair_log_id is None:
        from app.schemas.lifecycle import RepairCreate

        repair = lifecycle.log_repair(
            db,
            item,
            RepairCreate(
                repair_date=clock.today(),
                issue=f"Area check: {issue.checklist_item.title}. {issue.description}"[:2000],
                set_under_repair=False,
            ),
            user,
        )
        db.flush()
        issue.repair_log_id = repair.id
        _event(db, issue, IssueEventKind.COMMENT, user, comment=f"{REPAIR_LOGGED}{item.asset_id}")


def comment(db: Session, issue: AreaIssue, text: str, user: User) -> None:
    _event(db, issue, IssueEventKind.COMMENT, user, comment=text)


def resolve_with_photos(
    db: Session, issue: AreaIssue, photo_ids: list[int], user: User
) -> AreaCheckSubmission:
    """The "after" photo. The issue becomes resolved at once; the model's
    verdict on the photo follows and is shown before anyone closes it."""
    _ensure_open(issue)
    if issue.status == IssueStatus.RESOLVED:
        raise Conflict("An after photo was already sent; an administrator is reviewing it")
    submission = area_capture.create_submission(
        db,
        user,
        location_id=issue.location_id,
        photo_ids=photo_ids,
        purpose=SubmissionPurpose.AFTER,
    )
    submission.issue_id = issue.id
    issue.after_submission_id = submission.id
    for photo in submission.photos:
        add_evidence(db, issue, photo.id, EvidenceKind.AFTER, user)
    _event(db, issue, IssueEventKind.AFTER_PHOTO, user, new=f"{len(submission.photos)} photo(s)")
    _set_status(db, issue, IssueStatus.RESOLVED, user)
    return submission


def after_result(db: Session, issue: AreaIssue) -> dict | None:
    """What the model made of the latest "after" photos, for this issue's
    checklist item. `status` is the worst across the photos: an issue seen in
    any of them outweighs an "ok" in another."""
    if issue.after_submission_id is None:
        return None
    submission = db.get(AreaCheckSubmission, issue.after_submission_id)
    if submission is None:
        return None
    code = issue.checklist_item.code
    verdicts = [
        photo.results[code]
        for photo in submission.photos
        if photo.results and code in photo.results
    ]
    order = {"issue": 0, "not_visible": 1, "ok": 2}
    worst = min(verdicts, key=lambda v: order.get(v["status"], 1)) if verdicts else None
    return {
        "submission_id": submission.id,
        "analysis_status": submission.analysis_status,
        "error": submission.error,
        "status": worst["status"] if worst else None,
        "confidence": worst["confidence"] if worst else None,
        "seen": worst["seen"] if worst else None,
    }


# --- listing ----------------------------------------------------------------------


def list_issues(
    db: Session,
    *,
    limit: int,
    offset: int,
    assignee_id: int | None = None,
    status: IssueStatus | None = None,
    active_only: bool = False,
    severity: Severity | None = None,
    department_id: int | None = None,
    location_id: int | None = None,
    domain: ChecklistDomain | None = None,
    overdue: bool = False,
) -> tuple[list[AreaIssue], int]:
    where = []
    if assignee_id is not None:
        where.append(AreaIssue.assignee_id == assignee_id)
    if status is not None:
        where.append(AreaIssue.status == status)
    elif active_only:
        where.append(AreaIssue.status.in_(NOT_CLOSED))
    if severity is not None:
        where.append(AreaIssue.severity == severity)
    if department_id is not None:
        where.append(AreaIssue.department_id == department_id)
    if location_id is not None:
        where.append(AreaIssue.location_id == location_id)
    if domain is not None:
        where.append(
            AreaIssue.checklist_item_id.in_(
                select(ChecklistItem.id).where(ChecklistItem.domain == domain)
            )
        )
    if overdue:
        where += [AreaIssue.status.in_(ACTIVE), AreaIssue.due_date < clock.today()]
    total = db.scalar(select(func.count()).select_from(AreaIssue).where(*where)) or 0
    rows = db.scalars(
        select(AreaIssue)
        .where(*where)
        # What a list row shows, loaded for the page at once.
        .options(
            selectinload(AreaIssue.checklist_item),
            selectinload(AreaIssue.location),
            selectinload(AreaIssue.assignee),
        )
        .order_by(
            (AreaIssue.status == IssueStatus.CLOSED),
            SEVERITY_RANK,  # critical first
            AreaIssue.due_date,
            AreaIssue.id,
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def is_overdue(issue: AreaIssue) -> bool:
    return issue.status in ACTIVE and issue.due_date < clock.today()


# --- the clock --------------------------------------------------------------------


def overdue_body(count: int) -> str:
    """For the person the issues are assigned to: Urdu first, then English."""
    english = (
        f"{count} issue{'' if count == 1 else 's'} assigned to you "
        f"{'is' if count == 1 else 'are'} past the due date."
    )
    return f"آپ کے ذمے {count} کام کا وقت گزر چکا ہے۔ / {english}"


def notify_overdue(db: Session) -> list[Notification]:
    """Tells the assignee and the administrators, once, when an issue passes
    its due date. Returns the notifications (deliver after commit)."""
    late = db.scalars(
        select(AreaIssue)
        .where(
            AreaIssue.status.in_(ACTIVE),
            AreaIssue.due_date < clock.today(),
            AreaIssue.overdue_notified_at.is_(None),
        )
        .with_for_update(skip_locked=True)
    ).all()
    if not late:
        return []
    now = datetime.now(UTC)
    per_assignee: dict[int, int] = {}
    for issue in late:
        issue.overdue_notified_at = now
        if issue.assignee_id is not None:
            per_assignee[issue.assignee_id] = per_assignee.get(issue.assignee_id, 0) + 1
    reviewers = set(notifications.users_with(db, Permission.AREA_CHECKS_REVIEW))
    saved: list[Notification] = []
    for user_id, count in per_assignee.items():
        if user_id in reviewers:
            continue
        saved += notifications.notify(
            db,
            [user_id],
            kind=NotificationKind.AREA_ISSUE,
            title=OVERDUE_TITLE,
            body=overdue_body(count),
            url="/area-checks/my-issues",
        )
    count = len(late)
    saved += notifications.notify(
        db,
        reviewers,
        kind=NotificationKind.AREA_ISSUE,
        title="Area check issues overdue",
        body=f"{count} issue{'' if count == 1 else 's'} "
        f"{'has' if count == 1 else 'have'} passed the due date.",
        url="/area-checks/issues?overdue=true",
    )
    log.info("area_issues_overdue_notified", issues=count)
    return saved


def photo_ids_kept_for_issues(db: Session) -> set[int]:
    """Photos that are evidence of an issue which is not closed (retention)."""
    return set(
        db.scalars(
            select(AreaIssueEvidence.photo_id)
            .join(AreaIssue, AreaIssue.id == AreaIssueEvidence.issue_id)
            .where(AreaIssue.status != IssueStatus.CLOSED)
        )
    )
