from itertools import pairwise

import pytest

from subgen.segmentation import (
    Cue, Segment, SegmentationOptions, Word, apply_translation, build_cues, clean_segments, distribute,
    finalize, is_hallucination, segment_texts, wrap_text,
)


def words(text: str, start: float = 0.0, step: float = 0.3, gap: float = 0.0) -> list[Word]:
    """Contiguous faster-whisper style words (leading space) for ``text``."""
    result, cursor = [], start
    for token in text.split():
        result.append(Word(cursor, cursor + step, f" {token}"))
        cursor += step + gap
    return result


def segment(text: str, **kwargs) -> Segment:
    ws = words(text, **kwargs)
    return Segment(ws[0].start, ws[-1].end, text, ws)


def assert_no_overlaps(cues: list[Cue], min_gap: int) -> None:
    for cue in cues:
        assert cue.end_ms > cue.start_ms
    for previous, current in pairwise(cues):
        assert current.start_ms - previous.end_ms >= min_gap


# --------------------------------------------------------------------------- build_cues


class TestBuildCues:
    def test_short_segment_becomes_one_cue_with_word_timing(self):
        cues = build_cues([segment("Hello there friend", start=1.0)], SegmentationOptions())
        assert [(c.start_ms, c.end_ms, c.text) for c in cues] == [(1000, 1900, "Hello there friend")]

    def test_respects_max_characters(self):
        text = " ".join(["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"] * 4)
        options = SegmentationOptions(max_line_chars=20, max_lines=1, max_cue_ms=60000)
        cues = build_cues([segment(text, step=0.1)], options)
        assert len(cues) > 1
        assert all(len(c.text) <= 20 for c in cues)
        assert " ".join(c.text for c in cues) == text  # nothing lost or duplicated

    def test_max_chars_is_line_chars_times_lines(self):
        assert SegmentationOptions(max_line_chars=30, max_lines=3).max_chars == 90

    def test_respects_max_duration(self):
        text = "one two three four five six seven eight nine ten"
        options = SegmentationOptions(max_cue_ms=3000)
        cues = build_cues([segment(text, step=1.0)], options)
        assert len(cues) >= 4
        assert all(c.end_ms - c.start_ms <= 3000 for c in cues)
        assert " ".join(c.text for c in cues) == text

    def test_long_pause_starts_new_cue(self):
        ws = [Word(0.0, 0.4, " Hi"), Word(0.4, 0.8, " there"), Word(2.0, 2.4, " Bye"), Word(2.4, 2.8, " now")]
        cues = build_cues([Segment(0.0, 2.8, "Hi there Bye now", ws)], SegmentationOptions(pause_split_ms=700))
        assert [c.text for c in cues] == ["Hi there", "Bye now"]
        assert cues[1].start_ms == 2000

    def test_short_pause_does_not_split(self):
        ws = [Word(0.0, 0.4, " Hi"), Word(0.4, 0.8, " there"), Word(1.2, 1.6, " Bye")]
        cues = build_cues([Segment(0.0, 1.6, "Hi there Bye", ws)], SegmentationOptions(pause_split_ms=700))
        assert [c.text for c in cues] == ["Hi there Bye"]

    def test_overflow_prefers_clause_punctuation(self):
        options = SegmentationOptions(max_line_chars=40, max_lines=1)
        cues = build_cues([segment("I went home, and then I made some dinner for everyone")], options)
        assert [c.text for c in cues] == ["I went home,", "and then I made some dinner for everyone"]

    def test_overflow_without_punctuation_breaks_at_limit(self):
        options = SegmentationOptions(max_line_chars=40, max_lines=1)
        cues = build_cues([segment("I went home and then I made some dinner for everyone")], options)
        assert [c.text for c in cues] == ["I went home and then I made some dinner", "for everyone"]

    def test_sentence_end_closes_cue_once_long_enough(self):
        cues = build_cues([segment("This is a fairly long first sentence. Second one here")], SegmentationOptions())
        assert [c.text for c in cues] == ["This is a fairly long first sentence.", "Second one here"]

    def test_short_sentence_is_not_split_off(self):
        cues = build_cues([segment("Yes. I agree with you")], SegmentationOptions())
        assert [c.text for c in cues] == ["Yes. I agree with you"]

    def test_cues_remember_their_segment_index(self):
        cues = build_cues([segment("First segment"), segment("Second segment", start=5.0)], SegmentationOptions())
        assert [(c.text, c.segment) for c in cues] == [("First segment", 0), ("Second segment", 1)]

    def test_segment_without_word_timestamps_spreads_time_over_text(self):
        cues = build_cues([Segment(0.0, 4.0, "hello world foo bar")], SegmentationOptions())
        assert [(c.start_ms, c.end_ms, c.text) for c in cues] == [(0, 4000, "hello world foo bar")]

    def test_long_segment_without_word_timestamps_is_still_split(self):
        text = " ".join(f"word{i}" for i in range(40))
        options = SegmentationOptions(max_line_chars=30, max_lines=1, max_cue_ms=60000)
        cues = build_cues([Segment(10.0, 30.0, text)], options)
        assert len(cues) > 1
        assert all(len(c.text) <= 30 for c in cues)
        assert cues[0].start_ms == 10000
        assert abs(cues[-1].end_ms - 30000) <= 1  # int() truncation of float seconds
        assert " ".join(c.text for c in cues) == text

    def test_unspaced_text_without_word_timestamps_is_joined_without_spaces(self):
        cues = build_cues([Segment(0.0, 2.0, "你好世界")], SegmentationOptions(unspaced=True))
        assert [(c.start_ms, c.end_ms, c.text) for c in cues] == [(0, 2000, "你好世界")]

    def test_blank_words_are_ignored(self):
        ws = [Word(0.0, 0.3, " Hello"), Word(0.3, 0.4, "  "), Word(0.4, 0.7, " world")]
        cues = build_cues([Segment(0.0, 0.7, "Hello world", ws)], SegmentationOptions())
        assert [c.text for c in cues] == ["Hello world"]

    def test_empty_input(self):
        assert build_cues([], SegmentationOptions()) == []
        assert build_cues([Segment(0.0, 1.0, "   ")], SegmentationOptions()) == []


# --------------------------------------------------------------------------- wrap_text


class TestWrapText:
    def test_short_text_is_unchanged_and_whitespace_collapsed(self):
        assert wrap_text("  Hello   there ", 42, 2) == "Hello there"

    def test_spaced_text_is_balanced_over_two_lines(self):
        result = wrap_text("The quick brown fox jumps over the lazy dog, and then it sleeps", 42, 2)
        top, bottom = result.split("\n")
        assert all(len(line) <= 42 for line in (top, bottom))
        assert abs(len(top) - len(bottom)) <= 6
        assert result.replace("\n", " ") == "The quick brown fox jumps over the lazy dog, and then it sleeps"

    def test_prefers_break_after_sentence_end_when_nearly_balanced(self):
        assert wrap_text("We should leave now. The train departs at noon today", 42, 2) == (
            "We should leave now.\nThe train departs at noon today"
        )

    def test_balance_beats_punctuation_far_from_middle(self):
        result = wrap_text("Well, I suppose we could go to the market, but it is raining", 42, 2)
        assert not result.startswith("Well,\n")
        top, bottom = result.split("\n")
        assert abs(len(top) - len(bottom)) <= 6

    def test_unspaced_text_is_split_into_equal_halves(self):
        text = "一二三四五六七八九十" * 2
        assert wrap_text(text, 12, 2, unspaced=True) == "一二三四五六七八九十\n一二三四五六七八九十"

    def test_text_without_spaces_is_split_even_when_not_flagged_unspaced(self):
        result = wrap_text("あ" * 30, 16, 2)
        assert result.split("\n") == ["あ" * 15, "あ" * 15]

    def test_very_long_text_uses_more_lines_of_similar_length(self):
        result = wrap_text("a " * 60, 42, 2)
        lines = result.split("\n")
        assert len(lines) == 3
        assert all(len(line) <= 42 for line in lines)


# --------------------------------------------------------------------------- finalize


class TestFinalize:
    options = SegmentationOptions()  # min_gap 80, min_cue 1000, linger 250, max_cue 6000

    def test_adds_linger_when_there_is_room(self):
        result = finalize([Cue(0, 2000, "A"), Cue(5000, 6000, "B")], self.options)
        assert result[0].end_ms == 2250

    def test_extends_short_cue_to_minimum_duration(self):
        (cue,) = finalize([Cue(0, 200, "Hi")], self.options)
        assert (cue.start_ms, cue.end_ms) == (0, 1000)

    def test_minimum_duration_never_runs_into_next_cue(self):
        # Too short to read and no room to grow: merged with the next cue instead of overlapping it.
        (cue,) = finalize([Cue(0, 200, "Hi"), Cue(500, 1500, "There")], self.options)
        assert (cue.text, cue.start_ms) == ("Hi There", 0)
        assert cue.end_ms - cue.start_ms >= 1000

    def test_short_cue_far_from_neighbours_is_not_merged(self):
        first, second = finalize([Cue(0, 200, "Hi"), Cue(2500, 3500, "There")], self.options)
        assert (first.text, first.end_ms) == ("Hi", 1000)
        assert second.start_ms == 2500

    def test_overlapping_cues_are_separated_by_min_gap(self):
        first, second = finalize([Cue(0, 3000, "A"), Cue(2000, 4000, "B")], self.options)
        assert first.end_ms == 1920
        assert second.start_ms == 2000
        assert_no_overlaps([first, second], 80)

    def test_adjacent_cues_get_min_gap(self):
        first, second = finalize([Cue(0, 1000, "A"), Cue(1000, 2000, "B")], self.options)
        assert second.start_ms - first.end_ms == 80

    def test_same_start_cues_are_pushed_apart(self):
        result = finalize([Cue(0, 1000, "A"), Cue(0, 500, "B")], self.options)
        assert [c.text for c in result] == ["B A"]  # sorted by (start, end), then the brief cue merged
        assert_no_overlaps(result, 80)

    def test_unsorted_input_is_sorted(self):
        result = finalize([Cue(5000, 6000, "B"), Cue(0, 1000, "A")], self.options)
        assert [c.text for c in result] == ["A", "B"]

    def test_duration_is_capped(self):
        (cue,) = finalize([Cue(0, 20000, "Long")], self.options)
        assert cue.end_ms == 6000 + 250

    def test_negative_start_is_clamped(self):
        (cue,) = finalize([Cue(-500, 800, "A")], self.options)
        assert cue.start_ms == 0

    def test_blank_cues_are_dropped_and_text_wrapped(self):
        long = "The quick brown fox jumps over the lazy dog, and then it sleeps"
        result = finalize([Cue(0, 1000, "   "), Cue(2000, 5000, long, segment=3)], self.options)
        assert len(result) == 1
        assert "\n" in result[0].text and result[0].segment == 3

    def test_dense_cluster_never_overlaps(self):
        cues = [Cue(i * 150, i * 150 + 900, f"c{i}") for i in range(30)] + [Cue(100, 50, "inverted")]
        result = finalize(cues, self.options)
        assert_no_overlaps(result, self.options.min_gap_ms)
        words = " ".join(c.text.replace("\n", " ") for c in result).split()
        assert sorted(words) == sorted([f"c{i}" for i in range(30)] + ["inverted"])  # nothing lost


# --------------------------------------------------------------------------- clean_segments


def seg(text: str, start: float = 0.0, end: float = 2.0, **kwargs) -> Segment:
    return Segment(start, end, text, **kwargs)


class TestCleanSegments:
    @pytest.mark.parametrize("text", [
        "Thanks for watching!",
        "Thank you for watching.",
        "Subtitles by the Amara.org community",
        "Please subscribe",
        "ご視聴ありがとうございました",
        "...",
    ])
    def test_drops_known_hallucinations(self, text):
        assert clean_segments([seg(text)]) == []

    def test_drops_low_confidence_you(self):
        assert clean_segments([seg("you", no_speech_prob=0.6)]) == []
        assert clean_segments([seg("You.", avg_logprob=-1.2)]) == []

    def test_keeps_confident_short_phrases(self):
        kept = clean_segments([seg("you", no_speech_prob=0.1, avg_logprob=-0.2), seg("Thank you.", 3, 4)])
        assert [s.text for s in kept] == ["you", "Thank you."]

    def test_keeps_legitimate_dialogue(self):
        texts = ["I want to thank you for coming tonight.", "Watch out!", "Subscribe? To what?"]
        kept = clean_segments([seg(t, i * 3, i * 3 + 2) for i, t in enumerate(texts)])
        assert [s.text for s in kept] == texts

    def test_drops_whisper_silence_rule_and_high_compression(self):
        silent = seg("Some words here", no_speech_prob=0.8, avg_logprob=-1.5)
        looping = seg("na na na na na na na na na na na na na na na na", compression_ratio=3.5)
        assert clean_segments([silent, looping]) == []

    def test_collapses_three_or_more_repeats(self):
        segments = [seg("Hello!", i, i + 0.5) for i in range(5)]
        kept = clean_segments(segments)
        assert len(kept) == 2
        assert [s.start for s in kept] == [0, 1]

    def test_repeat_detection_ignores_case_and_punctuation(self):
        segments = [seg("Go", 0, 1), seg("go!", 1, 2), seg("GO.", 2, 3)]
        assert len(clean_segments(segments)) == 2

    def test_alternating_repeats_are_kept(self):
        segments = [seg(t, i, i + 0.5) for i, t in enumerate(["A one", "B two", "A one", "B two", "A one"])]
        assert len(clean_segments(segments)) == 5

    def test_drops_empty_and_zero_length_segments_and_strips_text(self):
        kept = clean_segments([seg("   "), seg("Real", 2, 2), seg("  Padded  ", 3, 4)])
        assert [s.text for s in kept] == ["Padded"]

    def test_filter_disabled_keeps_hallucinations_and_repeats(self):
        segments = [seg("Thanks for watching!", 0, 1)] + [seg("Again", i, i + 0.5) for i in range(1, 5)]
        assert len(clean_segments(segments, filter_hallucinations=False)) == 5

    def test_is_hallucination_for_blank_text(self):
        assert is_hallucination(seg("?!"))


# --------------------------------------------------------------------------- translation distribution


class TestDistribute:
    def test_single_part_returns_whole_text(self):
        assert distribute("  Bonjour tout le monde ", [10]) == ["Bonjour tout le monde"]

    def test_empty_text(self):
        assert distribute("   ", [5, 5]) == []

    def test_splits_into_requested_parts_without_losing_words(self):
        text = "one two three four five six seven eight"
        pieces = distribute(text, [10, 10])
        assert len(pieces) == 2
        assert " ".join(pieces) == text

    def test_split_is_proportional_to_source_lengths(self):
        pieces = distribute("one two three four five six seven eight", [30, 10])
        assert pieces == ["one two three four five six", "seven eight"]
        reverse = distribute("one two three four five six seven eight", [10, 30])
        assert len(reverse[0]) < len(reverse[1])

    def test_prefers_punctuation_near_the_boundary(self):
        pieces = distribute("We left the house, then we drove to town", [1, 1])
        assert pieces == ["We left the house,", "then we drove to town"]

    def test_fewer_tokens_than_cues_returns_fewer_parts(self):
        assert distribute("Oui merci", [5, 5, 5]) == ["Oui", "merci"]

    def test_zero_weights_are_treated_as_one(self):
        pieces = distribute("a b c d", [0, 0])
        assert len(pieces) == 2 and " ".join(pieces) == "a b c d"

    def test_unspaced_text_is_split_by_character(self):
        pieces = distribute("你好世界朋友们", [1, 1], unspaced=True)
        assert len(pieces) == 2 and "".join(pieces) == "你好世界朋友们"

    def test_single_word_in_spaced_language_is_not_cut_mid_word(self):
        assert distribute("Bonjour", [10, 10], unspaced=False) == ["Bonjour"]


class TestApplyTranslation:
    def test_spreads_translation_over_segment_cues(self):
        cues = [Cue(0, 1000, "first part here", 0), Cue(1100, 2000, "second part here", 0)]
        result = apply_translation(cues, ["uno dos tres cuatro cinco seis"], unspaced=False)
        assert [(c.start_ms, c.end_ms, c.segment) for c in result] == [(0, 1000, 0), (1100, 2000, 0)]
        assert " ".join(c.text for c in result) == "uno dos tres cuatro cinco seis"

    def test_merges_trailing_cues_when_translation_is_shorter(self):
        cues = [Cue(0, 1000, "aaaa", 0), Cue(1100, 2000, "bbbb", 0), Cue(2100, 3000, "cccc", 0)]
        result = apply_translation(cues, ["Oui merci"], unspaced=False)
        assert [(c.start_ms, c.end_ms, c.text) for c in result] == [(0, 1000, "Oui"), (1100, 3000, "merci")]

    def test_single_token_translation_covers_all_cues(self):
        cues = [Cue(0, 1000, "aaaa", 0), Cue(1100, 2000, "bbbb", 0)]
        result = apply_translation(cues, ["你好"[:1]], unspaced=True)
        assert [(c.start_ms, c.end_ms, c.text) for c in result] == [(0, 2000, "你")]

    def test_segments_are_independent_and_empty_translations_dropped(self):
        cues = [Cue(0, 1000, "a", 0), Cue(2000, 3000, "b", 1), Cue(4000, 5000, "c", 2)]
        result = apply_translation(cues, ["Eins", "", "Drei"], unspaced=False)
        assert [(c.text, c.segment, c.start_ms) for c in result] == [("Eins", 0, 0), ("Drei", 2, 4000)]

    def test_missing_translation_entries_are_dropped(self):
        cues = [Cue(0, 1000, "a", 0), Cue(2000, 3000, "b", 1)]
        assert [c.text for c in apply_translation(cues, ["Only"], unspaced=False)] == ["Only"]

    def test_segment_texts_rebuilds_source_per_segment(self):
        cues = [Cue(0, 1, "Hello", 0), Cue(1, 2, "world", 0), Cue(3, 4, "Bye", 2)]
        assert segment_texts(cues, 3) == ["Hello world", "", "Bye"]
        assert segment_texts([Cue(0, 1, "你好", 0), Cue(1, 2, "世界", 0)], 1, unspaced=True) == ["你好世界"]


class TestMergeShort:
    def test_unreadable_cue_squeezed_between_neighbours_is_merged(self):
        from subgen.segmentation import Cue, SegmentationOptions, finalize

        options = SegmentationOptions(min_cue_ms=1000, min_gap_ms=80, linger_ms=0)
        cues = [Cue(0, 6200, "Today we talk about old ships"), Cue(6280, 6760, "and about the"),
                Cue(6840, 9330, "people who fix them.")]
        result = finalize(cues, options)
        assert [c.text.replace("\n", " ") for c in result] == [
            "Today we talk about old ships", "and about the people who fix them."]
        assert all(c.end_ms - c.start_ms >= 1000 for c in result)

    def test_short_cue_with_room_is_extended_not_merged(self):
        from subgen.segmentation import Cue, SegmentationOptions, finalize

        options = SegmentationOptions(min_cue_ms=1000, min_gap_ms=80, linger_ms=0)
        result = finalize([Cue(0, 300, "Yes."), Cue(5000, 6500, "Later line.")], options)
        assert [c.text for c in result] == ["Yes.", "Later line."]
        assert result[0].end_ms == 1000


class TestTranslationCleanup:
    def test_continuation_unit_is_not_capitalised(self):
        from subgen.segmentation import match_source_case

        assert match_source_case("und über die Menschen", "And about the people", "en") == "and about the people"
        assert match_source_case("Heute sprechen wir", "Today we talk", "en") == "Today we talk"

    def test_pronoun_acronyms_and_german_nouns_are_kept(self):
        from subgen.segmentation import match_source_case

        assert match_source_case("ich gehe", "I go", "en") == "I go"
        assert match_source_case("the nasa team", "NASA team", "fr") == "NASA team"
        assert match_source_case("and the people", "Menschen und", "de") == "Menschen und"

    def test_arabic_vowel_marks_are_removed_only_for_arabic_script(self):
        from subgen.segmentation import normalize_script

        assert normalize_script("يَأْتُونَ إِلَى أَبْوَابِهِمْ", "ar") == "يأتون إلى أبوابهم"
        assert normalize_script("café", "fr") == "café"

    def test_space_before_punctuation_is_removed_except_french_high_punctuation(self):
        from subgen.segmentation import normalize_script

        assert normalize_script("الجسر ، قهوة في يدها .", "ar") == "الجسر، قهوة في يدها."
        assert normalize_script("Really ? Yes , sure !", "en") == "Really? Yes, sure!"
        assert normalize_script("Vraiment ? Oui , bien sûr !", "fr") == "Vraiment ? Oui, bien sûr !"
