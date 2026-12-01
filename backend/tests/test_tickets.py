"""Fault tickets: reported from a scan, assigned, followed, resolved."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Category, Department, RepairLog, User
from app.models.enums import Role
from app.models.notifications import Notification
from tests.conftest import auth_headers, make_user
from tests.test_items import create
from tests.test_lifecycle import category, icu  # noqa: F401

API = "/api/v1"


def report(client: TestClient, headers: dict, item: dict) -> dict:
    response = client.post(
        f"{API}/items/{item['id']}/problems",
        headers=headers,
        json={"problem_type": "not_working", "note": "No display"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["ticket_id"]
    return response.json()


def test_a_reported_problem_is_assigned_worked_on_and_resolved(
    client: TestClient,
    db: Session,
    staff: User,
    staff_headers: dict,
    manager: User,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
) -> None:
    tech = make_user(db, "tech", Role.STAFF, department_id=department.id)
    outsider = make_user(db, "icu_staff", Role.STAFF, department_id=icu.id)
    tech_headers, outsider_headers = auth_headers(client, tech), auth_headers(client, outsider)
    monitor = create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Monitor"},
    )
    reported = report(client, staff_headers, monitor)
    url = f"{API}/tickets/{reported['ticket_id']}"

    # The manager's queue; the reporter's own list; nobody else's.
    queue = client.get(f"{API}/tickets", headers=manager_headers).json()
    assert [t["status"] for t in queue["items"]] == ["open"]
    assert queue["items"][0]["number"].startswith("T-")
    mine = client.get(f"{API}/tickets", params={"view": "reported"}, headers=staff_headers)
    assert mine.json()["total"] == 1
    assert (
        client.get(f"{API}/tickets", params={"view": "queue"}, headers=staff_headers).status_code
        == 403
    )
    assert client.get(url, headers=outsider_headers).status_code == 404
    assert client.get(url, headers=tech_headers).status_code == 404  # not involved yet
    assert client.get(f"{API}/tickets/summary", headers=manager_headers).json() == {
        "unassigned": 1,
        "assigned_to_me": 0,
    }

    # Assigning: the manager, to someone of the department.
    assert (
        client.post(
            f"{url}/assign", json={"assignee_id": tech.id}, headers=staff_headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{url}/assign", json={"assignee_id": outsider.id}, headers=manager_headers
        ).status_code
        == 422
    )
    people = {p["id"] for p in client.get(f"{url}/assignees", headers=manager_headers).json()}
    assert tech.id in people and outsider.id not in people
    assigned = client.post(
        f"{url}/assign", json={"assignee_id": tech.id}, headers=manager_headers
    ).json()
    assert assigned["status"] == "assigned" and assigned["assignee"]["id"] == tech.id
    told = db.query(Notification).filter_by(user_id=tech.id, kind="ticket").one()
    assert told.url == f"/tickets/{reported['ticket_id']}" and "Monitor" not in told.body

    # The assignee works on it; the reporter comments but cannot move it.
    waiting = client.post(
        f"{url}/status",
        json={"status": "waiting_vendor", "note": "Called GE"},
        headers=tech_headers,
    )
    assert waiting.status_code == 200 and waiting.json()["status"] == "waiting_vendor"
    assert (
        client.post(
            f"{url}/status", json={"status": "in_progress"}, headers=staff_headers
        ).status_code
        == 403
    )
    commented = client.post(
        f"{url}/comments", json={"text": "Still dark at 2pm"}, headers=staff_headers
    )
    assert commented.status_code == 200
    assert db.query(Notification).filter_by(user_id=tech.id, kind="ticket").count() == 2

    # Resolved: the repair it opened is closed with what was done.
    done = client.post(
        f"{url}/resolve",
        json={"action_taken": "Board replaced", "cost": "9000"},
        headers=tech_headers,
    ).json()
    assert done["status"] == "resolved" and done["closed_at"]
    repair = db.get(RepairLog, reported["repair"]["id"])
    db.refresh(repair)
    assert repair.closed_at is not None and repair.action_taken == "Board replaced"
    kinds = [e["kind"] for e in done["events"]]
    assert kinds == ["created", "assigned", "status", "comment", "resolved"]
    assert (
        client.post(
            f"{url}/status", json={"status": "in_progress"}, headers=tech_headers
        ).status_code
        == 409
    )


def test_ticket_and_repair_stay_in_step(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    monitor = create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Pump"},
    )
    first = report(client, staff_headers, monitor)
    second = report(client, staff_headers, monitor)

    # Closing the repair from the item page resolves its ticket.
    closed = client.post(
        f"{API}/repairs/{first['repair']['id']}/close", json={}, headers=staff_headers
    )
    assert closed.status_code == 200
    ticket = client.get(f"{API}/tickets/{first['ticket_id']}", headers=manager_headers).json()
    assert ticket["status"] == "resolved" and ticket["events"][-1]["kind"] == "resolved"

    # Cancelled as a duplicate: its repair entry is removed (kept, not counted).
    url = f"{API}/tickets/{second['ticket_id']}"
    assert (
        client.post(
            f"{url}/cancel", json={"reason": "Same fault"}, headers=staff_headers
        ).status_code
        == 403
    )
    cancelled = client.post(
        f"{url}/cancel", json={"reason": "Same fault, see first"}, headers=manager_headers
    ).json()
    assert cancelled["status"] == "cancelled"
    repair = db.get(RepairLog, second["repair"]["id"])
    db.refresh(repair)
    assert repair.deleted_at is not None


def test_disposing_the_item_cancels_its_open_ticket(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    """A disposed item is read-only, so its ticket could never be resolved or
    cancelled afterwards: disposal cancels it (the fault was not fixed)."""
    monitor = create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Monitor"},
    )
    reported = report(client, staff_headers, monitor)
    disposed = client.post(
        f"{API}/items/{monitor['id']}/status-changes",
        headers=admin_headers,
        json={"status": "disposed", "reason": "Beyond economic repair"},
    )
    assert disposed.status_code == 200, disposed.text

    ticket = client.get(f"{API}/tickets/{reported['ticket_id']}", headers=manager_headers).json()
    assert ticket["status"] == "cancelled"
    assert ticket["closed_at"] is not None
    assert "The item was disposed" in [event["text"] for event in ticket["events"]]
    repair = db.get(RepairLog, ticket["repair_id"])
    assert repair is not None and repair.closed_at is not None


def test_a_ticket_locks_its_item_before_itself(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    """Closing a repair locks the item, the repair, then its ticket. Resolving
    a ticket must take the same order, or the two deadlock."""
    import re

    from sqlalchemy import event

    monitor = create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Monitor"},
    )
    reported = report(client, staff_headers, monitor)
    statements: list[str] = []
    listen = lambda conn, cursor, statement, *rest: statements.append(statement)  # noqa: E731
    engine = db.get_bind().engine
    event.listen(engine, "before_cursor_execute", listen)
    try:
        resolved = client.post(
            f"{API}/tickets/{reported['ticket_id']}/resolve",
            json={"action_taken": "Reseated the cable"},
            headers=manager_headers,
        )
    finally:
        event.remove(engine, "before_cursor_execute", listen)
    assert resolved.status_code == 200, resolved.text
    locked = [
        re.search(r"\bFROM (\w+)", sql).group(1)  # type: ignore[union-attr]
        for sql in statements
        if "FOR UPDATE" in sql
    ]
    assert locked.index("items") < locked.index("tickets"), locked
