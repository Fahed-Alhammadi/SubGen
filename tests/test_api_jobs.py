from datetime import timedelta

import pytest
from conftest import make_file
from sqlalchemy import select

from subgen import settings_store
from subgen.db import Job, JobStatus, utcnow
from subgen.media import scan_library


@pytest.fixture
def setup(factory, media_dir):
    """Two libraries with media and a spread of job states."""
    (media_dir / "movies").mkdir()
    (media_dir / "shows").mkdir()
    movies = factory.library(media_dir / "movies", name="Movies")
    shows = factory.library(media_dir / "shows", name="Shows")
    alpha = factory.media(movies, media_dir / "movies" / "Alpha.mkv")
    beta = factory.media(movies, media_dir / "movies" / "Beta.mkv")
    episode = factory.media(shows, media_dir / "shows" / "Episode.mkv")
    base = utcnow() - timedelta(hours=1)
    jobs = {
        "queued_low": factory.job(alpha, "en", created_at=base, priority=0),
        "queued_high": factory.job(beta, "en", created_at=base + timedelta(minutes=1), priority=50),
        "processing": factory.job(alpha, "ar", status=JobStatus.PROCESSING, created_at=base + timedelta(minutes=2)),
        "completed": factory.job(beta, "ar", status=JobStatus.COMPLETED, created_at=base + timedelta(minutes=3),
                                 output_path=str(media_dir / "movies" / "Beta.ar.srt")),
        "failed": factory.job(episode, "en", status=JobStatus.FAILED, created_at=base + timedelta(minutes=4),
                              error="boom"),
        "cancelled": factory.job(episode, "fr", status=JobStatus.CANCELLED, created_at=base + timedelta(minutes=5)),
    }
    return {"movies": movies, "shows": shows, "jobs": {k: v.id for k, v in jobs.items()}, "dir": media_dir}


def ids(response) -> list[int]:
    return [item["id"] for item in response.json()["items"]]


class TestListing:
    def test_default_is_newest_first(self, auth_client, setup):
        body = auth_client.get("/api/jobs").json()
        assert body["total"] == 6
        j = setup["jobs"]
        assert [i["id"] for i in body["items"]] == [
            j["cancelled"], j["failed"], j["completed"], j["processing"], j["queued_high"], j["queued_low"],
        ]

    def test_job_shape(self, auth_client, setup):
        item = auth_client.get(f"/api/jobs/{setup['jobs']['failed']}").json()
        assert item["media_name"] == "Episode.mkv" and item["library_name"] == "Shows"
        assert item["language"] == "en" and item["language_name"] == "English" and item["format"] == "srt"
        assert item["status"] == "failed" and item["error"] == "boom" and item["source"] == "library"
        assert item["options"] == {} and item["speed"] is None and item["eta_ms"] is None
        assert item["created_at"].endswith("+00:00")

    def test_unknown_job_is_404(self, auth_client, setup):
        assert auth_client.get("/api/jobs/99999").status_code == 404

    @pytest.mark.parametrize(("status", "expected"), [
        ("queued", {"queued_low", "queued_high"}),
        ("active", {"queued_low", "queued_high", "processing"}),
        ("failed", {"failed"}),
        ("all", {"queued_low", "queued_high", "processing", "completed", "failed", "cancelled"}),
    ])
    def test_status_filter(self, auth_client, setup, status, expected):
        response = auth_client.get("/api/jobs", params={"status": status})
        assert set(ids(response)) == {setup["jobs"][k] for k in expected}
        assert response.json()["total"] == len(expected)

    def test_unknown_status_is_422(self, auth_client, setup):
        assert auth_client.get("/api/jobs", params={"status": "bogus"}).status_code == 422

    def test_library_filter(self, auth_client, setup):
        response = auth_client.get("/api/jobs", params={"library_id": setup["shows"].id})
        assert set(ids(response)) == {setup["jobs"]["failed"], setup["jobs"]["cancelled"]}

    def test_search_filter_is_case_insensitive(self, auth_client, setup):
        response = auth_client.get("/api/jobs", params={"q": "bEtA"})
        assert set(ids(response)) == {setup["jobs"]["queued_high"], setup["jobs"]["completed"]}

    def test_search_wildcards_are_literal(self, auth_client, setup):
        assert auth_client.get("/api/jobs", params={"q": "Al_ha"}).json()["total"] == 0
        assert auth_client.get("/api/jobs", params={"q": "Al%a"}).json()["total"] == 0

    def test_sort_orders(self, auth_client, setup):
        j = setup["jobs"]
        oldest = ids(auth_client.get("/api/jobs", params={"sort": "oldest"}))
        assert oldest[:2] == [j["queued_low"], j["queued_high"]]
        queue = ids(auth_client.get("/api/jobs", params={"sort": "queue", "status": "queued"}))
        assert queue == [j["queued_high"], j["queued_low"]]
        assert auth_client.get("/api/jobs", params={"sort": "random"}).status_code == 422

    def test_pagination(self, auth_client, setup):
        everything = ids(auth_client.get("/api/jobs"))
        first = auth_client.get("/api/jobs", params={"limit": 4, "offset": 0}).json()
        second = auth_client.get("/api/jobs", params={"limit": 4, "offset": 4}).json()
        assert first["total"] == second["total"] == 6
        assert [i["id"] for i in first["items"] + second["items"]] == everything
        assert len(second["items"]) == 2

    @pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"offset": -1}])
    def test_invalid_paging_is_422(self, auth_client, setup, params):
        assert auth_client.get("/api/jobs", params=params).status_code == 422

    def test_dashboard(self, auth_client, setup):
        body = auth_client.get("/api/dashboard").json()
        assert body["libraries"] == 2 and body["media"] == 3
        assert body["jobs"] == {"queued": 2, "processing": 1, "completed": 1, "failed": 1, "cancelled": 1}
        j = setup["jobs"]
        assert [i["id"] for i in body["active"]] == [j["processing"], j["queued_high"], j["queued_low"]]
        assert {i["id"] for i in body["recent"]} == {j["completed"], j["failed"], j["cancelled"]}
        assert body["worker"]["state"] in {"idle", "loading", "processing", "error"}

    def test_status_is_the_dashboards_counts_and_worker_only(self, auth_client, setup):
        status = auth_client.get("/api/status").json()
        dashboard = auth_client.get("/api/dashboard").json()
        assert set(status) == {"jobs", "worker"}
        assert status["jobs"] == dashboard["jobs"]
        assert status["worker"]["state"] == dashboard["worker"]["state"]

    def test_status_needs_sign_in(self, client):
        assert client.get("/api/status").status_code == 401


class TestStateChanges:
    def status(self, db, job_id):
        db.expire_all()
        return db.get(Job, job_id)

    def test_cancel_queued_job(self, auth_client, setup, db):
        job_id = setup["jobs"]["queued_low"]
        assert auth_client.post(f"/api/jobs/{job_id}/cancel").json() == {"ok": True}
        job = self.status(db, job_id)
        assert job.status == JobStatus.CANCELLED and job.finished_at is not None

    def test_cancel_processing_job_requests_cancellation(self, auth_client, setup, db):
        job_id = setup["jobs"]["processing"]
        assert auth_client.post(f"/api/jobs/{job_id}/cancel").status_code == 200
        job = self.status(db, job_id)
        assert job.status == JobStatus.PROCESSING and job.cancel_requested is True

    @pytest.mark.parametrize("key", ["completed", "failed", "cancelled"])
    def test_cancel_finished_job_conflicts(self, auth_client, setup, key):
        assert auth_client.post(f"/api/jobs/{setup['jobs'][key]}/cancel").status_code == 409

    @pytest.mark.parametrize("key", ["failed", "cancelled"])
    def test_retry_failed_or_cancelled(self, auth_client, setup, db, key):
        job_id = setup["jobs"][key]
        assert auth_client.post(f"/api/jobs/{job_id}/retry").json() == {"ok": True}
        job = self.status(db, job_id)
        assert (job.status, job.error, job.progress, job.finished_at) == (JobStatus.QUEUED, None, 0, None)

    @pytest.mark.parametrize("key", ["processing", "queued_low", "completed"])
    def test_retry_other_states_conflicts(self, auth_client, setup, key):
        assert auth_client.post(f"/api/jobs/{setup['jobs'][key]}/retry").status_code == 409

    def test_actions_on_unknown_job_are_404(self, auth_client, setup):
        for method, path in (("post", "cancel"), ("post", "retry"), ("post", "regenerate")):
            assert getattr(auth_client, method)(f"/api/jobs/9999/{path}").status_code == 404
        assert auth_client.delete("/api/jobs/9999").status_code == 404

    def test_regenerate_creates_new_job(self, auth_client, setup, db):
        response = auth_client.post(f"/api/jobs/{setup['jobs']['completed']}/regenerate")
        new = self.status(db, response.json()["id"])
        assert (new.status, new.language, new.output_format) == (JobStatus.QUEUED, "ar", "srt")
        assert auth_client.post(f"/api/jobs/{setup['jobs']['completed']}/regenerate").status_code == 409

    def test_priority(self, auth_client, setup, db):
        job_id = setup["jobs"]["queued_low"]
        assert auth_client.put(f"/api/jobs/{job_id}/priority", json={"priority": 100}).status_code == 200
        assert self.status(db, job_id).priority == 100
        assert auth_client.put(f"/api/jobs/{job_id}/priority", json={"priority": 101}).status_code == 422

    def test_delete_job(self, auth_client, setup, db):
        completed = setup["jobs"]["completed"]
        assert auth_client.delete(f"/api/jobs/{completed}").json() == {"ok": True}
        assert self.status(db, completed) is None
        assert auth_client.delete(f"/api/jobs/{setup['jobs']['processing']}").status_code == 409


class TestBulk:
    def bulk(self, client, **body):
        return client.post("/api/jobs/bulk", json=body)

    def test_cancel_by_ids(self, auth_client, setup, db):
        j = setup["jobs"]
        response = self.bulk(auth_client, action="cancel", ids=[j["queued_low"], j["processing"], j["completed"]])
        assert response.json() == {"affected": 2}

    def test_retry_by_status(self, auth_client, setup, db):
        assert self.bulk(auth_client, action="retry", status="failed").json() == {"affected": 1}
        db.expire_all()
        assert db.get(Job, setup["jobs"]["failed"]).status == JobStatus.QUEUED

    def test_delete_skips_processing(self, auth_client, setup, db):
        assert self.bulk(auth_client, action="delete", status="all").json() == {"affected": 5}
        remaining = db.scalars(select(Job)).all()
        assert [j.id for j in remaining] == [setup["jobs"]["processing"]]

    def test_prioritize(self, auth_client, setup, db):
        j = setup["jobs"]
        response = self.bulk(auth_client, action="prioritize", ids=[j["queued_low"]], priority=-5)
        assert response.json() == {"affected": 1}
        db.expire_all()
        assert db.get(Job, j["queued_low"]).priority == -5

    @pytest.mark.parametrize("body", [
        {"action": "explode", "ids": [1]},
        {"action": "cancel"},
        {"action": "prioritize", "ids": [1]},
        {"action": "cancel", "status": "bogus"},
        {"action": "prioritize", "ids": [1], "priority": 500},
    ])
    def test_invalid_requests(self, auth_client, setup, body):
        assert self.bulk(auth_client, **body).status_code == 422


class TestDeleteSubtitle:
    def test_deletes_file_and_is_not_requeued(self, auth_client, factory, media_dir, db):
        make_file(media_dir / "Movie.mkv")
        library = factory.library(media_dir)
        media = factory.media(library, media_dir / "Movie.mkv")
        output = make_file(media_dir / "Movie.en.srt", b"1\n00:00:01,000 --> 00:00:02,000\nHi\n")
        job = factory.job(media, status=JobStatus.COMPLETED, output_path=str(output))

        assert auth_client.delete(f"/api/jobs/{job.id}/subtitle").json() == {"ok": True}
        assert not output.exists()
        db.expire_all()
        assert db.get(Job, job.id).output_path is None
        assert auth_client.delete(f"/api/jobs/{job.id}/subtitle").status_code == 404

        stats = scan_library(db, db.get(type(library), library.id), settings_store.all_values(db))
        assert stats["queued"] == 0

    def test_refuses_path_outside_library(self, auth_client, factory, media_dir, tmp_path):
        library = factory.library(media_dir)
        media = factory.media(library, media_dir / "Movie.mkv")
        outside = make_file(tmp_path / "victim.srt")
        job = factory.job(media, status=JobStatus.COMPLETED, output_path=str(outside))
        assert auth_client.delete(f"/api/jobs/{job.id}/subtitle").status_code == 403
        assert outside.exists()

    def test_refuses_non_subtitle_file(self, auth_client, factory, media_dir):
        library = factory.library(media_dir)
        media = factory.media(library, media_dir / "Movie.mkv")
        job = factory.job(media, status=JobStatus.COMPLETED, output_path=str(media_dir / "Movie.mkv"))
        assert auth_client.delete(f"/api/jobs/{job.id}/subtitle").status_code == 422
        assert (media_dir / "Movie.mkv").exists()
