import pytest

from subgen import settings_store as store
from subgen.db import AppSetting


class TestValidate:
    def test_typed_coercion(self):
        clean = store.validate({
            "beam_size": "7", "vad_filter": "off", "max_cue_seconds": "4.5", "srt_utf8_bom": True,
            "ignore_patterns": "  sample, extras  ", "translation_provider": "ollama", "source_language": "ja",
        })
        assert clean == {
            "beam_size": 7, "vad_filter": False, "max_cue_seconds": 4.5, "srt_utf8_bom": True,
            "ignore_patterns": "sample, extras", "translation_provider": "ollama", "source_language": "ja",
        }

    @pytest.mark.parametrize(("raw", "expected"), [
        (True, True), (False, False), ("true", True), ("YES", True), ("1", True), ("on", True),
        ("false", False), ("0", False), ("no", False), ("", False),
    ])
    def test_bool_values(self, raw, expected):
        assert store.validate({"vad_filter": raw}) == {"vad_filter": expected}

    @pytest.mark.parametrize(("key", "raw", "message"), [
        ("vad_filter", "maybe", "Skip silence (VAD): must be true or false"),
        ("vad_filter", 1, "must be true or false"),
        ("beam_size", 0, "Beam size: must be between 1 and 10"),
        ("beam_size", 11, "must be between 1 and 10"),
        ("beam_size", "abc", "must be a number"),
        ("beam_size", True, "must be a number"),
        ("beam_size", 2.5, "must be a whole number"),
        ("beam_size", None, "must be a number"),
        ("max_cue_seconds", 0.5, "must be between 1.0 and 15.0"),
        ("max_cue_seconds", "inf", "must be a finite number"),
        ("translation_provider", "deepl", "is not one of the available choices"),
        ("source_language", "xx", "is not one of the available choices"),
        ("ollama_url", "ftp://host", "must start with http:// or https://"),
        ("transcription_model", "a/b/c", "must be a model name"),
        ("transcription_model", "has space", "must be a model name"),
        ("ignore_patterns", "x" * 501, "must be at most 500 characters"),
        ("initial_prompt", "bad\x00char", "contains control characters"),
        ("ignore_patterns", 42, "must be text"),
    ])
    def test_rejects_invalid_values_with_readable_message(self, key, raw, message):
        with pytest.raises(ValueError, match=message.replace("(", r"\(").replace(")", r"\)")):
            store.validate({key: raw})

    def test_boundaries_are_inclusive(self):
        assert store.validate({"beam_size": 1, "max_lines": 3, "max_cue_seconds": 15}) == {
            "beam_size": 1, "max_lines": 3, "max_cue_seconds": 15.0,
        }

    def test_whole_float_is_accepted_for_int(self):
        assert store.validate({"beam_size": 4.0}) == {"beam_size": 4}

    def test_text_keeps_newlines_and_spacing(self):
        assert store.validate({"initial_prompt": "  Names:\n\tAlice  "}) == {"initial_prompt": "  Names:\n\tAlice  "}

    def test_source_language_accepts_auto(self):
        assert store.validate({"source_language": "auto"}) == {"source_language": "auto"}

    def test_unknown_key_rejected(self):
        with pytest.raises(ValueError, match="Unknown setting: nope"):
            store.validate({"nope": 1})

    def test_secret_none_means_keep(self):
        assert store.validate({"libretranslate_api_key": None}) == {}
        assert store.validate({"libretranslate_api_key": ""}) == {"libretranslate_api_key": ""}

    def test_nan_is_rejected_for_float_settings(self):
        with pytest.raises(ValueError):
            store.validate({"max_cue_seconds": "nan"})


class TestPersistence:
    def test_defaults_when_nothing_stored(self, db):
        values = store.all_values(db)
        assert values["beam_size"] == 5
        assert values["translation_provider"] == "huggingface"
        assert set(values) == set(store.FIELDS)

    def test_set_values_are_typed_on_read(self, db):
        store.set_values(db, {"beam_size": "3", "vad_filter": False, "ollama_temperature": "0.7"})
        values = store.all_values(db)
        assert (values["beam_size"], values["vad_filter"], values["ollama_temperature"]) == (3, False, 0.7)
        assert db.get(AppSetting, "vad_filter").value == "false"

    def test_invalid_update_changes_nothing(self, db):
        with pytest.raises(ValueError):
            store.set_values(db, {"beam_size": 4, "max_lines": 9})
        assert store.all_values(db)["beam_size"] == 5

    def test_corrupt_stored_value_falls_back_to_default(self, db):
        db.add(AppSetting(key="beam_size", value="ninety"))
        db.commit()
        assert store.all_values(db)["beam_size"] == 5

    def test_secret_lifecycle(self, db):
        store.set_values(db, {"libretranslate_api_key": "s3cret-value"})
        assert store.all_values(db)["libretranslate_api_key"] == "s3cret-value"
        assert store.public_values(db)["libretranslate_api_key"] == ""
        field = next(f for f in store.schema(db) if f["key"] == "libretranslate_api_key")
        assert field["is_set"] is True and field["default"] == ""

        store.set_values(db, {"libretranslate_api_key": None})  # keep
        assert store.all_values(db)["libretranslate_api_key"] == "s3cret-value"

        store.set_values(db, {"libretranslate_api_key": ""})  # clear
        assert store.all_values(db)["libretranslate_api_key"] == ""
        field = next(f for f in store.schema(db) if f["key"] == "libretranslate_api_key")
        assert field["is_set"] is False

    def test_reset_restores_defaults(self, db):
        store.set_values(db, {"beam_size": 2, "max_lines": 1})
        store.reset_values(db, ["beam_size"])
        values = store.all_values(db)
        assert values["beam_size"] == 5 and values["max_lines"] == 1

    def test_reset_unknown_key_rejected(self, db):
        store.set_values(db, {"beam_size": 2})
        with pytest.raises(ValueError, match="Unknown setting"):
            store.reset_values(db, ["beam_size", "bogus"])
        db.rollback()
        assert store.all_values(db)["beam_size"] == 2

    def test_merged_applies_overrides_without_saving(self, db):
        merged = store.merged(db, {"beam_size": 9})
        assert merged["beam_size"] == 9
        assert store.all_values(db)["beam_size"] == 5

    def test_schema_shape(self, db):
        schema = store.schema(db)
        assert [f["key"] for f in schema] == [f.key for f in store.SCHEMA]
        assert {f["group"] for f in schema} <= set(store.GROUPS)
        provider = next(f for f in schema if f["key"] == "translation_provider")
        assert {"value": "ollama", "label": "Ollama (local LLM)"} in provider["options"]
        assert provider["is_set"] is False
