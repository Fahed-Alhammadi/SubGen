import os
from pathlib import Path

import pytest

from subgen import subtitles
from subgen.paths import confined_path, sidecar_path
from subgen.segmentation import Cue
from subgen.subtitles import read_subtitles, sibling_subtitles, sidecar_languages, write_subtitles

MOVIE = Path("/media/movies/Movie.mkv")


def languages_for(names: list[str], media: Path = MOVIE) -> set[str]:
    return sidecar_languages(media, sibling_subtitles(media, names))


class TestSidecarDiscovery:
    @pytest.mark.parametrize(("name", "expected"), [
        ("Movie.en.srt", {"en"}),
        ("Movie.eng.srt", {"en"}),
        ("Movie.eng.sdh.srt", {"en"}),
        ("Movie.sdh.eng.srt", {"en"}),
        ("Movie.English.srt", {"en"}),
        ("Movie.ar.ass", {"ar"}),
        ("Movie.pt-BR.vtt", {"pt"}),
        ("Movie.zh-Hant.srt", {"zh-hant"}),
        ("Movie.fre.default.sub", {"fr"}),
        ("Movie.EN.SRT", {"en"}),
    ])
    def test_language_parsed_from_name(self, name, expected):
        assert languages_for([name]) == expected

    @pytest.mark.parametrize("name", [
        "Movie.en.forced.srt",
        "Movie.forced.eng.srt",
        "Movie.srt",
        "Movie.nfo",
        "Movie.en.txt",
        "Movie 2.en.srt",
        "Other.en.srt",
        "Movie2.en.srt",
    ])
    def test_ignored_names(self, name):
        assert languages_for([name]) == set()

    def test_mixed_listing(self):
        names = ["Movie.mkv", "Movie.en.srt", "Movie.ar.forced.srt", "Movie.French.srt", "Sequel.de.srt", "poster.jpg"]
        assert languages_for(names) == {"en", "fr"}

    def test_sibling_subtitles_filters_to_this_media_and_sorts(self):
        names = ["Movie.mkv", "Movie.en.srt", "Movie.ar.vtt", "Movie.nfo", "Movie 2.en.srt", "Movie.en.idx"]
        assert sibling_subtitles(MOVIE, names) == ["Movie.ar.vtt", "Movie.en.idx", "Movie.en.srt"]

    def test_sibling_subtitles_lists_directory(self, tmp_path):
        for name in ("Film.mkv", "Film.en.srt", "Film.de.ass", "Other.en.srt"):
            (tmp_path / name).write_text("x")
        assert sibling_subtitles(tmp_path / "Film.mkv") == ["Film.de.ass", "Film.en.srt"]

    def test_sibling_subtitles_of_missing_directory_is_empty(self, tmp_path):
        assert sibling_subtitles(tmp_path / "missing" / "Film.mkv") == []

    def test_subtitles_of_a_longer_named_video_are_not_attributed(self):
        names = ["Movie.mkv", "Movie.Extended.mkv", "Movie.Extended.en.srt"]
        assert languages_for(names) == set()


class TestPaths:
    def test_sidecar_path(self):
        assert sidecar_path(MOVIE, "ar", "srt") == Path("/media/movies/Movie.ar.srt")
        assert sidecar_path(Path("/m/Show.S01E01.mkv"), "zh-hant", "vtt").name == "Show.S01E01.zh-hant.vtt"

    @pytest.mark.parametrize(("language", "fmt"), [("en", "txt"), ("../x", "srt"), ("e n", "srt")])
    def test_sidecar_path_rejects_bad_input(self, language, fmt):
        with pytest.raises(ValueError):
            sidecar_path(MOVIE, language, fmt)

    def test_confined_path(self, tmp_path):
        inner = tmp_path / "lib" / "a.mkv"
        assert confined_path(inner, tmp_path) == inner.resolve()
        with pytest.raises(ValueError):
            confined_path(tmp_path / "lib" / ".." / ".." / "escape", tmp_path)

    def test_confined_path_follows_symlinks(self, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        root = tmp_path / "root"
        root.mkdir()
        (root / "link").symlink_to(outside, target_is_directory=True)
        with pytest.raises(ValueError):
            confined_path(root / "link", root)


CUES = [
    Cue(1000, 2500, "Line one\nLine two"),
    Cue(3000, 4200, "Ünïcödé — مرحبا 你好"),
    Cue(5000, 6000, "Single"),
]


class TestWriteRead:
    @pytest.mark.parametrize("fmt", ["srt", "vtt", "ass"])
    def test_round_trip_preserves_timing_and_multiline_text(self, tmp_path, fmt):
        path = tmp_path / f"Movie.en.{fmt}"
        write_subtitles(CUES, path, fmt, {})
        assert [(c.start_ms, c.end_ms, c.text) for c in read_subtitles(path)] == [
            (c.start_ms, c.end_ms, c.text) for c in CUES
        ]

    @pytest.mark.parametrize("fmt", ["srt", "vtt", "ass"])
    def test_write_leaves_no_temporary_files_and_readable_permissions(self, tmp_path, fmt):
        path = tmp_path / f"Movie.en.{fmt}"
        write_subtitles(CUES, path, fmt, {})
        assert sorted(os.listdir(tmp_path)) == [path.name]
        assert path.stat().st_mode & 0o777 == 0o644

    def test_overwrite_keeps_existing_permissions(self, tmp_path):
        path = tmp_path / "Movie.en.srt"
        path.write_text("old")
        path.chmod(0o640)
        write_subtitles(CUES, path, "srt", {})
        assert path.stat().st_mode & 0o777 == 0o640
        assert "Line one" in path.read_text()

    def test_failed_replace_keeps_old_file_and_cleans_up(self, tmp_path, monkeypatch):
        path = tmp_path / "Movie.en.srt"
        path.write_text("original")

        def broken_replace(*_args):
            raise OSError("disk full")

        monkeypatch.setattr(subtitles.os, "replace", broken_replace)
        with pytest.raises(OSError):
            write_subtitles(CUES, path, "srt", {})
        assert path.read_text() == "original"
        assert os.listdir(tmp_path) == [path.name]

    def test_srt_formatting(self, tmp_path):
        path = tmp_path / "a.srt"
        write_subtitles(CUES[:1], path, "srt", {})
        assert path.read_text(encoding="utf-8").strip() == "1\n00:00:01,000 --> 00:00:02,500\nLine one\nLine two"

    def test_srt_utf8_bom_option(self, tmp_path):
        path = tmp_path / "a.srt"
        write_subtitles(CUES, path, "srt", {"srt_utf8_bom": True})
        assert path.read_bytes().startswith(b"\xef\xbb\xbf")
        assert [c.text for c in read_subtitles(path)] == [c.text for c in CUES]

    def test_vtt_header(self, tmp_path):
        path = tmp_path / "a.vtt"
        write_subtitles(CUES, path, "vtt", {})
        assert path.read_text(encoding="utf-8").startswith("WEBVTT")

    def test_ass_style_uses_settings(self, tmp_path):
        path = tmp_path / "a.ass"
        write_subtitles(CUES, path, "ass", {"ass_font_name": "Noto Sans", "ass_font_size": 72})
        content = path.read_text(encoding="utf-8")
        assert "PlayResY: 1080" in content
        assert "Style: Default,Noto Sans,72" in content
        assert "Line one\\NLine two" in content

    @pytest.mark.parametrize("fmt", [
        "srt",
        "vtt",
        "ass",
    ])
    def test_empty_cue_list_round_trips(self, tmp_path, fmt):
        path = tmp_path / f"a.{fmt}"
        write_subtitles([], path, fmt, {})
        assert read_subtitles(path) == []
