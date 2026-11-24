"""Service contracts and the vendor's promises."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import clock
from app.models import Category, Department, RepairLog, User
from app.models.notifications import Notification
from app.services import contracts
from tests.test_items import create
from tests.test_lifecycle import category, icu  # noqa: F401

API = "/api/v1"


def contract_body(today, item_ids, **over) -> dict:
    return {
        "vendor": "Siemens Healthineers",
        "contract_type": "cmc",
        "start_date": str(today - timedelta(days=99)),
        "end_date": str(today + timedelta(days=265)),
        "cost": "4500000.00",
        "response_days": 2,
        "uptime_percent": "95",
        "pm_included": True,
        "item_ids": item_ids,
        **over,
    }


def test_a_contract_measures_response_and_uptime_against_its_promises(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    staff_headers: dict,
    admin: User,
    category: Category,
    department: Department,
) -> None:
    today = clock.today()
    ct = create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": department.id, "name": "CT"},
    )
    mri = create(
        client,
        admin_headers,
        {"category_id": category.id, "department_id": department.id, "name": "MRI"},
    )

    def repair(item, logged, days, called=None, came=None):
        db.add(
            RepairLog(
                item_id=item["id"],
                repair_date=logged,
                issue="Fault",
                logged_by_id=admin.id,
                downtime_days=days,
                closed_at=None
                if days is None
                else datetime.combine(logged + timedelta(days=days), datetime.min.time(), UTC),
                vendor="Siemens",
                vendor_called_on=called,
                vendor_attended_on=came,
            )
        )
        db.commit()

    # CT: came in 1 day (kept), then in 5 days (breach); down 20 days in all.
    repair(
        ct, today - timedelta(days=80), 10, today - timedelta(days=80), today - timedelta(days=79)
    )
    repair(
        ct, today - timedelta(days=40), 10, today - timedelta(days=40), today - timedelta(days=35)
    )
    # MRI: called 4 days ago, nobody has come, still open: already a breach.
    repair(mri, today - timedelta(days=4), None, today - timedelta(days=4))

    created = client.post(
        f"{API}/contracts", json=contract_body(today, [ct["id"], mri["id"]]), headers=admin_headers
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "active" and body["item_count"] == 2
    response = body["performance"]["response"]
    assert (response["calls"], response["attended"]) == (3, 2)
    assert (response["within_promise"], response["breaches"]) == (1, 2)
    assert response["response_days_average"] == 3.0 and response["response_days_longest"] == 5
    uptime = {row["item"]["name"]: row for row in body["performance"]["uptime"]}
    period = body["performance"]["period_days"]
    assert period == 100
    assert uptime["CT"]["days_down"] == 20 and uptime["CT"]["availability_percent"] == 80.0
    assert uptime["CT"]["meets_promise"] is False and uptime["MRI"]["meets_promise"] is True
    assert body["performance"]["items_below_promise"] == 1

    # The item page shows who covers it; staff cannot manage contracts.
    covering = client.get(f"{API}/items/{ct['id']}/contracts", headers=staff_headers)
    assert covering.status_code == 200 and covering.json()[0]["vendor"] == "Siemens Healthineers"
    assert client.get(f"{API}/contracts", headers=staff_headers).status_code == 403

    # Take MRI off: kept as history, not counted any more.
    url = f"{API}/contracts/{body['id']}"
    off = client.delete(f"{url}/items/{mri['id']}", headers=admin_headers)
    assert off.status_code == 200 and off.json()["item_count"] == 1
    assert client.delete(f"{url}/items/{mri['id']}", headers=admin_headers).status_code == 404
    again = client.post(
        f"{url}/items", json={"item_ids": [mri["id"], ct["id"]]}, headers=admin_headers
    )
    assert again.json()["item_count"] == 2  # CT not added twice

    # Dates make sense; cancelling keeps it.
    bad = client.patch(
        url, json={"end_date": str(today - timedelta(days=200))}, headers=admin_headers
    )
    assert bad.status_code == 422
    cancelled = client.patch(url, json={"is_active": False}, headers=admin_headers).json()
    assert cancelled["status"] == "cancelled"
    listed = client.get(
        f"{API}/contracts", params={"status": "cancelled"}, headers=admin_headers
    ).json()
    assert listed["total"] == 1
    assert (
        client.get(f"{API}/contracts", params={"q": "%"}, headers=admin_headers).json()["total"]
        == 0
    )  # "%" is not "everything"


def test_expiring_contracts_are_notified_once_per_milestone(
    client: TestClient, db: Session, admin_headers: dict, admin: User
) -> None:
    today = clock.today()
    for days in (45, 10, -5, -100):
        client.post(
            f"{API}/contracts",
            json=contract_body(
                today,
                [],
                start_date=str(today - timedelta(days=400)),
                end_date=str(today + timedelta(days=days)),
            ),
            headers=admin_headers,
        )
    assert contracts.notify_expiring(db) == 3  # not the one that ended 100 days ago
    assert contracts.notify_expiring(db) == 0
    note = db.query(Notification).filter_by(user_id=admin.id, kind="contract").one()
    assert note.body == "1 ended, 1 end within 30 days, 1 end within 60 days"
    # 16 days on: the 45-day one is inside 30 days and the 10-day one has
    # ended - each a new milestone, told once.
    assert contracts.notify_expiring(db, today + timedelta(days=16)) == 2
    assert contracts.notify_expiring(db, today + timedelta(days=16)) == 0
