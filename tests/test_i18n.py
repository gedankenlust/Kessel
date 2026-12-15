"""Tests for translations."""

import re

from kessel.i18n import I18n, set_language, t, tn


def test_both_languages_have_the_same_keys_and_placeholders() -> None:
    english, german = I18n._translations["en"], I18n._translations["de"]
    assert english.keys() == german.keys()
    for key, text in english.items():
        fields = re.compile(r"\{(\w+)\}")
        assert set(fields.findall(text)) == set(fields.findall(german[key])), key


def test_plural_forms() -> None:
    assert tn("library.chunks", 1) == "1 section"
    assert tn("library.chunks", 2) == "2 sections"
    set_language("de")
    assert tn("library.chunks", 1) == "1 Abschnitt"


def test_unknown_key_is_returned_unchanged() -> None:
    assert t("does.not_exist") == "does.not_exist"
