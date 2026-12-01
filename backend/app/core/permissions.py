"""Who may do what. This is the single source of truth for authorization:
routes ask for a Permission (see `require` in app.api.deps), never for a role.
"""

from enum import StrEnum
from typing import TYPE_CHECKING

from app.models.enums import ItemStatus, Role

if TYPE_CHECKING:
    from app.models.item import Item
    from app.models.org import Location
    from app.models.user import User


class Permission(StrEnum):
    INVENTORY_VIEW = "inventory:view"  # own department, unless INVENTORY_VIEW_ALL
    INVENTORY_VIEW_ALL = "inventory:view_all"  # every department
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
    USERS_MANAGE_DEPARTMENT = "users:manage_department"  # the staff of one's own department
    REFERENCE_MANAGE = "reference:manage"  # departments, locations, categories, custom fields
    DASHBOARD_VIEW = "dashboard:view"  # the dashboard figures, for what the user may see
    REPORTS_VIEW = "reports:view"  # hospital-wide reporting (administration)
    EXPORTS_CREATE = "exports:create"  # Excel export and PDF reports
    ALERTS_MANAGE = "alerts:manage"  # see, acknowledge and resolve alerts
    AUDIT_VIEW = "audit:view"
    ASSISTANT_USE = "assistant:use"  # ask ANA; she only ever shows what the user may see
    # Send a test notification to another user (everyone may send one to themselves).
    NOTIFICATIONS_TEST = "notifications:test"
    AREA_CHECKS_SUBMIT = "area_checks:submit"  # photograph one's surroundings at each shift
    AREA_CHECKS_REVIEW = "area_checks:review"  # review what the model flagged; run issues
    AREA_CHECKS_MANAGE = "area_checks:manage"  # checklist, shifts and settings
    # Physical verification (stock-take) of a location: a manager, their own
    # department's locations only (`can_verify_location`).
    VERIFICATIONS_MANAGE = "verifications:manage"
    # Service contracts (AMC / CMC / warranty) with vendors: administrators.
    CONTRACTS_MANAGE = "contracts:manage"
    # Fault tickets: assign, cancel and follow a department's tickets. A
    # manager: their own department only (`can_manage_ticket`).
    TICKETS_MANAGE = "tickets:manage"
    # Condition ratings: only category experts rate an item's condition. Held
    # by managers (only a manager can be an expert), but it does nothing until
    # an administrator makes them the expert of a category (`category_experts`); then they rate that
    # category's items in every department - the scope exception in
    # services/condition_ratings.py. Administrators rate any category.
    CONDITIONS_RATE = "conditions:rate"
    CONDITIONS_RATE_ALL = "conditions:rate_all"
    # The store catalogue (materials a store keeps: consumables, spare parts),
    # own department unless INVENTORY_VIEW_ALL; managing it is a manager's for
    # their own department, an administrator's for every one.
    STORES_VIEW = "stores:view"
    STORES_MANAGE = "stores:manage"


STAFF_PERMISSIONS = frozenset(
    {
        Permission.INVENTORY_VIEW,
        Permission.ITEMS_CREATE,
        Permission.ITEMS_EDIT_OWN,
        Permission.PHOTOS_UPLOAD,
        Permission.REPAIRS_LOG,
        Permission.TRANSFERS_REQUEST,
        Permission.STATUS_REQUEST,
        Permission.ASSISTANT_USE,
        Permission.DASHBOARD_VIEW,
        Permission.AREA_CHECKS_SUBMIT,
        Permission.STORES_VIEW,
    }
)

# A manager is staff who also runs their department: approves its requests
# and looks after its staff accounts. Scoped to that department by the
# object-level rules below - the permission alone is not enough.
MANAGER_PERMISSIONS = STAFF_PERMISSIONS | {
    Permission.STATUS_APPROVE,
    Permission.TRANSFERS_APPROVE,
    Permission.USERS_MANAGE_DEPARTMENT,
    Permission.VERIFICATIONS_MANAGE,
    Permission.TICKETS_MANAGE,
    # Only a manager can be a category expert (the user, 2026-11-27); the
    # permission does nothing until an administrator assigns categories.
    Permission.CONDITIONS_RATE,
    Permission.STORES_MANAGE,
}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.STAFF: STAFF_PERMISSIONS,
    Role.MANAGER: MANAGER_PERMISSIONS,
    Role.ADMIN: frozenset(Permission),  # everything
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS[role]


def has_permission(user: "User", permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[user.role]


# --- department scope ---------------------------------------------------------------
#
# Administrators see every department. Managers and staff see only the items
# their own department owns (`items.department_id`). Every query that returns
# items, and every route that loads one, must go through these.

NO_DEPARTMENT = -1  # matches nothing: a non-admin who has no department sees no items


def department_scope(user: "User") -> int | None:
    """The one department whose items this user may see; None = all of them."""
    if has_permission(user, Permission.INVENTORY_VIEW_ALL):
        return None
    return user.department_id if user.department_id is not None else NO_DEPARTMENT


def can_view_item(user: "User", item: "Item") -> bool:
    scope = department_scope(user)
    return scope is None or item.department_id == scope


def can_approve_status(user: "User", item: "Item", target: ItemStatus) -> bool:
    """May this user make (or approve) a status change that needs approval?
    Administrators: always. A manager: for their own department's items,
    except disposal - writing an item off for good stays with administrators."""
    if not has_permission(user, Permission.STATUS_APPROVE):
        return False
    if department_scope(user) is None:
        return True
    disposal = ItemStatus.DISPOSED in (target, item.status)
    return can_view_item(user, item) and not disposal


def can_approve_transfer(user: "User", item: "Item") -> bool:
    """Administrators: always. A manager: items their department owns now."""
    return has_permission(user, Permission.TRANSFERS_APPROVE) and can_view_item(user, item)


def can_edit_item(user: "User", item: "Item") -> bool:
    """Object-level rule: admins edit anything; staff edit only items they
    created, and only until an admin locks the record."""
    if item.deleted_at is not None or item.status == ItemStatus.DISPOSED:
        return False  # read-only for everyone
    if has_permission(user, Permission.ITEMS_EDIT_ANY):
        return True
    if not can_view_item(user, item):
        return False  # e.g. transferred to another department since
    return (
        has_permission(user, Permission.ITEMS_EDIT_OWN)
        and item.created_by_id == user.id
        and item.locked_at is None
        and item.deleted_at is None
    )


def can_add_item_photos(user: "User", item: "Item") -> bool:
    """Adding a photo to an existing item (how imported items get theirs):
    anyone with `photos:upload` who may see it - but a locked item's photos,
    like its fields, are changed by administrators only (the owner,
    2026-11-24). Maintenance and repair records stay open on a locked item."""
    if item.deleted_at is not None or item.status == ItemStatus.DISPOSED:
        return False
    if not (can_view_item(user, item) and has_permission(user, Permission.PHOTOS_UPLOAD)):
        return False
    return item.locked_at is None or has_permission(user, Permission.ITEMS_EDIT_ANY)


def can_verify_location(user: "User", location: "Location") -> bool:
    """Stock-take: administrators anywhere, a manager in their own department's
    locations. Everyone else: no (and another department's location is a 404)."""
    if not has_permission(user, Permission.VERIFICATIONS_MANAGE):
        return False
    scope = department_scope(user)
    return scope is None or location.department_id == scope
