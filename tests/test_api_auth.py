import pytest
from conftest import TEST_PASSWORD, login
from fastapi.testclient import TestClient

from subgen import main


class TestLogin:
    def test_successful_login_sets_session_and_csrf_cookies(self, client):
        response = login(client)
        assert response.status_code == 200 and response.json() == {"ok": True}
        cookies = response.headers.get_list("set-cookie")
        session = next(c for c in cookies if c.startswith("subgen_session="))
        csrf = next(c for c in cookies if c.startswith("subgen_csrf="))
        assert "HttpOnly" in session and "HttpOnly" not in csrf
        assert all("SameSite=strict" in c for c in (session, csrf))
        assert client.get("/api/session").json()["user"] == "admin"

    @pytest.mark.parametrize(("username", "password"), [("admin", "wrong-password-123"), ("root", TEST_PASSWORD)])
    def test_bad_credentials(self, client, username, password):
        response = login(client, password=password, username=username)
        assert response.status_code == 401
        assert "subgen_session" not in client.cookies
        assert client.get("/api/session").status_code == 401

    def test_missing_form_fields_is_422(self, client):
        response = client.post("/api/login", data={"username": "admin"})
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], str)

    def test_rate_limited_after_repeated_failures(self, client):
        for _ in range(5):
            assert login(client, password="wrong-password-123").status_code == 401
        response = login(client)  # even the right password is refused now
        assert response.status_code == 429

    def test_successful_login_resets_failure_counter(self, client):
        for _ in range(4):
            login(client, password="wrong-password-123")
        assert login(client).status_code == 200
        for _ in range(4):
            assert login(client, password="wrong-password-123").status_code == 401
        assert login(client).status_code == 200

    def test_failures_are_audited(self, auth_client):
        login(auth_client, password="wrong-password-123")
        actions = [item["action"] for item in auth_client.get("/api/audit").json()["items"]]
        assert "auth.failed" in actions and "auth.login" in actions

    def test_non_ascii_username_is_rejected_cleanly(self, monkeypatch):
        monkeypatch.setattr(main, "worker_loop", lambda *_: None)
        monkeypatch.setattr(main, "maintenance_loop", lambda *_: None)
        with TestClient(main.app, raise_server_exceptions=False) as raw:
            response = raw.post("/api/login", data={"username": "adminé", "password": TEST_PASSWORD})
        assert response.status_code == 401


class TestSessionAndCsrf:
    def test_api_requires_session(self, client):
        assert client.get("/api/jobs").status_code == 401
        assert client.get("/api/settings").status_code == 401

    def test_mutation_without_session_is_401(self, client):
        assert client.post("/api/libraries/scan").status_code == 401

    def test_mutation_without_csrf_header_is_403(self, auth_client):
        del auth_client.headers["x-csrf-token"]
        response = auth_client.post("/api/libraries/scan")
        assert response.status_code == 403
        assert response.json() == {"detail": "Invalid CSRF token"}

    def test_mutation_with_wrong_csrf_header_is_403(self, auth_client):
        auth_client.headers["x-csrf-token"] = "not-the-token"
        assert auth_client.put("/api/settings", json={"values": {}}).status_code == 403

    def test_mutation_with_csrf_header_succeeds(self, auth_client):
        assert auth_client.post("/api/libraries/scan").status_code == 200

    def test_get_does_not_need_csrf(self, auth_client):
        del auth_client.headers["x-csrf-token"]
        assert auth_client.get("/api/jobs").status_code == 200

    def test_tampered_session_cookie_is_rejected(self, auth_client):
        # Replace the cookie on its own domain: newer test clients store cookies under "testserver.local",
        # so a set() without the domain adds a second cookie and the valid one is still sent.
        domain = next(c.domain for c in auth_client.cookies.jar if c.name == "subgen_session")
        auth_client.cookies.set("subgen_session", auth_client.cookies["subgen_session"][:-2] + "xx", domain=domain)
        assert auth_client.get("/api/session").status_code == 401

    def test_logout_revokes_sessions(self, auth_client):
        old_session = auth_client.cookies["subgen_session"]
        domain = next(c.domain for c in auth_client.cookies.jar if c.name == "subgen_session")
        assert auth_client.post("/api/logout").status_code == 200
        auth_client.cookies.clear()
        auth_client.cookies.set("subgen_session", old_session, domain=domain)
        assert auth_client.get("/api/session").status_code == 401

    def test_non_ascii_csrf_header_is_403(self, monkeypatch):
        monkeypatch.setattr(main, "worker_loop", lambda *_: None)
        monkeypatch.setattr(main, "maintenance_loop", lambda *_: None)
        with TestClient(main.app, raise_server_exceptions=False) as raw:
            assert login(raw).status_code == 200
            response = raw.post("/api/libraries/scan", headers={"x-csrf-token": b"\xe9t\xe9"})
        assert response.status_code == 403


class TestPages:
    def test_home_redirects_to_login_when_logged_out(self, client):
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/login"

    def test_home_served_when_logged_in(self, auth_client):
        response = auth_client.get("/", follow_redirects=False)
        assert response.status_code == 200 and "text/html" in response.headers["content-type"]

    def test_login_page_redirects_home_when_logged_in(self, auth_client):
        response = auth_client.get("/login", follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/"

    def test_login_page_and_health_are_public(self, client):
        assert client.get("/login").status_code == 200
        assert client.get("/health").json() == {"status": "ok"}


class TestSecurityHeaders:
    @pytest.mark.parametrize("path", ["/health", "/login", "/api/session"])
    def test_headers_on_every_response(self, client, path):
        headers = client.get(path).headers
        csp = headers["content-security-policy"]
        assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp
        directives = {part.split()[0]: part.split()[1:] for part in csp.split("; ")}
        assert directives["script-src"] == ["'self'"]
        assert directives["style-src"] == ["'self'"]
        assert directives["object-src"] == ["'none'"]
        assert directives["frame-ancestors"] == ["'none'"]
        assert headers["x-frame-options"] == "DENY"
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "same-origin"
        assert headers["cross-origin-opener-policy"] == "same-origin"

    def test_api_and_pages_are_not_cached(self, auth_client):
        assert auth_client.get("/api/jobs").headers["cache-control"] == "no-store"
        assert auth_client.get("/login", follow_redirects=False).headers["cache-control"] == "no-store"

    def test_docs_are_disabled(self, client):
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
