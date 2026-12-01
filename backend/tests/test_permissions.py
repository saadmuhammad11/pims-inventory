"""Permission boundaries: what each role can and cannot reach."""

import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import (
    ROLE_PERMISSIONS,
    Permission,
    can_edit_item,
    has_permission,
    permissions_for,
)
from app.main import create_app
from app.models import Department, Item, User
from app.models.enums import Role
from tests.conftest import PASSWORD, auth_headers, login, make_user

API = "/api/v1"

NEW_USER = {"full_name": "New Person", "username": "newperson", "password": "a-long-password"}

# Every user-management route: (method, path, json body)
USER_MANAGEMENT_ROUTES = [
    ("GET", "/users", None),
    ("POST", "/users", NEW_USER),
    ("GET", "/users/{id}", None),
    ("PATCH", "/users/{id}", {"full_name": "Changed"}),
    ("POST", "/users/{id}/reset-password", {"new_password": "a-long-password"}),
]


# --- the role matrix ---------------------------------------------------------


def test_staff_permissions_are_exactly_the_agreed_set() -> None:
    assert permissions_for(Role.STAFF) == {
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


def test_admin_has_every_permission() -> None:
    assert permissions_for(Role.ADMIN) == set(Permission)


def test_every_role_is_in_the_matrix() -> None:
    assert set(ROLE_PERMISSIONS) == set(Role)


@pytest.mark.parametrize(
    "permission",
    [
        Permission.USERS_MANAGE,
        Permission.REFERENCE_MANAGE,
        Permission.ITEMS_DELETE,
        Permission.ITEMS_IMPORT,
        Permission.ITEMS_EDIT_ANY,
        Permission.ITEMS_LOCK,
        Permission.STATUS_APPROVE,
        Permission.TRANSFERS_APPROVE,
        Permission.EXPORTS_CREATE,
        Permission.REPORTS_VIEW,
        Permission.ALERTS_MANAGE,
        Permission.AUDIT_VIEW,
        Permission.NOTIFICATIONS_TEST,
        Permission.AREA_CHECKS_REVIEW,
        Permission.AREA_CHECKS_MANAGE,
        Permission.CONDITIONS_RATE_ALL,
        Permission.CONDITIONS_RATE,  # only managers can be category experts
    ],
)
def test_staff_lack_admin_permissions(permission: Permission) -> None:
    assert not has_permission(User(role=Role.STAFF), permission)


# --- object-level rule: editing items ----------------------------------------


def _item(created_by_id: int, **kwargs: object) -> Item:
    return Item(
        created_by_id=created_by_id,
        locked_at=None,
        deleted_at=None,
        **{"department_id": 7} | kwargs,
    )


def test_staff_can_edit_only_their_own_unlocked_items() -> None:
    staff = User(id=1, role=Role.STAFF, department_id=7)
    now = datetime.now(UTC)

    assert can_edit_item(staff, _item(created_by_id=1))
    assert not can_edit_item(staff, _item(created_by_id=2))  # someone else's
    assert not can_edit_item(staff, _item(created_by_id=1, department_id=8))  # moved away
    assert not can_edit_item(staff, Item(created_by_id=1, department_id=7, locked_at=now))
    assert not can_edit_item(staff, Item(created_by_id=1, department_id=7, deleted_at=now))


def test_admin_can_edit_any_item_even_when_locked() -> None:
    admin = User(id=9, role=Role.ADMIN)
    assert can_edit_item(admin, Item(created_by_id=1, locked_at=datetime.now(UTC)))


# --- route boundaries ---------------------------------------------------------


@pytest.mark.parametrize(("method", "path", "body"), USER_MANAGEMENT_ROUTES)
def test_user_management_requires_authentication(
    client: TestClient, staff: User, method: str, path: str, body: dict | None
) -> None:
    response = client.request(method, API + path.format(id=staff.id), json=body)
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path", "body"), USER_MANAGEMENT_ROUTES)
def test_staff_are_forbidden_from_user_management(
    client: TestClient,
    admin: User,
    staff_headers: dict[str, str],
    method: str,
    path: str,
    body: dict | None,
) -> None:
    response = client.request(
        method, API + path.format(id=admin.id), json=body, headers=staff_headers
    )
    assert response.status_code == 403
    assert "users:manage" in response.json()["detail"]


def test_staff_cannot_escalate_their_own_role(
    client: TestClient, db: Session, staff: User, staff_headers: dict[str, str]
) -> None:
    response = client.patch(
        f"{API}/users/{staff.id}", json={"role": "admin"}, headers=staff_headers
    )
    assert response.status_code == 403
    db.refresh(staff)
    assert staff.role == Role.STAFF


@pytest.mark.parametrize(("method", "path", "body"), USER_MANAGEMENT_ROUTES)
def test_admin_can_use_user_management(
    client: TestClient,
    staff: User,
    admin_headers: dict[str, str],
    method: str,
    path: str,
    body: dict | None,
) -> None:
    response = client.request(
        method, API + path.format(id=staff.id), json=body, headers=admin_headers
    )
    assert response.status_code in (200, 201, 204)


def test_only_public_routes_work_without_a_token(client: TestClient) -> None:
    """Guards against a future route being added without an auth dependency."""
    public = {
        ("GET", "/api/v1/health"),
        ("GET", "/api/v1/health/ready"),
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/auth/refresh"),
        ("POST", "/api/v1/auth/logout"),
    }
    schema = create_app().openapi()
    checked = 0
    for path, operations in schema["paths"].items():
        for method in operations:
            if (method.upper(), path) in public:
                continue
            url = re.sub(r"\{\w+\}", "1", path)
            response = client.request(method.upper(), url, json={})
            assert response.status_code == 401, f"{method.upper()} {path} is not protected"
            checked += 1
    assert checked >= 20


def test_me_lists_permissions_for_each_role(
    client: TestClient, admin_headers: dict[str, str], staff_headers: dict[str, str]
) -> None:
    staff_me = client.get(f"{API}/auth/me", headers=staff_headers).json()
    admin_me = client.get(f"{API}/auth/me", headers=admin_headers).json()
    assert "users:manage" not in staff_me["permissions"]
    assert "items:create" in staff_me["permissions"]
    assert set(admin_me["permissions"]) == {p.value for p in Permission}


def test_staff_can_list_departments(
    client: TestClient, department: Department, staff_headers: dict[str, str]
) -> None:
    response = client.get(f"{API}/departments", headers=staff_headers)
    assert response.status_code == 200
    assert [d["code"] for d in response.json()] == ["RAD"]


# --- user management behaviour ------------------------------------------------


def test_admin_creates_user_who_can_then_log_in(
    client: TestClient, department: Department, admin_headers: dict[str, str]
) -> None:
    response = client.post(
        f"{API}/users",
        headers=admin_headers,
        json={**NEW_USER, "username": "NewPerson", "department_id": department.id},
    )
    assert response.status_code == 201
    created = response.json()
    assert created["username"] == "newperson"
    assert created["role"] == "staff"
    assert created["department"]["code"] == "RAD"
    assert "password" not in created and "password_hash" not in created

    assert login(client, "newperson", NEW_USER["password"])


def test_duplicate_username_is_a_conflict(
    client: TestClient, staff: User, admin_headers: dict[str, str]
) -> None:
    response = client.post(
        f"{API}/users", headers=admin_headers, json={**NEW_USER, "username": "STAFF"}
    )
    assert response.status_code == 409


def test_unknown_department_is_rejected(client: TestClient, admin_headers: dict[str, str]) -> None:
    response = client.post(
        f"{API}/users", headers=admin_headers, json={**NEW_USER, "department_id": 999999}
    )
    assert response.status_code == 400


def test_deactivated_user_loses_access_immediately(
    client: TestClient, staff: User, admin_headers: dict[str, str]
) -> None:
    tokens = login(client, "staff")
    staff_headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get(f"{API}/auth/me", headers=staff_headers).status_code == 200

    response = client.patch(
        f"{API}/users/{staff.id}", json={"is_active": False}, headers=admin_headers
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False

    # The still-unexpired access token, the refresh token and the password all stop working.
    assert client.get(f"{API}/auth/me", headers=staff_headers).status_code == 401
    refresh = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401
    relogin = client.post(f"{API}/auth/login", json={"username": "staff", "password": PASSWORD})
    assert relogin.status_code == 401


def test_demoted_admin_loses_admin_access_immediately(
    client: TestClient, db: Session, admin: User, admin_headers: dict[str, str]
) -> None:
    second_admin = make_user(db, "admin2", Role.ADMIN)
    second_headers = auth_headers(client, second_admin)

    demote = client.patch(
        f"{API}/users/{second_admin.id}", json={"role": "staff"}, headers=admin_headers
    )
    assert demote.status_code == 200
    # Their existing access token still says "admin" inside; the server must not trust that.
    assert client.get(f"{API}/users", headers=second_headers).status_code == 403


def test_admin_cannot_lock_themselves_out(
    client: TestClient, admin: User, admin_headers: dict[str, str]
) -> None:
    for change in ({"is_active": False}, {"role": "staff"}):
        response = client.patch(f"{API}/users/{admin.id}", json=change, headers=admin_headers)
        assert response.status_code == 400


def test_reset_password_signs_user_out_and_sets_new_password(
    client: TestClient, staff: User, admin_headers: dict[str, str]
) -> None:
    tokens = login(client, "staff")

    response = client.post(
        f"{API}/users/{staff.id}/reset-password",
        json={"new_password": "reset-by-the-admin"},
        headers=admin_headers,
    )
    assert response.status_code == 204

    refresh = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401
    assert login(client, "staff", "reset-by-the-admin")


def test_assign_and_clear_department(
    client: TestClient, department: Department, staff: User, admin_headers: dict[str, str]
) -> None:
    url = f"{API}/users/{staff.id}"
    assigned = client.patch(url, json={"department_id": department.id}, headers=admin_headers)
    assert assigned.json()["department"]["id"] == department.id

    cleared = client.patch(url, json={"department_id": None}, headers=admin_headers)
    assert cleared.json()["department"] is None


def test_list_users_filters_and_paginates(
    client: TestClient, staff: User, admin_headers: dict[str, str]
) -> None:
    everyone = client.get(f"{API}/users", headers=admin_headers).json()
    assert everyone["total"] == 2

    searched = client.get(f"{API}/users", params={"q": "sta"}, headers=admin_headers).json()
    assert [u["username"] for u in searched["items"]] == ["staff"]

    paged = client.get(f"{API}/users", params={"limit": 1}, headers=admin_headers).json()
    assert len(paged["items"]) == 1 and paged["total"] == 2


# --- there is always an active administrator -----------------------------------------


def test_the_last_active_administrator_cannot_be_removed(
    client: TestClient, db: Session, admin: User, admin_headers: dict
) -> None:
    from fastapi import HTTPException

    from app.api.v1.endpoints.users import LAST_ADMIN, _keep_an_admin

    # Alone: neither demoting nor deactivating them is allowed (the API also
    # refuses it for one's own account; through the API the last-admin case
    # arises when two administrators remove each other at once - see below).
    for change in ({"is_active": False}, {"role": "staff"}):
        with pytest.raises(HTTPException) as refused:
            _keep_an_admin(db, admin, change)
        assert refused.value.status_code == 409 and refused.value.detail == LAST_ADMIN
    _keep_an_admin(db, admin, {"full_name": "Still admin"})  # anything else is fine

    # With a second administrator, either may go.
    boss = make_user(db, "boss", "admin")
    _keep_an_admin(db, admin, {"is_active": False})
    demoted = client.patch(f"{API}/users/{boss.id}", json={"role": "staff"}, headers=admin_headers)
    assert demoted.status_code == 200


def test_the_database_keeps_an_administrator_even_when_two_are_removed_at_once(
    engine,
) -> None:
    """Two administrators each removing the other at the same moment: each
    on its own sees the other still there. The trigger's lock makes the
    second wait for the first and then refuses it. Real connections, real
    commits (cleaned up at the end) - a single session could not show it."""
    import threading

    from sqlalchemy import text as sql
    from sqlalchemy.exc import IntegrityError

    from tests.conftest import PASSWORD_HASH

    with engine.begin() as setup:
        ids = [
            setup.scalar(
                sql(
                    "INSERT INTO users (full_name, username, password_hash, role) "
                    "VALUES (:n, :n, :h, 'admin') RETURNING id"
                ),
                {"n": name, "h": PASSWORD_HASH},
            )
            for name in ("race_a", "race_b")
        ]
    try:
        first = engine.connect()
        first_tx = first.begin()
        first.execute(sql("UPDATE users SET is_active = false WHERE id = :id"), {"id": ids[0]})

        outcome: dict[str, object] = {}

        def second() -> None:
            with engine.connect() as conn:
                try:
                    with conn.begin():
                        conn.execute(
                            sql("UPDATE users SET role = 'staff' WHERE id = :id"), {"id": ids[1]}
                        )
                    outcome["result"] = "committed"
                except IntegrityError as exc:
                    outcome["result"] = str(exc.orig)

        racer = threading.Thread(target=second)
        racer.start()
        racer.join(timeout=1.5)
        assert racer.is_alive(), "the second removal must wait for the first"
        first_tx.commit()
        first.close()
        racer.join(timeout=10)
        assert "active administrator" in str(outcome.get("result")), outcome
    finally:
        with engine.begin() as cleanup:
            cleanup.execute(sql("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": ids})
