"""Idle model unloading and free-disk-space guards for uploads and model downloads."""

import shutil
from collections import namedtuple

import pytest

from subgen import models, pipeline, storage, worker
from subgen.settings_store import set_values

GB = 1024**3
Usage = namedtuple("Usage", "total used free")


class FakeEngine(pipeline.Engine):
    def __init__(self):  # no device probing
        self.whisper = self.batched = self.translator = None
        self.whisper_key = self.translator_key = None
        self.last_used = 0.0
        self.unloads = 0

    def unload(self):
        self.unloads += 1
        super().unload()


class TestIdleUnload:
    def loaded(self, idle_seconds: float, monkeypatch) -> FakeEngine:
        engine = FakeEngine()
        engine.whisper, engine.translator, engine.whisper_key = object(), object(), ("m",)
        monkeypatch.setattr(worker, "monotonic", lambda: 10_000.0)
        engine.last_used = 10_000.0 - idle_seconds
        return engine

    def test_unloads_after_the_idle_time(self, monkeypatch):
        engine = self.loaded(15 * 60, monkeypatch)
        pipeline.set_state(model="Systran/faster-whisper-small")
        assert worker.unload_if_idle(engine) is True
        assert not engine.loaded() and engine.whisper_key is None
        assert pipeline.worker_state["model"] is None

    def test_keeps_models_before_the_idle_time(self, monkeypatch):
        engine = self.loaded(14 * 60, monkeypatch)
        assert worker.unload_if_idle(engine) is False and engine.loaded()

    def test_zero_keeps_models_loaded(self, monkeypatch, db):
        set_values(db, {"model_idle_minutes": 0})
        engine = self.loaded(10 * 3600, monkeypatch)
        assert worker.unload_if_idle(engine) is False and engine.loaded()

    def test_custom_minutes(self, monkeypatch, db):
        set_values(db, {"model_idle_minutes": 2})
        assert worker.unload_if_idle(self.loaded(121, monkeypatch)) is True

    def test_nothing_loaded_is_a_no_op(self, monkeypatch):
        engine = FakeEngine()
        assert worker.unload_if_idle(engine) is False and engine.unloads == 0

    def test_run_job_marks_engine_used_even_on_failure(self, monkeypatch):
        engine = FakeEngine()
        monkeypatch.setattr(worker, "monotonic", lambda: 42.0)
        monkeypatch.setattr(worker, "transcribe", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
        monkeypatch.setattr(worker, "_finish", lambda *a, **k: None)
        ctx = pipeline.JobContext(1, 1, None, 0, 0, "en", "srt", {}, None)
        worker.run_job(ctx, engine)
        assert engine.last_used == 42.0


@pytest.fixture
def disk(monkeypatch):
    """Pretend the disk has ``free`` bytes left."""
    state = {"free": 100 * GB}
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: Usage(500 * GB, 0, state["free"]))
    return state


class TestUploadSpace:
    def upload(self, client, content=b"x" * 1024):
        return client.post("/api/uploads", params={"filename": "clip.mp4"}, content=content,
                           headers={"content-type": "application/octet-stream"})

    def test_preflight_ok(self, auth_client, disk):
        assert auth_client.get("/api/uploads/space", params={"size": GB}).json() == {"ok": True}

    def test_preflight_refuses_when_reserve_would_be_used(self, auth_client, disk):
        disk["free"] = int(1.5 * GB)
        response = auth_client.get("/api/uploads/space", params={"size": GB})
        assert response.status_code == 507 and "Not enough disk space" in response.json()["detail"]

    def test_preflight_refuses_over_upload_limit(self, auth_client, disk):
        assert auth_client.get("/api/uploads/space", params={"size": 10**15}).status_code == 413

    def test_upload_refused_and_nothing_left_behind(self, auth_client, disk):
        from subgen.config import get_settings

        disk["free"] = GB // 2
        response = self.upload(auth_client)
        assert response.status_code == 507
        workspace = get_settings().workspace
        assert not workspace.exists() or not any(p.is_dir() for p in workspace.iterdir())

    def test_upload_allowed_with_space(self, auth_client, disk):
        assert self.upload(auth_client).status_code == 200


class TestDownloadSpace:
    def test_download_fails_cleanly_without_space(self, monkeypatch, disk):
        disk["free"] = 2 * GB
        monkeypatch.setattr(models, "_plan", lambda _repo: (None, 3 * GB))
        monkeypatch.setattr("huggingface_hub.snapshot_download", lambda **_k: pytest.fail("must not download"))
        item = models.Download(id="d1", kind="translation", repo_id="facebook/nllb-200-distilled-600M")
        models._download(item)
        assert item.status == "failed" and "Not enough disk space" in item.error
        assert "3.0 GB" in item.error


def test_human_sizes():
    assert storage.human(512) == "512 bytes"
    assert storage.human(1536 * 1024**2) == "1.5 GB"
