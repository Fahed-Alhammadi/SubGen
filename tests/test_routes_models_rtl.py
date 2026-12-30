"""Path-based app routes, default model handling and right-to-left subtitle output."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest

from subgen import main, models
from subgen.segmentation import Cue
from subgen.subtitles import read_subtitles, write_subtitles


class TestAppRoutes:
    @pytest.mark.parametrize("path", ["/queue", "/settings", "/editor/12", "/libraries/3", "/models", "/about", "/about/license", "/about/third-party"])
    def test_app_paths_serve_the_app(self, auth_client, path):
        response = auth_client.get(path)
        assert response.status_code == 200 and "text/html" in response.headers["content-type"]
        assert response.headers["cache-control"] == "no-store"

    def test_logged_out_redirects_to_login_with_return_path(self, client):
        response = client.get("/queue?status=failed", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login?next=/queue%3Fstatus%3Dfailed"

    @pytest.mark.parametrize("path", ["/nope", "/editor/abc", "/queue/1/2", "/about/12", "/about/nope", "/queue/license"])
    def test_unknown_paths_are_404(self, auth_client, path):
        assert auth_client.get(path).status_code == 404

    def test_login_and_health_keep_precedence(self, client):
        assert client.get("/login").status_code == 200
        assert client.get("/health").json() == {"status": "ok"}

    @pytest.mark.parametrize(("next_path", "expected"), [
        ("/queue", "/queue"), ("//evil.example", "/"), ("https://x", "/"), ("/\\evil.example", "/"),
        # A browser drops a raw tab or line break and would then read "//evil.example": they must stay encoded.
        ("/\t/evil.example", "/%09/evil.example"), ("/\n/evil.example", "/%0A/evil.example"),
    ])
    def test_login_page_redirects_to_safe_next_when_signed_in(self, auth_client, next_path, expected):
        response = auth_client.get("/login", params={"next": next_path}, follow_redirects=False)
        assert response.headers["location"] == expected

    @pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
    @pytest.mark.parametrize(("next_path", "expected"), [
        ("/queue?status=failed", "https://subgen.example/queue?status=failed"), ("/editor/12", "https://subgen.example/editor/12"),
        ("", "https://subgen.example/"), ("queue", "/"), ("//evil.example", "/"), ("/\\evil.example", "/"), ("/\t/evil.example", "/"),
        ("/\n/evil.example", "/"), ("/\t\\evil.example", "/"), ("https://evil.example", "/"), ("javascript:alert(1)", "/"),
        ("//", "/"), ("/.//evil.example", "https://subgen.example//evil.example"),
    ])
    def test_sign_in_page_returns_only_to_this_site(self, next_path, expected):
        source = (Path(main.__file__).parent / "static/js/login.js").read_text(encoding="utf-8")
        function = re.search(r"^function destination\(\) \{.*?^\}", source, re.MULTILINE | re.DOTALL).group(0)
        location = {"origin": "https://subgen.example", "search": f"?next={quote(next_path)}"}
        script = f"const window = {{ location: {json.dumps(location)} }};\n{function}\nprocess.stdout.write(destination());"
        result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True)
        assert result.stdout == expected


def install(kind: str, repo_id: str) -> None:
    path = models.model_path(kind, repo_id)
    path.mkdir(parents=True, exist_ok=True)
    (path / "model.bin").write_bytes(b"x")


@pytest.fixture
def model_dir():
    yield
    import shutil

    from subgen.config import get_settings

    shutil.rmtree(get_settings().model_dir, ignore_errors=True)


class TestModels:
    def test_defaults_are_built_in(self, auth_client, model_dir):
        values = auth_client.get("/api/settings").json()["values"]
        assert values["transcription_model"] == models.DEFAULT_WHISPER_MODEL
        assert values["translation_model"] == models.DEFAULT_TRANSLATION_MODEL
        selected = {m["kind"]: m for m in auth_client.get("/api/models").json()["selected"]}
        assert selected["whisper"] == {"kind": "whisper", "repo_id": models.DEFAULT_WHISPER_MODEL, "installed": False}

    def test_switching_returns_previous_which_can_then_be_deleted(self, auth_client, model_dir):
        install("whisper", models.DEFAULT_WHISPER_MODEL)
        install("whisper", "Systran/faster-whisper-tiny")
        owner, name = models.DEFAULT_WHISPER_MODEL.split("/")
        assert auth_client.delete(f"/api/models/whisper/{owner}/{name}").status_code == 409  # in use
        response = auth_client.post("/api/models/select", json={"kind": "whisper", "repo_id": "Systran/faster-whisper-tiny"})
        assert response.json() == {"ok": True, "previous": models.DEFAULT_WHISPER_MODEL}
        assert auth_client.delete(f"/api/models/whisper/{owner}/{name}").status_code == 200
        assert not models.is_installed("whisper", models.DEFAULT_WHISPER_MODEL)

    def test_reselecting_the_same_model_has_no_previous(self, auth_client, model_dir):
        install("whisper", models.DEFAULT_WHISPER_MODEL)
        response = auth_client.post("/api/models/select", json={"kind": "whisper", "repo_id": models.DEFAULT_WHISPER_MODEL})
        assert response.json()["previous"] is None

    def test_missing_selected_models_are_downloaded_once_per_hour(self, monkeypatch, model_dir):
        started = []
        monkeypatch.setattr(models, "_auto_attempts", {})
        monkeypatch.setattr(models, "start_download", lambda kind, repo: started.append((kind, repo)))
        install("translation", models.DEFAULT_TRANSLATION_MODEL)
        selected = {"whisper": models.DEFAULT_WHISPER_MODEL, "translation": models.DEFAULT_TRANSLATION_MODEL}
        assert models.ensure_selected_models(selected) == [models.DEFAULT_WHISPER_MODEL]
        assert models.ensure_selected_models(selected) == []  # retried at most hourly
        assert started == [("whisper", models.DEFAULT_WHISPER_MODEL)]

    def test_translation_skipped_when_not_using_local_models(self, monkeypatch, model_dir):
        monkeypatch.setattr(models, "_auto_attempts", {})
        monkeypatch.setattr(models, "start_download", lambda *_: pytest.fail("should not download"))
        install("whisper", models.DEFAULT_WHISPER_MODEL)
        assert models.ensure_selected_models({"whisper": models.DEFAULT_WHISPER_MODEL, "translation": None}) == []


RLE = "\u202b"  # right-to-left embedding, written as an escape so it stays visible


class TestRightToLeft:
    @pytest.mark.parametrize("fmt", ["srt", "vtt", "ass"])
    def test_arabic_lines_are_marked_rtl(self, tmp_path: Path, fmt):
        path = tmp_path / f"movie.ar.{fmt}"
        write_subtitles([Cue(0, 1000, "مرحبا.\nكيف حالك؟")], path, fmt, {}, "ar")
        raw = path.read_text(encoding="utf-8")
        assert f"{RLE}مرحبا." in raw and f"{RLE}كيف حالك؟" in raw
        assert read_subtitles(path)[0].text == "مرحبا.\nكيف حالك؟"  # editor sees clean text

    def test_rewriting_does_not_stack_marks(self, tmp_path: Path):
        path = tmp_path / "movie.ar.srt"
        write_subtitles([Cue(0, 1000, f"{RLE}مرحبا.")], path, "srt", {}, "ar")
        assert path.read_text(encoding="utf-8").count(RLE) == 1

    @pytest.mark.parametrize("language", ["en", None])
    def test_left_to_right_languages_are_untouched(self, tmp_path: Path, language):
        path = tmp_path / "movie.en.srt"
        write_subtitles([Cue(0, 1000, "Hello.")], path, "srt", {}, language)
        assert RLE not in path.read_text(encoding="utf-8")


class TestWorkerWaitsForInstall:
    def test_selected_model_download_holds_the_queue(self, monkeypatch):
        from subgen import worker

        item = models.Download(id="x", kind="whisper", repo_id=models.DEFAULT_WHISPER_MODEL, status="downloading")
        monkeypatch.setattr(models, "downloads", {"x": item})
        monkeypatch.setattr(worker, "downloads", models.downloads)
        assert worker._model_being_installed() == models.DEFAULT_WHISPER_MODEL
        item.status = "completed"
        assert worker._model_being_installed() is None

    def test_unselected_download_does_not_hold_the_queue(self, monkeypatch):
        from subgen import worker

        item = models.Download(id="y", kind="whisper", repo_id="Systran/faster-whisper-tiny", status="downloading")
        monkeypatch.setattr(models, "downloads", {"y": item})
        monkeypatch.setattr(worker, "downloads", models.downloads)
        assert worker._model_being_installed() is None
