import pytest

from subgen import languages
from subgen.languages import normalize, same_language


class TestNormalize:
    @pytest.mark.parametrize(("tag", "expected"), [
        ("en", "en"),
        ("eng", "en"),
        ("ara", "ar"),
        ("ger", "de"),
        ("deu", "de"),
        ("fre", "fr"),
        ("chi", "zh"),
        ("English", "en"),
        ("  ARABIC ", "ar"),
        ("Farsi", "fa"),
        ("jw", "jv"),   # Whisper's code for Javanese
        ("iw", "he"),   # legacy Hebrew code
        ("en-US", "en"),
        ("en_GB", "en"),
        ("pt-BR", "pt"),
        ("zh-TW", "zh-hant"),
        ("zh-Hant", "zh-hant"),
        ("zh-Hans", "zh"),
        ("tl", "tl"),
        ("fil", "fil"),
    ])
    def test_known_tags(self, tag, expected):
        assert normalize(tag) == expected

    @pytest.mark.parametrize("tag", [None, "", "und", "xx", "klingon", "zz-ZZ"])
    def test_unknown_tags(self, tag):
        assert normalize(tag) is None


class TestSameLanguage:
    def test_regional_variants_are_the_same_language(self):
        assert same_language("en", "en-US")
        assert same_language("eng", "English")
        assert same_language("pt", "pt-BR")

    def test_chinese_scripts_differ(self):
        assert not same_language("zh", "zh-hant")
        assert not same_language("zh-TW", "zh")
        assert same_language("zh-hant", "zh-tw")

    def test_different_languages(self):
        assert not same_language("en", "ar")

    @pytest.mark.parametrize(("left", "right"), [(None, "en"), ("en", None), ("", "")])
    def test_missing_values_are_never_equal(self, left, right):
        assert not same_language(left, right)


def test_helpers():
    assert languages.name("ar") == "Arabic"
    assert languages.name("qq") == "qq"
    assert languages.nllb_code("en") == "eng_Latn"
    assert languages.whisper_code("fil") == "tl"
    assert languages.whisper_code("ckb") is None
    assert languages.whisper_code(None) is None
    assert languages.is_valid_code("zh-hant")
    assert not languages.is_valid_code("EN")
    assert not languages.is_valid_code("e n")
    assert not languages.is_valid_code("")


def test_catalog_is_sorted_by_name_and_flags_capabilities():
    catalog = languages.catalog()
    names = [str(item["name"]) for item in catalog]
    assert names == sorted(names)
    arabic = next(item for item in catalog if item["code"] == "ar")
    assert arabic == {"code": "ar", "name": "Arabic", "translation": True, "whisper": True}
