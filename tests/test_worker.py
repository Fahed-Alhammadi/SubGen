import hashlib
import json

import pytest
from sqlalchemy import select

from subgen import pipeline, settings_store, worker
from subgen.db import Job, JobStatus, Transcript
from subgen.pipeline import Engine, TranscriptData
from subgen.segmentation import Segment, Word
from subgen.subtitles import read_subtitles


def spoken(text: str, start: float) -> Segment:
    words, cursor = [], start
    for token in text.split():
        words.append(Word(cursor, cursor + 0.3, f" {token}"))
        cursor += 0.3
    return Segment(start, cursor, text, words)


SEGMENTS = [spoken("Hello there, how are you today?", 1.0), spoken("I am fine, thank you very much.", 5.0)]


class FakeTranslator:
    def __init__(self):
        self.calls = []

    def translate(self, texts, source, target, progress=None):
        self.calls.append((list(texts), source, target))
        if progress:
            progress(len(texts), len(texts))
        return [f"[{target}] {text}" for text in texts]


@pytest.fixture
def engine(monkeypatch):
    def no_translator(self, values):
        raise AssertionError("translation should not be needed")

    monkeypatch.setattr(Engine, "load_translator", no_translator)
    monkeypatch.setattr(Engine, "load_whisper", lambda self, values: pytest.fail("Whisper must not load"))
    return Engine()


@pytest.fixture
def fake_transcribe(monkeypatch):
    """Replace transcription with canned segments; returns the list of calls."""
    state = {"language": "en", "segments": SEGMENTS, "error": None, "calls": []}

    def transcribe(ctx, values, reporter, engine):
        state["calls"].append(ctx)
        if state["error"]:
            raise state["error"]
        return TranscriptData(state["language"], 9000, [Segment(s.start, s.end, s.text, list(s.words))
                                                         for s in state["segments"]])

    monkeypatch.setattr(worker, "transcribe", transcribe)
    return state


@pytest.fixture
def movie(factory, media_dir):
    library = factory.library(media_dir, languages="en", formats="srt,vtt,ass")
    return factory.media(library, media_dir / "Movie.mkv")


def reload(db, job_id) -> Job:
    db.expire_all()
    return db.get(Job, job_id)


class TestClaim:
    def test_claims_highest_priority_then_oldest(self, factory, movie, db):
        low = factory.job(movie, "en", priority=0)
        high = factory.job(movie, "ar", priority=10)
        factory.job(movie, "fr", status=JobStatus.FAILED, priority=100)
        ctx = worker.claim_next()
        assert ctx.job_id == high.id and ctx.language == "ar" and ctx.media_path.name == "Movie.mkv"
        job = reload(db, high.id)
        assert job.status == JobStatus.PROCESSING and job.started_at is not None
        assert worker.claim_next().job_id == low.id
        assert worker.claim_next() is None

    def test_claim_parses_options(self, factory, movie):
        factory.job(movie, options=json.dumps({"source_language": "ja"}))
        assert worker.claim_next().options == {"source_language": "ja"}

    def test_recover_interrupted_jobs(self, factory, movie, db):
        job = factory.job(movie, status=JobStatus.PROCESSING, progress=40)
        worker.recover_interrupted_jobs()
        job = reload(db, job.id)
        assert (job.status, job.progress, job.error) == (JobStatus.QUEUED, 0, worker.RECOVERED)

    def test_recover_honours_pending_cancel(self, factory, movie, db):
        job = factory.job(movie, status=JobStatus.PROCESSING, cancel_requested=True, progress=40)
        worker.recover_interrupted_jobs()
        assert reload(db, job.id).status == JobStatus.CANCELLED

    def test_job_interrupted_twice_fails_instead_of_crash_looping(self, factory, movie, db):
        job = factory.job(movie, status=JobStatus.PROCESSING, error=worker.RECOVERED)
        worker.recover_interrupted_jobs()
        job = reload(db, job.id)
        assert job.status == JobStatus.FAILED and "twice" in job.error


class TestRunJob:
    def test_writes_subtitle_and_completes(self, factory, movie, media_dir, engine, fake_transcribe, db):
        job = factory.job(movie, "en", "srt")
        worker.run_job(worker.claim_next(), engine)
        job = reload(db, job.id)
        assert job.status == JobStatus.COMPLETED, job.error
        assert (job.progress, job.stage, job.error) == (100, "done", None)
        output = media_dir / "Movie.en.srt"
        assert job.output_path == str(output)
        cues = read_subtitles(output)
        assert " ".join(c.text.replace("\n", " ") for c in cues) == (
            "Hello there, how are you today? I am fine, thank you very much."
        )
        assert cues[0].start_ms == 1000
        assert pipeline.worker_state["state"] == "idle"

    def test_completes_queued_sibling_formats(self, factory, movie, media_dir, engine, fake_transcribe, db):
        main = factory.job(movie, "en", "srt")
        vtt = factory.job(movie, "en", "vtt")
        ass = factory.job(movie, "en", "ass")
        other_language = factory.job(movie, "ar", "vtt")
        other_options = factory.job(movie, "en", "vtt", options=json.dumps({"initial_prompt": "x"}))
        worker.run_job(worker.claim_next(), engine)

        assert len(fake_transcribe["calls"]) == 1
        for job_id, fmt in ((main.id, "srt"), (vtt.id, "vtt"), (ass.id, "ass")):
            job = reload(db, job_id)
            assert job.status == JobStatus.COMPLETED and job.output_path == str(media_dir / f"Movie.en.{fmt}")
            assert job.detected_language == "en" or job_id == main.id
            assert read_subtitles(media_dir / f"Movie.en.{fmt}")
        assert reload(db, other_language.id).status == JobStatus.QUEUED
        assert reload(db, other_options.id).status == JobStatus.QUEUED
        assert sorted(p.name for p in media_dir.iterdir()) == [
            "Movie.en.ass", "Movie.en.srt", "Movie.en.vtt", "Movie.mkv",
        ]

    def test_translates_when_languages_differ(self, factory, movie, media_dir, engine, fake_transcribe, db,
                                              monkeypatch):
        translator = FakeTranslator()
        monkeypatch.setattr(Engine, "load_translator", lambda self, values: translator)
        job = factory.job(movie, "ar", "srt")
        worker.run_job(worker.claim_next(), engine)
        assert reload(db, job.id).status == JobStatus.COMPLETED
        ((texts, source, target),) = translator.calls
        assert (source, target) == ("en", "ar")
        assert texts == ["Hello there, how are you today?", "I am fine, thank you very much."]
        written = " ".join(c.text.replace("\n", " ") for c in read_subtitles(media_dir / "Movie.ar.srt"))
        assert written == "[ar] Hello there, how are you today? [ar] I am fine, thank you very much."

    def test_translation_line_count_mismatch_fails(self, factory, movie, engine, fake_transcribe, db, monkeypatch):
        class Broken(FakeTranslator):
            def translate(self, texts, source, target, progress=None):
                return texts[:1]

        monkeypatch.setattr(Engine, "load_translator", lambda self, values: Broken())
        job = factory.job(movie, "ar", "srt")
        worker.run_job(worker.claim_next(), engine)
        job = reload(db, job.id)
        assert job.status == JobStatus.FAILED and "different number of lines" in job.error

    def test_unknown_spoken_language_cannot_be_translated(self, factory, movie, engine, fake_transcribe, db):
        fake_transcribe["language"] = None
        job = factory.job(movie, "ar", "srt")
        worker.run_job(worker.claim_next(), engine)
        job = reload(db, job.id)
        assert job.status == JobStatus.FAILED and "Could not detect the spoken language" in job.error

    def test_cancellation_request_cancels_job(self, factory, movie, media_dir, engine, fake_transcribe, db):
        job = factory.job(movie, "en", "srt")
        ctx = worker.claim_next()
        row = db.get(Job, job.id)
        row.cancel_requested = True
        db.commit()
        worker.run_job(ctx, engine)
        job = reload(db, job.id)
        assert job.status == JobStatus.CANCELLED and job.error == "Cancelled by administrator"
        assert job.output_path is None and not (media_dir / "Movie.en.srt").exists()

    def test_deleted_job_is_treated_as_cancelled(self, factory, movie, media_dir, engine, fake_transcribe, db):
        job = factory.job(movie, "en", "srt")
        ctx = worker.claim_next()
        db.delete(db.get(Job, job.id))
        db.commit()
        worker.run_job(ctx, engine)
        assert not (media_dir / "Movie.en.srt").exists()

    def test_transcription_error_fails_job_and_sets_worker_error(self, factory, movie, engine, fake_transcribe, db):
        fake_transcribe["error"] = RuntimeError("Could not extract audio: corrupt")
        job = factory.job(movie, "en", "srt")
        worker.run_job(worker.claim_next(), engine)
        job = reload(db, job.id)
        assert job.status == JobStatus.FAILED and job.error == "Could not extract audio: corrupt"
        assert pipeline.worker_state["state"] == "error"

    def test_only_hallucinations_means_no_speech(self, factory, movie, engine, fake_transcribe, db):
        fake_transcribe["segments"] = [Segment(0.0, 2.0, "Thanks for watching!")]
        job = factory.job(movie, "en", "srt")
        worker.run_job(worker.claim_next(), engine)
        job = reload(db, job.id)
        assert job.status == JobStatus.FAILED and "No speech" in job.error

    def test_missing_media_fails_before_loading_any_model(self, factory, movie, media_dir, engine, db):
        job = factory.job(movie, "en", "srt")
        (media_dir / "Movie.mkv").unlink()
        worker.run_job(worker.claim_next(), engine)  # real transcribe(); Engine.load_whisper would fail the test
        job = reload(db, job.id)
        assert job.status == JobStatus.FAILED and "no longer exists" in job.error

    def test_cached_transcript_skips_whisper(self, factory, movie, media_dir, engine, db):
        """The real transcribe() reuses a stored transcript whose signature matches the job."""
        job = factory.job(movie, "en", "srt")
        ctx = worker.claim_next()
        values = settings_store.all_values(db)
        params = {
            "model": pipeline.whisper_repo(str(values["transcription_model"])), "task": "transcribe",
            "language": None, "track": None, "beam": 5, "vad": True, "silence": 500, "prompt": "",
            "version": pipeline.TRANSCRIPT_VERSION, "threshold": 0.35, "dialogue": False, "boost": True,
        }
        signature = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
        data = pipeline._encode(TranscriptData("en", 9000, SEGMENTS))
        db.add(Transcript(media_id=movie.id, signature=signature, media_mtime_ns=movie.mtime_ns,
                          media_size=movie.size, language="en", duration_ms=9000, data=data))
        db.commit()
        worker.run_job(ctx, engine)
        job = reload(db, job.id)
        assert job.status == JobStatus.COMPLETED, job.error
        assert job.detected_language == "en" and job.duration_ms == 9000
        assert (media_dir / "Movie.en.srt").exists()
        assert db.scalars(select(Transcript)).one().signature == signature


def test_transcript_encoding_round_trip():
    original = TranscriptData("en", 9000, SEGMENTS, task="translate")
    row = Transcript(language="en", duration_ms=9000, data=pipeline._encode(original))
    decoded = pipeline._decode(row)
    assert decoded.task == "translate" and decoded.language == "en"
    assert [(s.text, len(s.words)) for s in decoded.segments] == [(s.text, len(s.words)) for s in SEGMENTS]
    assert decoded.segments[0].words[0] == SEGMENTS[0].words[0]


def test_segmentation_options_narrow_lines_for_unspaced_languages():
    values = {"max_line_chars": 42, "max_lines": 2, "max_cue_seconds": 6.0, "min_cue_seconds": 1.0,
              "min_gap_ms": 80, "linger_ms": 250, "pause_split_ms": 700}
    assert pipeline.segmentation_options(values, "en").max_line_chars == 42
    japanese = pipeline.segmentation_options(values, "ja")
    assert japanese.unspaced is True and japanese.max_line_chars == 19
    assert japanese.max_cue_ms == 6000
