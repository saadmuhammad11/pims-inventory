"""Preventive maintenance schedules."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import clock
from app.models import Category, Department, PmDueNotice
from app.models.notifications import Notification
from app.services import pm
from tests.test_items import create
from tests.test_lifecycle import icu  # noqa: F401

API = "/api/v1"


@pytest.fixture
def vents(db: Session) -> Category:
    category = Category(name="Ventilators", code="VEN", is_critical=True)
    db.add(category)
    db.commit()
    return category


def task(client: TestClient, headers: dict, category: Category, name: str, months: int) -> dict:
    response = client.post(
        f"{API}/categories/{category.id}/pm-tasks",
        headers=headers,
        json={"name": name, "interval_months": months},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_add_months_keeps_to_the_end_of_short_months() -> None:
    assert pm.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert pm.add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert pm.add_months(date(2026, 11, 15), 6) == date(2027, 5, 15)
    assert pm.add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)


def test_a_category_schedule_applies_to_its_items_with_item_overrides(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
    department: Department,
    vents: Category,
) -> None:
    today = clock.today()
    service = task(client, admin_headers, vents, "Preventive service", 6)
    task(client, admin_headers, vents, "Calibration", 12)
    # Names are unique per category; only administrators set tasks.
    dup = client.post(
        f"{API}/categories/{vents.id}/pm-tasks",
        headers=admin_headers,
        json={"name": "preventive SERVICE", "interval_months": 3},
    )
    assert dup.status_code == 409
    assert (
        client.post(
            f"{API}/categories/{vents.id}/pm-tasks",
            headers=staff_headers,
            json={"name": "X", "interval_months": 3},
        ).status_code
        == 403
    )

    bought = today - timedelta(days=400)
    vent = create(
        client,
        admin_headers,
        {
            "category_id": vents.id,
            "department_id": department.id,
            "name": "Vent",
            "purchase_date": str(bought),
        },
    )
    url = f"{API}/items/{vent['id']}/pm"
    schedule = {row["name"]: row for row in client.get(url, headers=staff_headers).json()}
    # Never done: due from the purchase date - long overdue.
    assert schedule["Preventive service"]["never_done"] is True
    assert schedule["Preventive service"]["next_due_on"] == str(pm.add_months(bought, 6))
    assert schedule["Preventive service"]["status"] == "overdue"

    # Done today: next due in 6 months; the record keeps when it was due.
    done = client.post(
        f"{url}/{service['id']}/records",
        headers=staff_headers,
        json={"done_on": str(today), "vendor": "Draeger", "cost": "5000"},
    )
    assert done.status_code == 201, done.text
    assert (
        done.json()["due_on"] == str(pm.add_months(bought, 6)) and done.json()["on_time"] is False
    )
    schedule = {row["name"]: row for row in client.get(url, headers=staff_headers).json()}
    assert schedule["Preventive service"]["next_due_on"] == str(pm.add_months(today, 6))
    assert schedule["Preventive service"]["status"] == "ok"
    # Not in the future, not before the last time.
    for bad in (today + timedelta(days=1), today - timedelta(days=10)):
        assert (
            client.post(
                f"{url}/{service['id']}/records", headers=staff_headers, json={"done_on": str(bad)}
            ).status_code
            == 422
        )

    # This item gets it every 3 months (administrators only), or not at all.
    setting = f"{url}/{service['id']}"
    assert (
        client.put(setting, json={"interval_months": 3}, headers=staff_headers).status_code == 403
    )
    own = client.put(setting, json={"interval_months": 3}, headers=admin_headers).json()
    row = next(r for r in own if r["task_id"] == service["id"])
    assert row["interval_overridden"] and row["next_due_on"] == str(pm.add_months(today, 3))
    off = client.put(setting, json={"is_active": False}, headers=admin_headers).json()
    row = next(r for r in off if r["task_id"] == service["id"])
    assert row["is_active"] is False and row["next_due_on"] is None
    assert (
        client.post(
            f"{url}/{service['id']}/records", headers=staff_headers, json={"done_on": str(today)}
        ).status_code
        == 409
    )

    history = client.get(f"{url}/records", headers=staff_headers).json()
    assert [r["vendor"] for r in history] == ["Draeger"]


def test_the_due_list_is_department_scoped_and_notified_once(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    staff_headers: dict,
    manager_headers: dict,
    manager,
    admin,
    department: Department,
    icu: Department,
    vents: Category,
) -> None:
    today = clock.today()
    task(client, admin_headers, vents, "Service", 6)
    ours = create(
        client,
        admin_headers,
        {
            "category_id": vents.id,
            "department_id": department.id,
            "name": "Ours",
            "purchase_date": str(today - timedelta(days=200)),
        },
    )
    soon = create(
        client,
        admin_headers,
        {
            "category_id": vents.id,
            "department_id": department.id,
            "name": "Soon",
            "purchase_date": str(pm.add_months(today, -6) + timedelta(days=10)),
        },
    )
    create(
        client,
        admin_headers,
        {
            "category_id": vents.id,
            "department_id": icu.id,
            "name": "Theirs",
            "purchase_date": str(today - timedelta(days=300)),
        },
    )

    mine = client.get(f"{API}/pm/due", headers=staff_headers).json()
    assert [r["item"]["name"] for r in mine["items"]] == ["Ours", "Soon"]
    assert [r["status"] for r in mine["items"]] == ["overdue", "due_soon"]
    every = client.get(f"{API}/pm/due", headers=admin_headers).json()
    assert every["total"] == 3
    assert client.get(f"{API}/pm/summary", headers=staff_headers).json() == {
        "overdue": 1,
        "due_soon": 1,
    }
    assert ours and soon

    assert pm.notify_due(db) == 3
    assert pm.notify_due(db) == 0  # never twice for the same due date
    assert db.query(PmDueNotice).count() == 3
    to_manager = db.query(Notification).filter_by(user_id=manager.id, kind="maintenance").one()
    assert to_manager.body == "1 overdue, 1 due soon" and to_manager.url == "/maintenance/planned"
    to_admin = db.query(Notification).filter_by(user_id=admin.id, kind="maintenance").one()
    assert to_admin.body == "2 overdue, 1 due soon"


def test_compliance_counts_on_time_late_and_overdue(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    staff_headers: dict,
    department: Department,
    vents: Category,
) -> None:
    today = clock.today()
    service = task(client, admin_headers, vents, "Service", 6)
    # Due 3 days ago, done today: within the 7-day grace - on time.
    a = create(
        client,
        admin_headers,
        {
            "category_id": vents.id,
            "department_id": department.id,
            "name": "A",
            "purchase_date": str(pm.add_months(today, -6) - timedelta(days=3)),
        },
    )
    # Due 60 days ago, done today: late.
    b = create(
        client,
        admin_headers,
        {
            "category_id": vents.id,
            "department_id": department.id,
            "name": "B",
            "purchase_date": str(pm.add_months(today, -6) - timedelta(days=60)),
        },
    )
    # Overdue and not done.
    create(
        client,
        admin_headers,
        {
            "category_id": vents.id,
            "department_id": department.id,
            "name": "C",
            "purchase_date": str(today - timedelta(days=400)),
        },
    )
    for item in (a, b):
        assert (
            client.post(
                f"{API}/items/{item['id']}/pm/{service['id']}/records",
                headers=staff_headers,
                json={"done_on": str(today)},
            ).status_code
            == 201
        )

    report = client.get(f"{API}/reports/pm-compliance", headers=admin_headers)
    assert report.status_code == 200, report.text
    totals = report.json()["totals"]
    assert (totals["done"], totals["on_time"], totals["late"], totals["overdue_now"]) == (
        2,
        1,
        1,
        1,
    )
    assert totals["compliance_percent"] == round(100 / 3, 1)
    assert report.json()["by_category"][0]["name"] == "Ventilators"
    assert client.get(f"{API}/reports/pm-compliance", headers=staff_headers).status_code == 403


def test_a_disposed_items_maintenance_records_cannot_be_removed(
    client: TestClient, admin_headers: dict, department: Department, vents: Category
) -> None:
    """Disposed items are read-only for everyone, administrators included."""
    service = task(client, admin_headers, vents, "Preventive service", 6)
    vent = create(
        client,
        admin_headers,
        {"category_id": vents.id, "department_id": department.id, "name": "V"},
    )
    done = client.post(
        f"{API}/items/{vent['id']}/pm/{service['id']}/records",
        headers=admin_headers,
        json={"done_on": str(clock.today())},
    )
    assert done.status_code == 201, done.text
    disposed = client.post(
        f"{API}/items/{vent['id']}/status-changes",
        headers=admin_headers,
        json={"status": "disposed", "reason": "Scrapped"},
    )
    assert disposed.status_code == 200, disposed.text
    refused = client.delete(f"{API}/pm-records/{done.json()['id']}", headers=admin_headers)
    assert refused.status_code == 409, refused.text
