"""SQLAlchemy models.

Import every model here so that `import app.models` registers all tables on
Base.metadata - Alembic autogenerate depends on it.
"""

from app.models.ai import AiExtraction
from app.models.audit import AuditLog
from app.models.category import Category, CategoryField
from app.models.imports import ImportBatch, ImportTemplate
from app.models.item import (
    Alert,
    AssetCounter,
    ChangeRequest,
    Item,
    ItemPhoto,
    RepairLog,
    StatusHistory,
    Transfer,
)
from app.models.ops import IdempotencyKey, LoginAttempt
from app.models.org import Department, Location
from app.models.user import RefreshToken, User

__all__ = [
    "AiExtraction",
    "Alert",
    "AssetCounter",
    "AuditLog",
    "Category",
    "CategoryField",
    "ChangeRequest",
    "Department",
    "IdempotencyKey",
    "ImportBatch",
    "ImportTemplate",
    "Item",
    "ItemPhoto",
    "Location",
    "LoginAttempt",
    "RefreshToken",
    "RepairLog",
    "StatusHistory",
    "Transfer",
    "User",
]
