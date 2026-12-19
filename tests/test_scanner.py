from pathlib import Path

import pytest
from conftest import make_file
from sqlalchemy import select

from subgen import settings_store
from subgen.db import Job, JobStatus, Library, Media
from subgen.media import ignore_matcher, scan_library


def scan(db, library, **overrides):
    values = settings_store.all_values(db)
    values.update(overrides)
    return scan_library(db, library, values)


def queued(db) -> set[tuple[str, str, str]]:
    rows = db.scalars(select(Job).where(Job.status == JobStatus.QUEUED)).all()
    return {(Path(j.media.path).name, j.language, j.output_format) for j in rows}


class TestQueueing:
    def test_queues_one_job_per_language_and_format(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        library = factory.library(media_dir, languages="en,ar", formats="srt,vtt")
        stats = scan(db, library)
        assert stats == {"found": 1, "queued": 4, "skipped": 0, "pruned": 0}
        assert queued(db) == {("Movie.mkv", lang, fmt) for lang in ("en", "ar") for fmt in ("srt", "vtt")}
        media = db.scalar(select(Media))
        assert media.path == str(media_dir / "Movie.mkv") and media.size == 64
        assert db.get(Library, library.id).last_scan_at is not None

    def test_walks_subdirectories_but_skips_hidden_and_system_folders(self, db, factory, media_dir):
        make_file(media_dir / "Show" / "Season 1" / "E01.mp4")
        make_file(media_dir / ".hidden" / "Secret.mkv")
        make_file(media_dir / "@eaDir" / "Thumb.mkv")
        make_file(media_dir / "#recycle" / "Old.mkv")
        make_file(media_dir / ".dotfile.mkv")
        make_file(media_dir / "notes.txt")
        make_file(media_dir / "song.mp3")  # audio is only accepted for Studio uploads
        library = factory.library(media_dir)
        assert scan(db, library)["found"] == 1
        assert queued(db) == {("E01.mp4", "en", "srt")}

    def test_files_still_being_copied_are_left_alone(self, db, factory, media_dir):
        make_file(media_dir / "Fresh.mkv", age=0)
        library = factory.library(media_dir)
        assert scan(db, library) == {"found": 0, "queued": 0, "skipped": 0, "pruned": 0}
        assert db.scalar(select(Media)) is None

    def test_rescan_does_not_duplicate_active_jobs(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        library = factory.library(media_dir)
        scan(db, library)
        stats = scan(db, library)
        assert stats["queued"] == 0 and stats["found"] == 1
        assert len(db.scalars(select(Job)).all()) == 1
        assert len(db.scalars(select(Media)).all()) == 1

    def test_changed_file_resets_cached_probe(self, db, factory, media_dir):
        path = make_file(media_dir / "Movie.mkv")
        library = factory.library(media_dir)
        scan(db, library)
        media = db.scalar(select(Media))
        media.probe, media.duration_ms = '{"audio": []}', 1234
        db.commit()
        make_file(path, b"\x01" * 128)
        scan(db, library)
        db.refresh(media)
        assert (media.size, media.probe, media.duration_ms) == (128, None, None)

    def test_system_library_is_never_scanned(self, db, media_dir):
        make_file(media_dir / "Upload.mkv")
        library = Library(name="system", path=str(media_dir), languages="en", formats="srt", system=True)
        db.add(library)
        db.commit()
        assert scan(db, library) == {"found": 0, "queued": 0, "skipped": 0, "pruned": 0}

    def test_library_outside_media_root_is_rejected(self, db, tmp_path):
        library = Library(name="evil", path=str(tmp_path), languages="en", formats="srt")
        db.add(library)
        db.commit()
        with pytest.raises(ValueError):
            scan(db, library)


class TestExistingSubtitles:
    def test_exact_sidecar_is_not_queued(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        make_file(media_dir / "Movie.en.srt", b"1\n")
        library = factory.library(media_dir, languages="en,ar")
        stats = scan(db, library)
        assert queued(db) == {("Movie.mkv", "ar", "srt")}
        assert stats["queued"] == 1

    @pytest.mark.parametrize("existing", ["Movie.eng.srt", "Movie.eng.sdh.srt", "Movie.English.srt", "Movie.en.ass"])
    def test_variant_sidecars_count_as_existing(self, db, factory, media_dir, existing):
        make_file(media_dir / "Movie.mkv")
        make_file(media_dir / existing, b"1\n")
        library = factory.library(media_dir, languages="en")
        assert scan(db, library) == {"found": 1, "queued": 0, "skipped": 1, "pruned": 0}

    def test_forced_only_subtitles_do_not_count(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        make_file(media_dir / "Movie.en.forced.srt", b"1\n")
        library = factory.library(media_dir, languages="en")
        assert scan(db, library)["queued"] == 1

    def test_other_movies_subtitles_do_not_count(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        make_file(media_dir / "Movie 2.en.srt", b"1\n")
        make_file(media_dir / "Sequel.eng.srt", b"1\n")
        library = factory.library(media_dir, languages="en")
        assert scan(db, library)["queued"] == 1

    def test_variants_ignored_when_skip_existing_disabled(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        make_file(media_dir / "Movie.English.srt", b"1\n")
        library = factory.library(media_dir, languages="en")
        assert scan(db, library, skip_existing_subtitles=False)["queued"] == 1

    def test_embedded_tracks_skipped_when_enabled(self, db, factory, media_dir, monkeypatch):
        make_file(media_dir / "Movie.mkv")
        info = {"duration_ms": 1000, "audio": [], "subtitles": [
            {"index": 0, "language": "en", "codec": "subrip", "title": None, "forced": False},
            {"index": 1, "language": "ar", "codec": "subrip", "title": None, "forced": True},
        ]}
        monkeypatch.setattr("subgen.audio.probe", lambda _path: info)
        library = factory.library(media_dir, languages="en,ar")
        stats = scan(db, library, skip_embedded_subtitles=True)
        assert stats["skipped"] == 1
        assert queued(db) == {("Movie.mkv", "ar", "srt")}


class TestIgnorePatterns:
    def test_default_patterns(self, db, factory, media_dir):
        for name in ("Movie.mkv", "Movie-sample.mkv", "Trailer.mkv", "Movie.Featurette.mp4", "Samples of Life.mkv"):
            make_file(media_dir / name)
        library = factory.library(media_dir)
        scan(db, library)
        assert {name for name, _, _ in queued(db)} == {"Movie.mkv", "Samples of Life.mkv"}

    def test_custom_patterns(self, db, factory, media_dir):
        for name in ("Movie.mkv", "Movie.extras.mkv", "Movie-sample.mkv"):
            make_file(media_dir / name)
        library = factory.library(media_dir)
        scan(db, library, ignore_patterns="extras")
        assert {name for name, _, _ in queued(db)} == {"Movie.mkv", "Movie-sample.mkv"}

    def test_matcher(self):
        matcher = ignore_matcher(" Sample , ,trailer")
        assert matcher("x.SAMPLE.mkv") and matcher("trailer.mp4")
        assert not matcher("Sampled.mkv") and not matcher("trailers2.mkv")
        assert ignore_matcher("")("sample.mkv") is False


class TestJobHistory:
    @pytest.mark.parametrize("status", [JobStatus.FAILED, JobStatus.CANCELLED])
    def test_failed_and_cancelled_jobs_are_not_requeued(self, db, factory, media_dir, status):
        make_file(media_dir / "Movie.mkv")
        library = factory.library(media_dir)
        media = factory.media(library, media_dir / "Movie.mkv")
        factory.job(media, status=status, error="boom")
        assert scan(db, library)["queued"] == 0
        assert len(db.scalars(select(Job)).all()) == 1

    def test_deliberately_deleted_subtitle_is_not_requeued(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        library = factory.library(media_dir)
        media = factory.media(library, media_dir / "Movie.mkv")
        factory.job(media, status=JobStatus.COMPLETED, output_path=None)
        assert scan(db, library)["queued"] == 0

    def test_externally_removed_output_is_requeued(self, db, factory, media_dir):
        make_file(media_dir / "Movie.mkv")
        library = factory.library(media_dir)
        media = factory.media(library, media_dir / "Movie.mkv")
        factory.job(media, status=JobStatus.COMPLETED, output_path=str(media_dir / "Movie.en.srt"))
        assert scan(db, library)["queued"] == 1


class TestPruning:
    def _library_with_gone_media(self, db, factory, media_dir):
        library = factory.library(media_dir)
        gone = media_dir / "Gone.mkv"
        media = factory.media(library, gone)
        factory.job(media, status=JobStatus.COMPLETED, output_path=str(media_dir / "Gone.en.srt"))
        gone.unlink()
        return library, media

    def test_prunes_deleted_media_when_other_files_were_found(self, db, factory, media_dir):
        make_file(media_dir / "Kept.mkv")
        library, gone = self._library_with_gone_media(db, factory, media_dir)
        assert scan(db, library)["pruned"] == 1
        assert [Path(m.path).name for m in db.scalars(select(Media))] == ["Kept.mkv"]
        assert db.scalar(select(Job).where(Job.media_id == gone.id)) is None

    def test_never_prunes_when_nothing_was_found(self, db, factory, media_dir):
        library, _ = self._library_with_gone_media(db, factory, media_dir)
        assert scan(db, library)["pruned"] == 0
        assert len(db.scalars(select(Media)).all()) == 1

    def test_pruning_can_be_disabled(self, db, factory, media_dir):
        make_file(media_dir / "Kept.mkv")
        library, _ = self._library_with_gone_media(db, factory, media_dir)
        assert scan(db, library, prune_missing_media=False)["pruned"] == 0

    def test_media_with_processing_job_is_kept(self, db, factory, media_dir):
        make_file(media_dir / "Kept.mkv")
        library = factory.library(media_dir)
        busy = factory.media(library, media_dir / "Busy.mkv")
        factory.job(busy, status=JobStatus.PROCESSING)
        (media_dir / "Busy.mkv").unlink()
        assert scan(db, library)["pruned"] == 0

    def test_ignored_but_existing_media_is_kept(self, db, factory, media_dir):
        make_file(media_dir / "Kept.mkv")
        library = factory.library(media_dir)
        factory.media(library, make_file(media_dir / "Movie-sample.mkv"))
        assert scan(db, library)["pruned"] == 0
