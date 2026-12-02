"""Maintenance records: what is overdue or coming due, and recording the work."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import clock
from app.models import Category, Department
from tests.test_reporting import hvac, icu, med, register  # noqa: F401

API = "/api/v1"


def day(offset: int) -> str:
    return str(clock.today() + timedelta(days=offset))


def due(client: TestClient, headers: dict, **params: object) -> list[dict]:
    response = client.get(f"{API}/maintenance", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_overdue_and_upcoming_maintenance_most_urgent_first(
    client: TestClient, admin_headers: dict, med: Category, hvac: Category, icu: Department
) -> None:
    register(client, admin_headers, med, icu, name="Monitor",
             custom={"next_calibration_due": day(-12), "amc_expiry": day(40)})  # fmt: skip
    register(client, admin_headers, hvac, icu, name="Chiller", custom={"next_service_due": day(5)})
    register(
        client, admin_headers, med, icu, name="Pump", custom={"next_calibration_due": day(200)}
    )
    register(
        client, admin_headers, med, icu, name="Scale", warranty_expiry=day(3)
    )  # not maintenance

    rows = due(client, admin_headers)
    assert [(row["item"]["name"], row["kind"], row["days_left"]) for row in rows] == [
        ("Monitor", "calibration", -12),
        ("Chiller", "service", 5),
        ("Monitor", "amc", 40),
    ]
    assert rows[0]["overdue"] is True and rows[1]["overdue"] is False

    assert [row["item"]["name"] for row in due(client, admin_headers, overdue_only=True)] == [
        "Monitor"
    ]
    assert [row["kind"] for row in due(client, admin_headers, kind="service")] == ["service"]
    assert len(due(client, admin_headers, within_days=365)) == 4  # now the pump too

    summary = client.get(f"{API}/maintenance/summary", headers=admin_headers).json()
    assert summary == {"overdue": 1, "due_30": 1, "due_90": 2, "open_repairs": 0}


def test_staff_see_only_their_departments_maintenance(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    med: Category,
    icu: Department,
    department: Department,
) -> None:
    register(
        client, admin_headers, med, icu, name="Theirs", custom={"next_calibration_due": day(-1)}
    )
    register(client, admin_headers, med, department, name="Ours",
             custom={"next_calibration_due": day(-2)})  # fmt: skip
    assert [row["item"]["name"] for row in due(client, staff_headers)] == ["Ours"]
    assert due(client, staff_headers, department_id=icu.id)[0]["item"]["name"] == "Ours"
    assert len(due(client, admin_headers)) == 2
    assert len(due(client, admin_headers, department_id=icu.id)) == 1
    summary = client.get(f"{API}/maintenance/summary", headers=staff_headers).json()
    assert summary["overdue"] == 1
    assert client.get(f"{API}/maintenance").status_code == 401


def test_recording_the_work_takes_the_item_off_the_overdue_list(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    med: Category,
    hvac: Category,
    department: Department,
    icu: Department,
) -> None:
    field = med.fields[0].__class__(
        category_id=med.id, key="last_calibration_date", label="Last calibration date",
        field_type="date", display_order=9,
    )  # fmt: skip
    db.add(field)
    db.commit()
    db.refresh(med)  # the test shares one session with the API: reload the field list
    item = register(client, admin_headers, med, department, name="Monitor",
                    custom={"next_calibration_due": day(-12)})  # fmt: skip
    url = f"{API}/items/{item['id']}/maintenance"

    for bad in (
        {"kind": "calibration", "done_on": day(2), "next_due": day(300)},  # done in the future
        {"kind": "calibration", "done_on": day(0), "next_due": day(-3)},  # next before done
    ):
        assert client.post(url, json=bad, headers=staff_headers).status_code == 422
    assert due(client, staff_headers, overdue_only=True) != []

    done = client.post(
        url, json={"kind": "calibration", "done_on": day(0), "next_due": day(365)},
        headers=staff_headers,
    )  # fmt: skip
    assert done.status_code == 200, done.text
    assert done.json() is None  # a year away: not on the 90-day list any more
    assert due(client, staff_headers) == []
    saved = client.get(f"{API}/items/{item['id']}", headers=staff_headers).json()["custom_fields"]
    assert saved["next_calibration_due"] == day(365) and saved["last_calibration_date"] == day(0)

    # The change is in the activity log, against the person who recorded it.
    log = client.get(f"{API}/audit-log", params={"item_id": item["id"]}, headers=admin_headers)
    assert "custom fields" in log.json()["items"][0]["summary"]

    # A kind the category does not track, and another department's item.
    chiller = register(client, admin_headers, hvac, department, name="Chiller")
    wrong = {"kind": "calibration", "done_on": day(0), "next_due": day(90)}
    refused = client.post(
        f"{API}/items/{chiller['id']}/maintenance", json=wrong, headers=staff_headers
    )
    assert refused.status_code == 409
    theirs = register(client, admin_headers, med, icu, custom={"next_calibration_due": day(-1)})
    assert (
        client.post(
            f"{API}/items/{theirs['id']}/maintenance", json=wrong, headers=staff_headers
        ).status_code
        == 404
    )


def test_recording_work_checks_that_item_only_not_the_whole_inventory(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    monkeypatch,
) -> None:
    from app.models import Alert
    from app.models.enums import AlertStatus
    from app.services import alerts as alert_service

    item = register(client, admin_headers, med, department, name="Monitor",
                    custom={"next_calibration_due": day(-12)})  # fmt: skip
    other = register(client, admin_headers, med, department, name="Pump",
                     custom={"next_calibration_due": day(-3)})  # fmt: skip
    # Calibration alerts from before 2026-12-02 (they are no longer raised).
    from datetime import date as _date

    from app.models.enums import AlertType

    for owner, days in ((item, -12), (other, -3)):
        db.add(Alert(item_id=owner["id"], alert_type=AlertType.CALIBRATION_DUE,
                     due_date=_date.fromisoformat(day(days))))  # fmt: skip
    db.commit()

    def whole_check(*args: object, **kwargs: object) -> None:
        raise AssertionError("the whole daily check ran for one item")

    monkeypatch.setattr(alert_service, "check", whole_check)
    done = client.post(
        f"{API}/items/{item['id']}/maintenance",
        json={"kind": "calibration", "done_on": day(0), "next_due": day(10)},
        headers=admin_headers,
    )
    assert done.status_code == 200, done.text
    # The new date is 10 days off: on the list. Calibration raises no alert any
    # more; this item's old one is closed, the other item's is left to the daily check.
    assert done.json()["days_left"] == 10 and done.json()["item"]["id"] == item["id"]

    db.expire_all()
    mine = {
        (a.due_date.isoformat(), a.status)
        for a in db.query(Alert).filter(Alert.item_id == item["id"])
    }
    assert mine == {(day(-12), AlertStatus.DISMISSED)}
    theirs = [a.status for a in db.query(Alert).filter(Alert.item_id == other["id"])]
    assert theirs == [AlertStatus.OPEN]

    # Recorded again with the same date: nothing new, nothing twice.
    again = client.post(
        f"{API}/items/{item['id']}/maintenance",
        json={"kind": "calibration", "done_on": day(0), "next_due": day(10)},
        headers=admin_headers,
    )
    assert again.status_code == 200
    assert db.query(Alert).filter(Alert.item_id == item["id"]).count() == 1
    # Far enough away, it leaves the list (null) and raises nothing.
    far = client.post(
        f"{API}/items/{item['id']}/maintenance",
        json={"kind": "calibration", "done_on": day(0), "next_due": day(300)},
        headers=admin_headers,
    )
    assert far.status_code == 200 and far.json() is None


def test_the_list_is_paged_before_items_are_loaded_and_the_badge_loads_none(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    monkeypatch,
) -> None:
    from app.services import maintenance

    for n in range(5):
        register(client, admin_headers, med, department, name=f"Monitor {n}",
                 custom={"next_calibration_due": day(-10 + n)})  # fmt: skip
    page = client.get(
        f"{API}/maintenance", params={"limit": 2, "offset": 1}, headers=admin_headers
    ).json()
    assert page["total"] == 5 and page["limit"] == 2 and page["offset"] == 1
    assert [row["item"]["name"] for row in page["items"]] == ["Monitor 1", "Monitor 2"]

    loaded: list[int] = []
    real = maintenance._entry
    monkeypatch.setattr(
        maintenance, "_entry", lambda item, *rest: loaded.append(item.id) or real(item, *rest)
    )
    client.get(f"{API}/maintenance", params={"limit": 2}, headers=admin_headers)
    assert len(loaded) == 2  # only the page
    loaded.clear()
    summary = client.get(f"{API}/maintenance/summary", headers=admin_headers).json()
    assert summary == {"overdue": 5, "due_30": 0, "due_90": 0, "open_repairs": 0} and loaded == []


def test_a_locked_item_still_takes_maintenance_and_repairs_but_not_photos(
    client: TestClient,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    med: Category,
    department: Department,
) -> None:
    """The owner, 2026-11-24: staff and managers may still record maintenance
    and repairs on a locked item, but may not change its photos or fields."""
    from tests.test_items import jpeg_bytes

    item = register(client, admin_headers, med, department, name="Monitor",
                    custom={"next_calibration_due": day(-5)})  # fmt: skip
    url = f"{API}/items/{item['id']}"
    assert client.post(f"{url}/lock", headers=admin_headers).status_code == 200

    def add_photo(headers: dict):
        return client.post(
            f"{API}/photos",
            data={"item_id": str(item["id"])},
            files={"files": ("a.jpg", jpeg_bytes(), "image/jpeg")},
            headers=headers,
        )

    for headers in (staff_headers, manager_headers):
        refused = add_photo(headers)
        assert refused.status_code == 403 and "locked" in refused.json()["detail"]
        assert client.patch(url, json={"name": "Renamed"}, headers=headers).status_code == 403
        done = client.post(
            f"{url}/maintenance",
            json={"kind": "calibration", "done_on": day(0), "next_due": day(365)},
            headers=headers,
        )
        assert done.status_code == 200, done.text
        repair = client.post(
            f"{url}/repairs",
            json={"repair_date": day(0), "issue": "Battery", "set_under_repair": False},
            headers=headers,
        )
        assert repair.status_code == 201, repair.text

    # Administrators change photos of a locked item; staff may not remove one.
    photo = add_photo(admin_headers)
    assert photo.status_code == 201
    photo_id = photo.json()[0]["id"]
    assert client.delete(f"{API}/photos/{photo_id}", headers=staff_headers).status_code == 403
    # Unlocked again (administrators only), staff may photograph it.
    assert client.post(f"{url}/unlock", headers=staff_headers).status_code == 403
    assert client.post(f"{url}/unlock", headers=admin_headers).status_code == 200
    assert add_photo(staff_headers).status_code == 201


def test_repairs_are_part_of_maintenance(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    med: Category,
    icu: Department,
    department: Department,
) -> None:
    ours = register(client, admin_headers, med, department, name="Ours")
    theirs = register(client, admin_headers, med, icu, name="Theirs")
    url = f"{API}/maintenance/repairs"

    def log(item: dict, days_ago: int, issue: str) -> dict:
        response = client.post(
            f"{API}/items/{item['id']}/repairs",
            json={"repair_date": day(-days_ago), "issue": issue, "set_under_repair": True},
            headers=admin_headers,
        )
        assert response.status_code == 201, response.text
        return response.json()

    newer = log(ours, 2, "Fan noisy")
    older = log(ours, 9, "Not cooling")
    log(theirs, 5, "Screen dead")

    page = client.get(url, headers=admin_headers).json()
    assert page["total"] == 3
    assert [row["issue"] for row in page["items"]] == ["Not cooling", "Screen dead", "Fan noisy"]
    first = page["items"][0]
    assert first["item"]["name"] == "Ours" and first["days_open"] == 9 and first["is_open"]

    # Staff: their own department only; a closed repair leaves the open list.
    assert [r["issue"] for r in client.get(url, headers=staff_headers).json()["items"]] == [
        "Not cooling",
        "Fan noisy",
    ]
    closed = client.post(f"{API}/repairs/{older['id']}/close", json={}, headers=admin_headers)
    assert closed.status_code == 200, closed.text
    still_open = client.get(url, headers=staff_headers).json()["items"]
    assert [row["id"] for row in still_open] == [newer["id"]]
    done = client.get(url, params={"state": "closed"}, headers=staff_headers).json()["items"]
    assert [row["id"] for row in done] == [older["id"]] and not done[0]["is_open"]
    summary = client.get(f"{API}/maintenance/summary", headers=admin_headers).json()
    assert summary["open_repairs"] == 2
    assert client.get(url).status_code == 401
