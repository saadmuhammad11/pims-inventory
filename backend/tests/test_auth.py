from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.user import User
from tests.conftest import PASSWORD, login

API = "/api/v1"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_login_returns_working_token_pair(client: TestClient, staff: User) -> None:
    tokens = login(client, "staff")
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 15 * 60

    me = client.get(f"{API}/auth/me", headers=bearer(tokens["access_token"]))
    assert me.status_code == 200
    assert me.json()["username"] == "staff"
    assert me.json()["role"] == "staff"
    assert "password_hash" not in me.json()


def test_login_is_case_insensitive_on_username(client: TestClient, staff: User) -> None:
    assert login(client, "  STAFF ")["access_token"]


def test_login_rejects_bad_credentials(client: TestClient, staff: User) -> None:
    for username, password in [("staff", "wrong-password"), ("nobody", PASSWORD)]:
        response = client.post(
            f"{API}/auth/login", json={"username": username, "password": password}
        )
        assert response.status_code == 401
        # Same message either way: do not reveal which usernames exist.
        assert response.json()["detail"] == "Incorrect username or password"


def test_inactive_user_cannot_log_in(client: TestClient, db: Session, staff: User) -> None:
    staff.is_active = False
    db.commit()
    response = client.post(f"{API}/auth/login", json={"username": "staff", "password": PASSWORD})
    assert response.status_code == 401


def test_protected_route_requires_a_valid_access_token(client: TestClient, staff: User) -> None:
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me", headers=bearer("garbage")).status_code == 401
    assert client.get(f"{API}/auth/me").headers["WWW-Authenticate"] == "Bearer"


def test_expired_access_token_is_rejected(client: TestClient, staff: User) -> None:
    expired = jwt.encode(
        {
            "sub": str(staff.id),
            "type": "access",
            "jti": "x",
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        get_settings().jwt_secret,
        algorithm="HS256",
    )
    assert client.get(f"{API}/auth/me", headers=bearer(expired)).status_code == 401


def test_token_signed_with_another_secret_is_rejected(client: TestClient, staff: User) -> None:
    forged = jwt.encode(
        {
            "sub": str(staff.id),
            "type": "access",
            "jti": "x",
            "role": "admin",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "some-other-secret-that-is-long-enough-000",
        algorithm="HS256",
    )
    assert client.get(f"{API}/auth/me", headers=bearer(forged)).status_code == 401


def test_refresh_token_cannot_be_used_as_access_token(client: TestClient, staff: User) -> None:
    tokens = login(client, "staff")
    assert client.get(f"{API}/auth/me", headers=bearer(tokens["refresh_token"])).status_code == 401


def test_access_token_cannot_be_used_as_refresh_token(client: TestClient, staff: User) -> None:
    tokens = login(client, "staff")
    response = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert response.status_code == 401


def test_refresh_rotates_and_old_refresh_token_stops_working(
    client: TestClient, staff: User
) -> None:
    tokens = login(client, "staff")

    refreshed = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]
    assert (
        client.get(f"{API}/auth/me", headers=bearer(new_tokens["access_token"])).status_code == 200
    )

    reused = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reused.status_code == 401


def test_logout_revokes_the_refresh_token(client: TestClient, staff: User) -> None:
    tokens = login(client, "staff")
    body = {"refresh_token": tokens["refresh_token"]}

    assert client.post(f"{API}/auth/logout", json=body).status_code == 204
    assert client.post(f"{API}/auth/refresh", json=body).status_code == 401
    # Logging out twice is not an error.
    assert client.post(f"{API}/auth/logout", json=body).status_code == 204


def test_change_password(client: TestClient, staff: User) -> None:
    other_device = login(client, "staff")
    tokens = login(client, "staff")
    headers = bearer(tokens["access_token"])

    wrong = client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": "not-it", "new_password": "a-brand-new-password"},
    )
    assert wrong.status_code == 400

    too_short = client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert too_short.status_code == 422

    changed = client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "a-brand-new-password"},
    )
    assert changed.status_code == 200

    # Old password is dead, new one works, other sessions are signed out,
    # and the session that made the change got a usable new pair.
    old = client.post(f"{API}/auth/login", json={"username": "staff", "password": PASSWORD})
    assert old.status_code == 401
    assert login(client, "staff", "a-brand-new-password")
    stale = client.post(
        f"{API}/auth/refresh", json={"refresh_token": other_device["refresh_token"]}
    )
    assert stale.status_code == 401
    fresh = client.post(
        f"{API}/auth/refresh", json={"refresh_token": changed.json()["refresh_token"]}
    )
    assert fresh.status_code == 200


def test_change_password_requires_authentication(client: TestClient) -> None:
    response = client.post(
        f"{API}/auth/change-password",
        json={"current_password": "x", "new_password": "a-brand-new-password"},
    )
    assert response.status_code == 401
