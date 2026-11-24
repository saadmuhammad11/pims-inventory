from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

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
)
from app.schemas.common import PersonBrief
from app.schemas.reference import LocationRead, Name, OptionalText, _blank_to_none

ChecklistCode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{2,5}-[0-9]{2,3}$"),
]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
Cues = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=600)]


class AreaTypeRead(BaseModel):
    value: AreaType
    label: str


class ChecklistItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    domain: ChecklistDomain
    title: str
    description: str | None
    # What the model is told to look for.
    visual_cues: str
    default_severity: Severity
    source_reference: str | None
    # The item is checked in photos of these kinds of area.
    area_types: list[AreaType]
    is_active: bool


class ChecklistItemCreate(BaseModel):
    """`code` is generated (next free number in the domain: IPC-18) when left
    out. It is permanent."""

    code: ChecklistCode | None = None
    domain: ChecklistDomain
    title: Title
    description: OptionalText = None
    visual_cues: Cues
    default_severity: Severity
    source_reference: OptionalText = None
    area_types: list[AreaType] = Field(min_length=1)


class ChecklistItemUpdate(BaseModel):
    """Partial update. The code and domain cannot change. Set `is_active` to
    false to stop checking an item; what was already flagged for it is kept."""

    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    description: OptionalText = None
    visual_cues: Cues | None = None
    default_severity: Severity | None = None
    source_reference: OptionalText = None
    area_types: list[AreaType] | None = Field(default=None, min_length=1)
    is_active: bool | None = None


class ShiftRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    # Local time of day (APP_TIMEZONE) at which the round of checks opens.
    start_time: time
    is_active: bool


class ShiftCreate(BaseModel):
    name: Name
    start_time: time


class ShiftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    start_time: time | None = None
    is_active: bool | None = None


class DueDays(BaseModel):
    """Days allowed to resolve an issue, by severity."""

    critical: int = Field(ge=0, le=365)
    high: int = Field(ge=0, le=365)
    medium: int = Field(ge=0, le=365)
    low: int = Field(ge=0, le=365)


class AreaCheckSettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # Minutes after a shift starts during which a check can be submitted.
    window_minutes: int
    # Minutes after a shift starts at which those who have not submitted are reminded.
    reminder_minutes: int
    # Days a photo with no issues is kept.
    retention_clean_days: int
    # Days a photo attached to an issue is kept after the issue is closed.
    retention_issue_days: int
    # Flags the model is less sure of than this are marked "low confidence".
    confidence_threshold: float
    due_days: DueDays
    # Also blur legible text (screens, charts) before a photo is stored.
    blur_text: bool
    # The timezone shift times are in (APP_TIMEZONE; not editable here).
    timezone: str = ""


class AreaCheckSettingsUpdate(BaseModel):
    """Partial update. The reminder must fall inside the window."""

    model_config = ConfigDict(extra="forbid")

    window_minutes: int | None = Field(default=None, ge=15, le=480)
    reminder_minutes: int | None = Field(default=None, ge=5, le=475)
    retention_clean_days: int | None = Field(default=None, ge=1, le=3650)
    retention_issue_days: int | None = Field(default=None, ge=1, le=3650)
    confidence_threshold: float | None = Field(default=None, ge=0, le=1)
    due_days: DueDays | None = None
    blur_text: bool | None = None


# --- capture ----------------------------------------------------------------------


class AreaPhotoRead(BaseModel):
    """A stored photo. Faces were blurred before it was kept; fetch the image
    with `GET /area-checks/photos/{id}` (or `/thumbnail`)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    width: int
    height: int
    faces_blurred: int
    created_at: datetime
    # The file has been deleted (retention policy); only this record remains.
    purged_at: datetime | None


class RoundBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    shift_name: str
    opens_at: datetime
    # A check for this round must be submitted before this moment.
    closes_at: datetime
    # Started by an administrator to try the flow; not counted in compliance.
    is_test: bool = False


class MyAreaCheckStatus(BaseModel):
    """What the capture screen needs to know about the signed-in user."""

    # The round the user is being asked for right now; null = nothing is due.
    due: RoundBrief | None
    # Their check in that round: pending, submitted or missed.
    status: AssignmentStatus | None
    # Where the check starts from (the user's usual location), if set.
    default_location_id: int | None
    max_photos: int


class SubmissionCreate(BaseModel):
    # Leave out: the check is recorded for the person's assigned location
    # (their `location_id`, set by an administrator). Send it only to record
    # the check somewhere else.
    location_id: int | None = None
    # The id returned by `POST /area-checks/photos`, taken in the last few
    # minutes. Exactly one photo per check (a list, so that more could be
    # allowed again without changing the shape).
    photo_ids: list[int] = Field(min_length=1, max_length=10)


class SubmissionLocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Where the photo was really taken.
    location_id: int


class SubmissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    user: PersonBrief
    location: LocationRead
    area_type: AreaType | None
    # The round it counted for; null = sent outside a round.
    round_id: int | None
    purpose: SubmissionPurpose
    # queued / running: still being analysed. failed: see `error`.
    analysis_status: AnalysisStatus
    # Once analysed: no_issues, or flagged (an administrator is reviewing).
    outcome: SubmissionOutcome | None
    error: str | None
    photos: list[AreaPhotoRead]
    # Of what the model flagged: still waiting for an administrator, and
    # confirmed as real (an issue was raised). Both 0 = nothing came of it.
    flags_pending: int = 0
    issues_raised: int = 0


class MyHistoryEntry(BaseModel):
    """One line of a person's own history: a check they sent, or one they
    were asked for and did not send. Deliberately this little - it is what the
    staff screen shows (thumbnail, when, one coloured mark)."""

    model_config = ConfigDict(from_attributes=True)

    # Stable within the list: "s<submission id>" or "m<assignment id>".
    key: str
    # When the check was sent; for a missed one, when it was asked for.
    at: datetime
    # ok = sent, and no problem found (so far: a check still being analysed is
    # ok until something is flagged). problem = the model flagged something
    # and an administrator has not dismissed it. missed = not sent in time.
    status: Literal["ok", "problem", "missed"]
    # Null for a missed check.
    submission_id: int | None
    # The photo of the check (`purged_at` set = the file is gone); null for a
    # missed check.
    photo: AreaPhotoRead | None


# --- review -----------------------------------------------------------------------

Note = Annotated[
    Annotated[str, StringConstraints(max_length=1000)] | None, BeforeValidator(_blank_to_none)
]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ChecklistItemBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    title: str
    domain: ChecklistDomain
    # The standard the item comes from (document, section, indicator) - shown
    # beside every flag and issue so a reviewer can see what it rests on.
    source_reference: str | None = None


class BoxRead(BaseModel):
    """A region of the photo as fractions (0-1) of its width and height."""

    x: float
    y: float
    width: float
    height: float


class FlagRead(BaseModel):
    """One checklist item the model says is wrong in one photo."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    checklist_item: ChecklistItemBrief
    severity: Severity
    # 0-1: how sure the model was.
    confidence: float
    # Below the threshold in force at the time: treat with extra doubt.
    low_confidence: bool
    description: str
    box: BoxRead
    photo: AreaPhotoRead
    submission_id: int
    submitted_by: PersonBrief
    location: LocationRead
    department_id: int
    round_id: int | None
    # Flags with the same key belong together on screen: the same location in
    # the same round (or, outside a round, on the same day).
    group_key: str
    decision: FlagDecision
    decided_by_id: int | None
    decided_at: datetime | None
    decision_note: str | None
    # The issue this flag opened or was added to.
    issue_id: int | None
    # Pending flags: an issue already open for this problem at this location.
    # Confirming adds the photo to it instead of opening a second issue.
    open_issue_id: int | None = None


class FlagConfirm(BaseModel):
    """Confirm a flag as a real problem. All fields are optional."""

    model_config = ConfigDict(extra="forbid")

    # Override the severity before the issue is raised.
    severity: Severity | None = None
    note: Note = None
    # Assign the new issue straight away.
    assignee_id: int | None = None
    # Equipment: the inventory item concerned ...
    item_id: int | None = None
    # ... and whether to log a repair for it.
    create_repair: bool = False


class FlagReject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note = None


class FlagUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity


class QueueRead(BaseModel):
    """The analysis queue."""

    model_config = ConfigDict(from_attributes=True)

    queued: int
    running: int
    # Analyses that failed and can be run again.
    failed: int
    oldest_queued_at: datetime | None
    analysed_last_hour: int
    # Mean seconds per check over the last hour; null if none.
    average_seconds: float | None
    model: str | None
    # False = no vision model is configured: nothing can be analysed.
    ai_enabled: bool
    workers: int


class ReviewSummaryRead(BaseModel):
    # Flags waiting for a decision (the badge on the review queue).
    pending: int
    pending_critical: int
    queue: QueueRead
    # Active locations with no area type: photos taken there cannot be checked.
    locations_without_area_type: int = 0


class TestRoundCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Who to ask. Inactive and excused people are skipped, as in a real round.
    user_ids: list[int] = Field(min_length=1, max_length=50)
    # How long the check stays open, and when the reminder goes out.
    window_minutes: int = Field(default=10, ge=2, le=240)
    reminder_minutes: int = Field(default=5, ge=1, le=239)


class TestRoundPerson(BaseModel):
    user_id: int
    full_name: str
    # pending, submitted or missed - or null for someone who was not asked.
    status: AssignmentStatus | None = None
    notified_at: datetime | None = None
    reminded_at: datetime | None = None
    submission_id: int | None = None
    # Why this person was not asked (only in the answer to starting a round).
    skipped_reason: str | None = None


class TestRoundRead(BaseModel):
    id: int
    opens_at: datetime
    reminder_at: datetime
    closes_at: datetime
    # Set once the window has closed and unanswered checks were marked missed.
    closed_at: datetime | None
    people: list[TestRoundPerson]
    # Chosen but not asked, with the reason (inactive, excused, ...).
    skipped: list[TestRoundPerson] = []


class ItemAccuracyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    checklist_item_id: int
    code: str
    title: str
    domain: ChecklistDomain
    flagged: int
    confirmed: int
    rejected: int
    pending: int
    low_confidence: int
    low_confidence_rejected: int
    # confirmed / (confirmed + rejected); null until a flag has been decided.
    precision: float | None


class AccuracyRead(BaseModel):
    """How often the model's flags were real, per checklist item."""

    items: list[ItemAccuracyRead]
    flagged: int
    confirmed: int
    rejected: int
    precision: float | None
    # Models that have produced flags (pass one as `model` to compare them).
    models: list[str]


# --- issues -----------------------------------------------------------------------


class AfterResultRead(BaseModel):
    """What the model made of the latest "after" photo, for this issue's item."""

    submission_id: int
    analysis_status: AnalysisStatus
    error: str | None
    # ok = looks dealt with; issue = still visible; not_visible = cannot tell.
    status: str | None
    confidence: float | None
    seen: str | None


class EvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: EvidenceKind
    photo: AreaPhotoRead
    created_at: datetime
    # Where the problem is in the photo (before photos that came from a flag).
    box: BoxRead | None = None


class IssueEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    kind: IssueEventKind
    user: PersonBrief | None
    from_value: str | None
    to_value: str | None
    comment: str | None


class ItemLink(BaseModel):
    id: int
    asset_id: str
    name: str


class IssueRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    checklist_item: ChecklistItemBrief
    location: LocationRead
    department_id: int
    severity: Severity
    status: IssueStatus
    description: str
    assignee: PersonBrief | None
    due_date: date
    is_overdue: bool = False
    item: ItemLink | None = None
    repair_log_id: int | None
    resolved_at: datetime | None
    closed_at: datetime | None
    evidence_count: int = 0


class IssueDetail(IssueRead):
    evidence: list[EvidenceRead]
    events: list[IssueEventRead]
    after_result: AfterResultRead | None = None


class IssueUpdate(BaseModel):
    """Partial update (administrators). `assignee_id: null` unassigns;
    `item_id: null` removes the link to an inventory item."""

    model_config = ConfigDict(extra="forbid")

    assignee_id: int | None = None
    severity: Severity | None = None
    due_date: date | None = None
    item_id: int | None = None
    create_repair: bool = False


class IssueStatusChange(BaseModel):
    """`in_progress` (the assignee starts work, or an administrator sends a
    resolved issue back - then `comment` is required) or `closed`."""

    status: IssueStatus
    comment: Note = None


class IssueComment(BaseModel):
    comment: Comment


class IssueResolve(BaseModel):
    # Ids from `POST /area-checks/photos`: the "after" photo(s).
    photo_ids: list[int] = Field(min_length=1, max_length=10)


# --- compliance, area health, dashboard -------------------------------------------


class TallyRead(BaseModel):
    """Checks asked for, sent and missed - for a shift, a department, a person or a day."""

    model_config = ConfigDict(from_attributes=True)

    label: str
    # The department or user id where the row is one; null otherwise.
    key: int | str | None = None
    department: str | None = None
    asked: int
    submitted: int
    missed: int
    # submitted / asked; null when nothing was asked.
    rate: float | None


class MissedCheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    shift_name: str
    user_id: int
    full_name: str
    department: str | None


class ComplianceRead(BaseModel):
    """Only rounds whose window has closed are counted."""

    model_config = ConfigDict(from_attributes=True)

    day_from: date
    day_to: date
    department_id: int | None
    total: TallyRead
    by_shift: list[TallyRead]
    by_department: list[TallyRead]
    # Lowest rate first.
    by_person: list[TallyRead]
    # One entry per day (`label` is the date), oldest first.
    trend: list[TallyRead]
    # Newest first.
    missed: list[MissedCheckRead]


class RecurringIssueRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    title: str
    # Times it was confirmed in the last 30 days.
    times: int


class LocationHealthRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    location: LocationRead
    department_name: str
    # Issues not yet closed, by severity (only severities present).
    open_issues: dict[str, int]
    open_total: int
    overdue: int
    # The same problem confirmed here more than once in the last 30 days.
    recurring: list[RecurringIssueRead]
    last_check_at: datetime | None


class AreaDashboardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # Today's rounds whose window has closed.
    today: TallyRead
    # Asked today, window still open.
    pending_today: int
    open_issues: int
    open_critical: int
    overdue: int
    pending_flags: int
    # Open issues by checklist group: ipc, safety, equipment.
    by_domain: dict[str, int]
    top_recurring: list[RecurringIssueRead]
