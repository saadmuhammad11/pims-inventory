from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import AuditAction
from app.schemas.common import PersonBrief


class AuditItemRef(BaseModel):
    """The inventory item an entry is about, when there is one."""

    id: int
    asset_id: str
    name: str


class AuditFieldChange(BaseModel):
    field: str
    before: Any
    after: Any


class AuditLogEntry(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": 9041,
                "created_at": "2026-11-17T09:12:44Z",
                "user": {"id": 4, "full_name": "Nadia Hussain"},
                "action": "update",
                "entity_type": "items",
                "entity_id": 87,
                "summary": "Changed item PIMS-MED-2026-000017 (Syringe pump): status",
                "item": {"id": 87, "asset_id": "PIMS-MED-2026-000017", "name": "Syringe pump"},
                "changes": [{"field": "status", "before": "in_use", "after": "in_store"}],
                "request_id": "5b25401f06e94eeca2e41ab3a13b8b12",
            }
        }
    )

    id: int
    created_at: datetime
    # Who did it. Null = the system itself, or a failed sign-in (nobody was signed in).
    user: PersonBrief | None
    action: AuditAction
    # The table the record is in (`items`, `users`, ...); `reports` or `assistant` for events.
    entity_type: str
    entity_id: int
    # One sentence saying what happened, ready to show.
    summary: str
    item: AuditItemRef | None
    # For record changes: the fields that changed. Passwords are always "[redacted]".
    changes: list[AuditFieldChange]
    request_id: str | None
