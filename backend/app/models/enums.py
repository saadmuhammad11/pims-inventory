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
    IMPORTED = "imported"
