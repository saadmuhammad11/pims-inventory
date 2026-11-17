"""Who may do what. This is the single source of truth for authorization:
routes ask for a Permission (see `require` in app.api.deps), never for a role.
"""

from enum import StrEnum
from typing import TYPE_CHECKING

from app.models.enums import ItemStatus, Role

if TYPE_CHECKING:
    from app.models.item import Item
    from app.models.user import User


class Permission(StrEnum):
    INVENTORY_VIEW = "inventory:view"
    ITEMS_CREATE = "items:create"
    ITEMS_EDIT_OWN = "items:edit_own"  # own items, until an admin locks them
    ITEMS_EDIT_ANY = "items:edit_any"
    ITEMS_LOCK = "items:lock"
    ITEMS_DELETE = "items:delete"  # soft delete
    ITEMS_IMPORT = "items:import"  # bulk import from Excel / CSV
    PHOTOS_UPLOAD = "photos:upload"
    REPAIRS_LOG = "repairs:log"
    TRANSFERS_REQUEST = "transfers:request"
    TRANSFERS_APPROVE = "transfers:approve"
    STATUS_REQUEST = "status:request"
    STATUS_APPROVE = "status:approve"  # includes condemn / dispose
    USERS_MANAGE = "users:manage"
    REFERENCE_MANAGE = "reference:manage"  # departments, locations, categories, custom fields
    REPORTS_VIEW = "reports:view"  # the administration dashboard
    EXPORTS_CREATE = "exports:create"  # Excel export and PDF reports
    ALERTS_MANAGE = "alerts:manage"  # see, acknowledge and resolve alerts
    AUDIT_VIEW = "audit:view"


STAFF_PERMISSIONS = frozenset(
    {
        Permission.INVENTORY_VIEW,
        Permission.ITEMS_CREATE,
        Permission.ITEMS_EDIT_OWN,
        Permission.PHOTOS_UPLOAD,
        Permission.REPAIRS_LOG,
        Permission.TRANSFERS_REQUEST,
        Permission.STATUS_REQUEST,
    }
)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.STAFF: STAFF_PERMISSIONS,
    Role.ADMIN: frozenset(Permission),  # everything
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS[role]


def has_permission(user: "User", permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[user.role]


def can_edit_item(user: "User", item: "Item") -> bool:
    """Object-level rule: admins edit anything; staff edit only items they
    created, and only until an admin locks the record."""
    if item.deleted_at is not None or item.status == ItemStatus.DISPOSED:
        return False  # read-only for everyone
    if has_permission(user, Permission.ITEMS_EDIT_ANY):
        return True
    return (
        has_permission(user, Permission.ITEMS_EDIT_OWN)
        and item.created_by_id == user.id
        and item.locked_at is None
        and item.deleted_at is None
    )
