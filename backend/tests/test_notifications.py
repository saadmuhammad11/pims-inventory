"""Notifications: the in-app inbox, device registration, and web push.

No test talks to a real push service: conftest switches push off, and the
tests that need it pass a fake channel or a fake `httpx.post`.
"""

import base64
import json
import struct
import time
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.models import Alert, AuditLog, Category, Department, Item, Notification, PushSubscription
from app.models.enums import AlertType, NotificationKind, PushChannelName, Role
from app.models.user import User
from app.notifications import webpush
from app.notifications.push import PushFailed, PushMessage, SubscriptionGone, push_channels
from app.services import alerts as alert_service
from app.services import notifications as notification_service
from tests.conftest import auth_headers, make_user

API = "/api/v1"


def b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


class Browser:
    """The receiving side of a push subscription: its key pair and secret."""

    def __init__(self, endpoint: str = "https://fcm.googleapis.com/fcm/send/device-1") -> None:
        self.endpoint = endpoint
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.public = webpush.public_key_bytes(self.private.public_key())
        self.secret = b"0123456789abcdef"

    @property
    def body(self) -> dict:
        return {
            "endpoint": self.endpoint,
            "expirationTime": None,  # browsers send it; the API ignores it
            "keys": {"p256dh": b64(self.public), "auth": b64(self.secret)},
            "device_label": "Chrome on Android",
        }

    def decrypt(self, message: bytes) -> bytes:
        """RFC 8291 from the browser's side - written independently of
        webpush.encrypt, so the two only agree if both follow the standard."""
        salt, (record_size, key_length) = message[:16], struct.unpack(">IB", message[16:21])
        sender = message[21 : 21 + key_length]
        sealed = message[21 + key_length :]
        assert record_size == 4096 and key_length == 65
        shared = self.private.exchange(
            ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender)
        )

        def hkdf(length: int, salt: bytes, info: bytes, key: bytes) -> bytes:
            return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(key)

        ikm = hkdf(32, self.secret, b"WebPush: info\x00" + self.public + sender, shared)
        key = hkdf(16, salt, b"Content-Encoding: aes128gcm\x00", ikm)
        nonce = hkdf(12, salt, b"Content-Encoding: nonce\x00", ikm)
        plain = AESGCM(key).decrypt(nonce, sealed, None)
        assert plain.endswith(b"\x02")  # last-record delimiter
        return plain[:-1]


class FakeChannel:
    """Stands in for a push service: records what it is asked to send."""

    name = "webpush"

    def __init__(self, fail_with: dict[str, Exception] | None = None) -> None:
        self.sent: list[tuple[str, PushMessage]] = []
        self.fail_with = fail_with or {}

    def send(self, subscription: PushSubscription, message: PushMessage) -> None:
        if subscription.endpoint in self.fail_with:
            raise self.fail_with[subscription.endpoint]
        self.sent.append((subscription.endpoint, message))


@pytest.fixture
def channel(monkeypatch: pytest.MonkeyPatch) -> FakeChannel:
    fake = FakeChannel()
    monkeypatch.setattr(
        notification_service, "push_channels", lambda: {PushChannelName.WEBPUSH: fake}
    )
    return fake


def subscribe(client: TestClient, headers: dict, browser: Browser, expect: int = 201) -> dict:
    response = client.post(f"{API}/push/subscriptions", json=browser.body, headers=headers)
    assert response.status_code == expect, response.text
    return response.json()


def send_test(client: TestClient, headers: dict, user_id: int | None = None) -> dict:
    response = client.post(f"{API}/notifications/test", json={"user_id": user_id}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def inbox(client: TestClient, headers: dict, **params: object) -> list[dict]:
    response = client.get(f"{API}/notifications", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


# --- the encryption and the request a push service receives ---------------------------


def test_a_message_can_be_opened_by_the_browser_it_was_encrypted_for() -> None:
    browser, other = Browser(), Browser()
    payload = json.dumps({"title": "2 new alerts", "url": "/alerts"}).encode()
    keys = browser.body["keys"]
    message = webpush.encrypt(payload, keys["p256dh"], keys["auth"])

    assert browser.decrypt(message) == payload
    assert payload not in message  # the relaying push service sees ciphertext only
    with pytest.raises(Exception):  # noqa: B017 - any failure to decrypt will do
        other.decrypt(message)
    # A fresh sender key and salt every time: two sends never look alike.
    assert webpush.encrypt(payload, keys["p256dh"], keys["auth"]) != message
    with pytest.raises(ValueError, match="limit"):
        webpush.encrypt(b"x" * 5000, keys["p256dh"], keys["auth"])


def vapid_channel() -> tuple[webpush.WebPushChannel, ec.EllipticCurvePrivateKey]:
    server = ec.generate_private_key(ec.SECP256R1())
    channel = webpush.WebPushChannel(
        public_key=b64(webpush.public_key_bytes(server.public_key())),
        private_key=b64(server.private_numbers().private_value.to_bytes(32, "big")),
        subject="mailto:it@example.org",
        timeout=3,
        ttl_seconds=3600,
    )
    return channel, server


def subscription_for(browser: Browser) -> PushSubscription:
    keys = browser.body["keys"]
    return PushSubscription(endpoint=browser.endpoint, p256dh=keys["p256dh"], auth=keys["auth"])


MESSAGE = PushMessage(notification_id=7, kind="test", title="Hello", body="There", url="/alerts")


def test_the_push_request_is_signed_for_that_push_service_and_encrypted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channel, server = vapid_channel()
    browser = Browser("https://updates.push.services.mozilla.com/wpush/v2/abc")
    seen: dict = {}

    def fake_post(url: str, **kwargs: object) -> httpx.Response:
        seen.update(url=url, **kwargs)
        return httpx.Response(201)

    monkeypatch.setattr(webpush.httpx, "post", fake_post)
    channel.send(subscription_for(browser), MESSAGE)

    assert seen["url"] == browser.endpoint and seen["follow_redirects"] is False
    headers = seen["headers"]
    assert headers["Content-Encoding"] == "aes128gcm" and headers["TTL"] == "3600"
    assert json.loads(browser.decrypt(seen["content"])) == {
        "id": 7,
        "kind": "test",
        "title": "Hello",
        "body": "There",
        "url": "/alerts",
    }
    # VAPID: a short-lived ES256 token naming the push service it is for.
    scheme, token, key = headers["Authorization"].replace(",", "").split()
    assert scheme == "vapid" and key == f"k={channel._public_key}"
    claims = jwt.decode(
        token.removeprefix("t="),
        server.public_key(),
        algorithms=["ES256"],
        audience="https://updates.push.services.mozilla.com",
    )
    assert claims["sub"] == "mailto:it@example.org"
    assert claims["exp"] - datetime.now(UTC).timestamp() <= 24 * 3600


@pytest.mark.parametrize(
    ("status", "outcome"),
    [(200, None), (201, None), (404, SubscriptionGone), (410, SubscriptionGone),
     (403, SubscriptionGone), (429, PushFailed), (500, PushFailed)],
)  # fmt: skip
def test_push_service_answers_become_delivered_gone_or_failed(
    monkeypatch: pytest.MonkeyPatch, status: int, outcome: type[Exception] | None
) -> None:
    channel, _ = vapid_channel()
    monkeypatch.setattr(webpush.httpx, "post", lambda url, **kwargs: httpx.Response(status))
    if outcome is None:
        channel.send(subscription_for(Browser()), MESSAGE)
    else:
        with pytest.raises(outcome):
            channel.send(subscription_for(Browser()), MESSAGE)


def test_no_internet_is_a_failure_not_a_lost_device(monkeypatch: pytest.MonkeyPatch) -> None:
    channel, _ = vapid_channel()

    def unreachable(url: str, **kwargs: object) -> httpx.Response:
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(webpush.httpx, "post", unreachable)
    with pytest.raises(PushFailed):
        channel.send(subscription_for(Browser()), MESSAGE)


def test_push_is_off_without_keys_and_on_with_them(
    client: TestClient, staff_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert push_channels() == {}
    config = client.get(f"{API}/push/config", headers=staff_headers).json()
    assert config == {"enabled": False, "vapid_public_key": None}

    channel, _ = vapid_channel()
    monkeypatch.setattr(get_settings(), "vapid_public_key", channel._public_key)
    monkeypatch.setattr(get_settings(), "vapid_private_key", b64(b"\x01" * 32))
    assert list(push_channels()) == [PushChannelName.WEBPUSH]
    config = client.get(f"{API}/push/config", headers=staff_headers).json()
    assert config == {"enabled": True, "vapid_public_key": channel._public_key}


# --- registering devices ------------------------------------------------------------------


def test_a_user_registers_several_devices_and_removes_one(
    client: TestClient, staff_headers: dict, db: Session, staff: User
) -> None:
    phone = subscribe(client, staff_headers, Browser("https://fcm.googleapis.com/fcm/send/phone"))
    laptop = subscribe(
        client, staff_headers, Browser("https://updates.push.services.mozilla.com/wpush/v2/pc")
    )
    assert phone["device_label"] == "Chrome on Android" and phone["channel"] == "webpush"

    listed = client.get(f"{API}/push/subscriptions", headers=staff_headers).json()
    assert [d["id"] for d in listed] == [laptop["id"], phone["id"]]
    assert "keys" not in listed[0] and "auth" not in listed[0]  # the secrets are never read back

    response = client.delete(f"{API}/push/subscriptions/{phone['id']}", headers=staff_headers)
    assert response.status_code == 204
    remaining = client.get(f"{API}/push/subscriptions", headers=staff_headers).json()
    assert [d["id"] for d in remaining] == [laptop["id"]]
    # Device addresses and keys are secrets: none of this is in the audit log.
    assert not db.scalars(
        select(AuditLog).where(AuditLog.entity_type == "push_subscriptions")
    ).all()


def test_registering_again_updates_and_a_device_follows_whoever_signed_in_last(
    client: TestClient, staff_headers: dict, admin_headers: dict, db: Session
) -> None:
    shared = Browser("https://fcm.googleapis.com/fcm/send/ward-tablet")
    first = subscribe(client, staff_headers, shared)
    again = subscribe(client, staff_headers, shared)
    assert again["id"] == first["id"]

    moved = subscribe(client, admin_headers, shared)
    assert moved["id"] == first["id"]
    assert client.get(f"{API}/push/subscriptions", headers=staff_headers).json() == []
    assert len(client.get(f"{API}/push/subscriptions", headers=admin_headers).json()) == 1
    assert db.query(PushSubscription).count() == 1


def test_one_users_devices_are_invisible_to_another(
    client: TestClient, staff_headers: dict, admin_headers: dict
) -> None:
    device = subscribe(client, staff_headers, Browser())
    assert client.get(f"{API}/push/subscriptions", headers=admin_headers).json() == []
    response = client.delete(f"{API}/push/subscriptions/{device['id']}", headers=admin_headers)
    assert response.status_code == 404


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/x",  # not https
        "https://example.com/push/x",  # not a push service
        "https://fcm.googleapis.com.example.com/x",  # look-alike
        "https://192.168.100.11:5000/api/v1/users",  # this network
        "https://backend:8000/api/v1/health",
        "https://user:pw@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
    ],
)
def test_the_server_only_ever_posts_to_real_push_services(
    client: TestClient, staff_headers: dict, endpoint: str
) -> None:
    response = client.post(
        f"{API}/push/subscriptions", json=Browser(endpoint).body, headers=staff_headers
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["loc"] == ["body", "endpoint"]


def test_the_allowed_push_hosts_come_from_the_setting(
    client: TestClient, staff_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PUSH_ALLOWED_HOSTS is what decides - not a list fixed in the code."""
    endpoint = "https://fcm.googleapis.com/fcm/send/abc"
    monkeypatch.setattr(get_settings(), "push_allowed_hosts", ["push.example.org"])
    refused = client.post(
        f"{API}/push/subscriptions", json=Browser(endpoint).body, headers=staff_headers
    )
    assert refused.status_code == 422
    allowed = Browser("https://eu.push.example.org/send/abc").body
    accepted = client.post(f"{API}/push/subscriptions", json=allowed, headers=staff_headers)
    assert accepted.status_code in (200, 201), accepted.text
    # A look-alike that merely ends with the allowed name is not under it.
    spoof = Browser("https://evilpush.example.org.attacker.net/x").body
    assert (
        client.post(f"{API}/push/subscriptions", json=spoof, headers=staff_headers).status_code
        == 422
    )
    lookalike = Browser("https://notpush.example.org/x").body
    assert (
        client.post(f"{API}/push/subscriptions", json=lookalike, headers=staff_headers).status_code
        == 422
    )


def test_keys_that_are_not_browser_keys_are_refused(
    client: TestClient, staff_headers: dict
) -> None:
    body = Browser().body
    body["keys"] = {"p256dh": b64(b"\x04" + b"\x00" * 64), "auth": b64(b"short-secret-123")}
    response = client.post(f"{API}/push/subscriptions", json=body, headers=staff_headers)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "keys"]


def test_a_runaway_client_cannot_pile_up_devices(
    client: TestClient, staff_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notification_service, "MAX_DEVICES_PER_USER", 2)
    for name in ("a", "b", "c"):
        subscribe(client, staff_headers, Browser(f"https://fcm.googleapis.com/fcm/send/{name}"))
    listed = client.get(f"{API}/push/subscriptions", headers=staff_headers).json()
    assert [d["endpoint"][-1] for d in listed] == ["c", "b"]  # the oldest made room


# --- sending ------------------------------------------------------------------------------


def test_every_notification_is_in_the_app_even_with_no_device_and_push_off(
    client: TestClient, staff_headers: dict
) -> None:
    result = send_test(client, staff_headers)
    assert result["push_enabled"] is False and result["devices"] == 0
    assert result["notification"]["url"] == "/notifications"

    assert client.get(f"{API}/notifications/summary", headers=staff_headers).json() == {"unread": 1}
    (row,) = inbox(client, staff_headers)
    assert (
        row["title"] == "آزمائشی پیغام / Test notification"
        and row["read_at"] is None
        and row["kind"] == "test"
    )

    read = client.post(f"{API}/notifications/{row['id']}/read", headers=staff_headers).json()
    assert read["read_at"] is not None
    assert client.get(f"{API}/notifications/summary", headers=staff_headers).json() == {"unread": 0}
    assert inbox(client, staff_headers, unread=True) == []


def test_push_goes_to_every_device_of_the_user_in_addition(
    client: TestClient, staff_headers: dict, admin_headers: dict, channel: FakeChannel
) -> None:
    subscribe(client, staff_headers, Browser("https://fcm.googleapis.com/fcm/send/phone"))
    subscribe(client, staff_headers, Browser("https://fcm.googleapis.com/fcm/send/laptop"))
    subscribe(client, admin_headers, Browser("https://fcm.googleapis.com/fcm/send/admin-pc"))

    result = send_test(client, staff_headers)
    assert (result["devices"], result["delivered"], result["failed"]) == (2, 2, 0)
    assert sorted(endpoint[-5:] for endpoint, _ in channel.sent) == ["aptop", "phone"]
    message = channel.sent[0][1]
    assert (
        message.url == "/notifications" and message.notification_id == result["notification"]["id"]
    )
    assert len(inbox(client, staff_headers)) == 1 and inbox(client, admin_headers) == []

    device = client.get(f"{API}/push/subscriptions", headers=staff_headers).json()[0]
    assert device["last_success_at"] is not None and device["last_failure_at"] is None


def test_expired_subscriptions_are_removed_and_failures_are_kept_for_next_time(
    client: TestClient, staff_headers: dict, channel: FakeChannel, db: Session
) -> None:
    gone, flaky, fine = (
        f"https://fcm.googleapis.com/fcm/send/{name}" for name in ("gone", "flaky", "fine")
    )
    for endpoint in (gone, flaky, fine):
        subscribe(client, staff_headers, Browser(endpoint))
    channel.fail_with = {gone: SubscriptionGone("410"), flaky: PushFailed("503")}

    result = send_test(client, staff_headers)
    assert (result["devices"], result["delivered"], result["failed"], result["removed"]) == (
        3, 1, 1, 1,
    )  # fmt: skip
    left = {
        d["endpoint"]: d
        for d in client.get(f"{API}/push/subscriptions", headers=staff_headers).json()
    }
    assert set(left) == {flaky, fine}
    assert left[flaky]["last_failure_at"] is not None and left[flaky]["last_success_at"] is None
    assert (
        db.scalar(select(PushSubscription.failure_count).where(PushSubscription.endpoint == flaky))
        == 1
    )
    # The notification itself was saved regardless.
    assert len(inbox(client, staff_headers)) == 1


def test_a_crashing_channel_never_loses_the_notification(
    client: TestClient, staff_headers: dict, channel: FakeChannel
) -> None:
    browser = Browser()
    subscribe(client, staff_headers, browser)
    channel.fail_with = {browser.endpoint: RuntimeError("boom")}
    result = send_test(client, staff_headers)
    assert (result["delivered"], result["failed"]) == (0, 1)
    assert len(inbox(client, staff_headers)) == 1


def test_only_an_administrator_tests_somebody_elses_notifications(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    manager_headers: dict,
    staff: User,
    admin: User,
    channel: FakeChannel,
) -> None:
    subscribe(client, staff_headers, Browser())
    for headers in (staff_headers, manager_headers):
        response = client.post(
            f"{API}/notifications/test", json={"user_id": admin.id}, headers=headers
        )
        assert response.status_code == 403
    assert inbox(client, admin_headers) == []

    result = send_test(client, admin_headers, staff.id)
    assert (result["devices"], result["delivered"]) == (1, 1)
    (row,) = inbox(client, staff_headers)
    assert row["body"].endswith("/ Sent by an administrator to check that notifications reach you.")
    assert row["body"].startswith("ایڈمن")
    assert inbox(client, admin_headers) == []  # it went to the staff member, not the sender

    missing = client.post(
        f"{API}/notifications/test", json={"user_id": 999999}, headers=admin_headers
    )
    assert missing.status_code == 404


def test_a_deactivated_user_is_not_pushed_to(
    client: TestClient, staff_headers: dict, admin_headers: dict, staff: User, db: Session,
    channel: FakeChannel,
) -> None:  # fmt: skip
    subscribe(client, staff_headers, Browser())
    staff.is_active = False
    db.commit()
    rows, report = notification_service.send(
        db, [staff.id], kind=NotificationKind.TEST, title="t", body="b", url="/"
    )
    assert report.devices == 0 and channel.sent == [] and len(rows) == 1


def test_an_inbox_is_private(client: TestClient, staff_headers: dict, admin_headers: dict) -> None:
    mine = send_test(client, staff_headers)["notification"]
    assert inbox(client, admin_headers) == []
    response = client.post(f"{API}/notifications/{mine['id']}/read", headers=admin_headers)
    assert response.status_code == 404
    client.post(f"{API}/notifications/read-all", headers=admin_headers)
    assert client.get(f"{API}/notifications/summary", headers=staff_headers).json() == {"unread": 1}

    response = client.post(f"{API}/notifications/read-all", headers=staff_headers)
    assert response.json() == {"unread": 0}
    assert inbox(client, staff_headers)[0]["read_at"] is not None


def test_a_notification_only_links_into_the_app(db: Session, staff: User) -> None:
    for url in ("https://example.com/", "//example.com", "alerts"):
        with pytest.raises(ValueError):
            notification_service.notify(
                db, [staff.id], kind=NotificationKind.TEST, title="t", body="b", url=url
            )


def test_old_notifications_are_pruned(db: Session, staff: User) -> None:
    old = datetime.now(UTC) - timedelta(days=get_settings().notification_keep_days + 1)
    row = {"user_id": staff.id, "kind": NotificationKind.TEST, "body": "", "url": "/"}
    db.add_all([Notification(title="old", created_at=old, **row), Notification(title="new", **row)])
    db.commit()
    assert notification_service.prune(db) == 1
    assert [n.title for n in db.scalars(select(Notification))] == ["new"]


# --- alerts tell the people who manage them ---------------------------------------------------


def test_new_alerts_notify_administrators_once_with_counts_only(
    client: TestClient,
    db: Session,
    admin: User,
    staff: User,
    department: Department,
    admin_headers: dict,
    staff_headers: dict,
    channel: FakeChannel,
) -> None:
    second_admin = make_user(db, "admin2", Role.ADMIN)
    make_user(db, "gone", Role.ADMIN, is_active=False)
    subscribe(client, admin_headers, Browser())
    category = Category(name="Medical", code="MED")
    db.add(category)
    db.commit()
    today = clock.today()
    for number in (1, 2):
        db.add(
            Item(
                asset_id=f"PIMS-MED-2026-00000{number}",
                name=f"Secret ventilator {number}",
                category_id=category.id,
                department_id=department.id,
                created_by_id=admin.id,
                warranty_expiry=today + timedelta(days=3),
            )
        )
    db.commit()

    result = alert_service.run_check(db, senders=[])
    assert len(result.created) == 2 and {a.alert_type for a in result.created} == {
        AlertType.WARRANTY_EXPIRY
    }
    assert db.query(Alert).count() == 2

    (row,) = inbox(client, admin_headers)
    assert (row["title"], row["body"], row["url"], row["kind"]) == (
        "2 new alerts", "Warranty expiring: 2", "/alerts", "alerts",
    )  # fmt: skip
    assert len(inbox(client, auth_headers(client, second_admin))) == 1
    assert inbox(client, staff_headers) == []  # staff do not manage alerts

    # One push for the batch, and nothing in it identifies an item.
    ((_, message),) = channel.sent
    assert "Secret" not in json.dumps(message.payload()) and "PIMS-MED" not in json.dumps(
        message.payload()
    )

    # Nothing new on the next run: nobody is told again.
    alert_service.run_check(db, senders=[])
    assert len(inbox(client, admin_headers)) == 1 and len(channel.sent) == 1


# --- a batch goes out side by side, on one set of connections, against a deadline -------


class SlowChannel(FakeChannel):
    def __init__(self, seconds: float) -> None:
        super().__init__()
        self.seconds = seconds

    def send(self, subscription: PushSubscription, message: PushMessage) -> None:
        time.sleep(self.seconds)
        super().send(subscription, message)


def _devices(db: Session, user: User, count: int) -> None:
    db.add_all(
        PushSubscription(
            user_id=user.id,
            channel=PushChannelName.WEBPUSH,
            endpoint=f"https://fcm.googleapis.com/fcm/send/device-{n}",
            p256dh="k",
            auth="a",
        )
        for n in range(count)
    )
    db.commit()


def _saved(db: Session, user: User) -> list[Notification]:
    rows = notification_service.notify(
        db, [user.id], kind=NotificationKind.TEST, title="Hello", body="There", url="/alerts"
    )
    db.commit()
    return rows


def test_pushes_of_one_batch_go_out_side_by_side(db: Session, staff: User) -> None:
    _devices(db, staff, 6)
    slow = SlowChannel(0.3)
    started = time.monotonic()
    report = notification_service.deliver(db, _saved(db, staff), {PushChannelName.WEBPUSH: slow})
    # One after another this is 1.8 s.
    assert time.monotonic() - started < 1.2
    assert (report.devices, report.delivered, report.failed) == (6, 6, 0)
    assert len(slow.sent) == 6


def test_a_batch_that_outruns_its_deadline_is_dropped_not_waited_for(
    db: Session, staff: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _devices(db, staff, 4)
    monkeypatch.setattr(get_settings(), "push_delivery_deadline_seconds", 0.2)
    monkeypatch.setattr(get_settings(), "push_concurrency", 2)
    started = time.monotonic()
    report = notification_service.deliver(
        db, _saved(db, staff), {PushChannelName.WEBPUSH: SlowChannel(1.0)}
    )
    assert time.monotonic() - started < 0.8  # did not wait for the push service
    assert (report.devices, report.delivered, report.failed, report.removed) == (4, 0, 4, 0)
    # Not having been tried in time says nothing about the device.
    assert set(db.scalars(select(PushSubscription.failure_count))) == {0}
    # The notification itself is in the inbox regardless.
    assert db.scalar(select(Notification.id).where(Notification.user_id == staff.id)) is not None
    time.sleep(1.1)  # let the abandoned sends finish before the next test


def test_a_batch_shares_one_set_of_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    channel, _ = vapid_channel()
    made: list = []

    class FakeClient:
        def __init__(self, **options: object) -> None:
            self.options, self.posts, self.closed = options, [], False
            made.append(self)

        def post(self, url: str, **kwargs: object) -> httpx.Response:
            self.posts.append(url)
            return httpx.Response(201)

        def close(self) -> None:
            self.closed = True

    def fresh_connection(url: str, **kwargs: object) -> httpx.Response:
        raise AssertionError("a new connection was made for one push")

    monkeypatch.setattr(webpush.httpx, "Client", FakeClient)
    monkeypatch.setattr(webpush.httpx, "post", fresh_connection)
    channel.open()
    channel.open()  # asked twice, opened once
    for _ in range(3):
        channel.send(subscription_for(Browser()), MESSAGE)
    channel.close()
    assert len(made) == 1 and len(made[0].posts) == 3 and made[0].closed
    assert made[0].options["follow_redirects"] is False
