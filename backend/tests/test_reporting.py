"""Dashboard figures, Excel export, PDF reports and alerts."""

import io
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.models import Alert, AuditLog, Category, CategoryField, Department
from app.models.enums import AlertStatus, AlertType, FieldType
from app.notifications import SENDERS, AlertMessage
from app.scheduler import build_scheduler
from app.services import alerts as alert_service
from app.services import pdf_reports
from tests.test_items import create
from tests.test_lifecycle import change_status, log_repair

API = "/api/v1"
TODAY = clock.today()


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def date_field(category: Category, key: str, label: str, order: int) -> CategoryField:
    return CategoryField(
        category_id=category.id,
        key=key,
        label=label,
        field_type=FieldType.DATE,
        display_order=order,
    )


@pytest.fixture
def med(db: Session) -> Category:
    category = Category(name="Medical Equipment", code="MED")
    db.add(category)
    db.flush()
    db.add_all(
        [
            date_field(category, "next_calibration_due", "Next calibration due", 1),
            date_field(category, "amc_expiry", "AMC expiry", 2),
            CategoryField(
                category_id=category.id,
                key="criticality",
                label="Criticality",
                field_type=FieldType.SELECT,
                options=["high", "low"],
                display_order=3,
            ),
        ]
    )
    db.commit()
    return category


@pytest.fixture
def hvac(db: Session) -> Category:
    category = Category(name="HVAC", code="HVC")
    db.add(category)
    db.flush()
    db.add(date_field(category, "next_service_due", "Next service due", 1))
    db.commit()
    return category


@pytest.fixture
def icu(db: Session) -> Department:
    icu = Department(name="ICU", code="ICU")
    db.add(icu)
    db.commit()
    return icu


def register(client, headers, category: Category, department: Department, **fields: Any) -> dict:
    custom = fields.pop("custom", {})
    return create(
        client,
        headers,
        {
            "category_id": category.id,
            "department_id": department.id,
            "name": "Ventilator",
            "custom_fields": custom,
            **fields,
        },
    )


def get(client: TestClient, headers: dict, path: str, expect: int = 200, **params: Any):
    response = client.get(f"{API}{path}", params=params, headers=headers)
    assert response.status_code == expect, response.text
    return response


def alerts(client: TestClient, headers: dict, **params: Any) -> list[dict]:
    return get(client, headers, "/alerts", **params).json()["items"]


def run_check(client: TestClient, headers: dict) -> dict:
    response = client.post(f"{API}/alerts/check", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- who may use it ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "permission"),
    [
        ("GET", "/exports/items", "exports:create"),
        ("GET", "/exports/asset-register", "exports:create"),
        ("GET", "/exports/department-inventory", "exports:create"),
        ("GET", "/exports/condemned-disposed-register", "exports:create"),
        ("GET", "/exports/repair-history", "exports:create"),
        ("GET", "/alerts", "alerts:manage"),
        ("GET", "/alerts/summary", "alerts:manage"),
        ("POST", "/alerts/check", "alerts:manage"),
        ("POST", "/alerts/1/acknowledge", "alerts:manage"),
        ("POST", "/alerts/1/resolve", "alerts:manage"),
    ],
)
def test_reporting_is_for_administrators(
    client: TestClient, staff_headers: dict, method: str, path: str, permission: str
) -> None:
    response = client.request(method, f"{API}{path}", json={}, headers=staff_headers)
    assert response.status_code == 403
    assert permission in response.json()["detail"]


# --- dashboard ------------------------------------------------------------------------------


def test_dashboard_totals_and_filters(
    client: TestClient,
    admin_headers: dict,
    med: Category,
    hvac: Category,
    department: Department,
    icu: Department,
) -> None:
    register(client, admin_headers, med, department, condition_rating=10)
    register(client, admin_headers, med, department, condition_rating=8)
    register(client, admin_headers, med, icu, condition_rating=2)
    register(client, admin_headers, hvac, icu, name="Split AC")  # unrated
    condemned = register(client, admin_headers, hvac, icu, name="Old AC", condition_rating=1)
    change_status(client, admin_headers, condemned, "condemned")
    deleted = register(client, admin_headers, med, icu)
    client.delete(f"{API}/items/{deleted['id']}", headers=admin_headers)

    data = get(client, admin_headers, "/reports/dashboard").json()
    assert (data["total_items"], data["in_service_items"]) == (5, 4)  # deleted never counted
    assert [(c["category"]["code"], c["count"]) for c in data["by_category"]] == [
        ("MED", 3),
        ("HVC", 2),
    ]
    assert [(d["department"]["code"], d["count"]) for d in data["by_department"]] == [
        ("ICU", 3),
        ("RAD", 2),
    ]
    assert {s["status"]: s["count"] for s in data["by_status"]} == {
        "in_use": 4,
        "in_store": 0,
        "under_repair": 0,
        "condemned": 1,
        "disposed": 0,
    }
    # Condition counts items in service only: the condemned AC (rated 1) is left out.
    assert [(b["min"], b["max"], b["count"]) for b in data["condition"]["bands"]] == [
        (10, 10, 1),
        (7, 9, 1),
        (4, 6, 0),
        (1, 3, 1),
    ]
    assert data["condition"]["unrated"] == 1
    assert [i["name"] for i in data["recent_items"]][:2] == ["Old AC", "Split AC"]
    assert data["today"] == TODAY.isoformat()

    one = get(client, admin_headers, "/reports/dashboard", department_id=department.id).json()
    assert one["total_items"] == 2 and [c["count"] for c in one["by_category"]] == [2]
    both = get(
        client, admin_headers, "/reports/dashboard", department_id=icu.id, category_id=med.id
    ).json()
    assert both["total_items"] == 1 and both["condition"]["bands"][3]["count"] == 1


def test_dashboard_repairs_over_time_and_top_items(
    client: TestClient, admin_headers: dict, med: Category, department: Department, icu: Department
) -> None:
    costly = register(client, admin_headers, med, department, name="CT scanner")
    frequent = register(client, admin_headers, med, icu, name="Infusion pump")
    last_month = (TODAY.replace(day=1) - timedelta(days=1)).isoformat()
    log_repair(client, admin_headers, costly, cost="90000", completed=True)
    log_repair(client, admin_headers, costly, cost="10000.50", repair_date=last_month)
    for _ in range(3):
        log_repair(client, admin_headers, frequent, cost="100", completed=True)
    old = (TODAY - timedelta(days=800)).isoformat()
    log_repair(client, admin_headers, frequent, cost="5000000", repair_date=old)  # out of window

    repairs = get(client, admin_headers, "/reports/dashboard").json()["repairs"]
    assert len(repairs["months"]) == 12
    assert repairs["months"][-1]["month"] == f"{TODAY:%Y-%m}"
    assert (repairs["months"][-1]["repairs"], Decimal(repairs["months"][-1]["cost"])) == (
        4,
        Decimal("90300"),
    )
    assert Decimal(repairs["months"][-2]["cost"]) == Decimal("10000.50")
    assert (repairs["total_repairs"], Decimal(repairs["total_cost"])) == (5, Decimal("100300.50"))
    assert [(r["item"]["name"], r["repairs"]) for r in repairs["top_by_cost"]] == [
        ("CT scanner", 2),
        ("Infusion pump", 3),
    ]
    assert [r["item"]["name"] for r in repairs["top_by_count"]] == ["Infusion pump", "CT scanner"]

    scoped = get(client, admin_headers, "/reports/dashboard", department_id=icu.id, months=3)
    assert len(scoped.json()["repairs"]["months"]) == 3
    assert Decimal(scoped.json()["repairs"]["total_cost"]) == Decimal("300")


def test_dashboard_dates_coming_due(
    client: TestClient, admin_headers: dict, med: Category, hvac: Category, department: Department
) -> None:
    register(client, admin_headers, med, department, warranty_expiry=day(10))
    register(client, admin_headers, med, department, warranty_expiry=day(45))
    register(client, admin_headers, med, department, warranty_expiry=day(90))
    register(client, admin_headers, med, department, warranty_expiry=day(91))  # beyond 90
    register(client, admin_headers, med, department, warranty_expiry=day(-5))  # just lapsed
    register(client, admin_headers, med, department, warranty_expiry=day(-400))  # long ago
    register(
        client,
        admin_headers,
        med,
        department,
        name="Defibrillator",
        custom={"next_calibration_due": day(-400), "amc_expiry": day(20)},
    )
    register(client, admin_headers, hvac, department, custom={"next_service_due": day(0)})
    gone = register(client, admin_headers, med, department, warranty_expiry=day(3))
    change_status(client, admin_headers, gone, "condemned")  # out of service: not counted

    data = get(client, admin_headers, "/reports/dashboard").json()
    due = {row.pop("alert_type"): row for row in data["due"]}
    assert due == {
        "warranty_expiry": {"overdue": 1, "within_30": 1, "within_60": 2, "within_90": 3},
        # Overdue work stays due however long ago it was; a lapsed warranty does not.
        "calibration_due": {"overdue": 1, "within_30": 0, "within_60": 0, "within_90": 0},
        "amc_expiry": {"overdue": 0, "within_30": 1, "within_60": 1, "within_90": 1},
        "service_due": {"overdue": 0, "within_30": 1, "within_60": 1, "within_90": 1},
    }
    first = data["due_items"][0]
    assert (first["alert_type"], first["days_left"], first["item"]["name"]) == (
        "calibration_due",
        -400,
        "Defibrillator",
    )
    assert [row["days_left"] for row in data["due_items"]] == [-400, -5, 0, 10, 20, 45, 90]


def test_dashboard_replacement_candidates(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    both = register(client, admin_headers, med, department, name="Both", condition_rating=2)
    often = register(client, admin_headers, med, department, name="Often", condition_rating=9)
    register(client, admin_headers, med, department, name="Worn", condition_rating=3)
    register(client, admin_headers, med, department, name="Fine", condition_rating=4)
    retired = register(client, admin_headers, med, department, name="Retired", condition_rating=1)
    change_status(client, admin_headers, retired, "condemned")
    for item in (both, often):
        for _ in range(get_settings().replacement_repair_threshold):
            log_repair(client, admin_headers, item, completed=True)

    report = get(client, admin_headers, "/reports/dashboard").json()["replacement"]
    assert report["total"] == 3
    assert (report["repair_threshold"], report["condition_max"]) == (3, 3)
    assert [(c["item"]["name"], c["reasons"]) for c in report["items"]] == [
        ("Both", ["frequent_repairs", "low_condition"]),
        ("Often", ["frequent_repairs"]),
        ("Worn", ["low_condition"]),
    ]
    assert report["items"][0]["recent_repairs"] == 3


# --- Excel export ---------------------------------------------------------------------------


def workbook(response) -> Any:
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert f"pims-inventory-{TODAY.isoformat()}.xlsx" in response.headers["content-disposition"]
    return load_workbook(io.BytesIO(response.content))


def test_excel_export_has_custom_fields_as_columns(
    client: TestClient,
    admin: Any,
    admin_headers: dict,
    med: Category,
    hvac: Category,
    department: Department,
) -> None:
    monitor = register(
        client,
        admin_headers,
        med,
        department,
        name='=HYPERLINK("http://x")',
        manufacturer="Philips",
        purchase_cost="125000.50",
        purchase_date="2024-03-01",
        condition_rating=7,
        custom={"next_calibration_due": "2027-01-15", "criticality": "high"},
    )
    log_repair(client, admin_headers, monitor, cost="2500", completed=True)
    register(
        client, admin_headers, hvac, department, name="AC", custom={"next_service_due": day(5)}
    )

    book = workbook(get(client, admin_headers, "/exports/items"))
    sheet = book["Inventory"]
    header = [cell.value for cell in sheet[1]]
    assert header[:3] == ["Asset ID", "Name", "Category"]
    # Custom columns follow the core ones: HVAC's, then Medical Equipment's in form order.
    assert header[-4:] == ["Next service due", "Next calibration due", "AMC expiry", "Criticality"]
    assert sheet.max_row == 3

    rows = {row[0].value: dict(zip(header, row, strict=True)) for row in sheet.iter_rows(min_row=2)}
    row = rows[monitor["asset_id"]]
    assert row["Name"].value == '=HYPERLINK("http://x")' and row["Name"].data_type == "s"  # inert
    assert row["Purchase cost (PKR)"].value == 125000.5
    assert row["Purchase date"].value.date() == date(2024, 3, 1)
    assert (row["Repairs"].value, row["Total repair cost (PKR)"].value) == (1, 2500)
    assert row["Next calibration due"].value.date() == date(2027, 1, 15)  # a real date cell
    assert row["Criticality"].value == "high"
    assert row["Next service due"].value is None  # another category's field
    assert row["Status"].value == "In use" and row["Condition (1-10)"].value == 7

    about = {r[0].value: r[1].value for r in book["About this export"].iter_rows()}
    assert about["Generated by"] == f"{admin.full_name} ({admin.username})"
    assert about["Items"] == 2 and about["Filters"].startswith("None")
    assert "Pakistan Institute of Medical Sciences" in about["Organisation"]


def test_excel_export_applies_the_list_filters(
    client: TestClient,
    admin_headers: dict,
    med: Category,
    hvac: Category,
    department: Department,
    icu: Department,
) -> None:
    register(client, admin_headers, med, department, name="Dell monitor")
    register(client, admin_headers, med, icu, name="Dell laptop")
    stored = register(client, admin_headers, hvac, icu, name="Chiller")
    change_status(client, admin_headers, stored, "in_store")

    def names(**params: Any) -> list[str]:
        book = workbook(get(client, admin_headers, "/exports/items", **params))
        return [row[1].value for row in book["Inventory"].iter_rows(min_row=2)]

    listed = get(client, admin_headers, "/items", q="dell", department_id=icu.id).json()
    assert names(q="dell", department_id=icu.id) == [i["name"] for i in listed["items"]]
    assert names(status=["in_store"]) == ["Chiller"]
    assert names(category_id=med.id, sort="name") == ["Dell laptop", "Dell monitor"]
    assert names(q="nothing-matches") == []

    book = workbook(get(client, admin_headers, "/exports/items", department_id=icu.id, q="dell"))
    filters = {r[0].value: r[1].value for r in book["About this export"].iter_rows()}["Filters"]
    assert filters == "Search: dell\nDepartment: ICU"
    # Only the categories present contribute columns.
    assert "Next service due" not in [cell.value for cell in book["Inventory"][1]]


# --- PDF reports ----------------------------------------------------------------------------


@pytest.fixture
def readable_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_reports, "PAGE_COMPRESSION", 0)


def pdf_text(response) -> str:
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    return response.content.decode("latin-1").replace("\\(", "(").replace("\\)", ")")


@pytest.mark.usefixtures("readable_pdf")
def test_pdf_reports_carry_the_audit_header(
    client: TestClient, admin: Any, admin_headers: dict, med: Category, department: Department
) -> None:
    register(client, admin_headers, med, department, name="Ventilator", serial_number="SN-777")
    for name in (
        "asset-register",
        "department-inventory",
        "condemned-disposed-register",
        "repair-history",
    ):
        response = get(client, admin_headers, f"/exports/{name}")
        text = pdf_text(response)
        assert f"pims-{name}-{TODAY.isoformat()}.pdf" in response.headers["content-disposition"]
        assert "Pakistan Institute of Medical Sciences (PIMS), Islamabad" in text
        assert f"by {admin.full_name} ({admin.username})" in text
        assert f"Generated {clock.now():%d %b %Y}" in text
        assert "Page 1 of 1" in text
        assert "Prepared by" in text and "Approved by" in text


@pytest.mark.usefixtures("readable_pdf")
def test_asset_register_and_department_inventory(
    client: TestClient, admin_headers: dict, med: Category, department: Department, icu: Department
) -> None:
    kept = register(client, admin_headers, med, department, name="Ventilator", purchase_cost="100")
    register(client, admin_headers, med, icu, name="Defibrillator", purchase_cost="250.50")
    disposed = register(client, admin_headers, med, icu, name="Scrapped")
    change_status(client, admin_headers, disposed, "disposed")

    register_text = pdf_text(get(client, admin_headers, "/exports/asset-register"))
    assert kept["asset_id"] in register_text and disposed["asset_id"] in register_text
    assert "Total: 3 items" in register_text and "350.50" in register_text
    assert "All departments and categories" in register_text

    by_department = get(client, admin_headers, "/exports/department-inventory")
    text = pdf_text(by_department)
    assert "ICU (ICU)" in text and "Radiology (RAD)" in text
    assert "Page 1 of 2" in text  # one department per page
    assert disposed["asset_id"] not in text  # disposed items have left the hospital
    assert "Department total: 1 item" in text

    one = pdf_text(
        get(client, admin_headers, "/exports/department-inventory", department_id=icu.id)
    )
    assert "Department: ICU" in one and "Radiology (RAD)" not in one


@pytest.mark.usefixtures("readable_pdf")
def test_condemned_register_and_repair_history(
    client: TestClient, admin: Any, admin_headers: dict, med: Category, department: Department
) -> None:
    item = register(client, admin_headers, med, department, name="Autoclave")
    in_use = register(client, admin_headers, med, department, name="Centrifuge")
    log_repair(client, admin_headers, item, cost="1200", issue="Door seal", completed=True)
    log_repair(client, admin_headers, in_use, cost="300", issue="Rotor noise")
    log_repair(client, admin_headers, in_use, issue="Ancient", repair_date="2020-01-05")
    change_status(client, admin_headers, item, "condemned", reason="Beyond repair")

    text = pdf_text(get(client, admin_headers, "/exports/condemned-disposed-register"))
    assert "Condemned (awaiting disposal)" in text
    assert item["asset_id"] in text and in_use["asset_id"] not in text
    assert "Beyond repair" in text and admin.full_name in text

    everything = pdf_text(get(client, admin_headers, "/exports/repair-history"))
    assert "Door seal" in everything and "Rotor noise" in everything and "Ancient" in everything
    assert "Total: 3 repairs" in everything and "1,500.00" in everything
    assert "1 repair(s) still open" not in everything and "2 repair(s) still open" in everything

    recent = pdf_text(
        get(client, admin_headers, "/exports/repair-history", date_from=day(-30), date_to=day(0))
    )
    assert "Ancient" not in recent and "Total: 2 repairs" in recent and "Period:" in recent

    empty = pdf_text(get(client, admin_headers, "/exports/repair-history", date_to="2019-01-01"))
    assert "No repairs in this period." in empty


# --- alerts: the daily check ----------------------------------------------------------------


def test_check_raises_alerts_within_each_lead_time(
    client: TestClient, admin_headers: dict, med: Category, hvac: Category, department: Department
) -> None:
    settings = get_settings()
    lead = settings.alert_warranty_lead_days
    register(client, admin_headers, med, department, name="Soon", warranty_expiry=day(lead))
    register(client, admin_headers, med, department, name="Later", warranty_expiry=day(lead + 1))
    register(client, admin_headers, med, department, name="Lapsed", warranty_expiry=day(-10))
    register(client, admin_headers, med, department, name="Long ago", warranty_expiry=day(-200))
    register(
        client,
        admin_headers,
        med,
        department,
        name="Analyser",
        custom={
            "next_calibration_due": day(-200),  # overdue work is always raised
            "amc_expiry": day(settings.alert_amc_lead_days),
        },
    )
    register(
        client,
        admin_headers,
        hvac,
        department,
        name="Chiller",
        custom={"next_service_due": day(settings.alert_service_lead_days + 1)},  # not yet
    )
    retired = register(client, admin_headers, med, department, warranty_expiry=day(1))
    change_status(client, admin_headers, retired, "condemned")

    assert run_check(client, admin_headers) == {"created": 4, "dismissed": 0}
    found = {(a["item"]["name"], a["alert_type"]) for a in alerts(client, admin_headers)}
    assert found == {
        ("Soon", "warranty_expiry"),
        ("Lapsed", "warranty_expiry"),
        ("Analyser", "calibration_due"),
        ("Analyser", "amc_expiry"),
    }
    # Most urgent first.
    assert alerts(client, admin_headers)[0]["item"]["name"] == "Analyser"
    # Running it again changes nothing.
    assert run_check(client, admin_headers) == {"created": 0, "dismissed": 0}
    assert get(client, admin_headers, "/alerts/summary").json() == {
        "open": 4,
        "acknowledged": 0,
        "overdue": 2,
    }


def test_lead_times_are_configurable(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    register(client, admin_headers, med, department, warranty_expiry=day(75))
    assert alert_service.check(db).created == []
    monkeypatch.setattr(get_settings(), "alert_warranty_lead_days", 90)
    assert len(alert_service.check(db).created) == 1


def test_only_an_active_date_field_with_the_known_key_raises_alerts(
    client: TestClient, db: Session, admin_headers: dict, hvac: Category, department: Department
) -> None:
    register(client, admin_headers, hvac, department, custom={"next_service_due": day(2)})
    field = db.query(CategoryField).filter_by(key="next_service_due").one()

    field.is_active = False  # the admin hid the field: its values stop raising alerts
    db.commit()
    assert run_check(client, admin_headers)["created"] == 0
    field.is_active = True
    db.commit()
    assert run_check(client, admin_headers)["created"] == 1


def test_acknowledge_and_resolve(
    client: TestClient,
    db: Session,
    admin: Any,
    admin_headers: dict,
    med: Category,
    department: Department,
) -> None:
    register(client, admin_headers, med, department, warranty_expiry=day(5))
    run_check(client, admin_headers)
    alert = alerts(client, admin_headers)[0]
    assert (alert["status"], alert["due_date"], alert["acknowledged_by"]) == ("open", day(5), None)
    url = f"{API}/alerts/{alert['id']}"

    acknowledged = client.post(f"{url}/acknowledge", headers=admin_headers).json()
    assert acknowledged["status"] == "acknowledged"
    assert acknowledged["acknowledged_by"]["id"] == admin.id and acknowledged["acknowledged_at"]
    assert client.post(f"{url}/acknowledge", headers=admin_headers).status_code == 200  # idempotent
    assert get(client, admin_headers, "/alerts/summary").json()["acknowledged"] == 1
    assert len(alerts(client, admin_headers)) == 1  # still listed until resolved

    resolved = client.post(
        f"{url}/resolve", json={"note": " Extended with the vendor "}, headers=admin_headers
    ).json()
    assert (resolved["status"], resolved["note"]) == ("resolved", "Extended with the vendor")
    assert resolved["resolved_by"]["id"] == admin.id
    assert alerts(client, admin_headers) == []
    assert [a["id"] for a in alerts(client, admin_headers, status=["resolved"])] == [alert["id"]]

    # Closed is final, and the same date never raises a second alert.
    assert client.post(f"{url}/resolve", json={}, headers=admin_headers).status_code == 409
    assert client.post(f"{url}/acknowledge", headers=admin_headers).status_code == 409
    assert run_check(client, admin_headers) == {"created": 0, "dismissed": 0}
    assert (
        client.post(f"{API}/alerts/999999/resolve", json={}, headers=admin_headers).status_code
        == 404
    )

    audit = (
        db.query(AuditLog)
        .filter_by(entity_type="alerts", entity_id=alert["id"])
        .order_by(AuditLog.id)
        .all()
    )
    assert [(row.action, row.user_id) for row in audit] == [
        ("create", admin.id),  # raised by "check now"; the scheduler's rows have no user
        ("update", admin.id),
        ("update", admin.id),
    ]


def test_alert_is_dismissed_when_its_date_moves_and_a_new_one_follows(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    item = register(client, admin_headers, med, department, custom={"next_calibration_due": day(3)})
    run_check(client, admin_headers)
    first = alerts(client, admin_headers)[0]

    # Calibration done: the next due date moves a year on.
    client.patch(
        f"{API}/items/{item['id']}",
        json={"custom_fields": {"next_calibration_due": day(368)}},
        headers=admin_headers,
    )
    assert run_check(client, admin_headers) == {"created": 0, "dismissed": 1}
    assert alerts(client, admin_headers) == []
    closed = alerts(client, admin_headers, status=["dismissed"])[0]
    assert closed["id"] == first["id"] and closed["resolved_by"] is None
    assert day(368) in closed["note"]

    # ...and moved to a near date, a fresh alert is raised for it.
    client.patch(
        f"{API}/items/{item['id']}",
        json={"custom_fields": {"next_calibration_due": day(7)}},
        headers=admin_headers,
    )
    assert run_check(client, admin_headers) == {"created": 1, "dismissed": 0}
    assert alerts(client, admin_headers)[0]["due_date"] == day(7)


def test_alerts_close_when_the_item_leaves_service(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    item = register(client, admin_headers, med, department, warranty_expiry=day(5))
    run_check(client, admin_headers)
    change_status(client, admin_headers, item, "disposed")
    assert run_check(client, admin_headers) == {"created": 0, "dismissed": 1}
    assert "left service" in alerts(client, admin_headers, status=["dismissed"])[0]["note"]


def test_alert_list_filters(
    client: TestClient,
    admin_headers: dict,
    med: Category,
    hvac: Category,
    department: Department,
    icu: Department,
) -> None:
    register(client, admin_headers, med, department, warranty_expiry=day(5))
    register(client, admin_headers, hvac, icu, custom={"next_service_due": day(1)})
    run_check(client, admin_headers)

    assert len(alerts(client, admin_headers)) == 2
    assert [a["alert_type"] for a in alerts(client, admin_headers, department_id=icu.id)] == [
        "service_due"
    ]
    assert len(alerts(client, admin_headers, category_id=med.id)) == 1
    assert len(alerts(client, admin_headers, alert_type="warranty_expiry")) == 1
    page = get(client, admin_headers, "/alerts", limit=1, offset=1).json()
    assert (page["total"], len(page["items"])) == (2, 1)


# --- alerts: delivery channels and the scheduler -----------------------------------------


class Recorder:
    name = "recorder"

    def __init__(self) -> None:
        self.batches: list[list[AlertMessage]] = []

    def send(self, messages: list[AlertMessage]) -> None:
        self.batches.append(messages)


class Broken:
    name = "broken"

    def send(self, messages: list[AlertMessage]) -> None:
        raise RuntimeError("gateway down")


def test_new_alerts_go_to_every_channel_once_even_if_one_fails(
    client: TestClient, db: Session, admin_headers: dict, med: Category, department: Department
) -> None:
    item = register(client, admin_headers, med, department, warranty_expiry=day(-2))
    recorder = Recorder()

    result = alert_service.run_check(db, senders=[Broken(), recorder])
    assert len(result.created) == 1
    (message,) = recorder.batches[0]
    assert (message.asset_id, message.alert_type, message.days_left) == (
        item["asset_id"],
        AlertType.WARRANTY_EXPIRY,
        -2,
    )
    assert message.department_name == "Radiology"
    assert message.text == (
        f"Warranty expiring: Ventilator ({item['asset_id']}), Radiology - {day(-2)}, "
        "2 day(s) overdue"
    )
    # The alert was saved despite the broken channel, and is not sent again.
    assert db.query(Alert).one().status == AlertStatus.OPEN
    alert_service.run_check(db, senders=[recorder])
    assert len(recorder.batches) == 1


def test_channels_come_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import Settings
    from app.notifications import get_alert_senders

    assert "log" in SENDERS
    monkeypatch.setattr(get_settings(), "alert_channels", ["log"])
    assert [sender.name for sender in get_alert_senders()] == ["log"]
    with pytest.raises(ValueError, match="Unknown alert channel"):
        Settings(alert_channels=["carrier-pigeon"])
    with pytest.raises(ValueError, match="time zone"):
        Settings(app_timezone="Mars/Olympus")
    with pytest.raises(ValueError):
        Settings(alert_check_time="25:00")


def test_scheduler_runs_the_check_daily_at_the_configured_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "alert_check_time", "06:45")
    scheduler = build_scheduler()
    jobs = {job.id: job for job in scheduler.get_jobs()}
    assert set(jobs) == {"alert_check", "alert_check_now", "housekeeping", "area_check_tick"}
    # Area-check rounds are driven by rows in the database; the job only looks often.
    assert jobs["area_check_tick"].trigger.interval.total_seconds() == 60
    trigger = jobs["alert_check"].trigger
    fields = {field.name: str(field) for field in trigger.fields}
    assert (fields["hour"], fields["minute"], fields["day"]) == ("6", "45", "*")
    assert str(trigger.timezone) == "Asia/Karachi"


def test_a_failing_check_does_not_kill_the_scheduler(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import scheduler

    def explode(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("database is down")

    monkeypatch.setattr(scheduler.alerts, "run_check", explode)
    scheduler.alert_check()  # logged, not raised


def test_dashboard_condition_by_rating_and_average(
    client: TestClient, admin_headers: dict, med: Category, icu: Department
) -> None:
    for rating in (2, 8, 8, None):
        register(client, admin_headers, med, icu, condition_rating=rating)
    condition = get(client, admin_headers, "/reports/dashboard").json()["condition"]
    assert [row["rating"] for row in condition["by_rating"]] == list(range(1, 11))
    assert {row["rating"]: row["count"] for row in condition["by_rating"] if row["count"]} == {
        2: 1,
        8: 2,
    }
    assert condition["average"] == 6.0 and condition["unrated"] == 1


def test_dashboard_compares_with_the_start_of_the_month(
    client: TestClient, admin_headers: dict, db: Session, med: Category, icu: Department
) -> None:
    from datetime import datetime, timedelta

    from app.db.history import allow_backdating
    from app.models import Item, StatusHistory

    board = get(client, admin_headers, "/reports/dashboard").json()
    assert board["previous_month"] is None  # nothing on record before this month

    old = register(client, admin_headers, med, icu)
    moved = register(client, admin_headers, med, icu)
    register(client, admin_headers, med, icu)  # registered this month
    long_ago = datetime.now(get_settings().timezone) - timedelta(days=70)
    allow_backdating(db)
    for item in (old, moved):
        db.get(Item, item["id"]).created_at = long_ago
        for row in db.query(StatusHistory).filter_by(item_id=item["id"]):
            row.changed_at = long_ago
    db.commit()
    change_status(client, admin_headers, moved, "under_repair")  # this month

    board = get(client, admin_headers, "/reports/dashboard").json()
    assert board["total_items"] == 3
    previous = board["previous_month"]
    assert previous["total_items"] == 2
    assert previous["in_use"] == 2 and previous["under_repair"] == 0
    assert previous["as_of"] < board["today"]


# --- exports at size, and headings that come from data ---------------------------------


def test_a_custom_field_label_can_never_be_a_formula_in_the_export(
    client: TestClient, db: Session, admin_headers: dict, med: Category, department: Department
) -> None:
    db.add(
        CategoryField(
            category_id=med.id,
            key="ward_note",
            label='=HYPERLINK("http://x","click")',
            field_type=FieldType.TEXT,
            display_order=9,
        )
    )
    db.commit()
    db.refresh(med)
    register(client, admin_headers, med, department, custom={"ward_note": "bed 4"})
    sheet = workbook(get(client, admin_headers, "/exports/items"))["Inventory"]
    heading = sheet[1][-1]
    assert heading.value == '=HYPERLINK("http://x","click")' and heading.data_type == "s"
    assert sheet[2][-1].value == "bed 4"
    # Still a styled, filterable sheet.
    assert sheet.freeze_panes == "C2" and sheet.auto_filter.ref.startswith("A1:")
    assert sheet.column_dimensions["B"].width == 32


def test_the_excel_export_is_read_in_batches_and_keeps_every_row(
    client: TestClient,
    admin_headers: dict,
    med: Category,
    department: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import exports

    monkeypatch.setattr(exports, "EXPORT_BATCH", 2)
    made = [register(client, admin_headers, med, department, name=f"Pump {n}") for n in range(5)]
    log_repair(client, admin_headers, made[4], cost="300", completed=True)
    book = workbook(get(client, admin_headers, "/exports/items", sort="asset_id"))
    sheet = book["Inventory"]
    header = [cell.value for cell in sheet[1]]
    rows = [dict(zip(header, row, strict=True)) for row in sheet.iter_rows(min_row=2)]
    assert [row["Asset ID"].value for row in rows] == [item["asset_id"] for item in made]
    assert [row["Repairs"].value for row in rows] == [0, 0, 0, 0, 1]
    about = {row[0].value: row[1].value for row in book["About this export"].iter_rows()}
    assert about["Items"] == 5


def test_an_export_larger_than_the_limit_is_refused_with_the_reason(
    client: TestClient,
    admin_headers: dict,
    med: Category,
    department: Department,
    icu: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for _ in range(3):
        register(client, admin_headers, med, department)
    register(client, admin_headers, med, icu)
    monkeypatch.setattr(get_settings(), "export_excel_max_rows", 3)
    monkeypatch.setattr(get_settings(), "export_pdf_max_rows", 3)

    refused = get(client, admin_headers, "/exports/items", expect=422).json()["detail"]
    assert refused[0]["type"] == "value_error"
    assert "4 items" in refused[0]["msg"] and "Narrow the filter" in refused[0]["msg"]
    for name in ("asset-register", "department-inventory"):
        detail = get(client, admin_headers, f"/exports/{name}", expect=422).json()["detail"]
        assert "the most one file may hold is 3" in detail[0]["msg"]
    # Narrowed, the same exports are made.
    get(client, admin_headers, "/exports/items", department_id=icu.id)
    get(client, admin_headers, "/exports/asset-register", department_id=department.id)
    # A refused export is not a download: nothing about it in the activity log.
    downloads = db_downloads(client, admin_headers)
    assert downloads == 2


def db_downloads(client: TestClient, headers: dict) -> int:
    return get(client, headers, "/audit-log", action="download").json()["total"]
