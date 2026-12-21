"""0.8 simplified setup: generated secret key, automatic Secure cookies, proxy ranges and the limits that
moved from environment variables to Settings."""

import logging
import os
import stat
import subprocess
import sys

import pytest
from conftest import TEST_PASSWORD, login, make_file, save_settings
from pydantic import SecretStr, ValidationError
from sqlalchemy import select
from starlette.requests import Request

from subgen import pipeline, security, settings_store, storage
from subgen.config import Settings, load_secret_key
from subgen.db import Job
from subgen.media import scan_library

BASE = {"admin_password": TEST_PASSWORD}


def settings(**values) -> Settings:
    return Settings(_env_file=None, **{**BASE, **values})


def request(scheme: str = "http", headers: dict[str, str] | None = None, peer: str = "198.51.100.7") -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "method": "GET", "path": "/", "scheme": scheme, "headers": raw,
                    "client": (peer, 50000), "server": ("subgen", 8080), "query_string": b""})


class TestEnvironment:
    def test_only_the_password_is_required(self, monkeypatch):
        for key in [k for k in os.environ if k.startswith("SUBGEN_")]:
            monkeypatch.delenv(key)
        monkeypatch.setenv("SUBGEN_ADMIN_PASSWORD", TEST_PASSWORD)
        config = Settings(_env_file=None)
        assert config.secret_key is None and config.secure_cookies is None
        monkeypatch.delenv("SUBGEN_ADMIN_PASSWORD")
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    @pytest.mark.parametrize("value", ["", "  "])
    def test_empty_secret_key_means_generate(self, value):
        assert settings(secret_key=value).secret_key is None

    def test_short_secret_key_is_rejected(self):
        with pytest.raises(ValidationError, match="32 characters"):
            settings(secret_key="too-short")

    @pytest.mark.parametrize(("value", "expected"), [("auto", None), ("", None), ("AUTO", None), ("true", True),
                                                     ("false", False)])
    def test_secure_cookies_accepts_auto(self, value, expected):
        assert settings(secure_cookies=value).secure_cookies is expected

    def test_trusted_proxies_accept_ranges(self):
        config = settings(trusted_proxies="127.0.0.1, 172.18.0.0/16 ,fd00::/8")
        assert [str(n) for n in config.proxy_networks] == ["127.0.0.1/32", "172.18.0.0/16", "fd00::/8"]

    def test_bad_trusted_proxy_is_rejected_with_its_name(self):
        with pytest.raises(ValidationError, match="nginx"):
            settings(trusted_proxies="127.0.0.1,nginx")

    def test_values_are_normalised(self):
        config = settings(log_level="debug", whisper_device="CUDA", whisper_compute_type="INT8")
        assert (config.log_level, config.whisper_device, config.whisper_compute_type) == ("DEBUG", "cuda", "int8")
        assert settings(log_level="warn").log_level == "WARNING"
        assert settings(whisper_compute_type="default").whisper_compute_type == "default"

    def test_cached_values_are_copies(self):
        settings_store.current()["max_upload_mb"] = 1
        assert settings_store.current()["max_upload_mb"] == 20480

    @pytest.mark.parametrize(("key", "value"), [("log_level", "verbose"), ("whisper_compute_type", "fp8"),
                                                ("whisper_device", "gpu")])
    def test_unknown_values_are_rejected(self, key, value):
        with pytest.raises(ValidationError):
            settings(**{key: value})


class TestSecretKey:
    def test_generated_once_and_reused(self, tmp_path):
        config = settings(config_dir=tmp_path / "config", secret_key=None)
        first = load_secret_key(config)
        path = tmp_path / "config" / "secret_key"
        assert len(first) >= 32 and path.read_text().strip() == first
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert load_secret_key(config) == first
        assert [p.name for p in path.parent.iterdir()] == ["secret_key"]  # no staging files left

    def test_environment_wins_and_writes_nothing(self, tmp_path):
        config = settings(config_dir=tmp_path, secret_key="k" * 40)
        assert load_secret_key(config) == "k" * 40
        assert not (tmp_path / "secret_key").exists()

    def test_damaged_file_is_replaced(self, tmp_path):
        (tmp_path / "secret_key").write_text("short\n")
        key = load_secret_key(settings(config_dir=tmp_path, secret_key=None))
        assert len(key) >= 32 and (tmp_path / "secret_key").read_text().strip() == key


class TestSecureCookies:
    @pytest.fixture(autouse=True)
    def automatic(self, monkeypatch):
        monkeypatch.setattr(security.settings, "secure_cookies", None)

    @pytest.mark.parametrize(("scheme", "headers", "expected"), [
        ("http", {}, False),
        ("https", {}, True),
        ("http", {"X-Forwarded-Proto": "https"}, True),
        ("http", {"X-Forwarded-Proto": "HTTPS, http"}, True),
        ("http", {"X-Forwarded-Proto": "http"}, False),
        ("http", {"Forwarded": "for=203.0.113.9; proto=https"}, True),
        ("http", {"Forwarded": "for=203.0.113.9;proto=http"}, False),
    ])
    def test_automatic(self, scheme, headers, expected):
        assert security.secure_cookies(request(scheme, headers)) is expected

    @pytest.mark.parametrize("forced", [True, False])
    def test_environment_overrides(self, monkeypatch, forced):
        monkeypatch.setattr(security.settings, "secure_cookies", forced)
        assert security.secure_cookies(request("https" if not forced else "http")) is forced

    def test_plain_http_login_cookies_are_not_secure(self, client):
        cookies = login(client).headers.get_list("set-cookie")
        assert cookies and not any("secure" in c.lower() for c in cookies)
        assert client.get("/api/session").status_code == 200  # the browser keeps them over HTTP

    def test_login_behind_https_proxy_sets_secure(self, client):
        response = client.post("/api/login", data={"username": "admin", "password": TEST_PASSWORD},
                               headers={"X-Forwarded-Proto": "https"})
        cookies = response.headers.get_list("set-cookie")
        assert {c.split("=")[0] for c in cookies if "Secure" in c} >= {"subgen_session", "subgen_csrf"}


class TestTrustedProxyRanges:
    @pytest.fixture(autouse=True)
    def docker_network(self, monkeypatch):
        monkeypatch.setattr(security.settings, "trusted_proxies", "127.0.0.1,172.18.0.0/16")

    def test_proxy_in_range_passes_client_address(self):
        req = request(headers={"X-Forwarded-For": "203.0.113.9"}, peer="172.18.0.5")
        assert security.client_ip(req) == "203.0.113.9"

    def test_chain_of_trusted_proxies_is_skipped(self):
        req = request(headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.9, 172.18.0.9"}, peer="172.18.0.5")
        assert security.client_ip(req) == "203.0.113.9"

    def test_ipv4_mapped_peer_counts(self):
        req = request(headers={"X-Forwarded-For": "203.0.113.9"}, peer="::ffff:172.18.0.5")
        assert security.client_ip(req) == "203.0.113.9"

    @pytest.mark.parametrize("peer", ["172.19.0.5", "testclient", "unknown"])
    def test_other_peers_are_not_trusted(self, peer):
        req = request(headers={"X-Forwarded-For": "203.0.113.9"}, peer=peer)
        assert security.client_ip(req) == peer


class TestAllowedHosts:
    def test_unset_allows_any_host(self):
        assert settings().allowed_host_list == []

    def test_list_adds_the_loopback_names_for_the_health_check(self):
        hosts = settings(allowed_hosts=" SubGen.example.com, *.lan ,192.168.1.20").allowed_host_list
        assert hosts == ["subgen.example.com", "*.lan", "192.168.1.20", "localhost", "127.0.0.1", "[::1]"]

    @pytest.mark.parametrize("bad", ["https://subgen.example.com", "subgen.example.com:8080", "example.com/x",
                                     "*", "*.", ".example.com", "sub gen.lan"])
    def test_urls_ports_and_bare_wildcards_are_refused(self, bad):
        with pytest.raises(ValidationError, match="SUBGEN_ALLOWED_HOSTS"):
            settings(allowed_hosts=bad)

    def test_the_app_refuses_other_host_names(self, tmp_path):
        """A fresh process: the check is set up when the app module is imported."""
        script = (
            "from fastapi.testclient import TestClient\n"
            "from subgen.main import app\n"
            "client = TestClient(app)\n"
            "for host in ('subgen.example.com', 'tv.lan', 'localhost', '127.0.0.1:8080', 'evil.example'):\n"
            "    print(host, client.get('/health', headers={'Host': host}).status_code)\n"
        )
        env = {**os.environ, "SUBGEN_ALLOWED_HOSTS": "subgen.example.com,*.lan",
               "SUBGEN_CONFIG_DIR": str(tmp_path / "config"), "SUBGEN_MODEL_DIR": str(tmp_path / "models")}
        result = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True,
                                timeout=120, check=True)
        assert result.stdout.split() == [
            "subgen.example.com", "200", "tv.lan", "200", "localhost", "200", "127.0.0.1:8080", "200",
            "evil.example", "400",
        ]


class TestSettingsInTheUi:
    def test_moved_settings_are_in_the_schema(self, auth_client):
        groups = {f["key"]: f["group"] for f in auth_client.get("/api/settings").json()["schema"]}
        assert {k: groups.get(k) for k in (
            "whisper_device", "whisper_compute_type", "stable_file_seconds", "max_upload_mb", "min_free_mb",
            "log_level", "session_hours", "login_attempts", "login_window_seconds",
        )} == {
            "whisper_device": "transcription", "whisper_compute_type": "transcription",
            "stable_file_seconds": "scanning", "max_upload_mb": "workspace", "min_free_mb": "system",
            "log_level": "system", "session_hours": "security", "login_attempts": "security",
            "login_window_seconds": "security",
        }

    def test_environment_values_are_the_defaults(self, auth_client):
        schema = {f["key"]: f for f in auth_client.get("/api/settings").json()["schema"]}
        # conftest sets SUBGEN_WHISPER_DEVICE=cpu, SUBGEN_LOG_LEVEL=WARNING, SUBGEN_LOGIN_ATTEMPTS=5
        assert schema["whisper_device"]["default"] == "cpu"
        assert schema["log_level"]["default"] == "WARNING"
        assert schema["login_attempts"]["default"] == 5
        assert schema["session_hours"]["default"] == 24

    def test_out_of_range_environment_default_is_clamped(self):
        item = settings_store.Field("x", "system", "X", "int", 99999, min=1, max=720)
        assert settings_store._within_range(item).default == 720
        assert settings_store._within_range(settings_store.Field("y", "system", "Y", "bool", True)).default is True

    def test_invalid_choice_is_rejected(self, auth_client):
        response = auth_client.put("/api/settings", json={"values": {"whisper_device": "tpu"}})
        assert response.status_code == 422 and "Processing device" in response.json()["detail"]

    def test_system_info_reports_saved_device(self, auth_client):
        save_settings(whisper_device="cuda", whisper_compute_type="int8_float16")
        info = auth_client.get("/api/system").json()
        assert (info["device_mode"], info["compute_type"]) == ("cuda", "int8_float16")


class TestSavedLimitsApplyWithoutRestart:
    def test_session_length(self, client):
        save_settings(session_hours=2)
        session = next(c for c in login(client).headers.get_list("set-cookie") if c.startswith("subgen_session="))
        assert "Max-Age=7200" in session

    def test_session_length_applies_to_existing_sessions(self, auth_client, monkeypatch):
        assert auth_client.get("/api/session").status_code == 200
        monkeypatch.setattr(security, "session_seconds", lambda: -1)
        assert auth_client.get("/api/session").status_code == 401

    def test_login_attempts(self, client):
        save_settings(login_attempts=2)
        for _ in range(2):
            assert login(client, password="wrong-password-123").status_code == 401
        assert login(client).status_code == 429

    def test_login_window(self, client, monkeypatch):
        save_settings(login_attempts=1, login_window_seconds=10)
        assert login(client, password="wrong-password-123").status_code == 401
        clock = security.time.monotonic() + 11
        monkeypatch.setattr(security.time, "monotonic", lambda: clock)
        assert login(client).status_code == 200

    def test_free_disk_reserve(self, monkeypatch, tmp_path):
        monkeypatch.setattr(storage, "free_bytes", lambda _path: 600 * 1024 * 1024)
        save_settings(min_free_mb=512)
        storage.require_space(tmp_path, 50 * 1024 * 1024, "a test")
        save_settings(min_free_mb=1024)
        with pytest.raises(storage.NotEnoughSpace, match="1.0 GB spare"):
            storage.require_space(tmp_path, 0, "a test")

    def test_stable_file_time(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv", age=600)
        library = factory.library(media_dir)
        save_settings(stable_file_seconds=3600)
        assert scan_library(db, library)["queued"] == 0
        save_settings(stable_file_seconds=60)
        assert scan_library(db, library)["queued"] == 1
        assert len(db.scalars(select(Job)).all()) == 1

    def test_log_level(self):
        root = logging.getLogger()
        before = root.level
        try:
            save_settings(log_level="DEBUG")
            assert root.level == logging.DEBUG
            save_settings(log_level="ERROR")
            assert root.level == logging.ERROR
        finally:
            root.setLevel(before)


class TestDevice:
    @pytest.mark.parametrize(("values", "expected"), [
        ({"whisper_device": "cpu", "whisper_compute_type": "auto"}, ("cpu", "int8")),
        ({"whisper_device": "cuda", "whisper_compute_type": "auto"}, ("cuda", "float16")),
        ({"whisper_device": "cuda", "whisper_compute_type": "int8_float16"}, ("cuda", "int8_float16")),
        ({"whisper_device": "cpu", "whisper_compute_type": "float32"}, ("cpu", "float32")),
    ])
    def test_resolve(self, values, expected):
        assert pipeline.resolve_device(values) == expected

    @pytest.mark.parametrize(("gpus", "expected"), [(0, ("cpu", "int8")), (1, ("cuda", "float16"))])
    def test_auto_follows_the_gpu(self, monkeypatch, gpus, expected):
        monkeypatch.setattr(pipeline, "_cuda_devices", gpus)
        assert pipeline.resolve_device({"whisper_device": "auto", "whisper_compute_type": "auto"}) == expected

    def test_changing_the_device_reloads_models(self):
        engine = pipeline.Engine()
        engine.configure({"whisper_device": "cpu", "whisper_compute_type": "int8"})
        engine.whisper, engine.whisper_key = object(), ("repo", "cpu", "int8")
        engine.configure({"whisper_device": "cuda", "whisper_compute_type": "float16"})
        # load_whisper compares this key; a different device or precision loads the model again
        assert ("repo", engine.device, engine.compute) != engine.whisper_key


class TestTranslationDevice:
    """Whisper (CUDA 12) can see the GPU while torch (CUDA 13, driver 580+) can't: translate on the CPU then."""

    @pytest.fixture(autouse=True)
    def unchecked(self, monkeypatch):
        monkeypatch.setattr(pipeline, "_torch_cuda", None)

    def test_cpu_stays_cpu_without_asking_torch(self, monkeypatch):
        monkeypatch.setattr("torch.cuda.is_available", lambda: pytest.fail("torch was asked"))
        assert pipeline.translation_device("cpu") == "cpu"

    def test_gpu_when_torch_can_use_it(self, monkeypatch):
        monkeypatch.setattr("torch.cuda.is_available", lambda: True)
        assert pipeline.translation_device("cuda") == "cuda"

    def test_cpu_with_a_warning_when_the_driver_is_too_old(self, monkeypatch, caplog):
        monkeypatch.setattr("torch.cuda.is_available", lambda: False)
        with caplog.at_level(logging.WARNING, logger="subgen.pipeline"):
            assert pipeline.translation_device("cuda") == "cpu"
            assert pipeline.translation_device("cuda") == "cpu"
        warnings = [r for r in caplog.records if "driver 580" in r.getMessage()]
        assert len(warnings) == 1  # checked once, not on every job

    def test_a_broken_cuda_setup_falls_back_to_the_cpu(self, monkeypatch):
        def broken():
            raise RuntimeError("CUDA driver initialization failed")
        monkeypatch.setattr("torch.cuda.is_available", broken)
        assert pipeline.translation_device("cuda") == "cpu"

    def test_the_translator_loads_on_the_fallback_device(self, monkeypatch, tmp_path):
        monkeypatch.setattr("torch.cuda.is_available", lambda: False)
        (tmp_path / "config.json").write_text("{}")
        monkeypatch.setattr(pipeline, "translation_model_dir", lambda name: tmp_path)
        loaded = []
        monkeypatch.setattr(pipeline, "HuggingFaceTranslator", lambda path, device, batch: loaded.append(device))
        engine = pipeline.Engine()
        engine.device = "cuda"
        engine.load_translator({"translation_provider": "huggingface", "translation_model": "m",
                                "translation_batch_size": 8})
        assert loaded == ["cpu"] and engine.translator_key == ("m", "cpu", 8)


def test_secret_value_is_never_in_settings_repr():
    assert "k" * 40 not in repr(settings(secret_key=SecretStr("k" * 40)))


class TestSecretFiles:
    """SUBGEN_<NAME>_FILE reads a value from a file (Docker/Compose secrets)."""

    @pytest.fixture
    def clean_env(self, monkeypatch):
        for key in [k for k in os.environ if k.startswith("SUBGEN_")]:
            monkeypatch.delenv(key)
        return monkeypatch

    def test_password_and_key_from_files(self, clean_env, tmp_path):
        (tmp_path / "pw").write_text(TEST_PASSWORD + "\r\n")
        (tmp_path / "key").write_text("k" * 40 + "\n")
        (tmp_path / "user").write_text("owner")
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD_FILE", str(tmp_path / "pw"))
        clean_env.setenv("SUBGEN_SECRET_KEY_FILE", str(tmp_path / "key"))
        clean_env.setenv("SUBGEN_ADMIN_USERNAME_FILE", str(tmp_path / "user"))
        config = Settings(_env_file=None)
        assert config.admin_password.get_secret_value() == TEST_PASSWORD
        assert config.secret_key.get_secret_value() == "k" * 40
        assert config.admin_username == "owner"
        assert "admin_password_file" not in config.model_dump()

    def test_empty_variable_next_to_file_is_ignored(self, clean_env, tmp_path):
        (tmp_path / "pw").write_text(TEST_PASSWORD)
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD", "")
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD_FILE", str(tmp_path / "pw"))
        assert Settings(_env_file=None).admin_password.get_secret_value() == TEST_PASSWORD

    def test_both_set_is_refused(self, clean_env, tmp_path):
        (tmp_path / "pw").write_text(TEST_PASSWORD)
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD", TEST_PASSWORD)
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD_FILE", str(tmp_path / "pw"))
        with pytest.raises(ValidationError, match="not both"):
            Settings(_env_file=None)

    def test_missing_file_is_named(self, clean_env, tmp_path):
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD_FILE", str(tmp_path / "missing"))
        with pytest.raises(ValidationError, match="SUBGEN_ADMIN_PASSWORD_FILE: cannot read"):
            Settings(_env_file=None)

    def test_empty_file_is_refused(self, clean_env, tmp_path):
        (tmp_path / "pw").write_text("\r\n")
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD_FILE", str(tmp_path / "pw"))
        with pytest.raises(ValidationError, match="SUBGEN_ADMIN_PASSWORD_FILE: .* is empty"):
            Settings(_env_file=None)

    def test_short_password_in_file_is_still_rejected(self, clean_env, tmp_path):
        (tmp_path / "pw").write_text("short\n")
        clean_env.setenv("SUBGEN_ADMIN_PASSWORD_FILE", str(tmp_path / "pw"))
        with pytest.raises(ValidationError, match="12 characters"):
            Settings(_env_file=None)
