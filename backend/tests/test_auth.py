from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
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


@pytest.mark.parametrize("algorithm", ["none", "HS512"])
def test_a_token_with_another_algorithm_is_rejected(
    client: TestClient, staff: User, algorithm: str
) -> None:
    """`alg: none` (no signature at all) and a different algorithm signed with
    the real secret: only the one pinned algorithm is accepted."""
    claims = {
        "sub": str(staff.id),
        "type": "access",
        "jti": "x",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    key = None if algorithm == "none" else get_settings().jwt_secret
    forged = jwt.encode(claims, key, algorithm=algorithm)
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


# --- audit fixes: token reuse, weak secrets, throttle ------------------------------------


def _refresh(client: TestClient, token: str) -> int:
    return client.post(f"{API}/auth/refresh", json={"refresh_token": token}).status_code


def test_a_refresh_token_replayed_long_after_it_was_exchanged_signs_everyone_out(
    client: TestClient, db: Session, staff: User
) -> None:
    from sqlalchemy import select

    from app.models.user import RefreshToken

    first = login(client, "staff")
    second = client.post(
        f"{API}/auth/refresh", json={"refresh_token": first["refresh_token"]}
    ).json()

    def live() -> int:
        db.expire_all()
        rows = db.scalars(select(RefreshToken).where(RefreshToken.user_id == staff.id)).all()
        return sum(row.revoked_at is None for row in rows)

    # Two tabs racing: the loser is refused, the winner's session lives on.
    assert _refresh(client, first["refresh_token"]) == 401
    assert live() == 1

    # The same token presented minutes later has been copied by someone.
    rows = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == staff.id).order_by(RefreshToken.id)
    ).all()
    earlier = rows[0].revoked_at - timedelta(minutes=5)
    rows[0].revoked_at = earlier
    rows[1].created_at = earlier
    db.commit()
    assert _refresh(client, first["refresh_token"]) == 401
    assert live() == 0
    assert _refresh(client, second["refresh_token"]) == 401


def test_a_signed_out_token_presented_again_leaves_other_devices_alone(
    client: TestClient, db: Session, staff: User
) -> None:
    from sqlalchemy import select

    from app.models.user import RefreshToken

    phone = login(client, "staff")
    desk = login(client, "staff")
    client.post(f"{API}/auth/logout", json={"refresh_token": desk["refresh_token"]})
    for row in db.scalars(select(RefreshToken).where(RefreshToken.revoked_at.is_not(None))):
        row.revoked_at -= timedelta(minutes=5)
    db.commit()
    assert _refresh(client, desk["refresh_token"]) == 401
    assert _refresh(client, phone["refresh_token"]) == 200


def test_production_refuses_weak_secrets_and_other_modes_accept_them() -> None:
    import pytest
    from pydantic import ValidationError

    from app.core.config import Settings

    strong = {
        "jwt_secret": "f" * 64,
        "postgres_password": "a-long-database-password",
        "seed_admin_password": "Quite-Long-Enough-1",
        "seed_staff1_password": None,
        "seed_staff2_password": None,
    }
    assert Settings(app_env="production", **strong).app_env == "production"

    weak = {
        "jwt_secret": "change-me-generate-with-openssl-rand-hex-32",
        "postgres_password": "change-me-db",
        "seed_admin_password": "12345678",
        "seed_staff1_password": "1234",
        "seed_staff2_password": "password",
    }
    for name, value in weak.items():
        with pytest.raises(ValidationError) as refused:
            Settings(app_env="production", **{**strong, name: value})
        message = str(refused.value.errors()[0]["msg"])
        assert name.upper() in message, message
        assert value not in message  # the setting is named, never its value
    # Development and test start with all of them.
    for mode in ("development", "test"):
        assert Settings(app_env=mode, **weak).app_env == mode


def test_a_bare_number_is_not_a_local_model_address() -> None:
    import pytest
    from pydantic import ValidationError

    from app.core.config import Settings

    assert Settings(ai_vlm_base_url="http://vllm:8000").ai_vlm_base_url == "http://vllm:8000"
    with pytest.raises(ValidationError):
        Settings(ai_vlm_base_url="http://134744072:8000")  # 8.8.8.8 written as one number


def test_sign_in_attempts_for_one_username_are_taken_one_at_a_time(
    client: TestClient, db: Session, staff: User, monkeypatch
) -> None:
    from app.services import login_throttle

    order: list[str] = []
    real_lock, real_check = login_throttle.lock, login_throttle.check
    monkeypatch.setattr(login_throttle, "lock", lambda *a: (order.append("lock"), real_lock(*a))[1])
    monkeypatch.setattr(
        login_throttle, "check", lambda *a: (order.append("check"), real_check(*a))[1]
    )
    wrong = client.post(f"{API}/auth/login", json={"username": "staff", "password": "nope-nope"})
    assert wrong.status_code == 401
    assert order == ["lock", "check"]  # counted only once the earlier attempt is recorded


# --- having to change a default password, and tokens older than a password ------------


def weak(db: Session, user: User, password: str = "1234") -> None:
    user.password_hash = hash_password(password)
    db.commit()


def test_a_new_account_chooses_its_own_password_in_production(
    client: TestClient, admin_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever set the first password must not keep knowing it."""
    monkeypatch.setattr(get_settings(), "app_env", "production")
    created = client.post(
        f"{API}/users",
        headers=admin_headers,
        json={
            "full_name": "New Nurse",
            "username": "new.nurse",
            "password": "a-good-first-password",
            "role": "staff",
        },
    )
    assert created.status_code == 201, created.text
    headers = bearer(login(client, "new.nurse", "a-good-first-password")["access_token"])
    assert client.get(f"{API}/auth/me", headers=headers).json()["must_change_password"] is True


def test_a_weak_password_must_be_changed_in_production_only(
    client: TestClient, db: Session, staff: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    weak(db, staff)
    # Development and test: a weak password is just a password.
    relaxed = bearer(login(client, "staff", "1234")["access_token"])
    assert client.get(f"{API}/auth/me", headers=relaxed).json()["must_change_password"] is False
    assert client.get(f"{API}/notifications", headers=relaxed).status_code == 200

    monkeypatch.setattr(get_settings(), "app_env", "production")
    headers = bearer(login(client, "staff", "1234")["access_token"])
    # Who am I still answers - that is how a client learns what to do next.
    me = client.get(f"{API}/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["must_change_password"] is True
    for method, path in (
        ("get", "/notifications"),
        ("get", "/items"),
        ("get", "/area-checks/my/status"),
        ("post", "/notifications/test"),
    ):
        refused = getattr(client, method)(f"{API}{path}", headers=headers)
        assert refused.status_code == 403, path
        assert refused.json()["detail"] == "Change your password to continue."

    # A new password that is itself too short is not a way out.
    short = client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": "1234", "new_password": "4321"},
    )
    assert short.status_code == 422
    changed = client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": "1234", "new_password": "a-brand-new-password"},
    )
    assert changed.status_code == 200
    fresh = bearer(changed.json()["access_token"])
    assert client.get(f"{API}/auth/me", headers=fresh).json()["must_change_password"] is False
    assert client.get(f"{API}/notifications", headers=fresh).status_code == 200
    # Signing in with the good password does not ask again.
    again = bearer(login(client, "staff", "a-brand-new-password")["access_token"])
    assert client.get(f"{API}/items", headers=again).status_code == 200

    # Somebody with a proper password is never asked.
    db.refresh(staff)
    assert staff.must_change_password is False and staff.password_changed_at is not None


def test_a_password_set_by_somebody_else_must_be_changed_in_production(
    client: TestClient,
    db: Session,
    staff: User,
    admin_headers: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = f"{API}/users/{staff.id}/reset-password"
    body = {"new_password": "chosen-by-the-admin"}
    assert client.post(url, json=body, headers=admin_headers).status_code == 204
    db.refresh(staff)
    assert staff.must_change_password is False  # not outside production

    monkeypatch.setattr(get_settings(), "app_env", "production")
    assert client.post(url, json=body, headers=admin_headers).status_code == 204
    db.refresh(staff)
    assert staff.must_change_password is True
    headers = bearer(login(client, "staff", "chosen-by-the-admin")["access_token"])
    assert client.get(f"{API}/items", headers=headers).status_code == 403
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 200


def test_an_access_token_from_before_a_password_reset_stops_working(
    client: TestClient, db: Session, staff: User, admin_headers: dict
) -> None:
    old = bearer(login(client, "staff")["access_token"])
    assert client.get(f"{API}/auth/me", headers=old).status_code == 200

    reset = client.post(
        f"{API}/users/{staff.id}/reset-password",
        json={"new_password": "chosen-by-the-admin"},
        headers=admin_headers,
    )
    assert reset.status_code == 204
    # Tokens carry whole seconds: put the change clearly after the old token.
    db.refresh(staff)
    staff.password_changed_at += timedelta(seconds=2)
    db.commit()
    assert client.get(f"{API}/auth/me", headers=old).status_code == 401
    staff.password_changed_at -= timedelta(seconds=2)  # back to the real moment
    db.commit()

    # The session that changes its own password keeps working with the pair
    # it is handed back.
    mine = login(client, "staff", "chosen-by-the-admin")
    changed = client.post(
        f"{API}/auth/change-password",
        headers=bearer(mine["access_token"]),
        json={"current_password": "chosen-by-the-admin", "new_password": "chosen-by-myself"},
    )
    assert changed.status_code == 200
    kept = bearer(changed.json()["access_token"])
    assert client.get(f"{API}/auth/me", headers=kept).status_code == 200
