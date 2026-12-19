"""Shared fixtures for the SubGen backend test suite.

Configuration is read from environment variables at import time (``get_settings()`` is cached and
``subgen.db`` creates its engine on import), so the environment is prepared here, before any
``subgen`` module is imported. Everything lives in one session-scoped temporary directory that is
removed when the session ends.
"""

import atexit
import os
import secrets
import shutil
import tempfile
import time
from pathlib import Path

_ROOT = Path(tempfile.mkdtemp(prefix="subgen-tests-")).resolve()
atexit.register(shutil.rmtree, _ROOT, ignore_errors=True)

TEST_PASSWORD = "correct-horse-battery-staple"
TEST_USER = "admin"

for _key in [k for k in os.environ if k.startswith("SUBGEN_")]:
    del os.environ[_key]
os.environ.update({
    "SUBGEN_ADMIN_USERNAME": TEST_USER,
    "SUBGEN_ADMIN_PASSWORD": TEST_PASSWORD,
    "SUBGEN_SECRET_KEY": secrets.token_urlsafe(32),
    "SUBGEN_SECURE_COOKIES": "false",
    "SUBGEN_CONFIG_DIR": str(_ROOT / "config"),
    "SUBGEN_MODEL_DIR": str(_ROOT / "models"),
    "SUBGEN_MEDIA_ROOT": str(_ROOT / "media"),
    "SUBGEN_WHISPER_DEVICE": "cpu",
    "SUBGEN_WHISPER_COMPUTE_TYPE": "int8",
    "SUBGEN_WORKER_POLL_SECONDS": "3600",
    "SUBGEN_STABLE_FILE_SECONDS": "60",
    "SUBGEN_LOGIN_ATTEMPTS": "5",
    "SUBGEN_LOGIN_WINDOW_SECONDS": "300",
    "SUBGEN_TRUSTED_PROXIES": "127.0.0.1",
    "SUBGEN_LOG_LEVEL": "WARNING",
    "SUBGEN_AUTO_INSTALL_MODELS": "false",
})
(_ROOT / "media").mkdir(parents=True, exist_ok=True)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from subgen import main, security, settings_store  # noqa: E402
from subgen.config import get_settings  # noqa: E402
from subgen.db import Base, Job, JobStatus, Library, Media, SessionLocal, engine, init_db  # noqa: E402

MEDIA_ROOT = get_settings().media_root.resolve()
OLD = 3600  # seconds; files this old pass the scanner's "stable file" check


@pytest.fixture(scope="session", autouse=True)
def _database():
    init_db()
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _isolation(monkeypatch):
    """Empty every table, reset login throttling and never call ffprobe."""
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    settings_store.invalidate()
    security.login_attempts.clear()
    monkeypatch.setattr("subgen.audio.probe", lambda _path: None)
    monkeypatch.setattr("subgen.api.media.probe", lambda _path: None)
    workspace = get_settings().workspace
    if workspace.exists():
        shutil.rmtree(workspace, ignore_errors=True)
    yield


@pytest.fixture
def media_dir(request) -> Path:
    """A fresh, resolved directory under SUBGEN_MEDIA_ROOT for one test."""
    folder = MEDIA_ROOT / f"{request.node.name[:60]}-{time.monotonic_ns()}"
    folder.mkdir(parents=True)
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def save_settings(**values) -> None:
    """Save values as the Settings page would (the cached copy is refreshed)."""
    with SessionLocal() as session:
        settings_store.set_values(session, values)


def make_file(path: Path, content: bytes = b"\x00" * 64, age: int = OLD) -> Path:
    """Create ``path`` with ``content`` and set its mtime ``age`` seconds in the past."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    past = time.time() - age
    os.utime(path, (past, past))
    return path


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def factory(db):
    """Helpers that insert rows directly so API tests do not depend on the scanner."""

    class Factory:
        def library(self, path: Path, languages: str = "en", formats: str = "srt", name: str | None = None,
                    enabled: bool = True) -> Library:
            library = Library(name=name or path.name[:100], path=str(path.resolve()), languages=languages,
                              formats=formats, enabled=enabled)
            db.add(library)
            db.commit()
            return library

        def media(self, library: Library, path: Path, source: str = "library") -> Media:
            if not path.exists():
                make_file(path)
            stat = path.stat()
            media = Media(library_id=library.id, path=str(path.resolve()), size=stat.st_size,
                          mtime_ns=stat.st_mtime_ns, source=source)
            db.add(media)
            db.commit()
            return media

        def job(self, media: Media, language: str = "en", output_format: str = "srt",
                status: JobStatus = JobStatus.QUEUED, **fields) -> Job:
            job = Job(media_id=media.id, language=language, output_format=output_format, status=status, **fields)
            db.add(job)
            db.commit()
            return job

    return Factory()


def _idle(*_args, **_kwargs) -> None:
    return None


@pytest.fixture
def client(monkeypatch):
    """The app with its lifespan (init_db, recovery, workspace) but without background threads."""
    monkeypatch.setattr(main, "worker_loop", _idle)
    monkeypatch.setattr(main, "maintenance_loop", _idle)
    with TestClient(main.app) as test_client:
        yield test_client


def login(test_client: TestClient, password: str = TEST_PASSWORD, username: str = TEST_USER):
    return test_client.post("/api/login", data={"username": username, "password": password})


@pytest.fixture
def auth_client(client):
    """A logged-in client that sends the CSRF header on every request."""
    response = login(client)
    assert response.status_code == 200, response.text
    client.headers["x-csrf-token"] = client.cookies["subgen_csrf"]
    return client
