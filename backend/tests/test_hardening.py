"""Production hardening: sign-in rate limit, idempotent item creation,
security headers, request size limits, upload type checks, and the shape of
the OpenAPI document handed to the mobile developer."""

import io
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.main import create_app
from app.models import Category, Department, IdempotencyKey, Item, LoginAttempt, User
from app.services import idempotency, login_throttle
from tests.conftest import PASSWORD, make_user
from tests.test_items import jpeg_bytes

API = "/api/v1"


def sign_in(client: TestClient, username: str, password: str = PASSWORD, **headers: str):
    return client.post(
        f"{API}/auth/login", json={"username": username, "password": password}, headers=headers
    )


# --- sign-in rate limit -----------------------------------------------------------------


def test_repeated_failed_sign_ins_are_blocked_then_released(
    client: TestClient, db: Session, staff: User, admin: User
) -> None:
    limit = get_settings().login_max_failures
    for _ in range(limit):
        assert sign_in(client, staff.username, "wrong-password").status_code == 401

    blocked = sign_in(client, " STAFF ", "wrong-password")  # same account, however typed
    assert blocked.status_code == 429
    assert "Too many failed sign-in attempts" in blocked.json()["detail"]
    assert 0 < int(blocked.headers["retry-after"]) <= get_settings().login_window_minutes * 60 + 1
    # Even the right password has to wait: otherwise guessing just continues.
    assert sign_in(client, staff.username).status_code == 429
    # Blocked attempts are not counted again, and other accounts are unaffected.
    assert db.query(LoginAttempt).count() == limit
    assert sign_in(client, admin.username).status_code == 200

    # Once the failures are older than the window, sign-in works again.
    old = datetime.now(UTC) - timedelta(minutes=get_settings().login_window_minutes + 1)
    for attempt in db.query(LoginAttempt):
        attempt.created_at = old
    db.commit()
    assert sign_in(client, staff.username).status_code == 200


def test_successful_sign_in_clears_earlier_failures(
    client: TestClient, db: Session, staff: User
) -> None:
    for _ in range(get_settings().login_max_failures - 1):
        sign_in(client, staff.username, "wrong-password")
    assert sign_in(client, staff.username).status_code == 200
    assert login_throttle.failures(db, staff.username) == 0
    for _ in range(get_settings().login_max_failures - 1):
        assert sign_in(client, staff.username, "wrong-password").status_code == 401  # not 429


def test_one_address_trying_many_usernames_is_blocked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, staff: User
) -> None:
    monkeypatch.setattr(get_settings(), "login_ip_max_failures", 6)
    for number in range(6):
        assert sign_in(client, f"guess{number}", "whatever-it-is").status_code == 401
    assert sign_in(client, staff.username).status_code == 429


def test_client_address_comes_from_the_proxy_only_when_trusted(
    client: TestClient, db: Session, staff: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    forged = {"X-Forwarded-For": "10.9.9.9"}
    sign_in(client, staff.username, "wrong-password", **forged)
    assert db.query(LoginAttempt).one().ip == "testclient"  # header ignored by default

    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    sign_in(client, staff.username, "wrong-password", **{"X-Forwarded-For": "1.2.3.4, 10.0.0.7"})
    assert {attempt.ip for attempt in db.query(LoginAttempt)} == {"testclient", "10.0.0.7"}


def test_sign_in_input_is_bounded(client: TestClient) -> None:
    assert sign_in(client, "a" * 129, "x").status_code == 422
    assert sign_in(client, "staff", "p" * 5000).status_code == 422  # never reaches the hasher
    assert sign_in(client, "", "").status_code == 422
    refresh = client.post(f"{API}/auth/refresh", json={"refresh_token": "t" * 5000})
    assert refresh.status_code == 422


def test_housekeeping_prunes_old_operational_rows(db: Session, staff: User) -> None:
    old = datetime.now(UTC) - timedelta(days=3)
    db.add_all(
        [
            LoginAttempt(username="x", ip="1.1.1.1", created_at=old),
            LoginAttempt(username="x", ip="1.1.1.1"),
            IdempotencyKey(user_id=staff.id, operation="create_item", key="old-key-1",
                           request_hash="h",
                           status_code=201, response={}, created_at=old),
            IdempotencyKey(user_id=staff.id, operation="create_item", key="new-key-1",
                           request_hash="h",
                           status_code=201, response={}),
        ]
    )  # fmt: skip
    db.commit()
    assert (login_throttle.prune(db), idempotency.prune(db)) == (1, 1)
    assert db.query(LoginAttempt).count() == 1 and db.query(IdempotencyKey).one().key == "new-key-1"


# --- idempotent item creation -------------------------------------------------------------


@pytest.fixture
def category(db: Session) -> Category:
    category = Category(name="Furniture", code="FUR")
    db.add(category)
    db.commit()
    return category


@pytest.fixture
def body(category: Category, department: Department) -> dict:
    return {"category_id": category.id, "department_id": department.id, "name": "Bed"}


def register(client: TestClient, headers: dict, body: dict, key: str | None = None):
    extra = {"Idempotency-Key": key} if key else {}
    return client.post(f"{API}/items", json=body, headers={**headers, **extra})


def test_retry_with_the_same_key_creates_the_item_once(
    client: TestClient, db: Session, staff_headers: dict, body: dict
) -> None:
    first = register(client, staff_headers, body, "3f2b8c1e-retry-1")
    assert first.status_code == 201 and "idempotency-replayed" not in first.headers

    retry = register(client, staff_headers, body, "3f2b8c1e-retry-1")
    assert retry.status_code == 201
    assert retry.headers["idempotency-replayed"] == "true"
    assert retry.json() == first.json()  # the very same item, asset id and all
    assert db.query(Item).count() == 1

    # A new action needs a new key; no key means no protection.
    assert (
        register(client, staff_headers, body, "3f2b8c1e-retry-2").json()["id"] != first.json()["id"]
    )
    register(client, staff_headers, body)
    register(client, staff_headers, body)
    assert db.query(Item).count() == 4


def test_key_reused_for_a_different_request_is_refused(
    client: TestClient, db: Session, staff_headers: dict, body: dict
) -> None:
    register(client, staff_headers, body, "same-key-0001")
    clash = register(client, staff_headers, {**body, "name": "Chair"}, "same-key-0001")
    assert clash.status_code == 422
    assert clash.json()["detail"][0]["loc"] == ["header", "Idempotency-Key"]
    assert db.query(Item).count() == 1


def test_keys_belong_to_one_user_and_failed_attempts_are_not_remembered(
    client: TestClient, db: Session, staff_headers: dict, admin_headers: dict, body: dict
) -> None:
    invalid = register(client, staff_headers, {**body, "name": ""}, "shared-key-01")
    assert invalid.status_code == 422
    # The failed attempt left nothing behind: the corrected request goes through.
    mine = register(client, staff_headers, body, "shared-key-01")
    theirs = register(client, admin_headers, body, "shared-key-01")
    assert mine.status_code == theirs.status_code == 201
    assert mine.json()["id"] != theirs.json()["id"]
    assert (
        register(client, staff_headers, body, "short").status_code == 422
    )  # too short to be unique


def test_expired_key_is_forgotten(
    client: TestClient, db: Session, staff_headers: dict, body: dict
) -> None:
    first = register(client, staff_headers, body, "expiring-key-1")
    stored = db.query(IdempotencyKey).one()
    stored.created_at = datetime.now(UTC) - timedelta(
        hours=get_settings().idempotency_key_ttl_hours + 1
    )
    db.commit()
    idempotency.prune(db)
    db.commit()
    assert (
        register(client, staff_headers, body, "expiring-key-1").json()["id"] != first.json()["id"]
    )


def test_two_attempts_racing_end_with_one_item(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    body: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second attempt arrives before the first has committed, so it does
    not see the key and does the work too. The unique key stops its commit;
    it must then answer with the first attempt's item, having created nothing."""
    first = register(client, staff_headers, body, "racing-key-001")
    real_find, calls = idempotency.find, []

    def find_after_the_race(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return None if len(calls) == 1 else real_find(*args, **kwargs)

    monkeypatch.setattr(idempotency, "find", find_after_the_race)
    second = register(client, staff_headers, body, "racing-key-001")
    assert second.status_code == 201 and second.headers["idempotency-replayed"] == "true"
    assert second.json()["asset_id"] == first.json()["asset_id"]
    assert db.query(Item).count() == 1


# --- headers and request limits -----------------------------------------------------------


def test_security_headers_are_on_every_response(client: TestClient, staff_headers: dict) -> None:
    for response in (
        client.get(f"{API}/health"),
        client.get(f"{API}/items"),  # 401
        client.get(f"{API}/items/999999", headers=staff_headers),  # 404
        client.post(f"{API}/auth/login", json={}),  # 422
    ):
        headers = response.headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["cache-control"] == "no-store"
        assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
        assert "strict-transport-security" not in headers  # only when served over HTTPS
        assert headers["x-request-id"]


def test_images_keep_their_own_cache_policy_and_docs_page_can_load(
    client: TestClient, staff_headers: dict
) -> None:
    photo = client.post(
        f"{API}/photos",
        files={"files": ("a.jpg", jpeg_bytes(), "image/jpeg")},
        headers=staff_headers,
    ).json()[0]
    image = client.get(f"{API}/photos/{photo['id']}/thumbnail", headers=staff_headers)
    # Kept, but checked with the server before each use (a shared phone's next
    # user must not be served another person's photo from the cache).
    assert image.headers["cache-control"] == "private, no-cache" and image.headers["etag"]
    again = client.get(
        f"{API}/photos/{photo['id']}/thumbnail",
        headers={**staff_headers, "If-None-Match": image.headers["etag"]},
    )
    assert again.status_code == 304 and again.content == b""
    # The ETag does not get round the permission check.
    stranger = client.get(
        f"{API}/photos/{photo['id']}/thumbnail", headers={"If-None-Match": image.headers["etag"]}
    )
    assert stranger.status_code == 401
    assert "content-security-policy" not in client.get(f"{API}/docs").headers


def test_hsts_and_docs_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings().model_copy(update={"hsts_enabled": True, "api_docs_enabled": False})
    monkeypatch.setattr("app.core.http.get_settings", lambda: settings)
    with TestClient(create_app(settings)) as hardened:
        health = hardened.get(f"{API}/health")
        assert health.headers["strict-transport-security"].startswith("max-age=31536000")
        assert hardened.get(f"{API}/docs").status_code == 404
        assert hardened.get(f"{API}/redoc").status_code == 404
        assert hardened.get(f"{API}/openapi.json").status_code == 200  # the contract stays


def test_oversized_requests_are_refused_before_being_read(
    client: TestClient, staff_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    huge_json = client.post(
        f"{API}/items", content=b'{"name": "' + b"x" * 1_100_000 + b'"}',
        headers={**staff_headers, "Content-Type": "application/json"},
    )  # fmt: skip
    assert huge_json.status_code == 413 and "1 MB" in huge_json.json()["detail"]
    assert huge_json.headers["x-content-type-options"] == "nosniff"

    # The 1 MB limit does not depend on how the Content-Type is spelled: FastAPI
    # parses `Application/JSON` and `+json` too, and reads any body whole.
    big = b"[" + b"1," * 600_000 + b"1]"
    for content_type in ("Application/JSON", "application/x+json", "text/plain", ""):
        dodged = client.post(
            f"{API}/auth/login", content=big, headers={"Content-Type": content_type}
        )
        assert dodged.status_code == 413, content_type

    monkeypatch.setattr(get_settings(), "request_max_body_mb", 1)
    upload = client.post(
        f"{API}/photos",
        files={"files": ("big.jpg", b"\xff\xd8\xff" + b"0" * 1_200_000, "image/jpeg")},
        headers=staff_headers,
    )
    assert upload.status_code == 413
    lied = client.post(
        f"{API}/items", content=b"{}", headers={**staff_headers, "Content-Length": "abc"}
    )
    assert lied.status_code in (400, 422)


def test_uploads_without_a_valid_token_are_refused_before_being_read(
    client: TestClient, admin_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FastAPI parses a multipart form (spooling big files to /tmp) before any
    dependency runs: an upload's token is checked before its body is read."""
    from starlette.formparsers import MultiPartParser

    async def must_not_parse(self: object) -> None:
        raise AssertionError("the upload's body was read before its token was checked")

    monkeypatch.setattr(MultiPartParser, "parse", must_not_parse)
    photo = {"files": ("big.jpg", b"\xff\xd8\xff" + b"0" * 2_000_000, "image/jpeg")}
    for headers in ({}, {"Authorization": "Bearer not-a-token"}, {"Authorization": "Basic eDp5"}):
        for path in ("/photos", "/imports", "/area-checks/photos"):
            refused = client.post(f"{API}{path}", files=photo, headers=headers)
            assert refused.status_code == 401, (path, headers)
            assert refused.headers["www-authenticate"] == "Bearer"
    # A refresh token is not an access token.
    refresh = client.post(
        f"{API}/auth/login", json={"username": "admin", "password": PASSWORD}
    ).json()["refresh_token"]
    wrong_kind = client.post(
        f"{API}/photos", files=photo, headers={"Authorization": f"Bearer {refresh}"}
    )
    assert wrong_kind.status_code == 401

    # Each upload route is held to its own size, not the general ceiling.
    monkeypatch.setattr(get_settings(), "import_max_file_mb", 1)
    too_big = client.post(
        f"{API}/imports",
        files={"file": ("big.csv", b"a,b\n" + b"1,2\n" * 600_000, "text/csv")},
        data={"category_id": "1"},
        headers=admin_headers,
    )
    assert too_big.status_code == 413 and "2 MB" in too_big.json()["detail"]


# --- uploads: what the bytes are, not what the name says ---------------------------------


def image_bytes(size: tuple[int, int], fmt: str, mode: str = "RGB") -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, "white" if mode != "1" else 1).save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "content_type", "data", "message"),
    [
        ("notes.jpg", "image/jpeg", b"just some text pretending to be a photo", "Only JPEG, PNG"),
        ("script.png", "image/png", b"<html><script>alert(1)</script></html>", "Only JPEG, PNG"),
        ("doc.jpg", "image/jpeg", b"%PDF-1.7 ...", "Only JPEG, PNG"),
        (
            "IMG_0001.HEIC",
            "image/heic",
            b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic",
            "HEIC",
        ),
        ("cut.jpg", "image/jpeg", b"\xff\xd8\xff\xe0 truncated", "not a readable image"),
        ("vast.png", "image/png", image_bytes((9000, 9000), "PNG", "1"), "too large"),
        # PNG/WebP are decoded at full size: a lower cap than JPEG (30 MP here).
        (
            "wide.png",
            "image/png",
            image_bytes((6000, 5000), "PNG", "1") + b"\0" * 100_000,
            "too large",
        ),
        # Over Pillow's own hard limit (~179 MP): refused, not a server error.
        ("huge.png", "image/png", image_bytes((15000, 15000), "PNG", "1"), "not a readable image"),
        ("empty.jpg", "image/jpeg", b"", "Only JPEG, PNG"),
    ],
)
def test_photo_upload_checks_the_bytes(
    client: TestClient, staff_headers: dict, name: str, content_type: str, data: bytes, message: str
) -> None:
    response = client.post(
        f"{API}/photos", files={"files": (name, data, content_type)}, headers=staff_headers
    )
    assert response.status_code == 415, response.text
    assert message in response.json()["detail"] and name in response.json()["detail"]


def test_a_refused_upload_leaves_no_files_behind(
    client: TestClient, staff_headers: dict, storage: Any
) -> None:
    """Good photos sent with a bad one: the request fails as a whole, and the
    files already written for the good ones go too (they have no row)."""
    response = client.post(
        f"{API}/photos",
        files=[
            ("files", ("good.jpg", jpeg_bytes(), "image/jpeg")),
            ("files", ("bad.jpg", b"not an image", "image/jpeg")),
        ],
        headers=staff_headers,
    )
    assert response.status_code == 415
    assert not [path for path in storage._root.rglob("*") if path.is_file()]


def test_large_phone_photos_are_accepted_and_shrunk(
    client: TestClient, staff_headers: dict, storage: Any
) -> None:
    """A 48-megapixel photo, sent the way a mobile client sends it: multipart,
    generic content type, no useful file name."""
    big = image_bytes((8000, 6000), "JPEG")
    response = client.post(
        f"{API}/photos",
        files={"files": ("blob", big, "application/octet-stream")},
        data={"kind": "label"},
        headers=staff_headers,
    )
    assert response.status_code == 201, response.text
    photo = response.json()[0]
    assert (photo["kind"], photo["content_type"]) == ("label", "image/jpeg")
    stored = client.get(f"{API}/photos/{photo['id']}/file", headers=staff_headers)
    width, height = Image.open(io.BytesIO(stored.content)).size
    assert max(width, height) == get_settings().photo_max_dimension and (width, height) == (
        2000,
        1500,
    )
    # PNG and WebP are converted too.
    for fmt in ("PNG", "WEBP"):
        other = client.post(
            f"{API}/photos",
            files={"files": (f"x.{fmt.lower()}", image_bytes((300, 200), fmt), "image/jpeg")},
            headers=staff_headers,
        )
        assert other.status_code == 201 and other.json()[0]["content_type"] == "image/jpeg"


def test_user_search_treats_wildcards_literally(
    client: TestClient, db: Session, admin_headers: dict
) -> None:
    make_user(db, "per_cent", "staff")
    found = client.get(f"{API}/users", params={"q": "%"}, headers=admin_headers).json()
    assert found["total"] == 0  # "%" is not "everything"
    assert (
        client.get(f"{API}/users", params={"q": "r_c"}, headers=admin_headers).json()["total"] == 1
    )
    assert (
        client.get(f"{API}/users", params={"q": "x" * 101}, headers=admin_headers).status_code
        == 422
    )
    assert (
        client.get(f"{API}/items", params={"q": "x" * 201}, headers=admin_headers).status_code
        == 422
    )


# --- the OpenAPI document is the contract the mobile app is built from ---------------


@pytest.fixture(scope="module")
def schema() -> dict:
    return create_app().openapi()


def operations(schema: dict):
    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            yield method.upper(), path, operation


def test_every_operation_is_documented(schema: dict) -> None:
    seen: set[str] = set()
    for method, path, operation in operations(schema):
        where = f"{method} {path}"
        assert operation.get("summary"), f"{where} has no summary"
        assert operation.get("tags"), f"{where} has no tag"
        assert re.fullmatch(r"[a-z][a-z0-9_]+", operation["operationId"]), where
        assert operation["operationId"] not in seen, f"duplicate operationId at {where}"
        seen.add(operation["operationId"])
        success = [code for code in operation["responses"] if code.startswith("2")]
        assert len(success) == 1, where
        if success[0] != "204":
            content = operation["responses"][success[0]].get("content", {})
            assert content, f"{where} documents no response body"
            for media_type, body in content.items():
                if media_type == "application/json":
                    assert body.get("schema"), f"{where} returns untyped JSON"


def test_errors_are_documented_with_one_shape(schema: dict) -> None:
    schemas = schema["components"]["schemas"]
    assert schemas["ErrorResponse"]["properties"]["detail"]["type"] == "string"
    assert schemas["ValidationErrorResponse"]["properties"]["detail"]["type"] == "array"
    for method, path, operation in operations(schema):
        if "/health" in path:
            continue
        for code in ("401", "403", "404", "409"):
            ref = operation["responses"][code]["content"]["application/json"]["schema"]["$ref"]
            assert ref.endswith("/ErrorResponse"), f"{method} {path} {code}"
    login = schema["paths"][f"{API}/auth/login"]["post"]["responses"]
    assert "429" in login and "Retry-After" in login["429"]["description"]


def test_key_requests_have_examples_and_the_scan_endpoint_exists(schema: dict) -> None:
    schemas = schema["components"]["schemas"]
    for name in ("LoginRequest", "TokenPair", "ItemCreate", "RepairCreate", "StatusChangeCreate",
                 "TransferCreate", "ExtractionRequest", "ErrorResponse"):  # fmt: skip
        assert schemas[name].get("example"), f"{name} has no example"
    scan = schema["paths"][f"{API}/items/by-asset-id/{{asset_id}}"]["get"]
    assert scan["operationId"] == "get_item_by_asset_id"
    create = schema["paths"][f"{API}/items"]["post"]
    assert "Idempotency-Key" in [p["name"] for p in create["parameters"]]
    assert (
        "multipart/form-data" in schema["paths"][f"{API}/photos"]["post"]["requestBody"]["content"]
    )


def test_list_endpoints_page_the_same_way(schema: dict) -> None:
    """Lists that can grow without bound return the Page envelope and take
    limit/offset; the rest are small reference lists or one item's history."""
    paged = {
        path
        for method, path, operation in operations(schema)
        if method == "GET" and "Page_" in str(operation["responses"]["200"].get("content", {}))
    }
    assert paged == {
        f"{API}/{name}"
        for name in (
            "items",
            "users",
            "alerts",
            "change-requests",
            "imports",
            "audit-log",
            "maintenance",
            "maintenance/repairs",
            "pm/due",
            "contracts",
            "tickets",
            "condition-ratings",
            "condition-ratings/items",
            "notifications",
            "area-checks/my/submissions",
            "area-checks/my/issues",
            "area-checks/flags",
            "area-checks/my/history",
            "area-checks/issues",
            "verifications",
            "store-materials",
        )
    }
    for path in paged:
        names = {p["name"] for p in schema["paths"][path]["get"]["parameters"]}
        assert {"limit", "offset"} <= names, path


def test_qr_scan_lookup(client: TestClient, staff_headers: dict, body: dict) -> None:
    item = register(client, staff_headers, body).json()
    for scanned in (item["asset_id"], f"  {item['asset_id'].lower()} "):
        found = client.get(f"{API}/items/by-asset-id/{scanned}", headers=staff_headers)
        assert found.status_code == 200 and found.json()["id"] == item["id"]
    missing = client.get(f"{API}/items/by-asset-id/PIMS-XXX-2020-000001", headers=staff_headers)
    assert (missing.status_code, missing.json()) == (404, {"detail": "Item not found"})
    assert (
        client.get(f"{API}/items/by-asset-id/{'x' * 65}", headers=staff_headers).status_code == 422
    )
    assert client.get(f"{API}/items/by-asset-id/{item['asset_id']}").status_code == 401


def test_abandoned_uploads_are_cleaned_up_but_attached_photos_never(
    client: TestClient, db: Session, staff_headers: dict, body: dict, storage: Any
) -> None:
    from app.models import ItemPhoto
    from app.services import photos as photo_service

    def upload() -> dict:
        files = {"files": ("a.jpg", jpeg_bytes(), "image/jpeg")}
        return client.post(f"{API}/photos", files=files, headers=staff_headers).json()[0]

    abandoned, recent, attached = upload(), upload(), upload()
    register(client, staff_headers, {**body, "photo_ids": [attached["id"]]})
    old = datetime.now(UTC) - timedelta(days=3)
    for photo_id in (abandoned["id"], attached["id"]):
        db.get(ItemPhoto, photo_id).created_at = old
    db.commit()

    assert photo_service.prune_unattached(db, storage) == 1
    db.commit()
    gone = db.get(ItemPhoto, abandoned["id"])
    assert gone.deleted_at is not None and not storage.exists(gone.storage_key)
    for kept in (recent, attached):  # too new to judge; in use
        photo = db.get(ItemPhoto, kept["id"])
        assert photo.deleted_at is None and storage.exists(photo.storage_key)
    assert photo_service.prune_unattached(db, storage) == 0


# --- audit fixes -------------------------------------------------------------------------


def test_only_a_plausible_request_id_is_taken_from_the_client(client: TestClient) -> None:
    kept = client.get(f"{API}/health", headers={"X-Request-ID": "mobile-7f3a9c21"})
    assert kept.headers["X-Request-ID"] == "mobile-7f3a9c21"
    for odd in ("x" * 200, "id with spaces 12345", "abc\tdef-123456"):
        made = client.get(f"{API}/health", headers={"X-Request-ID": odd})
        assert made.headers["X-Request-ID"] != odd and len(made.headers["X-Request-ID"]) == 32


def test_an_expired_key_that_was_not_pruned_yet_can_be_used_again(
    client: TestClient, db: Session, staff_headers: dict, body: dict
) -> None:
    assert register(client, staff_headers, body, "weekly-key-0001").status_code == 201
    stored = db.query(IdempotencyKey).one()
    stored.created_at = datetime.now(UTC) - timedelta(days=30)
    db.commit()
    again = register(client, staff_headers, body, "weekly-key-0001")
    assert again.status_code == 201 and "idempotency-replayed" not in again.headers
    assert db.query(Item).count() == 2 and db.query(IdempotencyKey).count() == 1


# --- housekeeping: sign-in tokens, and one failing step ---------------------------------


class _Shared:
    """Stands in for `get_sessionmaker()()`: the test's own session, left open."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def __enter__(self) -> Session:
        return self.db

    def __exit__(self, *exc: object) -> None:
        return None


def test_housekeeping_forgets_old_sign_in_tokens_and_survives_a_failing_step(
    db: Session, staff: User, storage: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import scheduler
    from app.models import RefreshToken

    now = datetime.now(UTC)
    db.add_all(
        [
            RefreshToken(user_id=staff.id, jti="long-gone", expires_at=now - timedelta(days=31)),
            RefreshToken(user_id=staff.id, jti="just-expired", expires_at=now - timedelta(days=2)),
            RefreshToken(user_id=staff.id, jti="live", expires_at=now + timedelta(days=14)),
        ]
    )
    db.commit()
    monkeypatch.setattr(scheduler, "get_sessionmaker", lambda: lambda: _Shared(db))
    monkeypatch.setattr(scheduler, "get_storage", lambda: storage)

    def broken(session: Session) -> int:
        raise RuntimeError("this step is broken tonight")

    # The first step fails; the ones after it still run.
    monkeypatch.setattr(login_throttle, "prune", broken)
    scheduler.housekeeping()
    left = {token.jti for token in db.query(RefreshToken).filter_by(user_id=staff.id)}
    assert left == {"just-expired", "live"}
