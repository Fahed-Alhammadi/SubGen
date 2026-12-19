import pytest
from conftest import make_file

from subgen.db import JobStatus
from subgen.segmentation import Cue
from subgen.subtitles import read_subtitles, write_subtitles


@pytest.fixture
def subtitle_job(factory, media_dir):
    def build(fmt="srt"):
        library = factory.library(media_dir, formats=fmt)
        media = factory.media(library, media_dir / "Movie.mkv")
        output = media_dir / f"Movie.en.{fmt}"
        write_subtitles([Cue(1000, 2000, "Hello\nthere"), Cue(3000, 4000, "Bye")], output, fmt, {})
        return factory.job(media, output_format=fmt, status=JobStatus.COMPLETED, output_path=str(output)), output

    return build


class TestSubtitleEditor:
    @pytest.mark.parametrize("fmt", ["srt", "vtt", "ass"])
    def test_get_returns_cues(self, auth_client, subtitle_job, fmt):
        job, output = subtitle_job(fmt)
        body = auth_client.get(f"/api/subtitles/{job.id}").json()
        assert body["job_id"] == job.id and body["name"] == output.name and body["format"] == fmt
        assert body["language"] == "en" and body["playable"] is False
        assert body["cues"] == [
            {"start_ms": 1000, "end_ms": 2000, "text": "Hello\nthere"},
            {"start_ms": 3000, "end_ms": 4000, "text": "Bye"},
        ]

    def test_put_saves_sorted_cues_atomically(self, auth_client, subtitle_job):
        job, output = subtitle_job()
        cues = [
            {"start_ms": 5000, "end_ms": 6000, "text": "Later"},
            {"start_ms": 0, "end_ms": 900, "text": "First\r\nline two"},
        ]
        assert auth_client.put(f"/api/subtitles/{job.id}", json=cues).json() == {"ok": True}
        assert [(c.start_ms, c.text) for c in read_subtitles(output)] == [(0, "First\nline two"), (5000, "Later")]
        assert not [p for p in output.parent.iterdir() if p.name.startswith(".subgen-")]
        assert auth_client.get(f"/api/subtitles/{job.id}").json()["cues"][0]["text"] == "First\nline two"

    @pytest.mark.parametrize("cues", [
        [{"start_ms": 2000, "end_ms": 2000, "text": "zero length"}],
        [{"start_ms": 3000, "end_ms": 1000, "text": "backwards"}],
        [{"start_ms": -1, "end_ms": 1000, "text": "negative"}],
        [{"start_ms": 0, "end_ms": 1000, "text": "x" * 4001}],
        [{"start_ms": 0, "end_ms": 1000}],
    ])
    def test_put_validation(self, auth_client, subtitle_job, cues):
        job, output = subtitle_job()
        before = output.read_bytes()
        assert auth_client.put(f"/api/subtitles/{job.id}", json=cues).status_code == 422
        assert output.read_bytes() == before

    def test_saving_empty_srt_can_be_reopened(self, auth_client, subtitle_job):
        job, _ = subtitle_job("srt")
        assert auth_client.put(f"/api/subtitles/{job.id}", json=[]).status_code == 422
        assert auth_client.get(f"/api/subtitles/{job.id}").status_code == 200

    def test_download(self, auth_client, subtitle_job):
        job, output = subtitle_job("vtt")
        response = auth_client.get(f"/api/subtitles/{job.id}/download")
        assert response.status_code == 200
        assert response.content == output.read_bytes()
        assert response.headers["content-type"].startswith("text/vtt")
        assert "attachment" in response.headers["content-disposition"]
        assert output.name in response.headers["content-disposition"]

    def test_missing_subtitle_states(self, auth_client, subtitle_job, factory):
        job, output = subtitle_job()
        assert auth_client.get("/api/subtitles/9999").status_code == 404
        output.unlink()
        assert auth_client.get(f"/api/subtitles/{job.id}").status_code == 404
        assert auth_client.put(f"/api/subtitles/{job.id}", json=[{"start_ms": 0, "end_ms": 1000, "text": "x"}]).status_code == 404
        queued = factory.job(job.media, language="ar")
        assert auth_client.get(f"/api/subtitles/{queued.id}").status_code == 404

    def test_path_outside_library_is_forbidden(self, auth_client, factory, media_dir, tmp_path):
        library = factory.library(media_dir)
        media = factory.media(library, media_dir / "Movie.mkv")
        secret = make_file(tmp_path / "secret.srt", b"1\n00:00:01,000 --> 00:00:02,000\nsecret\n")
        job = factory.job(media, status=JobStatus.COMPLETED, output_path=str(secret))
        assert auth_client.get(f"/api/subtitles/{job.id}").status_code == 403
        assert auth_client.get(f"/api/subtitles/{job.id}/download").status_code == 403
        assert auth_client.put(f"/api/subtitles/{job.id}", json=[{"start_ms": 0, "end_ms": 1000, "text": "x"}]).status_code == 403
        assert b"secret" in secret.read_bytes()


class TestSettingsApi:
    def test_get_returns_typed_values_and_schema(self, auth_client):
        body = auth_client.get("/api/settings").json()
        assert body["values"]["beam_size"] == 5 and body["values"]["vad_filter"] is True
        assert body["values"]["max_cue_seconds"] == 6.0
        beam = next(f for f in body["schema"] if f["key"] == "beam_size")
        assert beam["type"] == "int" and (beam["min"], beam["max"]) == (1, 10) and beam["is_set"] is False

    def test_put_updates_and_returns_values(self, auth_client):
        response = auth_client.put("/api/settings", json={"values": {"beam_size": 3, "vad_filter": "false"}})
        assert response.status_code == 200
        assert response.json()["ok"] is True
        assert response.json()["values"]["beam_size"] == 3 and response.json()["values"]["vad_filter"] is False
        assert auth_client.get("/api/settings").json()["values"]["beam_size"] == 3

    @pytest.mark.parametrize(("values", "message"), [
        ({"beam_size": 99}, "Beam size: must be between 1 and 10"),
        ({"translation_provider": "deepl"}, "Translation provider: is not one of the available choices"),
        ({"unknown_key": 1}, "Unknown setting: unknown_key"),
    ])
    def test_put_rejects_invalid(self, auth_client, values, message):
        response = auth_client.put("/api/settings", json={"values": {"beam_size": 4, **values}})
        assert response.status_code == 422 and response.json()["detail"] == message
        assert auth_client.get("/api/settings").json()["values"]["beam_size"] == 5  # nothing partially saved

    def test_secret_is_never_returned(self, auth_client):
        key = "libretranslate_api_key"
        response = auth_client.put("/api/settings", json={"values": {key: "top-secret-token"}})
        assert response.json()["values"][key] == ""
        body = auth_client.get("/api/settings").json()
        assert body["values"][key] == ""
        assert "top-secret-token" not in auth_client.get("/api/settings").text
        assert next(f for f in body["schema"] if f["key"] == key)["is_set"] is True

        auth_client.put("/api/settings", json={"values": {key: None}})
        assert next(f for f in auth_client.get("/api/settings").json()["schema"] if f["key"] == key)["is_set"]
        auth_client.put("/api/settings", json={"values": {key: ""}})
        assert not next(f for f in auth_client.get("/api/settings").json()["schema"] if f["key"] == key)["is_set"]

    def test_reset(self, auth_client):
        auth_client.put("/api/settings", json={"values": {"beam_size": 2, "max_lines": 1}})
        response = auth_client.post("/api/settings/reset", json={"keys": ["beam_size"]})
        assert response.status_code == 200
        assert response.json()["values"]["beam_size"] == 5 and response.json()["values"]["max_lines"] == 1
        assert auth_client.post("/api/settings/reset", json={"keys": ["nope"]}).status_code == 422

    def test_languages(self, auth_client):
        catalog = auth_client.get("/api/languages").json()
        assert {"code": "ar", "name": "Arabic", "translation": True, "whisper": True} in catalog


class TestAudit:
    def test_pagination_and_search(self, auth_client):
        for value in (2, 3, 4):
            auth_client.put("/api/settings", json={"values": {"beam_size": value}})
        everything = auth_client.get("/api/audit").json()
        assert everything["total"] == 4  # login + three updates
        assert [e["action"] for e in everything["items"]] == ["settings.update"] * 3 + ["auth.login"]

        first = auth_client.get("/api/audit", params={"limit": 2}).json()
        second = auth_client.get("/api/audit", params={"limit": 2, "offset": 2}).json()
        assert first["total"] == second["total"] == 4
        assert [e["id"] for e in first["items"] + second["items"]] == [e["id"] for e in everything["items"]]
        assert auth_client.get("/api/audit", params={"q": "LOGIN"}).json()["total"] == 1
        assert auth_client.get("/api/audit", params={"limit": 501}).status_code == 422

    def test_item_shape(self, auth_client):
        (item,) = auth_client.get("/api/audit").json()["items"]
        assert set(item) == {"id", "action", "target", "detail", "created_at"}
        assert item["target"] == "admin"


class TestSystem:
    def test_system_overview(self, auth_client):
        body = auth_client.get("/api/system").json()
        assert body["transcript_cache"] == {"count": 0, "bytes": 0}
        assert body["workspace"] == {"count": 0, "bytes": 0}
        assert {d["label"] for d in body["disks"]} >= {"Models", "Config"}

    def test_cache_clear(self, auth_client):
        assert auth_client.post("/api/system/cache/clear").json() == {"deleted": 0}
