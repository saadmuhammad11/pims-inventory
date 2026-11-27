"""Compulsory details when registering an item (ITEM_REQUIRED_FIELDS): by
default the hospital's list - make and location. The tests below run the
mechanism with a longer list (make, model, manufacture date, purchase date and
price), which a hospital may set in .env."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.models import Category, Department
from tests.test_lifecycle import category  # noqa: F401

API = "/api/v1"
REQUIRED = Settings.model_fields["item_required_fields"].default
COMPLETE = {
    "manufacturer": "Hamilton",
    "model": "C3",
    "manufacture_date": "2023-04-01",
    "purchase_date": "2023-09-12",
    "purchase_cost": "6400000.00",
}


@pytest.fixture
def strict(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rule switched on (the other tests switch it off), with five details."""
    monkeypatch.setattr(get_settings(), "item_required_fields", list(COMPLETE))


@pytest.fixture
def bare(category: Category, department: Department) -> dict:
    return {"category_id": category.id, "department_id": department.id, "name": "Ventilator"}


def test_make_and_location_are_compulsory_by_default() -> None:
    assert REQUIRED == ["manufacturer", "location_id"]
    with pytest.raises(ValueError, match="Unknown item field"):
        Settings(item_required_fields=["colour"])


def test_registering_without_them_lists_every_missing_field(
    client: TestClient, staff_headers: dict, strict: None, bare: dict
) -> None:
    refused = client.post(f"{API}/items", json=bare, headers=staff_headers)
    assert refused.status_code == 422
    problems = {error["loc"][-1]: error["msg"] for error in refused.json()["detail"]}
    assert set(problems) == set(COMPLETE)
    assert problems["purchase_cost"] == "Required: enter the purchase price"
    assert problems["manufacture_date"] == "Required: enter the date of manufacture"

    almost = {**bare, **COMPLETE, "model": "   "}  # blank is not an answer
    refused = client.post(f"{API}/items", json=almost, headers=staff_headers)
    assert [error["loc"][-1] for error in refused.json()["detail"]] == ["model"]


def test_a_complete_item_is_registered_and_cannot_lose_the_details(
    client: TestClient, staff_headers: dict, strict: None, bare: dict
) -> None:
    created = client.post(f"{API}/items", json={**bare, **COMPLETE}, headers=staff_headers)
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["manufacture_date"] == "2023-04-01" and item["purchase_cost"] == "6400000.00"

    url = f"{API}/items/{item['id']}"
    cleared = client.patch(url, json={"purchase_cost": None}, headers=staff_headers)
    assert cleared.status_code == 422 and cleared.json()["detail"][0]["loc"][-1] == "purchase_cost"
    corrected = client.patch(url, json={"purchase_cost": "6500000"}, headers=staff_headers)
    assert corrected.status_code == 200 and corrected.json()["purchase_cost"] == "6500000.00"
