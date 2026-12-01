"""Area checks: the review queue, issues, and the analysis queue.

Reviewing (`area_checks:review`) is the administrators'. The person an issue
is assigned to can see it, comment, start work and send the "after" photo.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission
from app.models import AreaCheckFlag, AreaCheckSubmission, AreaIssue, Item, User
from app.models.enums import ChecklistDomain, FlagDecision, IssueStatus, Severity
from app.schemas.area_checks import (
    AccuracyRead,
    AfterResultRead,
    EvidenceRead,
    FlagConfirm,
    FlagRead,
    FlagReject,
    FlagUpdate,
    IssueComment,
    IssueDetail,
    IssueRead,
    IssueResolve,
    IssueStatusChange,
    IssueUpdate,
    ItemAccuracyRead,
    ItemLink,
    QueueRead,
    ReviewSummaryRead,
    SubmissionLocationUpdate,
    SubmissionRead,
)
from app.schemas.common import Page
from app.services import area_analysis, area_capture, area_issues, area_review, notifications

router = APIRouter(prefix="/area-checks", tags=["area-checks"])

Reviewer = Annotated[User, Depends(require(Permission.AREA_CHECKS_REVIEW))]
Submitter = Annotated[User, Depends(require(Permission.AREA_CHECKS_SUBMIT))]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


# --- the analysis queue -----------------------------------------------------------


@router.get("/review/summary", summary="Counts for the review queue and the analysis queue")
def get_area_review_summary(_: Reviewer, db: DbSession) -> ReviewSummaryRead:
    counts = area_review.summary(db)
    return ReviewSummaryRead(
        pending=counts.pending,
        pending_critical=counts.pending_critical,
        queue=QueueRead.model_validate(area_analysis.queue_stats(db)),
        locations_without_area_type=area_analysis.locations_without_area_type(db),
    )


@router.post("/submissions/{submission_id}/reanalyse", summary="Run a failed analysis again")
def reanalyse_area_check_submission(
    submission_id: int, _: Reviewer, db: DbSession
) -> SubmissionRead:
    """Puts a check whose analysis failed back on the queue."""
    submission = db.get(AreaCheckSubmission, submission_id)
    if submission is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Area check not found")
    run_service(lambda: area_analysis.requeue(db, submission))
    db.commit()
    db.refresh(submission)
    return submission


@router.patch("/submissions/{submission_id}", summary="Correct where an area check was taken")
def correct_area_check_location(
    submission_id: int, body: SubmissionLocationUpdate, _: Reviewer, db: DbSession
) -> SubmissionRead:
    """A check is recorded for the person's assigned location; use this when
    they were somewhere else. Its flags move with it and are kept - nothing
    is deleted. If the new location is a different kind of area, the photo
    is analysed again against that area's checklist (`analysis_status` goes
    back to `queued`): flags it already has stay as they are, new ones are
    added. Refused with 409 once any of its flags has been decided."""
    submission = db.get(AreaCheckSubmission, submission_id)
    if submission is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Area check not found")
    run_service(lambda: area_capture.correct_location(db, submission, body.location_id))
    db.commit()
    db.refresh(submission)
    return submission


@router.get("/submissions", summary="List area checks whose analysis failed")
def list_failed_area_check_submissions(_: Reviewer, db: DbSession) -> list[SubmissionRead]:
    """The most recent 50 checks that could not be analysed (run them again
    with `POST /area-checks/submissions/{id}/reanalyse`)."""
    return area_analysis.failed(db)


# --- flags ------------------------------------------------------------------------


def _flag_read(flag: AreaCheckFlag, open_issue_id: int | None = None) -> FlagRead:
    return FlagRead.model_validate(
        {
            **{c.key: getattr(flag, c.key) for c in flag.__table__.columns},
            "checklist_item": flag.checklist_item,
            "photo": flag.photo,
            "location": flag.location,
            "submitted_by": flag.submission.user,
            "group_key": area_review.group_key(flag),
            "open_issue_id": open_issue_id if flag.decision == FlagDecision.PENDING else None,
        }
    )


def _flag(db: Session, flag_id: int) -> AreaCheckFlag:
    flag = db.get(AreaCheckFlag, flag_id)
    if flag is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Flag not found")
    return flag


@router.get("/flags", summary="List what the model flagged (the review queue)")
def list_area_check_flags(
    _: Reviewer,
    db: DbSession,
    decision: Annotated[
        FlagDecision | None, Query(description="Default: pending. Omit with `all=true`.")
    ] = FlagDecision.PENDING,
    all: Annotated[bool, Query(description="Every flag, whatever was decided")] = False,  # noqa: A002
    severity: Severity | None = None,
    department_id: int | None = None,
    location_id: int | None = None,
    domain: ChecklistDomain | None = None,
    low_confidence: bool | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> Page[FlagRead]:
    """Ordered so that flags of the same location and round are together;
    group them on `group_key`. `box` says where in the photo. Flags the model
    was unsure about are included, marked `low_confidence`."""
    flags, total = area_review.list_flags(
        db,
        limit=limit,
        offset=offset,
        decision=None if all else decision,
        severity=severity,
        department_id=department_id,
        location_id=location_id,
        domain=domain,
        low_confidence=low_confidence,
    )
    open_issues = area_review.open_issues_by_flag(db, flags)
    return Page(
        items=[_flag_read(flag, open_issues.get(flag.id)) for flag in flags],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.patch("/flags/{flag_id}", summary="Adjust a flag's severity")
def update_area_check_flag(flag_id: int, body: FlagUpdate, _: Reviewer, db: DbSession) -> FlagRead:
    flag = _flag(db, flag_id)
    run_service(lambda: area_review.set_severity(db, flag, body.severity))
    db.commit()
    return _flag_read(flag, area_review.open_issues_by_flag(db, [flag]).get(flag.id))


@router.post("/flags/{flag_id}/confirm", summary="Confirm a flag: raise an issue")
def confirm_area_check_flag(
    flag_id: int, body: FlagConfirm, user: Reviewer, db: DbSession
) -> FlagRead:
    """Opens an issue (`decision: confirmed`). If the same problem is already
    an open issue at that location, the photo is added to that issue as more
    evidence instead (`decision: attached`). Either way `issue_id` is set."""
    flag = _flag(db, flag_id)
    _, saved = run_service(
        lambda: area_review.confirm(
            db,
            flag,
            user,
            severity=body.severity,
            note=body.note,
            assignee_id=body.assignee_id,
            item_id=body.item_id,
            create_repair=body.create_repair,
        )
    )
    db.commit()
    notifications.deliver(db, saved)
    db.refresh(flag)
    return _flag_read(flag)


@router.post("/flags/{flag_id}/reject", summary="Reject a flag as a false positive")
def reject_area_check_flag(
    flag_id: int, body: FlagReject, user: Reviewer, db: DbSession
) -> FlagRead:
    flag = _flag(db, flag_id)
    run_service(lambda: area_review.reject(db, flag, user, body.note))
    db.commit()
    db.refresh(flag)
    return _flag_read(flag)


@router.get("/accuracy", summary="How often the model's flags were real, per checklist item")
def get_area_check_accuracy(
    _: Reviewer,
    db: DbSession,
    since: datetime | None = None,
    until: datetime | None = None,
    model: Annotated[str | None, Query(max_length=200)] = None,
) -> AccuracyRead:
    """Precision of the model's flags, from administrators' confirm / reject
    decisions. Use it to tune an item's wording or to compare models."""
    rows = area_review.accuracy(db, since=since, until=until, model=model)
    confirmed, rejected = sum(r.confirmed for r in rows), sum(r.rejected for r in rows)
    decided = confirmed + rejected
    return AccuracyRead(
        items=[ItemAccuracyRead.model_validate(row) for row in rows],
        flagged=sum(r.flagged for r in rows),
        confirmed=confirmed,
        rejected=rejected,
        precision=round(confirmed / decided, 3) if decided else None,
        models=area_review.models_seen(db),
    )


# --- issues -----------------------------------------------------------------------


def _item_link(db: Session, issue: AreaIssue, user: User) -> ItemLink | None:
    # Hard rule 8: an assignee from another department sees the issue, not the item.
    item = area_issues.visible_item(db, issue, user)
    return ItemLink(id=item.id, asset_id=item.asset_id, name=item.name) if item else None


def _issue_fields(
    db: Session, issue: AreaIssue, user: User, evidence_count: int | None = None
) -> dict:
    return {
        **{c.key: getattr(issue, c.key) for c in issue.__table__.columns},
        # The link itself is not shown to someone who may not see the item.
        "item_id": issue.item_id if area_issues.visible_item(db, issue, user) else None,
        "checklist_item": issue.checklist_item,
        "location": issue.location,
        "assignee": issue.assignee,
        "is_overdue": area_issues.is_overdue(issue),
        "item": _item_link(db, issue, user),
        "evidence_count": len(issue.evidence) if evidence_count is None else evidence_count,
    }


def _issue_page(
    db: Session, rows: list[AreaIssue], user: User, total: int, limit: int, offset: int
) -> Page[IssueRead]:
    """A page of issues without a query per row: evidence is counted in one
    statement and the linked items are loaded together."""
    counts = area_issues.evidence_counts(db, [issue.id for issue in rows])
    linked = {issue.item_id for issue in rows if issue.item_id is not None}
    if linked:
        # Into the session, so the per-row lookups below cost nothing.
        _ = db.scalars(select(Item).where(Item.id.in_(linked))).all()
    return Page(
        items=[
            IssueRead.model_validate(_issue_fields(db, issue, user, counts.get(issue.id, 0)))
            for issue in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _issue_detail(db: Session, issue: AreaIssue, user: User) -> IssueDetail:
    db.refresh(issue)
    result = area_issues.after_result(db, issue)
    return IssueDetail.model_validate(
        {
            **_issue_fields(db, issue, user),
            "evidence": [
                EvidenceRead(
                    id=e.id,
                    kind=e.kind,
                    photo=e.photo,
                    created_at=e.created_at,
                    box=e.flag.box if e.flag else None,
                )
                for e in issue.evidence
            ],
            "events": area_issues.events_for(db, issue, user),
            "after_result": AfterResultRead(**result) if result else None,
        }
    )


def _issue(db: Session, issue_id: int, user: User, *, lock: bool = False) -> AreaIssue:
    """`lock`: for a change - the row is locked until the commit and read
    afresh, so two people changing one issue at once take turns (a close and a
    reopen racing each other, or two "after" photos, cannot both pass)."""
    issue = (
        db.get(AreaIssue, issue_id, with_for_update=True, populate_existing=True)
        if lock
        else db.get(AreaIssue, issue_id)
    )
    if issue is None or not area_issues.can_see(user, issue):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Issue not found")
    return issue


@router.get("/issues", summary="List issues")
def list_area_issues(
    user: Reviewer,
    db: DbSession,
    status_: Annotated[IssueStatus | None, Query(alias="status")] = None,
    active: Annotated[bool, Query(description="Everything not closed")] = False,
    severity: Severity | None = None,
    department_id: int | None = None,
    location_id: int | None = None,
    domain: ChecklistDomain | None = None,
    assignee_id: int | None = None,
    overdue: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[IssueRead]:
    """Open issues first, most severe first, then by due date."""
    rows, total = area_issues.list_issues(
        db,
        limit=limit,
        offset=offset,
        status=status_,
        active_only=active,
        severity=severity,
        department_id=department_id,
        location_id=location_id,
        domain=domain,
        assignee_id=assignee_id,
        overdue=overdue,
    )
    return _issue_page(db, rows, user, total, limit, offset)


@router.get("/my/issues", summary="List the issues assigned to me")
def list_my_area_issues(
    user: Submitter,
    db: DbSession,
    active: bool = True,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[IssueRead]:
    rows, total = area_issues.list_issues(
        db, limit=limit, offset=offset, assignee_id=user.id, active_only=active
    )
    return _issue_page(db, rows, user, total, limit, offset)


@router.get("/issues/{issue_id}", summary="Get an issue with its photos and history")
def get_area_issue(issue_id: int, user: Submitter, db: DbSession) -> IssueDetail:
    """A reviewer, or the person it is assigned to. `after_result` is what the
    model made of the latest "after" photo - read it before closing."""
    return _issue_detail(db, _issue(db, issue_id, user), user)


@router.patch("/issues/{issue_id}", summary="Assign an issue, or change its severity or due date")
def update_area_issue(
    issue_id: int, body: IssueUpdate, user: Reviewer, db: DbSession
) -> IssueDetail:
    """Changing the severity resets the due date to the time allowed for the
    new severity; send `due_date` as well to set it by hand."""
    issue = _issue(db, issue_id, user, lock=True)
    changes = body.model_dump(exclude_unset=True)
    saved = []

    def apply() -> None:
        nonlocal saved
        if changes.get("severity") is not None:
            area_issues.change_severity(db, issue, body.severity, user)
        if changes.get("due_date") is not None:
            area_issues.change_due_date(db, issue, body.due_date, user)
        if "assignee_id" in changes:
            saved = area_issues.assign(db, issue, body.assignee_id, user)
        if "item_id" in changes:
            area_issues.link_item(db, issue, body.item_id, user, create_repair=body.create_repair)

    run_service(apply)
    db.commit()
    notifications.deliver(db, saved)
    return _issue_detail(db, issue, user)


@router.post("/issues/{issue_id}/status", summary="Start work on, reopen or close an issue")
def change_area_issue_status(
    issue_id: int, body: IssueStatusChange, user: Submitter, db: DbSession
) -> IssueDetail:
    issue = _issue(db, issue_id, user, lock=True)
    run_service(lambda: area_issues.change_status(db, issue, body.status, user, body.comment))
    db.commit()
    return _issue_detail(db, issue, user)


@router.post("/issues/{issue_id}/comments", summary="Comment on an issue")
def comment_on_area_issue(
    issue_id: int, body: IssueComment, user: Submitter, db: DbSession
) -> IssueDetail:
    issue = _issue(db, issue_id, user)
    area_issues.comment(db, issue, body.comment, user)
    db.commit()
    return _issue_detail(db, issue, user)


@router.post("/issues/{issue_id}/resolve", summary='Resolve an issue with an "after" photo')
def resolve_area_issue(
    issue_id: int, body: IssueResolve, user: Submitter, db: DbSession
) -> IssueDetail:
    """Upload the photo(s) with `POST /area-checks/photos` first. The issue
    becomes `resolved`; the photo is analysed for this issue's checklist item
    only, and `after_result` fills in once that is done."""
    issue = _issue(db, issue_id, user, lock=True)
    run_service(lambda: area_issues.resolve_with_photos(db, issue, body.photo_ids, user))
    db.commit()
    return _issue_detail(db, issue, user)
