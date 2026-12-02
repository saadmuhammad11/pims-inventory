"""SQLAlchemy models.

Import every model here so that `import app.models` registers all tables on
Base.metadata - Alembic autogenerate depends on it.
"""

from app.models.ai import AiExtraction
from app.models.area_checks import (
    AreaCheckAssignment,
    AreaCheckFlag,
    AreaCheckPhoto,
    AreaCheckRound,
    AreaCheckSettings,
    AreaCheckShift,
    AreaCheckSubmission,
    AreaIssue,
    AreaIssueEvent,
    AreaIssueEvidence,
    ChecklistItem,
    ChecklistItemAreaType,
)
from app.models.audit import AuditLog
from app.models.category import Category, CategoryField
from app.models.condition_ratings import CategoryExpert, ConditionRating
from app.models.contracts import Contract, ContractItem, ContractNotice
from app.models.imports import ImportBatch, ImportTemplate
from app.models.item import (
    Alert,
    AssetCounter,
    ChangeRequest,
    Item,
    ItemPhoto,
    ItemRestoration,
    RepairLog,
    StatusHistory,
    Transfer,
    VoidedAssetNumber,
)
from app.models.lists import ListValue
from app.models.notifications import Notification, PushSubscription
from app.models.ops import BackupNotice, IdempotencyKey, LoginAttempt
from app.models.org import Department, Location
from app.models.pm import PmDueNotice, PmItemSetting, PmRecord, PmTask
from app.models.scan import ItemSighting, ProblemReport, Verification, VerificationEntry
from app.models.stores import Store, StoreMaterial
from app.models.tickets import Ticket, TicketEvent
from app.models.user import RefreshToken, User

__all__ = [
    "CategoryExpert",
    "ConditionRating",
    "ListValue",
    "Store",
    "StoreMaterial",
    "Ticket",
    "TicketEvent",
    "Contract",
    "ContractItem",
    "ContractNotice",
    "PmDueNotice",
    "PmItemSetting",
    "PmRecord",
    "PmTask",
    "AiExtraction",
    "Alert",
    "ItemRestoration",
    "AreaCheckAssignment",
    "AreaCheckFlag",
    "AreaCheckPhoto",
    "AreaCheckRound",
    "AreaCheckSettings",
    "AreaCheckShift",
    "AreaCheckSubmission",
    "AreaIssue",
    "AreaIssueEvent",
    "AreaIssueEvidence",
    "AssetCounter",
    "AuditLog",
    "Category",
    "CategoryField",
    "ChangeRequest",
    "ChecklistItem",
    "ChecklistItemAreaType",
    "Department",
    "BackupNotice",
    "IdempotencyKey",
    "ImportBatch",
    "ImportTemplate",
    "Item",
    "ItemPhoto",
    "ItemSighting",
    "Location",
    "LoginAttempt",
    "Notification",
    "ProblemReport",
    "PushSubscription",
    "RefreshToken",
    "RepairLog",
    "StatusHistory",
    "Transfer",
    "User",
    "Verification",
    "VerificationEntry",
    "VoidedAssetNumber",
]
