"""Area checks: staff photograph their surroundings at each shift, a local
vision model checks the photo against a checklist, and an administrator turns
what it flags into tracked issues.

This module holds the reference side: the checklist, the shifts and the one
row of settings. All of it is audited like any other reference data.
"""

from datetime import date, datetime, time
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, intpk
from app.models.enums import (
    AnalysisStatus,
    AreaType,
    AssignmentStatus,
    ChecklistDomain,
    EvidenceKind,
    FlagDecision,
    IssueEventKind,
    IssueStatus,
    Severity,
    SubmissionOutcome,
    SubmissionPurpose,
    str_enum,
)

if TYPE_CHECKING:
    from app.models.org import Location
    from app.models.user import User


class ChecklistItem(TimestampMixin, Base):
    """One thing the model is asked to judge in a photo. Only things that can
    be seen belong here - nothing that needs a document or a measurement."""

    __tablename__ = "checklist_items"

    id: Mapped[intpk]
    # Permanent short name (IPC-05). The model answers by code, and decisions
    # are counted per code, so it never changes and is never reused.
    code: Mapped[str] = mapped_column(unique=True)
    domain: Mapped[ChecklistDomain] = mapped_column(str_enum(ChecklistDomain, "domain"))
    title: Mapped[str]
    description: Mapped[str | None]
    # What the model should look for, in plain words. Goes into the prompt.
    visual_cues: Mapped[str]
    default_severity: Mapped[Severity] = mapped_column(str_enum(Severity, "default_severity"))
    # The standard the item comes from (document and section).
    source_reference: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)

    area_links: Mapped[list["ChecklistItemAreaType"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def area_types(self) -> list[AreaType]:
        order = list(AreaType)
        return sorted((link.area_type for link in self.area_links), key=order.index)


class ChecklistItemAreaType(Base):
    """A checklist item applies in this type of area."""

    __tablename__ = "checklist_item_area_types"
    __table_args__ = (
        UniqueConstraint(
            "checklist_item_id", "area_type", name="uq_checklist_item_area_types_item_area"
        ),
    )

    id: Mapped[intpk]
    checklist_item_id: Mapped[int] = mapped_column(ForeignKey("checklist_items.id"), index=True)
    area_type: Mapped[AreaType] = mapped_column(str_enum(AreaType, "area_type"), index=True)

    item: Mapped[ChecklistItem] = relationship(back_populates="area_links")


class AreaCheckShift(TimestampMixin, Base):
    """A time of day at which a round of checks opens."""

    __tablename__ = "area_check_shifts"

    id: Mapped[intpk]
    name: Mapped[str]
    start_time: Mapped[time]  # in APP_TIMEZONE
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)


class AreaCheckSettings(TimestampMixin, Base):
    """The one row of settings (id is always 1). Read it with
    services.area_checks.get_settings_row, which creates it on first use."""

    __tablename__ = "area_check_settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    # How long after a shift starts a check can still be submitted.
    window_minutes: Mapped[int] = mapped_column(server_default=text("120"), default=120)
    # When, after the shift starts, people who have not submitted are reminded.
    reminder_minutes: Mapped[int] = mapped_column(server_default=text("60"), default=60)
    # Photos in which nothing was found are removed after this many days ...
    retention_clean_days: Mapped[int] = mapped_column(server_default=text("30"), default=30)
    # ... photos attached to an issue this many days after the issue is closed.
    retention_issue_days: Mapped[int] = mapped_column(server_default=text("30"), default=30)
    # A flag the model is less sure of than this is marked "low confidence".
    confidence_threshold: Mapped[float] = mapped_column(server_default=text("0.6"), default=0.6)
    # Days allowed to resolve an issue, by severity.
    due_days: Mapped[dict[str, int]] = mapped_column(
        JSONB,
        server_default=text("""'{"critical": 1, "high": 3, "medium": 7, "low": 14}'::jsonb"""),
        default=lambda: {"critical": 1, "high": 3, "medium": 7, "low": 14},
    )
    # Also blur legible text (screens, charts) before a photo is stored.
    blur_text: Mapped[bool] = mapped_column(server_default=false(), default=False)


# --- rounds, submissions and photos -----------------------------------------------


class AreaCheckRound(CreatedAtMixin, Base):
    """One shift on one day: the window in which everyone on that shift is
    asked for a check. Created by the scheduler; `opens_at` is unique, so a
    restart can never open the same round twice."""

    __tablename__ = "area_check_rounds"

    id: Mapped[intpk]
    # NULL for a test round, which belongs to no shift.
    shift_id: Mapped[int | None] = mapped_column(ForeignKey("area_check_shifts.id"), index=True)
    shift_name: Mapped[str]  # as it was called then
    # Started by an administrator to try the whole flow (see
    # area_schedule.start_test_round). Only the people chosen are asked, and it
    # is left out of the compliance figures.
    is_test: Mapped[bool] = mapped_column(server_default=false(), default=False)
    opens_at: Mapped[datetime] = mapped_column(unique=True)
    reminder_at: Mapped[datetime]
    closes_at: Mapped[datetime]
    # Set once the window has closed and unanswered checks were marked missed.
    closed_at: Mapped[datetime | None]


class AreaCheckAssignment(CreatedAtMixin, Base):
    """One person asked in one round. The notification timestamps are what
    stop a restarted scheduler from notifying anyone twice."""

    __tablename__ = "area_check_assignments"
    __table_args__ = (
        UniqueConstraint("round_id", "user_id", name="uq_area_check_assignments_round_user"),
    )

    id: Mapped[intpk]
    round_id: Mapped[int] = mapped_column(ForeignKey("area_check_rounds.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # The person's department then (compliance is reported per department).
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    status: Mapped[AssignmentStatus] = mapped_column(
        str_enum(AssignmentStatus, "status"),
        server_default=AssignmentStatus.PENDING.value,
        default=AssignmentStatus.PENDING,
    )
    notified_at: Mapped[datetime | None]
    reminded_at: Mapped[datetime | None]
    submission_id: Mapped[int | None] = mapped_column(
        ForeignKey("area_check_submissions.id"), index=True
    )

    round: Mapped[AreaCheckRound] = relationship()


class AreaCheckSubmission(CreatedAtMixin, Base):
    """A photo (the tables allow several) of one place by one person. This row is also the
    analysis job: the worker claims rows whose `analysis_status` is queued."""

    __tablename__ = "area_check_submissions"
    __table_args__ = (
        # What the worker asks for, over and over.
        Index(
            "ix_area_check_submissions_queue",
            "created_at",
            postgresql_where=text("analysis_status IN ('queued', 'running')"),
        ),
        # "The last check at each location" (area health, the dashboard card).
        Index("ix_area_check_submissions_location_id_created_at", "location_id", "created_at"),
    )

    id: Mapped[intpk]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # NULL = sent outside any round (a voluntary check, or an "after" photo).
    round_id: Mapped[int | None] = mapped_column(ForeignKey("area_check_rounds.id"), index=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    # The location's area type when the photo was taken; NULL if it had none.
    area_type: Mapped[AreaType | None] = mapped_column(str_enum(AreaType, "area_type"))
    purpose: Mapped[SubmissionPurpose] = mapped_column(
        str_enum(SubmissionPurpose, "purpose"),
        server_default=SubmissionPurpose.CHECK.value,
        default=SubmissionPurpose.CHECK,
    )
    # purpose = after: the issue this photo is meant to resolve.
    issue_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "area_issues.id", use_alter=True, name="fk_area_check_submissions_issue_id_area_issues"
        ),
        index=True,
    )

    analysis_status: Mapped[AnalysisStatus] = mapped_column(
        str_enum(AnalysisStatus, "analysis_status"),
        server_default=AnalysisStatus.QUEUED.value,
        default=AnalysisStatus.QUEUED,
    )
    attempts: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    # When a worker took the job. An old lock means the worker died: see the queue.
    locked_at: Mapped[datetime | None]
    analysed_at: Mapped[datetime | None]
    model: Mapped[str | None]
    duration_ms: Mapped[int | None]
    error: Mapped[str | None]
    outcome: Mapped[SubmissionOutcome | None] = mapped_column(
        str_enum(SubmissionOutcome, "outcome")
    )

    photos: Mapped[list["AreaCheckPhoto"]] = relationship(
        back_populates="submission", order_by="AreaCheckPhoto.id"
    )
    location: Mapped["Location"] = relationship()
    user: Mapped["User"] = relationship()


class AreaCheckPhoto(CreatedAtMixin, Base):
    """A photo as it is kept: faces already blurred. The picture the camera
    took is never stored anywhere. Uploaded first (no submission yet), then
    claimed by the submission - the same order as item photos."""

    __tablename__ = "area_check_photos"

    id: Mapped[intpk]
    submission_id: Mapped[int | None] = mapped_column(
        ForeignKey("area_check_submissions.id"), index=True
    )
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    storage_key: Mapped[str]
    thumbnail_key: Mapped[str]
    width: Mapped[int]
    height: Mapped[int]
    size_bytes: Mapped[int]
    # Difference hash (64 bits) of the picture as taken: finds the same photo
    # sent twice. Far too coarse to show anything in the picture.
    phash: Mapped[str] = mapped_column(index=True)
    faces_blurred: Mapped[int]
    text_blurred: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    # The model's verdict on every checklist item, by code (see services/area_analysis).
    results: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The file was deleted (retention, or never submitted). The row stays.
    purged_at: Mapped[datetime | None]

    submission: Mapped[AreaCheckSubmission | None] = relationship(back_populates="photos")


# --- what the model flagged -------------------------------------------------------


class AreaCheckFlag(TimestampMixin, Base):
    """One checklist item the model says is wrong in one photo. An
    administrator decides; the decisions are what the accuracy report counts."""

    __tablename__ = "area_check_flags"
    __table_args__ = (
        Index(
            "ix_area_check_flags_pending",
            "created_at",
            postgresql_where=text("decision = 'pending'"),
        ),
        # One verdict per checklist item per photo: a job written twice (a
        # lease that ran out under a slow model) fails instead of duplicating.
        UniqueConstraint(
            "submission_id",
            "photo_id",
            "checklist_item_id",
            name="uq_area_check_flags_submission_photo_item",
        ),
    )

    id: Mapped[intpk]
    submission_id: Mapped[int] = mapped_column(ForeignKey("area_check_submissions.id"), index=True)
    photo_id: Mapped[int] = mapped_column(ForeignKey("area_check_photos.id"), index=True)
    checklist_item_id: Mapped[int] = mapped_column(ForeignKey("checklist_items.id"), index=True)
    # Where it was seen (copied from the submission, for filtering and grouping).
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    round_id: Mapped[int | None] = mapped_column(ForeignKey("area_check_rounds.id"), index=True)
    # Starts as the checklist item's severity; only an administrator changes it.
    severity: Mapped[Severity] = mapped_column(str_enum(Severity, "severity"))
    confidence: Mapped[float]
    # Below the threshold in force when it was flagged: shown, but marked.
    low_confidence: Mapped[bool] = mapped_column(server_default=false(), default=False)
    description: Mapped[str]
    # Where in the photo, as fractions of its size: {x, y, width, height}.
    box: Mapped[dict[str, float]] = mapped_column(JSONB)
    model: Mapped[str | None]

    decision: Mapped[FlagDecision] = mapped_column(
        str_enum(FlagDecision, "decision"),
        server_default=FlagDecision.PENDING.value,
        default=FlagDecision.PENDING,
    )
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None]
    decision_note: Mapped[str | None]
    # The issue it opened (confirmed) or was added to (attached).
    issue_id: Mapped[int | None] = mapped_column(ForeignKey("area_issues.id"), index=True)

    checklist_item: Mapped[ChecklistItem] = relationship()
    photo: Mapped[AreaCheckPhoto] = relationship()
    submission: Mapped[AreaCheckSubmission] = relationship()
    location: Mapped["Location"] = relationship()


# --- issues -----------------------------------------------------------------------


class AreaIssue(TimestampMixin, Base):
    """A confirmed problem at a location, tracked until it is closed. At most
    one issue that is not closed per (location, checklist item): another flag
    for the same thing is added to it as evidence."""

    __tablename__ = "area_issues"
    __table_args__ = (
        Index(
            "uq_area_issues_one_open_per_location_item",
            "location_id",
            "checklist_item_id",
            unique=True,
            postgresql_where=text("status <> 'closed'"),
        ),
    )

    id: Mapped[intpk]
    checklist_item_id: Mapped[int] = mapped_column(ForeignKey("checklist_items.id"), index=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    severity: Mapped[Severity] = mapped_column(str_enum(Severity, "severity"))
    status: Mapped[IssueStatus] = mapped_column(
        str_enum(IssueStatus, "status"),
        server_default=IssueStatus.OPEN.value,
        default=IssueStatus.OPEN,
        index=True,
    )
    description: Mapped[str]  # what was seen, from the flag that opened it
    opened_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    due_date: Mapped[date]
    # Set once the "overdue" notification has gone out (cleared if the date moves).
    overdue_notified_at: Mapped[datetime | None]
    # Equipment issues: the inventory item concerned, and a repair logged for it.
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"), index=True)
    repair_log_id: Mapped[int | None] = mapped_column(ForeignKey("repair_logs.id"), index=True)
    # The latest "after" check (see AreaCheckSubmission.purpose).
    after_submission_id: Mapped[int | None] = mapped_column(
        ForeignKey("area_check_submissions.id"), index=True
    )
    resolved_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]

    checklist_item: Mapped[ChecklistItem] = relationship()
    location: Mapped["Location"] = relationship()
    assignee: Mapped["User | None"] = relationship(foreign_keys=[assignee_id])
    opened_by: Mapped["User"] = relationship(foreign_keys=[opened_by_id])
    evidence: Mapped[list["AreaIssueEvidence"]] = relationship(
        back_populates="issue", order_by="AreaIssueEvidence.id"
    )
    events: Mapped[list["AreaIssueEvent"]] = relationship(
        back_populates="issue", order_by="AreaIssueEvent.id"
    )


class AreaIssueEvidence(CreatedAtMixin, Base):
    """A photo that shows an issue (before) or its resolution (after)."""

    __tablename__ = "area_issue_evidence"
    __table_args__ = (
        UniqueConstraint("issue_id", "photo_id", name="uq_area_issue_evidence_issue_photo"),
    )

    id: Mapped[intpk]
    issue_id: Mapped[int] = mapped_column(ForeignKey("area_issues.id"), index=True)
    photo_id: Mapped[int] = mapped_column(ForeignKey("area_check_photos.id"), index=True)
    flag_id: Mapped[int | None] = mapped_column(ForeignKey("area_check_flags.id"), index=True)
    kind: Mapped[EvidenceKind] = mapped_column(str_enum(EvidenceKind, "kind"))

    issue: Mapped[AreaIssue] = relationship(back_populates="evidence")
    photo: Mapped[AreaCheckPhoto] = relationship()
    flag: Mapped["AreaCheckFlag | None"] = relationship()


class AreaIssueEvent(CreatedAtMixin, Base):
    """An issue's history and its comments, oldest first. Never changed."""

    __tablename__ = "area_issue_events"

    id: Mapped[intpk]
    issue_id: Mapped[int] = mapped_column(ForeignKey("area_issues.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )  # NULL = the system
    kind: Mapped[IssueEventKind] = mapped_column(str_enum(IssueEventKind, "kind"))
    from_value: Mapped[str | None]
    to_value: Mapped[str | None]
    comment: Mapped[str | None]

    issue: Mapped[AreaIssue] = relationship(back_populates="events")
    user: Mapped["User | None"] = relationship()
