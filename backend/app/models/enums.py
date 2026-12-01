from enum import StrEnum

from sqlalchemy import Enum


def str_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """TEXT column + CHECK constraint (ck_<table>_<name>) instead of a native
    Postgres enum: adding a value later is a simple constraint swap."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda cls: [member.value for member in cls],
    )


class Role(StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"  # runs one department: its staff and their requests
    STAFF = "staff"


class FieldType(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    SELECT = "select"
    BOOLEAN = "boolean"


class ItemStatus(StrEnum):
    IN_USE = "in_use"
    IN_STORE = "in_store"
    UNDER_REPAIR = "under_repair"
    CONDEMNED = "condemned"
    DISPOSED = "disposed"


class PhotoKind(StrEnum):
    PRODUCT = "product"
    LABEL = "label"
    OTHER = "other"


class AuditAction(StrEnum):
    # Changes to records - written automatically for every insert/update/delete.
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    # Things people do that change no record - written by app.db.audit.record_event.
    LOGIN = "login"
    LOGIN_FAILED = "login_failed"
    LOGOUT = "logout"
    DOWNLOAD = "download"  # a report, export or sticker sheet
    ASSISTANT = "assistant"  # asked ANA a question (the question itself is not kept)
    PHOTO_VIEW = "photo_view"  # opened someone else's area-check photo at full size
    SCAN = "scan"  # scanned a QR code or barcode (what was read, what it matched)


class AlertType(StrEnum):
    WARRANTY_EXPIRY = "warranty_expiry"
    CALIBRATION_DUE = "calibration_due"
    AMC_EXPIRY = "amc_expiry"
    SERVICE_DUE = "service_due"


class AlertStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class NotificationKind(StrEnum):
    """What a notification is about. A new kind needs a migration for the CHECK."""

    TEST = "test"  # "does this device receive notifications?"
    ALERTS = "alerts"  # the daily check raised new alerts
    AREA_CHECK = "area_check"  # an area check is due (or a reminder of one)
    AREA_ISSUE = "area_issue"  # something flagged, assigned or overdue in area checks
    BACKUP = "backup"  # the nightly backup failed, or none has completed for a day
    PROBLEM_REPORT = "problem_report"  # someone reported a problem with an item (Scan)
    MAINTENANCE = "maintenance"  # planned maintenance became due soon or overdue
    CONTRACT = "contract"  # a service contract expires soon, or has expired
    TICKET = "ticket"  # a fault ticket was assigned to you, or yours was updated
    CONDITION_RATING = "condition_rating"  # an item waits for a category expert's rating


class TicketStatus(StrEnum):
    OPEN = "open"  # reported, nobody assigned yet
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    WAITING_VENDOR = "waiting_vendor"
    RESOLVED = "resolved"  # fixed: its repair is closed
    CANCELLED = "cancelled"  # not a fault, or reported twice: its repair is removed


class TicketEventKind(StrEnum):
    CREATED = "created"
    ASSIGNED = "assigned"
    STATUS = "status"
    COMMENT = "comment"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"


class ConditionRatingStatus(StrEnum):
    """Condition is rated by a category expert only."""

    PENDING = "pending"  # a request: the item waits for an expert of its category
    RATED = "rated"  # an expert (or an administrator) gave the rating


class ContractType(StrEnum):
    AMC = "amc"  # annual maintenance contract: service visits, labour
    CMC = "cmc"  # comprehensive: also parts
    WARRANTY = "warranty"  # the maker's warranty, treated as a contract


class PushChannelName(StrEnum):
    """How a device is reached (see app.notifications.push). Mobile channels
    (fcm, apns) are added here, with a migration for the CHECK."""

    WEBPUSH = "webpush"  # a browser or installed web app (W3C Push API)


class RequestType(StrEnum):
    STATUS_CHANGE = "status_change"
    TRANSFER = "transfer"


class RequestStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class ExtractionStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    UNAVAILABLE = "unavailable"  # AI auto-fill is not configured


class ImportStatus(StrEnum):
    UPLOADED = "uploaded"  # being mapped / dry-run; nothing in the inventory yet
    # Being imported, a chunk at a time. If it stops part way (a lost
    # connection), the rows done so far are in; importing again continues.
    IMPORTING = "importing"
    IMPORTED = "imported"


class ListKind(StrEnum):
    """The managed lists (services/lists.py): values a form offers to choose
    from. A text field is matched to its list's spelling when saved; a value
    not on the list is still accepted (the "Other" choice)."""

    ITEM_NAME = "item_name"  # items.name
    MANUFACTURER = "manufacturer"  # items.manufacturer
    SUPPLIER = "supplier"  # items.supplier (suppliers and contractors)
    FUNDING_SOURCE = "funding_source"  # items.funding_source
    HOSPITAL_COMPONENT = "hospital_component"  # departments.hospital_component


# --- area checks ------------------------------------------------------------------


class AreaType(StrEnum):
    """What kind of place a location is: decides which checklist items apply."""

    WARD = "ward"
    ICU = "icu"
    OPERATING_THEATRE = "operating_theatre"
    EMERGENCY = "emergency"
    LABORATORY = "laboratory"
    PHARMACY = "pharmacy"
    STORE = "store"
    CORRIDOR = "corridor"  # corridors and waiting areas
    WASHROOM = "washroom"
    OFFICE = "office"
    KITCHEN = "kitchen"
    WASTE_STORAGE = "waste_storage"


class ChecklistDomain(StrEnum):
    IPC = "ipc"  # infection prevention and control
    SAFETY = "safety"
    EQUIPMENT = "equipment"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class AssignmentStatus(StrEnum):
    """One person's check in one round."""

    PENDING = "pending"  # asked, window still open
    SUBMITTED = "submitted"
    MISSED = "missed"  # the window closed without a submission


class SubmissionPurpose(StrEnum):
    CHECK = "check"  # a routine check of an area
    AFTER = "after"  # the "after" photo that resolves an issue


class AnalysisStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"  # the model failed twice; an administrator can re-run it


class SubmissionOutcome(StrEnum):
    NO_ISSUES = "no_issues"
    FLAGGED = "flagged"  # the model flagged something; an administrator decides


class FlagDecision(StrEnum):
    """What an administrator made of something the model flagged."""

    PENDING = "pending"
    CONFIRMED = "confirmed"  # a real problem: an issue was raised
    ATTACHED = "attached"  # a real problem already being tracked: added as evidence
    REJECTED = "rejected"  # a false positive


class IssueStatus(StrEnum):
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"  # an "after" photo was sent; waiting for an administrator
    CLOSED = "closed"


class EvidenceKind(StrEnum):
    BEFORE = "before"  # a photo in which the problem was flagged
    AFTER = "after"  # a photo sent to show it has been dealt with


class IssueEventKind(StrEnum):
    """An entry in an issue's history. Append-only."""

    OPENED = "opened"
    EVIDENCE_ADDED = "evidence_added"
    ASSIGNED = "assigned"
    STATUS_CHANGED = "status_changed"
    SEVERITY_CHANGED = "severity_changed"
    DUE_CHANGED = "due_changed"
    ITEM_LINKED = "item_linked"
    AFTER_PHOTO = "after_photo"
    COMMENT = "comment"


# --- scanning and stock-take ------------------------------------------------------


class ProblemType(StrEnum):
    """What a person reports from the Scan screen. One icon each on the screen."""

    BROKEN = "broken"
    NOT_WORKING = "not_working"
    DAMAGED = "damaged"
    MISSING_PARTS = "missing_parts"
    OTHER = "other"


class VerificationStatus(StrEnum):
    OPEN = "open"  # items are being scanned
    FINISHED = "finished"  # the lists are final; "missing" rows were written
    CANCELLED = "cancelled"  # abandoned; kept, but counts for nothing


class VerificationOutcome(StrEnum):
    FOUND = "found"  # scanned here, and registered here
    ELSEWHERE = "elsewhere"  # scanned here, registered somewhere else (or nowhere)
    MISSING = "missing"  # registered here, not scanned before the session finished


class PriceControl(StrEnum):
    """How a store values a material (SAP's price control): V = moving
    average, S = standard price."""

    MOVING_AVERAGE = "moving_average"
    STANDARD = "standard"
