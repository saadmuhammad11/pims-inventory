"""Condition is rated by category experts only: new items are rating requests
for them, and they rate any item of their categories - in every department,
read-only otherwise."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Category, CategoryExpert, ConditionRating, Department, User
from app.models.enums import Role
from app.models.notifications import Notification
from tests.conftest import auth_headers, make_user
from tests.test_items import create
from tests.test_lifecycle import category, icu  # noqa: F401

API = "/api/v1"


def make_expert(client: TestClient, admin_headers: dict, user: User, category_id: int) -> dict:
    response = client.post(
        f"{API}/category-experts",
        headers=admin_headers,
        json={"user_id": user.id, "category_id": category_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def notices(db: Session, user: User) -> list[Notification]:
    return list(
        db.scalars(
            select(Notification).where(Notification.user_id == user.id).order_by(Notification.id)
        )
    )


def base(category: Category, department: Department, **extra: object) -> dict:
    return {"category_id": category.id, "department_id": department.id, **extra}


def test_staff_cannot_rate_and_a_new_item_asks_the_expert(
    client: TestClient,
    db: Session,
    staff: User,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
) -> None:
    engineer = make_user(db, "bme", Role.MANAGER, department_id=icu.id)  # ICU's manager
    engineer_headers = auth_headers(client, engineer)
    expert = make_expert(client, admin_headers, engineer, category.id)
    assert expert["department"] == "ICU" and expert["category"]["code"] == "MED"
    me = client.get(f"{API}/auth/me", headers=engineer_headers).json()
    assert me["expert_category_ids"] == [category.id]

    # Staff and managers do not rate.
    for headers in (staff_headers, manager_headers):
        refused = client.post(
            f"{API}/items", headers=headers, json=base(category, department, name="X",
                                                       condition_rating=9),
        )  # fmt: skip
        assert refused.status_code == 422
        assert refused.json()["detail"][0]["loc"][-1] == "condition_rating"

    ventilator = create(client, staff_headers, base(category, department, name="Ventilator"))
    assessment = ventilator["condition_assessment"]
    assert assessment["pending"] and not assessment["can_rate"]
    assert ventilator["condition_rating"] is None
    edit = client.patch(
        f"{API}/items/{ventilator['id']}", headers=staff_headers, json={"condition_rating": 5}
    )
    assert edit.status_code == 422

    sent = notices(db, engineer)
    assert [n.kind for n in sent] == ["condition_rating"]
    assert "Ventilator" not in sent[0].body  # counts only
    assert notices(db, staff) == []

    # The expert's queue, across departments; the item page stays closed.
    queue = client.get(f"{API}/condition-ratings", headers=engineer_headers).json()
    assert queue["total"] == 1
    request = queue["items"][0]
    assert request["item"]["asset_id"] == ventilator["asset_id"]
    assert request["can_rate"] and not request["can_open_item"]
    assert request["requested_by"]["id"] == staff.id
    hidden = client.get(f"{API}/items/{ventilator['id']}", headers=engineer_headers)
    assert hidden.status_code == 404
    summary = client.get(f"{API}/condition-ratings/summary", headers=engineer_headers)
    assert summary.json() == {"pending": 1}
    assert client.get(f"{API}/condition-ratings", headers=staff_headers).json()["total"] == 0

    url = f"{API}/items/{ventilator['id']}/condition-rating"
    not_expert = client.post(url, headers=staff_headers, json={"condition_rating": 7})
    assert not_expert.status_code == 403
    rated = client.post(
        url, headers=engineer_headers, json={"condition_rating": 7, "note": "Minor scratches"}
    )
    assert rated.status_code == 201, rated.text
    assert rated.json()["status"] == "rated"
    assert rated.json()["rated_by"]["id"] == engineer.id

    item = client.get(f"{API}/items/{ventilator['id']}", headers=staff_headers).json()
    assert item["condition_rating"] == 7
    assert item["condition_assessment"]["pending"] is False
    assert item["condition_assessment"]["rated_by"]["id"] == engineer.id
    assert item["condition_assessment"]["note"] == "Minor scratches"
    assert client.get(f"{API}/condition-ratings", headers=engineer_headers).json()["total"] == 0
    changes = db.scalars(
        select(AuditLog).where(AuditLog.entity_type == "items", AuditLog.action == "update")
    ).all()
    assert any((row.after or {}).get("condition_rating") == 7 for row in changes)

    # The staff member sees the rating among their department's ratings.
    rated_list = client.get(
        f"{API}/condition-ratings", params={"status": "rated"}, headers=staff_headers
    ).json()
    assert rated_list["total"] == 1


def test_experts_rate_earlier_items_again_and_the_history_is_kept(
    client: TestClient,
    db: Session,
    manager: User,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
) -> None:
    rated_before = create(
        client, admin_headers, base(category, icu, name="Monitor", condition_rating=9)
    )
    assert rated_before["condition_assessment"]["pending"] is False
    unrated = create(client, manager_headers, base(category, department, name="Pump"))
    other = Category(name="Furniture", code="FUR")
    db.add(other)
    db.commit()
    create(client, admin_headers, base(other, department, name="Chair"))

    make_expert(client, admin_headers, manager, category.id)
    listed = client.get(f"{API}/condition-ratings/items", headers=manager_headers).json()
    assert {row["item"]["name"] for row in listed["items"]} == {"Monitor", "Pump"}  # not Chair
    pump = next(row for row in listed["items"] if row["item"]["name"] == "Pump")
    assert pump["pending"] and pump["condition_rating"] is None
    monitor = next(row for row in listed["items"] if row["item"]["name"] == "Monitor")
    assert monitor["condition_rating"] == 9 and not monitor["can_open_item"]  # ICU's item
    only_unrated = client.get(
        f"{API}/condition-ratings/items", params={"unrated": "true"}, headers=manager_headers
    ).json()
    assert [row["item"]["name"] for row in only_unrated["items"]] == ["Pump"]

    # Re-rating another department's earlier item.
    again = client.post(
        f"{API}/items/{rated_before['id']}/condition-rating",
        headers=manager_headers,
        json={"condition_rating": 6},
    )
    assert again.status_code == 201
    assert again.json()["previous_rating"] == 9
    history = client.get(
        f"{API}/items/{rated_before['id']}/condition-ratings", headers=manager_headers
    ).json()
    assert [(row["rating"], row["previous_rating"]) for row in history] == [(6, 9), (9, None)]

    # An expert of the category may also rate in the form, for their own department.
    edited = client.patch(
        f"{API}/items/{unrated['id']}", headers=manager_headers, json={"condition_rating": 4}
    )
    assert edited.status_code == 200, edited.text
    rows = db.scalars(select(ConditionRating).where(ConditionRating.item_id == unrated["id"])).all()
    assert [(r.status.value, r.rating) for r in rows] == [("rated", 4)]  # request fulfilled
    cleared = client.patch(
        f"{API}/items/{unrated['id']}", headers=manager_headers, json={"condition_rating": None}
    )
    assert cleared.status_code == 422


def test_without_an_expert_the_administrators_are_asked(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin: User,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    bed = create(client, staff_headers, base(category, department, name="Bed"))
    assert [n.kind for n in notices(db, admin)] == ["condition_rating"]
    assert client.get(f"{API}/condition-ratings", headers=admin_headers).json()["total"] == 1

    # A waiting request follows the item to its new category.
    furniture = Category(name="Furniture", code="FUR")
    db.add(furniture)
    db.commit()
    moved = client.patch(
        f"{API}/items/{bed['id']}",
        headers=staff_headers,
        json={"category_id": furniture.id, "custom_fields": {}},
    )
    assert moved.status_code == 200, moved.text
    row = db.scalar(select(ConditionRating).where(ConditionRating.item_id == bed["id"]))
    assert row is not None and row.category_id == furniture.id and row.status.value == "pending"

    disposed = client.post(
        f"{API}/items/{bed['id']}/status-changes",
        headers=admin_headers,
        json={"status": "disposed", "reason": "Beyond repair"},
    )
    assert disposed.status_code == 200, disposed.text
    assert client.get(f"{API}/condition-ratings", headers=admin_headers).json()["total"] == 0
    late = client.post(
        f"{API}/items/{bed['id']}/condition-rating",
        headers=admin_headers,
        json={"condition_rating": 2},
    )
    assert late.status_code == 409


def test_experts_are_managed_by_administrators_only(
    client: TestClient,
    db: Session,
    staff: User,
    staff_headers: dict,
    manager: User,
    manager_headers: dict,
    admin: User,
    admin_headers: dict,
    category: Category,
) -> None:
    body = {"user_id": manager.id, "category_id": category.id}
    by_manager = client.post(f"{API}/category-experts", headers=manager_headers, json=body)
    assert by_manager.status_code == 403
    assert client.get(f"{API}/category-experts", headers=staff_headers).status_code == 403
    # Only a manager can be an expert.
    as_staff = client.post(
        f"{API}/category-experts",
        headers=admin_headers,
        json={"user_id": staff.id, "category_id": category.id},
    )
    assert as_staff.status_code == 422
    assert "Only an HOD" in as_staff.text
    expert = make_expert(client, admin_headers, manager, category.id)
    duplicate = client.post(f"{API}/category-experts", headers=admin_headers, json=body)
    assert duplicate.status_code == 409
    to_admin = client.post(
        f"{API}/category-experts",
        headers=admin_headers,
        json={"user_id": admin.id, "category_id": category.id},
    )
    assert to_admin.status_code == 422
    listed = client.get(
        f"{API}/category-experts", params={"category_id": category.id}, headers=admin_headers
    ).json()
    assert [e["user"]["id"] for e in listed] == [manager.id]

    removed = client.delete(f"{API}/category-experts/{expert['id']}", headers=admin_headers)
    assert removed.status_code == 204
    assert client.get(f"{API}/category-experts", headers=admin_headers).json() == []
    gone = client.delete(f"{API}/category-experts/{expert['id']}", headers=admin_headers)
    assert gone.status_code == 404
    me = client.get(f"{API}/auth/me", headers=manager_headers).json()
    assert me["expert_category_ids"] == []
    rateable = client.get(f"{API}/condition-ratings/items", headers=manager_headers).json()
    assert rateable["total"] == 0


def test_people_outside_get_a_404(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
) -> None:
    item = create(client, staff_headers, base(category, department, name="Scale"))
    outsider = make_user(db, "icu_clerk", Role.STAFF, department_id=icu.id)
    headers = auth_headers(client, outsider)
    history = client.get(f"{API}/items/{item['id']}/condition-ratings", headers=headers)
    assert history.status_code == 404
    rate = client.post(
        f"{API}/items/{item['id']}/condition-rating", headers=headers, json={"condition_rating": 5}
    )
    assert rate.status_code == 404
    assert client.get(f"{API}/condition-ratings").status_code == 401


def test_a_taken_email_with_expert_categories_is_a_409(
    client: TestClient, db: Session, admin_headers: dict
) -> None:
    # Choosing expert categories queries the database, which wrote the user's
    # change first - the duplicate email escaped as a 500 (found by the
    # Postman contract run, 2026-12-09).
    make_user(db, "taken", Role.STAFF, email="taken@example.org")
    other = make_user(db, "other", Role.STAFF)
    changed = client.patch(
        f"{API}/users/{other.id}",
        headers=admin_headers,
        json={"email": "taken@example.org", "expert_category_ids": []},
    )
    assert changed.status_code == 409, changed.text
    assert changed.json()["detail"] == "Username or email is already in use"


def test_expert_categories_are_chosen_on_the_user_form(
    client: TestClient,
    db: Session,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    furniture = Category(name="Furniture", code="FUR")
    radiology = Department(name="X-Ray", code="XRAY")  # no manager yet
    db.add_all([furniture, radiology])
    db.commit()
    created = client.post(
        f"{API}/users",
        headers=admin_headers,
        json={"full_name": "Bio Engineer", "username": "bme2", "password": "a-long-password",
              "role": "manager", "department_id": radiology.id,
              "expert_category_ids": [category.id, furniture.id]},
    )  # fmt: skip
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]
    experts = client.get(
        f"{API}/category-experts", params={"user_id": user_id}, headers=admin_headers
    ).json()
    assert sorted(e["category"]["code"] for e in experts) == ["FUR", "MED"]

    # Replaced with exactly the list sent.
    changed = client.patch(
        f"{API}/users/{user_id}",
        headers=admin_headers,
        json={"expert_category_ids": [furniture.id]},
    )
    assert changed.status_code == 200, changed.text
    experts = client.get(
        f"{API}/category-experts", params={"user_id": user_id}, headers=admin_headers
    ).json()
    assert [e["category"]["code"] for e in experts] == ["FUR"]
    ended = db.scalars(
        select(CategoryExpert).where(
            CategoryExpert.user_id == user_id, CategoryExpert.removed_at.is_not(None)
        )
    ).all()
    assert [e.category_id for e in ended] == [category.id]  # kept, not deleted

    # Other fields leave the experts alone; no longer a manager ends them.
    renamed = client.patch(
        f"{API}/users/{user_id}", headers=admin_headers, json={"full_name": "B. Engineer"}
    )
    assert renamed.status_code == 200
    assert len(client.get(f"{API}/category-experts", params={"user_id": user_id},
                          headers=admin_headers).json()) == 1  # fmt: skip
    demoted = client.patch(f"{API}/users/{user_id}", headers=admin_headers, json={"role": "staff"})
    assert demoted.status_code == 200, demoted.text
    assert client.get(f"{API}/category-experts", params={"user_id": user_id},
                      headers=admin_headers).json() == []  # fmt: skip

    # Only for managers; unknown categories refused; managers cannot choose.
    as_staff = client.post(
        f"{API}/users",
        headers=admin_headers,
        json={"full_name": "S", "username": "stf2", "password": "a-long-password",
              "role": "staff", "department_id": department.id,
              "expert_category_ids": [category.id]},
    )  # fmt: skip
    assert as_staff.status_code == 422
    as_admin = client.post(
        f"{API}/users",
        headers=admin_headers,
        json={"full_name": "A", "username": "adm2", "password": "a-long-password",
              "role": "admin", "expert_category_ids": [category.id]},
    )  # fmt: skip
    assert as_admin.status_code == 422
    unknown = client.post(
        f"{API}/users",
        headers=admin_headers,
        json={"full_name": "B", "username": "bad2", "password": "a-long-password",
              "role": "manager", "department_id": radiology.id,
              "expert_category_ids": [999999]},
    )  # fmt: skip
    assert unknown.status_code == 422
    assert (
        client.get(f"{API}/users", params={"q": "bad2"}, headers=admin_headers).json()["total"] == 0
    )
    by_manager = client.post(
        f"{API}/users",
        headers=manager_headers,
        json={"full_name": "C", "username": "mgr2", "password": "a-long-password",
              "expert_category_ids": [category.id]},
    )  # fmt: skip
    assert by_manager.status_code == 403
