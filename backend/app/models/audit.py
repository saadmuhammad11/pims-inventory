from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, intpk
from app.models.enums import AuditAction, str_enum


class AuditLog(CreatedAtMixin, Base):
    """Every change to a record (written automatically by app.db.audit) and
    every recorded action that changes none - sign-ins, downloads... (written
    by `app.db.audit.record_event`). Never insert rows any other way.
    A database trigger rejects UPDATE and DELETE on this table."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_entity", "entity_type", "entity_id", "created_at"),
        Index("ix_audit_log_user_id_created_at", "user_id", "created_at"),
        Index("ix_audit_log_action_created_at", "action", "created_at"),
    )

    id: Mapped[intpk]
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # NULL = system
    action: Mapped[AuditAction] = mapped_column(str_enum(AuditAction, "action"))
    entity_type: Mapped[str]  # table name
    entity_id: Mapped[int] = mapped_column(BigInteger)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    request_id: Mapped[str | None]  # matches X-Request-ID in the server logs


# "Everything recorded against item N" (the item's history, the activity log's
# item filter) reads `item_id` out of the snapshots. Only rows that have one
# are indexed. services/audit_log.query compares it as text, as indexed here.
Index(
    "ix_audit_log_after_item_id",
    AuditLog.after["item_id"].astext,
    postgresql_where=text("(after ->> 'item_id') IS NOT NULL"),
)
Index(
    "ix_audit_log_before_item_id",
    AuditLog.before["item_id"].astext,
    postgresql_where=text("(before ->> 'item_id') IS NOT NULL"),
)
