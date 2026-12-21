"""Transcription accuracy and sync: audio preparation, speech clips, word snapping, sentence filtering."""

import shutil
import subprocess
from itertools import pairwise

import numpy as np
import pytest

from subgen import audio, pipeline, settings_store
from subgen.segmentation import Segment, Word, clean_segments, snap_to_speech

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
REAL_PROBE = audio.probe  # conftest stubs audio.probe for every test


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def onset(samples: np.ndarray) -> float:
    return int(np.argmax(np.abs(samples) > 0.05)) / audio.SAMPLE_RATE


# --------------------------------------------------------------------------- audio preparation


def test_audio_filters_order_and_options():
    assert audio.audio_filters() == audio.KEEP_START_DELAY
    chain = audio.audio_filters(dialogue_mix=True, boost_speech=True).split(",")
    assert chain[0].startswith("pan=mono|c0=FC") and chain[1].startswith("aresample=async=1")
    assert chain[-1].startswith("speechnorm=")


def test_track_channels_from_probe():
    info = {"audio": [{"channels": 2}, {"channels": 6}]}
    assert audio.track_channels(info, None) == 2
    assert audio.track_channels(info, 1) == 6
    assert audio.track_channels(info, 5) == 0
    assert audio.track_channels(None, 0) == 0


@needs_ffmpeg
def test_audio_start_delay_is_kept(tmp_path):
    """Audio that starts 2 s after the video must keep its 2 s offset (it used to start at 0)."""
    ffmpeg("-f", "lavfi", "-i", "color=c=black:s=64x64:d=6:r=10", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           str(tmp_path / "v.mp4"))
    ffmpeg("-f", "lavfi", "-i", "sine=f=1000:d=1,apad=whole_dur=3", "-c:a", "aac", str(tmp_path / "a.m4a"))
    media = tmp_path / "delayed.mkv"
    ffmpeg("-i", str(tmp_path / "v.mp4"), "-itsoffset", "2", "-i", str(tmp_path / "a.m4a"),
           "-map", "0:v", "-map", "1:a", "-c", "copy", str(media))
    samples = audio.load_audio(media, 0)
    assert onset(samples) == pytest.approx(2.0, abs=0.05)


@needs_ffmpeg
def test_dialogue_mix_favours_the_centre_channel(tmp_path):
    """A tone on the centre channel comes out louder than the same tone on a surround channel."""
    levels = {}
    for channel in ("FC", "BL"):
        path = tmp_path / f"{channel}.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=f=440:d=1", "-af", f"pan=5.1|{channel}=c0", str(path))
        levels[channel] = float(np.abs(audio.load_audio(path, 0, dialogue_mix=True)).max())
    assert levels["FC"] > 0.1 and levels["BL"] < 0.01


@needs_ffmpeg
def test_speech_boost_raises_quiet_audio(tmp_path):
    path = tmp_path / "quiet.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=f=300:d=3", "-af", "volume=-30dB", str(path))
    plain = np.abs(audio.load_audio(path, 0)[16000:]).max()
    boosted = np.abs(audio.load_audio(path, 0, boost_speech=True)[16000:]).max()
    assert boosted > plain * 4


@needs_ffmpeg
def test_probe_reports_channel_layout(tmp_path):
    path = tmp_path / "surround.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=f=440:d=1", "-af", "pan=5.1|FC=c0", str(path))
    track = REAL_PROBE(path)["audio"][0]
    assert track["channels"] == 6 and track["channel_layout"].startswith("5.1")


# --------------------------------------------------------------------------- speech clips and decoding options


def test_speech_clips_join_close_regions_and_keep_their_position():
    clips = pipeline.speech_clips([(3.0, 6.0), (8.0, 10.0), (20.0, 22.0)], duration=60.0)
    pad = pipeline.CLIP_PAD
    assert clips == [(3.0 - pad, 10.0 + pad), (20.0 - pad, 22.0 + pad)]


def test_speech_clips_never_exceed_thirty_seconds():
    regions = [(i * 5.0, i * 5.0 + 4.0) for i in range(20)]  # 100 s of speech with 1 s gaps
    clips = pipeline.speech_clips(regions, duration=200.0)
    assert all(end - start <= pipeline.CLIP_SECONDS for start, end in clips)
    assert clips[0][0] == 0.0 and clips[-1][1] == pytest.approx(99.0 + pipeline.CLIP_PAD)
    for previous, current in pairwise(clips):
        assert current[0] >= previous[1]


def test_speech_clips_are_clamped_to_the_audio():
    assert pipeline.speech_clips([(0.1, 2.0)], duration=2.2) == [(0.0, 2.2)]


VALUES = {"beam_size": 5, "initial_prompt": "", "filter_hallucinations": True, "vad_filter": True,
          "vad_min_silence_ms": 500, "vad_threshold": 0.35}


def test_whisper_kwargs_batched_uses_our_clips():
    kwargs = pipeline.whisper_kwargs(VALUES, "en", "transcribe", batched=True, clips=[(1.0, 5.0), (9.0, 12.0)])
    assert kwargs["clip_timestamps"] == [{"start": 1.0, "end": 5.0}, {"start": 9.0, "end": 12.0}]
    assert "vad_filter" not in kwargs and "hallucination_silence_threshold" not in kwargs
    assert kwargs["word_timestamps"] and kwargs["beam_size"] == 5


def test_whisper_kwargs_sequential_uses_flat_clip_list():
    kwargs = pipeline.whisper_kwargs(VALUES, None, "transcribe", batched=False, clips=[(1.0, 5.0), (9.0, 12.0)])
    assert kwargs["clip_timestamps"] == [1.0, 5.0, 9.0, 12.0]
    assert kwargs["hallucination_silence_threshold"] == 2.0


def test_whisper_kwargs_without_clips_falls_back_to_faster_whisper_vad():
    kwargs = pipeline.whisper_kwargs(VALUES, "en", "transcribe", batched=True, clips=None)
    assert kwargs["vad_filter"] is True
    assert kwargs["vad_parameters"] == {"min_silence_duration_ms": 500, "threshold": 0.35}
    off = pipeline.whisper_kwargs({**VALUES, "vad_filter": False}, "en", "transcribe", batched=False)
    assert off["vad_filter"] is False and "vad_parameters" not in off


def test_new_settings_have_movie_friendly_defaults():
    fields = {f.key: f for f in settings_store._schema()}
    assert fields["vad_threshold"].default == 0.35
    assert fields["boost_quiet_speech"].default is True
    assert fields["dialogue_mix"].default is True


# --------------------------------------------------------------------------- snapping word times to speech


def line(*spec: tuple[float, float, str]) -> Segment:
    ws = [Word(s, e, f" {t}") for s, e, t in spec]
    return Segment(ws[0].start, ws[-1].end, "".join(w.text for w in ws).strip(), ws)


def test_start_in_silence_moves_to_just_before_speech():
    segment = line((2.6, 3.4, "Come"), (3.4, 3.7, "on."))
    snap_to_speech([segment], [(3.1, 3.7)])
    assert segment.words[0].start == pytest.approx(2.9) and segment.start == pytest.approx(2.9)


def test_word_entirely_before_speech_is_moved_with_its_length():
    segment = line((2.5, 2.8, "Come"), (3.2, 3.5, "on."))
    snap_to_speech([segment], [(3.1, 3.6)])
    first = segment.words[0]
    assert first.start == pytest.approx(2.9) and first.end == pytest.approx(3.2)  # 0.3 s, up to "on."
    assert first.end <= segment.words[1].start


def test_large_gap_is_left_alone():
    """Speech detection may have missed a quiet start; never move a word further than max_shift."""
    segment = line((21.6, 22.0, "Meet"), (22.0, 22.3, "me"))
    snap_to_speech([segment], [(22.75, 24.0)])
    assert segment.words[0].start == 21.6


def test_words_inside_speech_are_untouched_and_ends_in_silence_move_back():
    segment = line((5.0, 5.3, "the"), (5.3, 6.4, "end."))
    snap_to_speech([segment], [(4.9, 5.9)])
    assert segment.words[0].start == 5.0 and segment.words[0].end == 5.3
    assert segment.words[1].end == pytest.approx(5.9) and segment.end == pytest.approx(5.9)


def test_snap_without_regions_changes_nothing():
    segment = line((1.0, 1.5, "Hi."))
    snap_to_speech([segment], [])
    assert segment.start == 1.0 and segment.end == 1.5


# --------------------------------------------------------------------------- sentence-level hallucination filter


def long_segment(sentences: list[str], **kwargs) -> Segment:
    ws, cursor = [], 0.0
    for sentence in sentences:
        for token in sentence.split():
            ws.append(Word(cursor, cursor + 0.3, f" {token}"))
            cursor += 0.3
        cursor += 1.0
    text = " ".join(sentences)
    return Segment(ws[0].start, ws[-1].end, text, ws, **kwargs)


def test_known_hallucination_removes_only_its_sentence():
    segment = long_segment(["We have to go now.", "Thank you for watching!", "Wait for me."])
    [kept] = clean_segments([segment])
    assert kept.text == "We have to go now. Wait for me."
    assert [w.text.strip() for w in kept.words][-1] == "me."


def test_decoding_loop_keeps_first_sentence_and_real_lines():
    segment = long_segment(["Where is she?", *["I'm sorry."] * 6, "Over there."], compression_ratio=3.5)
    [kept] = clean_segments([segment])
    assert kept.text == "Where is she? I'm sorry. Over there."


def test_two_repeats_in_a_segment_are_kept():
    [kept] = clean_segments([long_segment(["No.", "No.", "Please stop."])])
    assert kept.text == "No. No. Please stop."


def test_clean_multi_sentence_segment_is_returned_unchanged():
    segment = long_segment(["Stay quiet.", "The key is under the box."])
    assert clean_segments([segment]) == [segment]


def test_segment_of_only_hallucinated_sentences_is_dropped():
    assert clean_segments([long_segment(["Thanks for watching.", "Please subscribe."])]) == []


def test_unsure_rule_still_judges_the_whole_segment():
    segment = long_segment(["Hmm.", "Okay."], no_speech_prob=0.9, avg_logprob=-1.5)
    assert clean_segments([segment]) == []
