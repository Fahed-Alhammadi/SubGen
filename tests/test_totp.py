"""Two-factor sign-in enabled from Settings: setup, two-step login, disabling."""

import time

import pytest
from conftest import TEST_PASSWORD, TEST_USER, login

from subgen import security


@pytest.fixture(autouse=True)
def _fresh_counter(monkeypatch):
    monkeypatch.setattr(security, "_last_totp_counter", -1)


def code(secret: str, offset: int = 0) -> str:
    return security._totp_at(secret, int(time.time()) // 30 + offset)


def enable(auth_client) -> str:
    setup = auth_client.post("/api/totp/setup").json()
    assert setup["uri"].startswith("otpauth://totp/SubGen:admin?secret=")
    response = auth_client.post("/api/totp/enable", json={"secret": setup["secret"], "code": code(setup["secret"])})
    assert response.status_code == 200 and response.json()["enabled"] is True
    return setup["secret"]


class TestSetup:
    def test_off_by_default_and_login_is_one_step(self, client):
        assert login(client).json() == {"ok": True}
        assert client.get("/api/totp").json() == {"enabled": False, "managed_by_env": False}
        assert client.get("/api/session").json()["totp_enabled"] is False

    def test_wrong_code_does_not_enable(self, auth_client):
        secret = auth_client.post("/api/totp/setup").json()["secret"]
        response = auth_client.post("/api/totp/enable", json={"secret": secret, "code": "000000"})
        assert response.status_code == 422
        assert auth_client.get("/api/totp").json()["enabled"] is False

    def test_enable_then_setup_again_is_409(self, auth_client):
        enable(auth_client)
        assert auth_client.get("/api/session").json()["totp_enabled"] is True
        assert auth_client.post("/api/totp/setup").status_code == 409

    def test_setup_needs_session_and_csrf(self, client):
        assert client.post("/api/totp/setup").status_code == 401

    def test_disable_needs_a_valid_code(self, auth_client):
        secret = enable(auth_client)
        assert auth_client.post("/api/totp/disable", json={"code": "000000"}).status_code == 422
        response = auth_client.post("/api/totp/disable", json={"code": code(secret, 1)})
        assert response.status_code == 200 and response.json()["enabled"] is False


class TestTwoStepLogin:
    def test_password_then_code(self, auth_client):
        secret = enable(auth_client)
        auth_client.cookies.clear()
        first = login(auth_client)
        assert first.status_code == 200 and first.json() == {"ok": False, "totp_required": True}
        assert "subgen_session" not in auth_client.cookies
        assert auth_client.get("/api/session").status_code == 401
        second = auth_client.post("/api/login/totp", data={"totp_code": code(secret, 1)})
        assert second.status_code == 200 and second.json() == {"ok": True}
        assert auth_client.get("/api/session").json()["user"] == TEST_USER

    def test_wrong_code_is_401(self, auth_client):
        enable(auth_client)
        auth_client.cookies.clear()
        login(auth_client)
        response = auth_client.post("/api/login/totp", data={"totp_code": "000000"})
        assert response.status_code == 401
        assert "subgen_session" not in auth_client.cookies

    def test_code_step_without_password_step_is_401(self, auth_client):
        secret = enable(auth_client)
        auth_client.cookies.clear()
        response = auth_client.post("/api/login/totp", data={"totp_code": code(secret, 1)})
        assert response.status_code == 401 and "expired" in response.json()["detail"]

    def test_wrong_password_never_reaches_code_step(self, auth_client):
        enable(auth_client)
        auth_client.cookies.clear()
        response = login(auth_client, password="wrong-password-123")
        assert response.status_code == 401
        assert "subgen_pending" not in auth_client.cookies

    def test_code_in_the_same_request_still_works(self, auth_client):
        secret = enable(auth_client)
        auth_client.cookies.clear()
        response = auth_client.post(
            "/api/login", data={"username": TEST_USER, "password": TEST_PASSWORD, "totp_code": code(secret, 1)}
        )
        assert response.json() == {"ok": True}

    def test_codes_are_single_use(self, auth_client):
        secret = enable(auth_client)
        auth_client.cookies.clear()
        login(auth_client)
        assert auth_client.post("/api/login/totp", data={"totp_code": code(secret, 1)}).status_code == 200
        auth_client.cookies.clear()
        login(auth_client)
        assert auth_client.post("/api/login/totp", data={"totp_code": code(secret, 1)}).status_code == 401

    def test_code_step_is_rate_limited(self, auth_client):
        enable(auth_client)
        auth_client.cookies.clear()
        login(auth_client)
        statuses = [auth_client.post("/api/login/totp", data={"totp_code": "000000"}).status_code for _ in range(6)]
        assert statuses[-1] == 429


class TestEnvSecret:
    def test_env_secret_is_enforced_and_not_removable(self, auth_client, monkeypatch):
        from pydantic import SecretStr

        monkeypatch.setattr(security.settings, "totp_secret", SecretStr("JBSWY3DPEHPK3PXP"))
        assert auth_client.get("/api/totp").json() == {"enabled": True, "managed_by_env": True}
        assert auth_client.post("/api/totp/disable", json={"code": "000000"}).status_code == 409
