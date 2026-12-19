import json
import os

import pytest
from conftest import save_settings
from sqlalchemy import select

from subgen.config import get_settings
from subgen.db import Job, JobStatus, Media


@pytest.fixture
def movie(factory, media_dir):
    library = factory.library(media_dir, languages="en,ar", formats="srt")
    return factory.media(library, media_dir / "Movie.mp4")


def generate(client, media_id, **body):
    body.setdefault("languages", ["en"])
    body.setdefault("formats", ["srt"])
    return client.post(f"/api/media/{media_id}/generate", json=body)


class TestMediaListing:
    def test_list_and_detail(self, auth_client, movie, media_dir):
        (media_dir / "Movie.en.srt").write_text("1\n")
        (media_dir / "Movie.fr.forced.srt").write_text("1\n")
        body = auth_client.get("/api/media").json()
        assert body["total"] == 1
        (item,) = body["items"]
        assert item["name"] == "Movie.mp4" and item["playable"] is True and item["source"] == "library"
        assert [(s["language"], s["format"], s["exists"]) for s in item["subtitles"]] == [
            ("en", "srt", True), ("ar", "srt", False),
        ]
        assert item["external"] == ["Movie.en.srt", "Movie.fr.forced.srt"]
        detail = auth_client.get(f"/api/media/{movie.id}").json()
        assert detail["id"] == movie.id and detail["probe"] is None

    @pytest.mark.parametrize(("status", "expected"), [("missing", 1), ("complete", 0), ("failed", 0)])
    def test_status_filter(self, auth_client, movie, status, expected):
        assert auth_client.get("/api/media", params={"status": status}).json()["total"] == expected

    def test_bad_status_filter(self, auth_client, movie):
        assert auth_client.get("/api/media", params={"status": "weird"}).status_code == 422

    def test_detail_of_missing_file_is_404(self, auth_client, movie, media_dir):
        os.remove(media_dir / "Movie.mp4")
        assert auth_client.get(f"/api/media/{movie.id}").status_code == 404
        assert auth_client.get("/api/media/9999").status_code == 404

    def test_stream_supports_ranges(self, auth_client, movie, media_dir):
        (media_dir / "Movie.mp4").write_bytes(bytes(range(100)))
        response = auth_client.get(f"/api/media/{movie.id}/stream", headers={"Range": "bytes=10-19"})
        assert response.status_code == 206 and response.content == bytes(range(10, 20))
        assert response.headers["content-type"] == "video/mp4"


class TestGenerate:
    def test_creates_job_per_language_and_format(self, auth_client, movie, db):
        response = generate(auth_client, movie.id, languages=["en", "Arabic"], formats=["srt", "vtt"], priority=7)
        assert response.status_code == 200, response.text
        jobs = db.scalars(select(Job).where(Job.id.in_(response.json()["jobs"]))).all()
        assert {(j.language, j.output_format) for j in jobs} == {
            ("en", "srt"), ("en", "vtt"), ("ar", "srt"), ("ar", "vtt"),
        }
        assert all(j.priority == 7 and j.status == JobStatus.QUEUED and j.options is None for j in jobs)

    def test_options_are_normalised_and_stored(self, auth_client, movie, db):
        options = {"source_language": "eng", "audio_track": 1, "initial_prompt": "Names: Zed"}
        (job_id,) = generate(auth_client, movie.id, options=options).json()["jobs"]
        assert json.loads(db.get(Job, job_id).options) == {
            "source_language": "en", "audio_track": 1, "initial_prompt": "Names: Zed",
        }

    def test_auto_and_blank_options_are_dropped(self, auth_client, movie, db):
        options = {"source_language": "auto", "initial_prompt": "   "}
        (job_id,) = generate(auth_client, movie.id, options=options).json()["jobs"]
        assert db.get(Job, job_id).options is None

    def test_duplicate_active_job_conflicts(self, auth_client, movie, db):
        assert generate(auth_client, movie.id).status_code == 200
        assert generate(auth_client, movie.id).status_code == 409
        response = generate(auth_client, movie.id, languages=["en", "ar"])
        assert response.status_code == 200 and len(response.json()["jobs"]) == 1  # only the new pair
        assert len(db.scalars(select(Job)).all()) == 2

    def test_finished_jobs_do_not_block_regeneration(self, auth_client, movie, factory):
        factory.job(movie, status=JobStatus.COMPLETED)
        assert generate(auth_client, movie.id).status_code == 200

    @pytest.mark.parametrize("body", [
        {"formats": ["txt"]},
        {"formats": []},
        {"languages": []},
        {"languages": ["!!"]},
        {"priority": 101},
        {"options": {"source_language": "xx"}},
        {"options": {"source_language": "ckb"}},  # translation only, Whisper cannot transcribe it
        {"options": {"audio_track": -1}},
    ])
    def test_validation(self, auth_client, movie, body):
        assert generate(auth_client, movie.id, **body).status_code == 422

    def test_missing_media(self, auth_client, movie, media_dir):
        assert generate(auth_client, 9999).status_code == 404
        os.remove(media_dir / "Movie.mp4")
        assert generate(auth_client, movie.id).status_code == 404


def workspace_folders():
    workspace = get_settings().workspace
    return [p for p in workspace.iterdir() if p.is_dir()] if workspace.exists() else []


class TestUploads:
    def upload(self, client, name="clip.mp4", content=b"fake video bytes"):
        return client.post("/api/uploads", params={"filename": name}, content=content,
                           headers={"content-type": "application/octet-stream"})

    def test_upload_list_and_delete(self, auth_client, db):
        response = self.upload(auth_client)
        assert response.status_code == 200, response.text
        item = response.json()
        assert item["source"] == "upload" and item["name"] == "clip.mp4" and item["size"] == 16
        assert item["subtitles"] == [] and item["playable"] is True
        (folder,) = workspace_folders()
        assert (folder / "clip.mp4").read_bytes() == b"fake video bytes"

        (listed,) = auth_client.get("/api/uploads").json()
        assert listed["id"] == item["id"] and listed["jobs"] == [] and listed["expires_at"]
        assert generate(auth_client, item["id"], languages=["fr"]).status_code == 200
        assert auth_client.get("/api/uploads").json()[0]["jobs"][0]["language"] == "fr"
        assert auth_client.get("/api/media").json()["total"] == 0  # uploads are not library media

        assert auth_client.delete(f"/api/uploads/{item['id']}").json() == {"ok": True}
        assert not folder.exists()
        assert db.get(Media, item["id"]) is None
        assert auth_client.get("/api/uploads").json() == []

    def test_audio_files_are_accepted(self, auth_client):
        assert self.upload(auth_client, "podcast.MP3").status_code == 200

    def test_filename_is_sanitised(self, auth_client):
        item = self.upload(auth_client, "../../etc/..evil<>.mkv").json()
        assert item["name"] == "evil__.mkv"
        workspace = get_settings().workspace.resolve()
        assert os.path.commonpath([item["path"], str(workspace)]) == str(workspace)

    @pytest.mark.parametrize("name", ["notes.txt", "script.sh", "noextension", "movie.mkv.exe"])
    def test_bad_extension_is_422(self, auth_client, name):
        assert self.upload(auth_client, name).status_code == 422
        assert workspace_folders() == []

    def test_empty_upload_is_422_and_cleaned_up(self, auth_client):
        response = self.upload(auth_client, content=b"")
        assert response.status_code == 422
        assert workspace_folders() == []

    def test_oversize_declared_length_is_413(self, auth_client, monkeypatch):
        save_settings(max_upload_mb=1)
        response = self.upload(auth_client, content=b"x" * (1024 * 1024 + 1))
        assert response.status_code == 413
        assert workspace_folders() == []

    def test_oversize_streamed_body_is_413(self, auth_client, monkeypatch):
        save_settings(max_upload_mb=1)

        def chunks():
            for _ in range(5):
                yield b"x" * (300 * 1024)

        response = self.upload(auth_client, content=chunks())
        assert response.status_code == 413
        assert workspace_folders() == []

    def test_exactly_at_limit_is_accepted(self, auth_client, monkeypatch):
        save_settings(max_upload_mb=1)
        assert self.upload(auth_client, content=b"x" * (1024 * 1024)).status_code == 200

    def test_file_without_audio_is_rejected(self, auth_client, monkeypatch):
        monkeypatch.setattr("subgen.api.media.probe", lambda _p: {"duration_ms": 10, "audio": [], "subtitles": []})
        assert self.upload(auth_client).status_code == 422
        assert workspace_folders() == []

    def test_delete_non_upload_media_is_404(self, auth_client, movie):
        assert auth_client.delete(f"/api/uploads/{movie.id}").status_code == 404
        assert auth_client.delete("/api/uploads/9999").status_code == 404

    def test_delete_upload_with_processing_job_conflicts(self, auth_client, db):
        item = self.upload(auth_client).json()
        db.add(Job(media_id=item["id"], language="en", output_format="srt", status=JobStatus.PROCESSING))
        db.commit()
        assert auth_client.delete(f"/api/uploads/{item['id']}").status_code == 409

    def test_requires_filename(self, auth_client):
        assert auth_client.post("/api/uploads", content=b"abc").status_code == 422
