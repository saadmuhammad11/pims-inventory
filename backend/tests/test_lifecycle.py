"""Repairs, status rules, transfers, approvals, timelines, replacement flag."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.models import Category, ChangeRequest, Department, Location, RepairLog, User
from app.models.enums import Role
from tests.conftest import auth_headers, make_user
from tests.test_items import create, jpeg_bytes

API = "/api/v1"
TODAY = clock.today()  # the hospital's day, as the code under test uses


@pytest.fixture
def category(db: Session) -> Category:
    category = Category(name="Medical Equipment", code="MED")
    db.add(category)
    db.commit()
    return category


@pytest.fixture
def icu(db: Session) -> Department:
    icu = Department(name="ICU", code="ICU")
    db.add(icu)
    db.flush()
    db.add(Location(department_id=icu.id, block="B", floor="1", room="Bay 2"))
    db.commit()
    return icu


@pytest.fixture
def item(
    client: TestClient, staff_headers: dict, category: Category, department: Department
) -> dict:
    return create(
        client,
        staff_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Ventilator"},
    )


def get_item(client: TestClient, headers: dict, item: dict) -> dict:
    response = client.get(f"{API}/items/{item['id']}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def post(client: TestClient, headers: dict, path: str, body: dict | None = None, expect: int = 200):
    response = client.post(f"{API}{path}", json=body or {}, headers=headers)
    assert response.status_code == expect, response.text
    return response.json() if response.content else None


def change_status(client, headers, item, status: str, reason="Because it is needed", expect=200):
    return post(
        client,
        headers,
        f"/items/{item['id']}/status-changes",
        {"status": status, "reason": reason},
        expect,
    )


def transfer(client, headers, item, department: Department, location_id=None, expect=200):
    return post(
        client,
        headers,
        f"/items/{item['id']}/transfers",
        {
            "to_department_id": department.id,
            "to_location_id": location_id,
            "reason": "Ward reorganisation",
        },
        expect,
    )


def log_repair(client, headers, item, expect=201, **body: Any) -> dict:
    return post(
        client,
        headers,
        f"/items/{item['id']}/repairs",
        {"repair_date": str(TODAY), "issue": "Screen flickers", **body},
        expect,
    )


def timeline(client: TestClient, headers: dict, item: dict, name: str) -> list[dict]:
    response = client.get(f"{API}/items/{item['id']}/{name}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- repairs --------------------------------------------------------------------------


def test_repair_count_and_total_cost_are_derived_from_the_log(
    client: TestClient, staff: User, staff_headers: dict, item: dict
) -> None:
    log_repair(client, staff_headers, item, cost="1500.50", technician="Biomed Ltd", completed=True)
    log_repair(client, staff_headers, item, cost="499.50", completed=True)
    log_repair(client, staff_headers, item)  # no cost yet, still open

    detail = get_item(client, staff_headers, item)
    assert detail["repair_count"] == 3
    assert detail["open_repair_count"] == 1
    assert detail["total_repair_cost"] == "2000.00"
    assert detail["status"] == "in_use"  # logging alone does not change status

    repairs = timeline(client, staff_headers, item, "repairs")
    assert [r["is_open"] for r in repairs] == [True, False, False]  # newest first
    assert repairs[2]["technician"] == "Biomed Ltd"
    assert repairs[2]["logged_by"]["id"] == staff.id and repairs[2]["closed_by"]["id"] == staff.id


def test_repair_can_move_item_to_under_repair_and_closing_moves_it_back(
    client: TestClient, staff_headers: dict, item: dict
) -> None:
    change_status(client, staff_headers, item, "in_store")
    repair = log_repair(
        client,
        staff_headers,
        item,
        set_under_repair=True,
        repair_date=str(TODAY - timedelta(days=4)),
    )
    assert get_item(client, staff_headers, item)["status"] == "under_repair"

    closed = post(
        client,
        staff_headers,
        f"/repairs/{repair['id']}/close",
        {"action_taken": "Replaced panel", "cost": 12000},
    )
    assert closed["is_open"] is False and closed["action_taken"] == "Replaced panel"
    assert closed["cost"] == "12000.00"
    assert closed["downtime_days"] == 4  # defaulted from the repair date

    # Back to where it was before the repair - in store, not in use.
    assert get_item(client, staff_headers, item)["status"] == "in_store"
    history = timeline(client, staff_headers, item, "status-history")
    assert [(h["old_status"], h["new_status"], h["reason"]) for h in history[:2]] == [
        ("under_repair", "in_store", "Repair completed"),
        ("in_store", "under_repair", "Repair logged: Screen flickers"),
    ]
    post(client, staff_headers, f"/repairs/{repair['id']}/close", expect=409)  # already closed


def test_item_stays_under_repair_while_another_repair_is_open(
    client: TestClient, staff_headers: dict, item: dict
) -> None:
    first = log_repair(client, staff_headers, item, set_under_repair=True)
    second = log_repair(client, staff_headers, item, issue="Battery fault")

    post(client, staff_headers, f"/repairs/{first['id']}/close")
    assert get_item(client, staff_headers, item)["status"] == "under_repair"
    post(client, staff_headers, f"/repairs/{second['id']}/close")
    # The second repair did not itself put the item under repair, so closing it
    # leaves the status for a person to decide.
    assert get_item(client, staff_headers, item)["status"] == "under_repair"


def test_repair_validation_and_deletion(
    client: TestClient, db: Session, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    for bad in ({"cost": -5}, {"downtime_days": -1}, {"issue": " "}, {"repair_date": "soon"}):
        log_repair(client, staff_headers, item, expect=422, **bad)

    repair = log_repair(client, staff_headers, item, cost=100, completed=True)
    url = f"{API}/repairs/{repair['id']}"
    assert client.delete(url, headers=staff_headers).status_code == 403
    assert client.delete(url, headers=admin_headers).status_code == 204

    assert get_item(client, staff_headers, item)["repair_count"] == 0
    assert get_item(client, staff_headers, item)["total_repair_cost"] == "0.00"
    assert db.get(RepairLog, repair["id"]) is not None  # soft delete: the row is kept


# --- status changes ---------------------------------------------------------------------


def test_staff_move_between_open_statuses_immediately_with_a_reason(
    client: TestClient, staff: User, staff_headers: dict, item: dict
) -> None:
    result = change_status(client, staff_headers, item, "in_store", "Ward closed for renovation")
    assert result["status"] == "approved"
    assert get_item(client, staff_headers, item)["status"] == "in_store"

    newest = timeline(client, staff_headers, item, "status-history")[0]
    assert (newest["old_status"], newest["new_status"]) == ("in_use", "in_store")
    assert newest["reason"] == "Ward closed for renovation"
    assert newest["changed_by"]["id"] == staff.id and newest["requested_by"] is None

    change_status(client, staff_headers, item, "under_repair")
    change_status(client, staff_headers, item, "in_use")
    assert get_item(client, staff_headers, item)["status"] == "in_use"


def test_status_change_needs_a_reason_and_an_actual_change(
    client: TestClient, staff_headers: dict, item: dict
) -> None:
    for reason in ("", "  ", None):
        change_status(client, staff_headers, item, "in_store", reason, expect=422)
    change_status(client, staff_headers, item, "in_use", expect=409)  # already in use
    change_status(client, staff_headers, item, "scrapped", expect=422)


@pytest.mark.parametrize("target", ["condemned", "disposed"])
def test_condemn_and_dispose_by_staff_wait_for_admin_approval(
    client: TestClient,
    staff: User,
    admin: User,
    staff_headers: dict,
    admin_headers: dict,
    item: dict,
    target: str,
) -> None:
    request = change_status(client, staff_headers, item, target, "Beyond economic repair")
    assert request["status"] == "pending"
    assert (request["from_status"], request["target_status"]) == ("in_use", target)

    detail = get_item(client, staff_headers, item)
    assert detail["status"] == "in_use"  # nothing has changed yet
    assert [r["id"] for r in detail["pending_requests"]] == [request["id"]]

    # A second request for the same item is refused while one is pending.
    change_status(client, staff_headers, item, target, expect=409)
    # Staff cannot approve, not even their own request.
    post(client, staff_headers, f"/change-requests/{request['id']}/approve", expect=403)

    approved = post(
        client,
        admin_headers,
        f"/change-requests/{request['id']}/approve",
        {"remarks": "Board approved"},
    )
    assert approved["status"] == "approved"
    assert approved["decided_by"]["id"] == admin.id
    assert approved["decision_remarks"] == "Board approved"

    detail = get_item(client, admin_headers, item)
    assert detail["status"] == target and detail["pending_requests"] == []
    newest = timeline(client, admin_headers, item, "status-history")[0]
    assert newest["new_status"] == target and newest["reason"] == "Beyond economic repair"
    assert newest["changed_by"]["id"] == admin.id
    assert newest["requested_by"]["id"] == staff.id

    post(client, admin_headers, f"/change-requests/{request['id']}/approve", expect=409)


def test_rejection_needs_remarks_and_leaves_the_item_alone(
    client: TestClient, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    request = change_status(client, staff_headers, item, "condemned")
    url = f"/change-requests/{request['id']}/reject"

    post(client, admin_headers, url, expect=422)
    post(client, admin_headers, url, {"remarks": "  "}, expect=422)
    post(client, staff_headers, url, {"remarks": "no"}, expect=403)
    rejected = post(client, admin_headers, url, {"remarks": "Still under warranty - repair it"})

    assert rejected["status"] == "rejected"
    assert rejected["decision_remarks"] == "Still under warranty - repair it"
    detail = get_item(client, staff_headers, item)
    assert detail["status"] == "in_use" and detail["pending_requests"] == []
    assert len(timeline(client, staff_headers, item, "status-history")) == 1  # only registration
    # After a rejection a new request can be made.
    assert change_status(client, staff_headers, item, "condemned")["status"] == "pending"


def test_admin_condemns_directly_and_only_admin_brings_an_item_back(
    client: TestClient, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    assert change_status(client, admin_headers, item, "condemned")["status"] == "approved"
    assert get_item(client, staff_headers, item)["status"] == "condemned"

    # Leaving "condemned" is restricted too.
    back = change_status(client, staff_headers, item, "in_use", "Repaired after all")
    assert back["status"] == "pending"
    assert get_item(client, staff_headers, item)["status"] == "condemned"
    post(client, admin_headers, f"/change-requests/{back['id']}/approve")
    assert get_item(client, staff_headers, item)["status"] == "in_use"


def test_requester_can_cancel_a_pending_request(
    client: TestClient, db: Session, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    request = change_status(client, staff_headers, item, "disposed")
    url = f"/change-requests/{request['id']}/cancel"

    other = auth_headers(client, make_user(db, "otherstaff", Role.STAFF))
    post(client, other, url, expect=404)  # other staff cannot even see it
    post(client, admin_headers, url, expect=403)  # admins decide, they do not cancel
    assert post(client, staff_headers, url)["status"] == "cancelled"
    post(client, staff_headers, url, expect=409)
    post(client, admin_headers, f"/change-requests/{request['id']}/approve", expect=409)
    assert get_item(client, staff_headers, item)["status"] == "in_use"


def test_disposed_items_are_read_only_for_everyone(
    client: TestClient, staff_headers: dict, admin_headers: dict, item: dict, icu: Department
) -> None:
    pending_transfer = transfer(client, staff_headers, item, icu)
    assert pending_transfer["status"] == "pending"
    change_status(client, admin_headers, item, "disposed", "Sold as scrap, lot 14")

    detail = get_item(client, admin_headers, item)
    assert detail["status"] == "disposed" and detail["can_edit"] is False
    # The outstanding transfer request was closed off automatically.
    assert detail["pending_requests"] == []
    requests = client.get(
        f"{API}/change-requests", params={"item_id": item["id"]}, headers=admin_headers
    ).json()["items"]
    assert {r["id"]: r["status"] for r in requests}[pending_transfer["id"]] == "cancelled"

    url = f"{API}/items/{item['id']}"
    for headers in (staff_headers, admin_headers):
        assert client.patch(url, json={"notes": "x"}, headers=headers).status_code == 409
        change_status(client, headers, item, "in_use", expect=409)
        transfer(client, headers, item, icu, expect=409)
        log_repair(client, headers, item, expect=409)
        photo = client.post(
            f"{API}/photos",
            files=[("files", ("p.jpg", jpeg_bytes(), "image/jpeg"))],
            data={"item_id": item["id"]},
            headers=headers,
        )
        assert photo.status_code == 409
    assert client.delete(url, headers=admin_headers).status_code == 409
    assert client.post(f"{url}/lock", headers=admin_headers).status_code == 409
    post(client, admin_headers, f"/change-requests/{pending_transfer['id']}/approve", expect=409)

    # Still fully readable.
    assert get_item(client, staff_headers, item)["asset_id"] == item["asset_id"]
    assert timeline(client, staff_headers, item, "status-history")[0]["new_status"] == "disposed"


def test_open_repair_cannot_be_closed_once_the_item_is_disposed(
    client: TestClient, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    repair = log_repair(client, staff_headers, item)
    change_status(client, admin_headers, item, "disposed")
    post(client, staff_headers, f"/repairs/{repair['id']}/close", expect=409)
    # Disposal closed it: otherwise it would stay open for ever, counting as downtime.
    [closed] = timeline(client, staff_headers, item, "repairs")
    assert closed["is_open"] is False
    assert get_item(client, staff_headers, item)["open_repair_count"] == 0


# --- transfers -----------------------------------------------------------------------------


def test_staff_transfer_waits_for_approval_then_moves_the_item(
    client: TestClient,
    db: Session,
    staff: User,
    admin: User,
    staff_headers: dict,
    admin_headers: dict,
    item: dict,
    department: Department,
    icu: Department,
) -> None:
    bay = db.scalar(select(Location).where(Location.department_id == icu.id))
    request = transfer(client, staff_headers, item, icu, bay.id)
    assert request["status"] == "pending" and request["request_type"] == "transfer"
    assert request["from_department"]["id"] == department.id
    assert request["to_department"]["id"] == icu.id and request["to_location"]["room"] == "Bay 2"

    before = get_item(client, staff_headers, item)
    assert before["department"]["id"] == department.id  # not moved yet
    assert timeline(client, staff_headers, item, "transfers") == []

    post(client, admin_headers, f"/change-requests/{request['id']}/approve")

    # It now belongs to ICU, so Radiology's staff can no longer see it.
    assert client.get(f"{API}/items/{item['id']}", headers=staff_headers).status_code == 404
    after = get_item(client, admin_headers, item)
    assert after["department"]["id"] == icu.id and after["location"]["id"] == bay.id
    moves = timeline(client, admin_headers, item, "transfers")
    assert len(moves) == 1
    assert moves[0]["from_department"]["id"] == department.id
    assert moves[0]["to_department"]["id"] == icu.id and moves[0]["to_location"]["id"] == bay.id
    assert moves[0]["reason"] == "Ward reorganisation"
    assert moves[0]["transferred_by"]["id"] == admin.id
    assert moves[0]["requested_by"]["id"] == staff.id


def test_rejected_transfer_does_not_move_the_item(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    item: dict,
    department: Department,
    icu: Department,
) -> None:
    request = transfer(client, staff_headers, item, icu)
    post(
        client,
        admin_headers,
        f"/change-requests/{request['id']}/reject",
        {"remarks": "Needed here"},
    )
    assert get_item(client, staff_headers, item)["department"]["id"] == department.id
    assert timeline(client, staff_headers, item, "transfers") == []


def test_transfer_approval_can_be_switched_off(
    client: TestClient,
    staff: User,
    staff_headers: dict,
    admin_headers: dict,
    item: dict,
    icu: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "transfer_approval_required", False)

    result = transfer(client, staff_headers, item, icu)

    assert result["status"] == "approved"
    assert get_item(client, admin_headers, item)["department"]["id"] == icu.id
    move = timeline(client, admin_headers, item, "transfers")[0]
    assert move["transferred_by"]["id"] == staff.id and move["requested_by"] is None


def test_admin_transfers_immediately_and_invalid_transfers_are_refused(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    item: dict,
    department: Department,
    icu: Department,
) -> None:
    assert transfer(client, admin_headers, item, icu)["status"] == "approved"
    assert get_item(client, admin_headers, item)["department"]["id"] == icu.id

    transfer(client, admin_headers, item, icu, expect=409)  # already there
    bad = client.post(
        f"{API}/items/{item['id']}/transfers",
        json={"to_department_id": 999999, "to_location_id": 999999, "reason": "Moving it"},
        headers=admin_headers,
    )
    assert bad.status_code == 422
    assert {e["loc"][-1] for e in bad.json()["detail"]} == {"to_department_id", "to_location_id"}
    no_reason = client.post(
        f"{API}/items/{item['id']}/transfers",
        json={"to_department_id": department.id},
        headers=admin_headers,
    )
    assert no_reason.status_code == 422


def test_item_can_change_while_request_is_pending_and_approval_still_works(
    client: TestClient, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    request = change_status(client, staff_headers, item, "condemned")
    change_status(client, staff_headers, item, "in_store")  # a different, allowed move
    post(client, admin_headers, f"/change-requests/{request['id']}/approve")
    newest = timeline(client, staff_headers, item, "status-history")[0]
    assert (newest["old_status"], newest["new_status"]) == ("in_store", "condemned")


# --- approvals queue --------------------------------------------------------------------------


def test_approvals_queue_shows_admin_everything_and_staff_only_their_own(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
) -> None:
    payload = {"category_id": category.id, "department_id": department.id, "name": "Item"}
    colleague = make_user(db, "otherstaff", Role.STAFF, department_id=department.id)
    other_headers = auth_headers(client, colleague)
    first = create(client, staff_headers, payload)
    second = create(client, other_headers, payload)

    condemn = change_status(client, staff_headers, first, "condemned")
    move = transfer(client, other_headers, second, icu)
    change_status(client, staff_headers, second, "in_store")  # applied at once: not in the queue

    def queue(headers: dict, **params: Any) -> list[int]:
        response = client.get(
            f"{API}/change-requests", params={"status": "pending", **params}, headers=headers
        )
        assert response.status_code == 200
        return [r["id"] for r in response.json()["items"]]

    assert queue(admin_headers) == [condemn["id"], move["id"]]  # oldest first
    assert queue(admin_headers, request_type="transfer") == [move["id"]]
    assert queue(admin_headers, item_id=first["id"]) == [condemn["id"]]
    assert queue(staff_headers) == [condemn["id"]]
    assert queue(other_headers) == [move["id"]]

    everything = client.get(f"{API}/change-requests", headers=admin_headers).json()
    assert everything["total"] == 3
    row = everything["items"][-1]
    assert row["item"] == {"id": first["id"], "asset_id": first["asset_id"], "name": "Item"}

    assert client.get(f"{API}/change-requests").status_code == 401


def test_only_one_pending_request_per_item_and_type_at_database_level(
    db: Session, staff: User, item: dict
) -> None:
    from sqlalchemy.exc import IntegrityError

    def pending() -> ChangeRequest:
        return ChangeRequest(
            item_id=item["id"],
            request_type="transfer",
            reason="x",
            requested_by_id=staff.id,
            status="pending",
        )

    db.add(pending())
    db.commit()
    db.add(pending())
    with pytest.raises(IntegrityError, match="uq_change_requests_one_pending"):
        db.commit()


# --- audit timeline ------------------------------------------------------------------------------


def test_audit_timeline_lists_changes_and_is_admin_only(
    client: TestClient, staff: User, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    client.patch(f"{API}/items/{item['id']}", json={"model": "C3"}, headers=staff_headers)
    change_status(client, staff_headers, item, "in_store")

    assert client.get(f"{API}/items/{item['id']}/audit", headers=staff_headers).status_code == 403

    entries = timeline(client, admin_headers, item, "audit")
    assert [e["action"] for e in entries] == ["update", "update", "create"]  # newest first
    assert entries[0]["changes"] == [{"field": "status", "before": "in_use", "after": "in_store"}]
    assert entries[1]["changes"] == [{"field": "model", "before": None, "after": "C3"}]
    assert entries[1]["user"] == {"id": staff.id, "full_name": staff.full_name}
    created_fields = {c["field"] for c in entries[2]["changes"]}
    assert "asset_id" in created_fields and "created_at" not in created_fields


# --- replacement candidates -----------------------------------------------------------------------


def test_items_with_frequent_recent_repairs_are_flagged(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    item: dict,
    category: Category,
    department: Department,
) -> None:
    healthy = create(
        client,
        staff_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Healthy"},
    )
    old = str(TODAY - timedelta(days=400))
    log_repair(client, staff_headers, item, completed=True, repair_date=old)  # outside 12 months
    log_repair(client, staff_headers, item, completed=True)
    log_repair(client, staff_headers, item, completed=True)

    detail = get_item(client, staff_headers, item)
    assert detail["repair_count"] == 3 and detail["recent_repair_count"] == 2
    assert detail["is_replacement_candidate"] is False

    third = log_repair(
        client, staff_headers, item, completed=True, repair_date=str(TODAY - timedelta(days=300))
    )
    detail = get_item(client, staff_headers, item)
    assert detail["recent_repair_count"] == 3 and detail["is_replacement_candidate"] is True

    def listed(**params: Any) -> dict[str, bool]:
        response = client.get(f"{API}/items", params=params, headers=staff_headers)
        return {i["name"]: i["is_replacement_candidate"] for i in response.json()["items"]}

    assert listed() == {"Healthy": False, "Ventilator": True}
    assert listed(replacement_candidate=True) == {"Ventilator": True}
    assert listed(replacement_candidate=False) == {"Healthy": False}
    assert healthy["is_replacement_candidate"] is False

    # A removed repair entry no longer counts.
    client.delete(f"{API}/repairs/{third['id']}", headers=admin_headers)
    assert get_item(client, staff_headers, item)["is_replacement_candidate"] is False


def test_replacement_threshold_is_configurable_and_ignores_condemned_items(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    item: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_repair(client, staff_headers, item, completed=True)
    assert get_item(client, staff_headers, item)["is_replacement_candidate"] is False

    monkeypatch.setattr(get_settings(), "replacement_repair_threshold", 1)
    assert get_item(client, staff_headers, item)["is_replacement_candidate"] is True

    monkeypatch.setattr(get_settings(), "replacement_repair_window_months", 1)
    log_repair(
        client, staff_headers, item, completed=True, repair_date=str(TODAY - timedelta(days=45))
    )
    assert get_item(client, staff_headers, item)["recent_repair_count"] == 1

    change_status(client, admin_headers, item, "condemned")
    assert get_item(client, staff_headers, item)["is_replacement_candidate"] is False
    listed = client.get(
        f"{API}/items", params={"replacement_candidate": True}, headers=staff_headers
    ).json()
    assert listed["total"] == 0


def test_lifecycle_actions_need_a_signed_in_user_with_the_right_role(
    client: TestClient, admin_headers: dict, item: dict, department: Department
) -> None:
    item_url = f"{API}/items/{item['id']}"
    for path, body in [
        ("/repairs", {"repair_date": str(TODAY), "issue": "Broken"}),
        ("/status-changes", {"status": "in_store", "reason": "Because"}),
        ("/transfers", {"to_department_id": department.id, "reason": "Because"}),
    ]:
        assert client.post(item_url + path, json=body).status_code == 401
    for name in ("repairs", "transfers", "status-history", "audit"):
        assert client.get(f"{item_url}/{name}").status_code == 401
    assert client.get(f"{API}/items/999999/repairs", headers=admin_headers).status_code == 404


# --- audit fixes: removing a repair --------------------------------------------------------


def test_removing_the_open_repair_brings_the_item_back(
    client: TestClient, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    change_status(client, staff_headers, item, "in_store")
    repair = log_repair(client, staff_headers, item, set_under_repair=True)
    assert get_item(client, staff_headers, item)["status"] == "under_repair"

    gone = client.delete(f"{API}/repairs/{repair['id']}", headers=admin_headers)
    assert gone.status_code == 204, gone.text
    assert get_item(client, staff_headers, item)["status"] == "in_store"
    history = timeline(client, staff_headers, item, "status-history")
    assert "Repair entry removed" in [entry["reason"] for entry in history]


def test_a_disposed_items_repairs_cannot_be_removed(
    client: TestClient, staff_headers: dict, admin_headers: dict, item: dict
) -> None:
    repair = log_repair(client, staff_headers, item, completed=True)
    change_status(client, admin_headers, item, "disposed")
    refused = client.delete(f"{API}/repairs/{repair['id']}", headers=admin_headers)
    assert refused.status_code == 409, refused.text
    assert get_item(client, admin_headers, item)["repair_count"] == 1


def test_change_request_list_costs_the_same_however_long_it_is(
    client: TestClient, db: Session, staff_headers: dict, admin_headers: dict, item: dict, icu
) -> None:
    from sqlalchemy import event

    for target in ("in_store", "in_use", "in_store", "in_use"):
        change_status(client, staff_headers, item, target)
    transfer(client, admin_headers, item, icu)

    statements: list[str] = []
    listen = lambda conn, cursor, statement, *rest: statements.append(statement)  # noqa: E731
    engine = db.get_bind().engine
    event.listen(engine, "before_cursor_execute", listen)
    try:
        page = client.get(f"{API}/change-requests", headers=admin_headers).json()
    finally:
        event.remove(engine, "before_cursor_execute", listen)
    assert page["total"] == 5
    # One query per relationship for the page, not several per row.
    assert len(statements) < 20, len(statements)


def test_a_repair_records_the_vendor_and_its_turnaround(
    client: TestClient, staff_headers: dict, item: dict, icu: Department, admin_headers: dict
) -> None:
    today = clock.today()
    logged = post(
        client, staff_headers, f"/items/{item['id']}/repairs",
        {"repair_date": str(today - timedelta(days=10)), "issue": "Tube failure",
         "vendor": "Siemens", "vendor_called_on": str(today - timedelta(days=9))},
        expect=201,
    )  # fmt: skip
    assert (logged["vendor"], logged["vendor_called_on"]) == (
        "Siemens",
        str(today - timedelta(days=9)),
    )
    url = f"{API}/repairs/{logged['id']}"
    # The vendor comes while the repair is still open.
    came = client.patch(
        url, json={"vendor_attended_on": str(today - timedelta(days=4))}, headers=staff_headers
    )
    assert came.status_code == 200, came.text
    assert came.json()["vendor_attended_on"] == str(today - timedelta(days=4))
    assert came.json()["is_open"] is True and came.json()["vendor"] == "Siemens"
    # Came before it was called, or in the future: refused.
    for bad in (
        {"vendor_attended_on": str(today - timedelta(days=20))},
        {"vendor_called_on": str(today + timedelta(days=1))},
    ):
        assert client.patch(url, json=bad, headers=staff_headers).status_code == 422
    assert client.patch(url, json={"technician": "x"}, headers=staff_headers).status_code == 422
    # Another department cannot see it.
    other = client.post(f"{API}/items/{item['id']}/transfers", headers=admin_headers,
                        json={"to_department_id": icu.id, "reason": "Moved to ICU"})  # fmt: skip
    assert other.status_code == 200
    assert client.patch(url, json={"vendor": "X"}, headers=staff_headers).status_code == 404


def test_a_category_carries_its_planning_details(
    client: TestClient, admin_headers: dict, staff_headers: dict
) -> None:
    created = client.post(
        f"{API}/categories",
        json={"name": "CT Scanners", "code": "CT", "is_critical": True,
              "useful_life_years": 10, "replacement_cost": "250000000.00"},
        headers=admin_headers,
    )  # fmt: skip
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["is_critical"] is True and body["useful_life_years"] == 10
    assert body["replacement_cost"] == "250000000.00"
    url = f"{API}/categories/{body['id']}"
    cleared = client.patch(url, json={"replacement_cost": None}, headers=admin_headers).json()
    assert cleared["replacement_cost"] is None and cleared["is_critical"] is True
    for bad in ({"useful_life_years": 0}, {"useful_life_years": 99}, {"replacement_cost": "-1"},
                {"is_critical": None}):  # fmt: skip
        assert client.patch(url, json=bad, headers=admin_headers).status_code in (400, 422), bad
    assert client.patch(url, json={"is_critical": False}, headers=staff_headers).status_code == 403
