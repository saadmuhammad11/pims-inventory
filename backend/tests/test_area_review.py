"""Area checks, stage 5: the review queue, decisions, issues and their
lifecycle, the "after" photo, overdue notifications and the accuracy report."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.models import (
    AreaCheckFlag,
    AreaIssue,
    AuditLog,
    Category,
    Department,
    Item,
    Location,
    Notification,
    RepairLog,
    User,
)
from app.models.enums import (
    AnalysisStatus,
    AreaType,
    FlagDecision,
    IssueStatus,
    ItemStatus,
    PushChannelName,
    Role,
)
from app.services import area_analysis, area_checks, area_schedule
from app.storage.local import LocalStorage
from tests.conftest import auth_headers, make_user
from tests.test_area_analysis import FakeVision, answer, make_submission, ward_answer
from tests.test_area_capture import scene, upload

API = "/api/v1"
BASE = f"{API}/area-checks"


@pytest.fixture
def ward(db: Session, department: Department) -> Location:
    area_checks.ensure_defaults(db)
    place = Location(department_id=department.id, block="A", floor="1", area_type=AreaType.WARD)
    db.add(place)
    db.commit()
    return place


def analysed(db: Session, storage: LocalStorage, user: User, location: Location, **statuses):
    """A submission the (fake) model has looked at, flagging what `statuses` say."""
    submission = make_submission(db, storage, user, location)
    job = area_analysis.claim_next(db)
    area_analysis.process(db, storage, job, FakeVision(ward_answer(db, **statuses)))
    db.refresh(submission)
    return submission


def flags(client: TestClient, headers: dict, query: str = "") -> list[dict]:
    response = client.get(f"{BASE}/flags{query}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def confirm(client: TestClient, headers: dict, flag_id: int, **body) -> dict:
    response = client.post(f"{BASE}/flags/{flag_id}/confirm", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- the review queue -------------------------------------------------------------


def test_review_queue_lists_groups_and_filters(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    manager: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    other = Department(name="Pathology", code="PATH")
    db.add(other)
    db.flush()
    lab = Location(department_id=other.id, block="L", floor="0", area_type=AreaType.LABORATORY)
    db.add(lab)
    db.commit()

    analysed(
        db, storage, staff, ward, IPC_02="issue", SAF_11={"status": "issue", "confidence": 0.3}
    )
    analysed(db, storage, manager, ward, IPC_03="issue")
    lab_codes = [i.code for i in area_checks.list_checklist(db, area_type=AreaType.LABORATORY)]
    submission = make_submission(db, storage, staff, lab)
    area_analysis.process(
        db,
        storage,
        area_analysis.claim_next(db),
        FakeVision(answer(codes=lab_codes, EQP_01="issue")),
    )
    assert submission.id

    listed = flags(client, admin_headers)
    assert len(listed) == 4
    one = next(f for f in listed if f["checklist_item"]["code"] == "IPC-02")
    assert one["severity"] == "critical" and one["decision"] == "pending"
    assert one["box"] == {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}
    assert one["submitted_by"]["id"] == staff.id and one["location"]["id"] == ward.id
    assert one["photo"]["purged_at"] is None and one["open_issue_id"] is None

    # Two people photographed the ward on the same day: shown as one group.
    ward_keys = {f["group_key"] for f in listed if f["location"]["id"] == ward.id}
    lab_keys = {f["group_key"] for f in listed if f["location"]["id"] == lab.id}
    assert len(ward_keys) == 1 and len(lab_keys) == 1 and ward_keys != lab_keys

    def codes(query: str) -> set[str]:
        return {f["checklist_item"]["code"] for f in flags(client, admin_headers, query)}

    assert codes("?severity=critical") == {"IPC-02"}
    assert codes(f"?department_id={other.id}") == {"EQP-01"}
    assert codes("?domain=safety") == {"SAF-11"}
    assert codes("?low_confidence=true") == {"SAF-11"}

    summary = client.get(f"{BASE}/review/summary", headers=admin_headers).json()
    assert summary["pending"] == 4 and summary["pending_critical"] == 1


def test_only_reviewers_see_and_decide_flags(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    staff_headers: dict,
    manager_headers: dict,
    ward: Location,
) -> None:
    analysed(db, storage, staff, ward, IPC_03="issue")
    flag_id = db.scalar(select(AreaCheckFlag.id))
    for headers in (staff_headers, manager_headers):
        assert client.get(f"{BASE}/flags", headers=headers).status_code == 403
        assert (
            client.post(f"{BASE}/flags/{flag_id}/confirm", json={}, headers=headers).status_code
            == 403
        )
        assert (
            client.post(f"{BASE}/flags/{flag_id}/reject", json={}, headers=headers).status_code
            == 403
        )
        assert client.get(f"{BASE}/issues", headers=headers).status_code == 403
        assert client.get(f"{BASE}/accuracy", headers=headers).status_code == 403
    assert client.get(f"{BASE}/flags").status_code == 401


# --- deciding ---------------------------------------------------------------------


def test_confirming_a_flag_raises_an_issue(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    analysed(db, storage, staff, ward, IPC_03={"status": "issue", "seen": "Bin overflowing."})
    flag = flags(client, admin_headers)[0]

    decided = confirm(client, admin_headers, flag["id"], note="Seen on the round too")
    assert decided["decision"] == "confirmed" and decided["decided_by_id"] == admin.id
    assert decided["decision_note"] == "Seen on the round too" and decided["issue_id"]

    issue = client.get(f"{BASE}/issues/{decided['issue_id']}", headers=admin_headers).json()
    assert issue["status"] == "open" and issue["severity"] == "medium"
    assert issue["description"] == "Bin overflowing."
    assert issue["checklist_item"]["code"] == "IPC-03" and issue["location"]["id"] == ward.id
    # Medium = 7 days by default.
    assert issue["due_date"] == (clock.today() + timedelta(days=7)).isoformat()
    assert issue["is_overdue"] is False and issue["assignee"] is None
    assert [e["kind"] for e in issue["evidence"]] == ["before"]
    assert issue["evidence"][0]["box"] == flag["box"]
    assert [e["kind"] for e in issue["events"]] == ["opened"]

    # Decided once: it leaves the queue and cannot be decided again.
    assert flags(client, admin_headers) == []
    again = client.post(f"{BASE}/flags/{flag['id']}/reject", json={}, headers=admin_headers)
    assert again.status_code == 409
    # The decision is in the audit trail.
    assert db.scalar(
        select(AuditLog.id).where(
            AuditLog.entity_type == "area_check_flags", AuditLog.entity_id == flag["id"]
        )
    )


def test_the_same_problem_at_the_same_place_is_added_to_the_open_issue(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    manager: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    analysed(db, storage, staff, ward, IPC_03="issue")
    first = confirm(client, admin_headers, flags(client, admin_headers)[0]["id"])

    analysed(db, storage, manager, ward, IPC_03="issue")
    second = flags(client, admin_headers)[0]
    assert second["open_issue_id"] == first["issue_id"]
    attached = confirm(client, admin_headers, second["id"])
    assert attached["decision"] == "attached" and attached["issue_id"] == first["issue_id"]

    assert len(db.scalars(select(AreaIssue)).all()) == 1
    issue = client.get(f"{BASE}/issues/{first['issue_id']}", headers=admin_headers).json()
    assert len(issue["evidence"]) == 2 and issue["evidence_count"] == 2
    assert [e["kind"] for e in issue["events"]] == ["opened", "evidence_added"]


def test_rejecting_and_adjusting_severity(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    analysed(db, storage, staff, ward, IPC_03="issue", SAF_11="issue")
    by_code = {f["checklist_item"]["code"]: f for f in flags(client, admin_headers)}

    rejected = client.post(
        f"{BASE}/flags/{by_code['IPC-03']['id']}/reject",
        json={"note": "That is a laundry basket"},
        headers=admin_headers,
    ).json()
    assert rejected["decision"] == "rejected" and rejected["issue_id"] is None
    assert rejected["decision_note"] == "That is a laundry basket"

    raised = client.patch(
        f"{BASE}/flags/{by_code['SAF-11']['id']}", json={"severity": "high"}, headers=admin_headers
    )
    assert raised.status_code == 200 and raised.json()["severity"] == "high"
    decided = confirm(client, admin_headers, by_code["SAF-11"]["id"], severity="critical")
    issue = db.get(AreaIssue, decided["issue_id"])
    assert issue.severity == "critical"
    assert issue.due_date == clock.today() + timedelta(days=1)

    everything = flags(client, admin_headers, "?all=true")
    assert {f["decision"] for f in everything} == {"rejected", "confirmed"}
    assert (
        client.post(f"{BASE}/flags/999999/confirm", json={}, headers=admin_headers).status_code
        == 404
    )


def test_an_equipment_flag_can_be_linked_to_an_item_with_a_repair(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
    department: Department,
) -> None:
    category = Category(name="Medical", code="MED")
    db.add(category)
    db.flush()
    item = Item(
        asset_id="PIMS-MED-2026-000001",
        name="Infusion pump",
        category_id=category.id,
        department_id=department.id,
        status=ItemStatus.IN_USE,
        created_by_id=staff.id,
    )
    db.add(item)
    db.commit()

    analysed(db, storage, staff, ward, EQP_01={"status": "issue", "seen": "Cracked casing."})
    flag = flags(client, admin_headers)[0]
    decided = confirm(client, admin_headers, flag["id"], item_id=item.id, create_repair=True)
    issue = client.get(f"{BASE}/issues/{decided['issue_id']}", headers=admin_headers).json()
    assert issue["item"] == {"id": item.id, "asset_id": item.asset_id, "name": "Infusion pump"}
    repair = db.get(RepairLog, issue["repair_log_id"])
    assert repair.item_id == item.id and "Cracked casing." in repair.issue
    assert repair.closed_at is None

    missing = client.patch(
        f"{BASE}/issues/{issue['id']}", json={"item_id": 999999}, headers=admin_headers
    )
    assert missing.status_code == 422


# --- issues -----------------------------------------------------------------------


@pytest.fixture
def issue_id(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
) -> int:
    analysed(db, storage, staff, ward, SAF_06={"status": "issue", "seen": "Bare wires by the bed."})
    return confirm(client, admin_headers, flags(client, admin_headers)[0]["id"])["issue_id"]


def test_assigning_an_issue_tells_the_assignee(
    client: TestClient,
    db: Session,
    staff: User,
    admin_headers: dict,
    staff_headers: dict,
    issue_id: int,
) -> None:
    url = f"{BASE}/issues/{issue_id}"
    # Until it is assigned, staff cannot see it at all.
    assert client.get(url, headers=staff_headers).status_code == 404
    assert client.get(f"{BASE}/my/issues", headers=staff_headers).json()["total"] == 0

    assigned = client.patch(url, json={"assignee_id": staff.id}, headers=admin_headers)
    assert assigned.status_code == 200, assigned.text
    body = assigned.json()
    assert body["status"] == "assigned" and body["assignee"]["id"] == staff.id
    assert [e["kind"] for e in body["events"]][-2:] == ["assigned", "status_changed"]

    note = db.scalar(select(Notification).where(Notification.user_id == staff.id))
    assert (
        note.title == "آپ کو ایک کام دیا گیا ہے / An issue was assigned to you"
        and note.url == f"/area-checks/issues/{issue_id}"
    )
    # Nothing about what or where leaves the machine in a push.
    assert "wire" not in note.body.lower() and "block" not in note.body.lower()

    mine = client.get(f"{BASE}/my/issues", headers=staff_headers).json()
    assert [i["id"] for i in mine["items"]] == [issue_id]
    seen = client.get(url, headers=staff_headers)
    assert seen.status_code == 200
    # The assignee can see the evidence photo; other staff cannot.
    photo_id = seen.json()["evidence"][0]["photo"]["id"]
    assert client.get(f"{BASE}/photos/{photo_id}", headers=staff_headers).status_code == 200
    other = auth_headers(client, make_user(db, "bystander", Role.STAFF))
    assert client.get(f"{BASE}/photos/{photo_id}", headers=other).status_code == 404
    assert client.get(url, headers=other).status_code == 404

    # Only a reviewer assigns or edits.
    assert client.patch(url, json={"severity": "low"}, headers=staff_headers).status_code == 403
    unassigned = client.patch(url, json={"assignee_id": None}, headers=admin_headers).json()
    assert unassigned["status"] == "open" and unassigned["assignee"] is None
    assert client.patch(url, json={"assignee_id": 999999}, headers=admin_headers).status_code == 422


def test_severity_and_due_date_changes_are_recorded(
    client: TestClient, admin_headers: dict, issue_id: int
) -> None:
    url = f"{BASE}/issues/{issue_id}"
    today = clock.today()
    assert (
        client.get(url, headers=admin_headers).json()["due_date"]
        == (today + timedelta(days=1)).isoformat()
    )  # critical

    lowered = client.patch(url, json={"severity": "low"}, headers=admin_headers).json()
    assert lowered["severity"] == "low"
    assert lowered["due_date"] == (today + timedelta(days=14)).isoformat()
    kinds = [e["kind"] for e in lowered["events"]]
    assert kinds[-2:] == ["severity_changed", "due_changed"]

    by_hand = (today + timedelta(days=3)).isoformat()
    moved = client.patch(url, json={"due_date": by_hand}, headers=admin_headers).json()
    assert moved["due_date"] == by_hand
    assert moved["events"][-1]["from_value"] == (today + timedelta(days=14)).isoformat()

    commented = client.post(
        f"{url}/comments", json={"comment": "Electrician booked"}, headers=admin_headers
    ).json()
    assert commented["events"][-1]["kind"] == "comment"
    assert commented["events"][-1]["comment"] == "Electrician booked"
    assert (
        client.post(f"{url}/comments", json={"comment": " "}, headers=admin_headers).status_code
        == 422
    )


def test_an_issue_is_resolved_with_an_after_photo_and_closed_by_an_admin(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    staff_headers: dict,
    issue_id: int,
) -> None:
    url = f"{BASE}/issues/{issue_id}"
    client.patch(url, json={"assignee_id": staff.id}, headers=admin_headers)

    # Not by hand, and not closed before it is resolved.
    by_hand = client.post(f"{url}/status", json={"status": "resolved"}, headers=staff_headers)
    assert by_hand.status_code == 409 and "after" in by_hand.json()["detail"]
    early = client.post(f"{url}/status", json={"status": "closed"}, headers=admin_headers)
    assert early.status_code == 409

    started = client.post(f"{url}/status", json={"status": "in_progress"}, headers=staff_headers)
    assert started.status_code == 200 and started.json()["status"] == "in_progress"

    photo = upload(client, staff_headers, scene(70)).json()["id"]
    resolved = client.post(f"{url}/resolve", json={"photo_ids": [photo]}, headers=staff_headers)
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["status"] == "resolved" and body["resolved_at"]
    assert [e["kind"] for e in body["evidence"]] == ["before", "after"]
    assert (
        body["after_result"]["analysis_status"] == "queued"
        and body["after_result"]["status"] is None
    )
    # Not closed before the model has looked at the after photo.
    hasty = client.post(f"{url}/status", json={"status": "closed"}, headers=admin_headers)
    assert hasty.status_code == 409 and "still being checked" in hasty.json()["detail"]
    # It is not a routine check: the person's history still holds only the
    # check in which the problem was first seen.
    assert client.get(f"{BASE}/my/submissions", headers=staff_headers).json()["total"] == 1

    # The model looks at the after photo for this one item only, and raises no new flag.
    vision = FakeVision(
        answer(codes=["SAF-06"], SAF_06={"status": "ok", "seen": "Wiring is boxed in."})
    )
    job = area_analysis.claim_next(db)
    assert area_analysis.process(db, storage, job, vision) == AnalysisStatus.COMPLETED
    text = vision.calls[0]["parts"][0].text
    assert "SAF-06" in text and "IPC-01" not in text
    assert len(db.scalars(select(AreaCheckFlag)).all()) == 1

    shown = client.get(url, headers=admin_headers).json()["after_result"]
    assert shown["status"] == "ok" and shown["seen"] == "Wiring is boxed in."
    assert shown["analysis_status"] == "completed"

    # The assignee cannot close; a second after photo is refused while it waits.
    assert (
        client.post(f"{url}/status", json={"status": "closed"}, headers=staff_headers).status_code
        == 403
    )
    extra = upload(client, staff_headers, scene(71)).json()["id"]
    assert (
        client.post(
            f"{url}/resolve", json={"photo_ids": [extra]}, headers=staff_headers
        ).status_code
        == 409
    )

    closed = client.post(
        f"{url}/status", json={"status": "closed", "comment": "Checked"}, headers=admin_headers
    ).json()
    assert closed["status"] == "closed" and closed["closed_at"]
    assert closed["events"][-1]["comment"] == "Checked"
    # Closed is final.
    assert client.patch(url, json={"severity": "low"}, headers=admin_headers).status_code == 409
    assert (
        client.post(
            f"{url}/status", json={"status": "in_progress"}, headers=admin_headers
        ).status_code
        == 409
    )


def test_not_fixed_sends_a_resolved_issue_back(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    staff_headers: dict,
    issue_id: int,
) -> None:
    url = f"{BASE}/issues/{issue_id}"
    client.patch(url, json={"assignee_id": staff.id}, headers=admin_headers)
    photo = upload(client, staff_headers, scene(72)).json()["id"]
    client.post(f"{url}/resolve", json={"photo_ids": [photo]}, headers=staff_headers)
    area_analysis.process(
        db,
        storage,
        area_analysis.claim_next(db),
        FakeVision(
            answer(codes=["SAF-06"], SAF_06={"status": "issue", "seen": "Wires still bare."})
        ),
    )
    assert client.get(url, headers=admin_headers).json()["after_result"]["status"] == "issue"

    # Sending it back needs a reason, and is the reviewer's call.
    back = {"status": "in_progress"}
    assert client.post(f"{url}/status", json=back, headers=staff_headers).status_code == 403
    assert client.post(f"{url}/status", json=back, headers=admin_headers).status_code == 422
    reopened = client.post(
        f"{url}/status", json={**back, "comment": "Still exposed"}, headers=admin_headers
    ).json()
    assert reopened["status"] == "in_progress" and reopened["resolved_at"] is None

    # A new problem of the same kind there is still this issue, not a second one.
    again = upload(client, staff_headers, scene(73)).json()["id"]
    resolved = client.post(f"{url}/resolve", json={"photo_ids": [again]}, headers=staff_headers)
    assert resolved.status_code == 200 and resolved.json()["status"] == "resolved"


def test_a_closed_issue_lets_a_new_one_be_raised(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
    issue_id: int,
) -> None:
    issue = db.get(AreaIssue, issue_id)
    issue.status = IssueStatus.CLOSED
    db.commit()
    analysed(db, storage, staff, ward, SAF_06="issue")
    flag = flags(client, admin_headers)[0]
    assert flag["open_issue_id"] is None
    decided = confirm(client, admin_headers, flag["id"])
    assert decided["decision"] == "confirmed" and decided["issue_id"] != issue_id


def test_issue_list_filters_and_order(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    analysed(db, storage, staff, ward, IPC_03="issue", SAF_06="issue", EQP_05="issue")
    for flag in flags(client, admin_headers):
        confirm(client, admin_headers, flag["id"])

    listed = client.get(f"{BASE}/issues?active=true", headers=admin_headers).json()
    assert listed["total"] == 3
    # Most severe first.
    assert [i["severity"] for i in listed["items"]] == ["critical", "medium", "low"]

    def codes(query: str) -> list[str]:
        rows = client.get(f"{BASE}/issues?{query}", headers=admin_headers).json()["items"]
        return [row["checklist_item"]["code"] for row in rows]

    assert codes("severity=critical") == ["SAF-06"]
    assert codes("domain=equipment") == ["EQP-05"]
    assert codes(f"department_id={ward.department_id}&status=open") == [
        "SAF-06",
        "IPC-03",
        "EQP-05",
    ]
    assert codes("status=closed") == []
    assert codes("overdue=true") == []

    late = db.scalar(select(AreaIssue).where(AreaIssue.severity == "critical"))
    late.due_date = clock.today() - timedelta(days=1)
    db.commit()
    assert codes("overdue=true") == ["SAF-06"]
    assert (
        client.get(f"{BASE}/issues/{late.id}", headers=admin_headers).json()["is_overdue"] is True
    )


def test_overdue_issues_notify_the_assignee_and_admins_once(
    client: TestClient, db: Session, staff: User, admin: User, admin_headers: dict, issue_id: int
) -> None:
    client.patch(f"{BASE}/issues/{issue_id}", json={"assignee_id": staff.id}, headers=admin_headers)
    db.query(Notification).delete()
    db.commit()

    channels: dict = {PushChannelName.WEBPUSH: object()}
    assert area_schedule.tick(db, channels=channels).overdue == 0

    issue = db.get(AreaIssue, issue_id)
    issue.due_date = date.today() - timedelta(days=2)
    db.commit()
    assert area_schedule.tick(db, channels=channels).overdue == 2
    notes = {n.user_id: n for n in db.scalars(select(Notification))}
    assert notes[staff.id].title == "کام کا وقت گزر گیا / Area check issue overdue"
    assert notes[staff.id].body == (
        "آپ کے ذمے 1 کام کا وقت گزر چکا ہے۔ / 1 issue assigned to you is past the due date."
    )
    assert notes[admin.id].title == "Area check issues overdue"
    assert notes[admin.id].url == "/area-checks/issues?overdue=true"
    # Once - until the due date is moved and passes again.
    assert area_schedule.tick(db, channels=channels).overdue == 0


# --- accuracy ---------------------------------------------------------------------


def test_accuracy_report_counts_decisions_per_item(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    manager: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    empty = client.get(f"{BASE}/accuracy", headers=admin_headers).json()
    assert empty["items"] == [] and empty["precision"] is None

    analysed(
        db, storage, staff, ward, IPC_03="issue", SAF_11={"status": "issue", "confidence": 0.3}
    )
    analysed(db, storage, manager, ward, IPC_03="issue")
    analysed(db, storage, staff, ward, IPC_03="issue")
    pending = flags(client, admin_headers)
    bins = [f for f in pending if f["checklist_item"]["code"] == "IPC-03"]
    trip = next(f for f in pending if f["checklist_item"]["code"] == "SAF-11")
    confirm(client, admin_headers, bins[0]["id"])  # confirmed
    confirm(client, admin_headers, bins[1]["id"])  # attached to the same issue: also real
    client.post(f"{BASE}/flags/{trip['id']}/reject", json={}, headers=admin_headers)

    report = client.get(f"{BASE}/accuracy", headers=admin_headers).json()
    by_code = {row["code"]: row for row in report["items"]}
    assert by_code["IPC-03"] == {
        "checklist_item_id": by_code["IPC-03"]["checklist_item_id"],
        "code": "IPC-03",
        "title": "Overflowing waste bin",
        "domain": "ipc",
        "flagged": 3,
        "confirmed": 2,
        "rejected": 0,
        "pending": 1,
        "low_confidence": 0,
        "low_confidence_rejected": 0,
        "precision": 1.0,
    }
    assert by_code["SAF-11"]["precision"] == 0.0
    assert by_code["SAF-11"]["low_confidence"] == 1
    assert by_code["SAF-11"]["low_confidence_rejected"] == 1
    assert report["flagged"] == 4 and report["confirmed"] == 2 and report["rejected"] == 1
    assert report["precision"] == 0.667 and report["models"] == ["fake-vlm"]

    assert client.get(f"{BASE}/accuracy?model=other", headers=admin_headers).json()["items"] == []
    assert (
        db.scalar(select(AreaCheckFlag.decision).where(AreaCheckFlag.id == bins[1]["id"]))
        == FlagDecision.ATTACHED
    )


# --- audit fixes -------------------------------------------------------------------------


def test_an_assignee_from_another_department_does_not_see_the_linked_item(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
    department: Department,
) -> None:
    from tests.conftest import auth_headers, make_user

    elsewhere = Department(name="Stores", code="STO")
    category = Category(name="Medical", code="MED")
    db.add_all([elsewhere, category])
    db.flush()
    item = Item(
        asset_id="PIMS-MED-2026-000007",
        name="Infusion pump",
        category_id=category.id,
        department_id=elsewhere.id,
        status=ItemStatus.IN_USE,
        created_by_id=staff.id,
    )
    db.add(item)
    db.commit()

    analysed(db, storage, staff, ward, EQP_01={"status": "issue", "seen": "Cracked casing."})
    flag = flags(client, admin_headers)[0]
    issue_id = confirm(
        client,
        admin_headers,
        flag["id"],
        item_id=item.id,
        create_repair=True,
        assignee_id=staff.id,
    )["issue_id"]

    full = client.get(f"{BASE}/issues/{issue_id}", headers=admin_headers).json()
    assert full["item"]["asset_id"] == item.asset_id
    assert item.asset_id in str(full["events"])

    staff_headers = auth_headers(client, staff)
    mine = client.get(f"{BASE}/issues/{issue_id}", headers=staff_headers)
    assert mine.status_code == 200, mine.text
    assert mine.json()["item"] is None and mine.json().get("item_id") is None
    assert item.asset_id not in mine.text and "Infusion pump" not in mine.text
    assert "an item of another department" in mine.text
    listed = client.get(f"{BASE}/my/issues", headers=staff_headers).json()["items"][0]
    assert listed["item"] is None and listed["evidence_count"] == 1

    # Someone of the item's own department, given the issue, does see it.
    colleague = make_user(db, "storekeeper", Role.STAFF, department_id=elsewhere.id)
    client.patch(
        f"{BASE}/issues/{issue_id}", json={"assignee_id": colleague.id}, headers=admin_headers
    )
    theirs = client.get(f"{BASE}/issues/{issue_id}", headers=auth_headers(client, colleague))
    assert theirs.json()["item"]["asset_id"] == item.asset_id


def test_a_flag_is_decided_once(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    analysed(db, storage, staff, ward, SAF_06={"status": "issue", "seen": "Bare wires."})
    flag_id = flags(client, admin_headers)[0]["id"]
    confirm(client, admin_headers, flag_id)
    late = client.post(f"{BASE}/flags/{flag_id}/reject", json={}, headers=admin_headers)
    assert late.status_code == 409
    again = client.post(f"{BASE}/flags/{flag_id}/confirm", json={}, headers=admin_headers)
    assert again.status_code == 409


def test_changing_an_issue_locks_it_first(
    client: TestClient, db: Session, admin_headers: dict, issue_id: int
) -> None:
    """Two people changing one issue at once must take turns: a close and a
    reopen racing each other, or two "after" photos, cannot both pass."""
    from sqlalchemy import event

    statements: list[str] = []
    listen = lambda conn, cursor, statement, *rest: statements.append(statement)  # noqa: E731
    engine = db.get_bind().engine
    event.listen(engine, "before_cursor_execute", listen)
    try:
        started = client.post(
            f"/api/v1/area-checks/issues/{issue_id}/status",
            json={"status": "in_progress"},
            headers=admin_headers,
        )
    finally:
        event.remove(engine, "before_cursor_execute", listen)
    assert started.status_code == 200, started.text
    assert any("FROM area_issues" in sql and "FOR UPDATE" in sql for sql in statements)
