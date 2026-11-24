"""Department scope and the department manager.

Administrators see everything. Managers and staff see only the items their own
department owns; a manager also decides that department's requests and looks
after its staff accounts."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Category, Department, User
from app.models.enums import Role
from tests.conftest import auth_headers, make_user
from tests.test_assistant import ask, call, say, tool_result, use_model  # noqa: F401
from tests.test_items import create
from tests.test_lifecycle import category, change_status, icu, post, transfer  # noqa: F401

API = "/api/v1"


@pytest.fixture
def ours(client: TestClient, admin_headers: dict, category: Category, department: Department):
    """An item of the staff user's own department (Radiology)."""
    return create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": department.id, "name": "X-ray unit"},
    )


@pytest.fixture
def theirs(client: TestClient, admin_headers: dict, category: Category, icu: Department):
    """An item of another department (ICU)."""
    return create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": icu.id, "name": "Ventilator"},
    )


def test_staff_see_only_their_own_departments_items(
    client: TestClient, staff_headers: dict, admin_headers: dict, ours: dict, theirs: dict
) -> None:
    def listed(headers: dict) -> list[str]:
        return sorted(
            i["name"] for i in client.get(f"{API}/items", headers=headers).json()["items"]
        )

    assert listed(admin_headers) == ["Ventilator", "X-ray unit"]
    assert listed(staff_headers) == ["X-ray unit"]
    # Asking for the other department by filter does not help.
    other = client.get(
        f"{API}/items", params={"department_id": theirs["department"]["id"]}, headers=staff_headers
    )
    assert other.json()["total"] == 0

    assert client.get(f"{API}/items/{ours['id']}", headers=staff_headers).status_code == 200
    for path in (
        f"/items/{theirs['id']}",
        f"/items/by-asset-id/{theirs['asset_id']}",
        f"/items/{theirs['id']}/qr",
        f"/items/{theirs['id']}/repairs",
        f"/items/{theirs['id']}/status-history",
    ):
        assert client.get(f"{API}{path}", headers=staff_headers).status_code == 404, path
        assert client.get(f"{API}{path}", headers=admin_headers).status_code == 200, path

    sheet = {"item_ids": [ours["id"], theirs["id"]], "layout": "a4_21"}
    assert (
        client.post(f"{API}/items/qr-sheet", json=sheet, headers=staff_headers).status_code == 404
    )
    assert (
        client.post(f"{API}/items/qr-sheet", json=sheet, headers=admin_headers).status_code == 200
    )


def test_staff_cannot_touch_or_register_for_another_department(
    client: TestClient, staff_headers: dict, theirs: dict, category: Category, icu: Department
) -> None:
    item = f"{API}/items/{theirs['id']}"
    assert client.patch(item, json={"name": "Mine"}, headers=staff_headers).status_code == 404
    repair = {"repair_date": "2026-11-01", "issue": "Broken"}
    assert client.post(f"{item}/repairs", json=repair, headers=staff_headers).status_code == 404
    status = {"status": "in_store", "reason": "Because"}
    assert (
        client.post(f"{item}/status-changes", json=status, headers=staff_headers).status_code == 404
    )

    new = {"category_id": category.id, "department_id": icu.id, "name": "Sneaky"}
    refused = client.post(f"{API}/items", json=new, headers=staff_headers)
    assert refused.status_code == 403 and "own department" in refused.json()["detail"]


def test_a_user_without_a_department_sees_nothing(
    client: TestClient, db: Session, ours: dict
) -> None:
    headers = auth_headers(client, make_user(db, "floater", Role.STAFF))
    assert client.get(f"{API}/items", headers=headers).json()["total"] == 0
    assert client.get(f"{API}/items/{ours['id']}", headers=headers).status_code == 404


def test_manager_decides_their_departments_requests(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    ours: dict,
    theirs: dict,
    icu: Department,
) -> None:
    def queue(headers: dict) -> list[int]:
        rows = client.get(f"{API}/change-requests", params={"status": "pending"}, headers=headers)
        return [row["id"] for row in rows.json()["items"]]

    icu_staff = auth_headers(client, make_user(db, "icustaff", Role.STAFF, department_id=icu.id))
    condemn = change_status(client, staff_headers, ours, "condemned")
    elsewhere = change_status(client, icu_staff, theirs, "condemned")
    assert condemn["status"] == elsewhere["status"] == "pending"

    # The manager's queue is their own department's; ICU's request does not exist to them.
    assert queue(manager_headers) == [condemn["id"]]
    assert queue(admin_headers) == [condemn["id"], elsewhere["id"]]
    post(client, manager_headers, f"/change-requests/{elsewhere['id']}/approve", expect=404)

    approved = post(client, manager_headers, f"/change-requests/{condemn['id']}/approve")
    assert approved["status"] == "approved"
    assert client.get(f"{API}/items/{ours['id']}", headers=staff_headers).json()["status"] == (
        "condemned"
    )

    # Disposal is for administrators: a manager's own request waits, and they cannot approve it.
    dispose = change_status(client, manager_headers, ours, "disposed")
    assert dispose["status"] == "pending"
    refused = post(client, manager_headers, f"/change-requests/{dispose['id']}/approve", expect=403)
    assert "administrator" in refused["detail"]
    assert post(client, admin_headers, f"/change-requests/{dispose['id']}/approve")["status"] == (
        "approved"
    )


def test_manager_condemns_and_transfers_without_waiting(
    client: TestClient, manager_headers: dict, staff_headers: dict, ours: dict, icu: Department
) -> None:
    waiting = transfer(client, staff_headers, ours, icu)
    assert waiting["status"] == "pending"  # staff must ask
    post(client, manager_headers, f"/change-requests/{waiting['id']}/reject", {"remarks": "No"})

    assert change_status(client, manager_headers, ours, "condemned")["status"] == "approved"
    assert change_status(client, manager_headers, ours, "in_use")["status"] == "approved"
    assert transfer(client, manager_headers, ours, icu)["status"] == "approved"
    # It is ICU's now: gone from this manager's view.
    assert client.get(f"{API}/items/{ours['id']}", headers=manager_headers).status_code == 404


def test_manager_looks_after_their_own_staff(
    client: TestClient,
    db: Session,
    manager: User,
    manager_headers: dict,
    staff: User,
    staff_headers: dict,
    department: Department,
    icu: Department,
) -> None:
    outsider = make_user(db, "icustaff", Role.STAFF, department_id=icu.id)
    make_user(db, "boss", Role.ADMIN)

    team = client.get(f"{API}/users", headers=manager_headers).json()["items"]
    assert sorted(user["username"] for user in team) == ["manager", "staff"]
    assert client.get(f"{API}/users", headers=staff_headers).status_code == 403

    new = {"full_name": "New Tech", "username": "newtech", "password": "a-long-password"}
    created = client.post(f"{API}/users", json=new, headers=manager_headers)
    assert created.status_code == 201
    assert created.json()["role"] == "staff" and created.json()["department"]["id"] == department.id

    for bad in ({"role": "manager"}, {"role": "admin"}, {"department_id": icu.id}):
        body = {**new, "username": "another", **bad}
        assert client.post(f"{API}/users", json=body, headers=manager_headers).status_code == 403

    mine, other = f"{API}/users/{staff.id}", f"{API}/users/{outsider.id}"
    reset = {"new_password": "another-long-password"}
    assert (
        client.post(f"{mine}/reset-password", json=reset, headers=manager_headers).status_code
        == 204
    )
    assert client.patch(mine, json={"is_active": False}, headers=manager_headers).status_code == 200
    assert client.patch(mine, json={"role": "manager"}, headers=manager_headers).status_code == 403
    assert (
        client.patch(mine, json={"department_id": icu.id}, headers=manager_headers).status_code
        == 403
    )
    assert client.get(other, headers=manager_headers).status_code == 404
    assert (
        client.post(f"{other}/reset-password", json=reset, headers=manager_headers).status_code
        == 404
    )
    own = f"{API}/users/{manager.id}"
    assert client.patch(own, json={"full_name": "Boss"}, headers=manager_headers).status_code == 403


def test_a_department_has_one_manager(
    client: TestClient, admin_headers: dict, manager: User, staff: User, department: Department
) -> None:
    second = {
        "full_name": "Second",
        "username": "second",
        "password": "a-long-password",
        "role": "manager",
        "department_id": department.id,
    }
    refused = client.post(f"{API}/users", json=second, headers=admin_headers)
    assert refused.status_code == 409 and "already has a manager" in refused.json()["detail"]
    promote = client.patch(
        f"{API}/users/{staff.id}", json={"role": "manager"}, headers=admin_headers
    )
    assert promote.status_code == 409

    nowhere = {**second, "department_id": None}
    assert client.post(f"{API}/users", json=nowhere, headers=admin_headers).status_code == 400

    # Once the first steps down, the seat is free.
    url = f"{API}/users/{manager.id}"
    assert client.patch(url, json={"role": "staff"}, headers=admin_headers).status_code == 200
    assert (
        client.patch(
            f"{API}/users/{staff.id}", json={"role": "manager"}, headers=admin_headers
        ).status_code
        == 200
    )


def test_dashboard_is_limited_to_the_users_department(
    client: TestClient,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    ours: dict,
    theirs: dict,
    icu: Department,
) -> None:
    def total(headers: dict, **params: object) -> int:
        response = client.get(f"{API}/reports/dashboard", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()["total_items"]

    assert total(admin_headers) == 2 and total(admin_headers, department_id=icu.id) == 1
    assert total(staff_headers) == 1 and total(manager_headers) == 1
    assert total(staff_headers, department_id=icu.id) == 1  # still their own, not ICU's


def test_the_assistant_only_reads_the_users_department(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    use_model,
    ours: dict,
    theirs: dict,
) -> None:
    fake = use_model(
        call("search_items"), call("get_item", asset_id=theirs["asset_id"]), say("Ok.")
    )
    ask(client, staff_headers, "What do we have?")
    assert tool_result(fake, 1)["total_matches"] == 1
    assert "error" in tool_result(fake, 2)
    assert "of Radiology" in fake.seen[0][0]["content"]

    fake = use_model(call("search_items"), say("Ok."))
    ask(client, admin_headers, "What do we have?")
    assert tool_result(fake)["total_matches"] == 2


# --- every item route, found from the app itself ----------------------------------------


def _item_routes(client: TestClient) -> list[tuple[str, str, object]]:
    """(method, path, example body) for every operation with an item id in its
    path. Read from the OpenAPI document, so a route added later is covered
    without editing this."""
    schema = client.app.openapi()
    components = schema["components"]["schemas"]
    found = []
    for path, operations in schema["paths"].items():
        if not path.startswith(f"{API}/items/{{item_id}}"):
            continue
        for method, operation in operations.items():
            body = None
            content = operation.get("requestBody", {}).get("content", {})
            if "application/json" in content:
                ref = content["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
                # Its documented example, or {} (a partial update). A body that
                # fails validation shows up below as a 422 naming the route:
                # then give its request model an example.
                body = components[ref].get("example", {})
            found.append((method.upper(), path, body))
    return found


@pytest.mark.parametrize("who", ["staff", "manager"])
def test_every_item_route_answers_404_for_another_departments_item(
    client: TestClient,
    staff_headers: dict,
    manager_headers: dict,
    ours: dict,
    theirs: dict,
    who: str,
) -> None:
    """Hard rule 8, for every route that takes an item id - including ones
    added after this test was written. 404, never 403 or a validation error
    (that would mean the body was checked before the item's scope)."""
    headers = staff_headers if who == "staff" else manager_headers
    routes = _item_routes(client)
    assert len(routes) >= 15  # the route table was read
    for method, path, body in routes:
        # Any other id in the path (a task, ...) is a number that exists nowhere:
        # the item's scope must already answer.
        url = re.sub(r"\{\w+\}", "999999", path.replace("{item_id}", str(theirs["id"])))
        response = client.request(method, url, json=body, headers=headers)
        if response.status_code == 403:
            # Allowed only when the role may not do this to any item (deleting,
            # locking): the same answer for their own item reveals nothing.
            own = client.request(
                method,
                re.sub(r"\{\w+\}", "999999", path.replace("{item_id}", str(ours["id"]))),
                json=body,
                headers=headers,
            )
            assert own.status_code == 403, f"{method} {path}: 403 for another department's item"
            continue
        assert response.status_code == 404, f"{method} {path}: {response.status_code}"

    # Photos take the item id in the form, not the path.
    photo = client.post(
        f"{API}/photos",
        data={"item_id": str(theirs["id"])},
        files={"files": ("a.jpg", b"\xff\xd8\xff", "image/jpeg")},
        headers=headers,
    )
    assert photo.status_code == 404


def test_a_manager_reactivates_only_accounts_they_deactivated(
    client: TestClient,
    staff: User,
    manager_headers: dict,
    admin_headers: dict,
    manager: User,
) -> None:
    """The owner, 2026-11-24: an account an administrator deactivated is
    reactivated by an administrator; a manager may undo only their own."""
    url = f"{API}/users/{staff.id}"

    # The manager's own deactivation: theirs to undo.
    off = client.patch(url, json={"is_active": False}, headers=manager_headers)
    assert off.status_code == 200 and off.json()["deactivated_by_id"] == manager.id
    on = client.patch(url, json={"is_active": True}, headers=manager_headers)
    assert on.status_code == 200 and on.json()["deactivated_by_id"] is None

    # An administrator's: not the manager's.
    assert client.patch(url, json={"is_active": False}, headers=admin_headers).status_code == 200
    refused = client.patch(url, json={"is_active": True}, headers=manager_headers)
    assert refused.status_code == 403 and "administrator" in refused.json()["detail"]
    assert client.get(url, headers=admin_headers).json()["is_active"] is False
    # Other edits of that account still work for the manager.
    assert (
        client.patch(url, json={"full_name": "Renamed"}, headers=manager_headers).status_code == 200
    )
    assert client.patch(url, json={"is_active": True}, headers=admin_headers).status_code == 200
