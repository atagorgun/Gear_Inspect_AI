"""Bilingual (TR/EN) catalogs: complete, consistent and covering every enum shown in the UI."""

import string

import pytest

from gearinspect.domain.enums import DeviceVerdict, Flank, HumanDisposition, ReasonCode, RequirementScope, Verdict
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator, load_catalog


def _placeholders(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_catalogs_have_identical_keys_and_placeholders():
    tr, en = load_catalog("tr"), load_catalog("en")
    assert set(tr) == set(en)
    for key in tr:
        assert tr[key].strip() and en[key].strip(), key
        assert _placeholders(tr[key]) == _placeholders(en[key]), key


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_every_displayed_enum_value_is_translated(language):
    catalog = load_catalog(language)
    groups = {"verdict": Verdict, "reason": ReasonCode, "device": DeviceVerdict,
              "disposition": HumanDisposition, "scope": RequirementScope, "flank": Flank}
    for prefix, enum in groups.items():
        for member in enum:
            assert f"{prefix}.{member.value}" in catalog, (language, prefix, member)


def test_default_is_turkish_with_real_turkish_characters():
    t = Translator()
    assert t.language == "tr"
    assert t.t("nav.settings") == "Ayarlar"
    assert any(ch in "".join(load_catalog("tr").values()) for ch in "çğıöşüİ")


def test_switch_language_and_formatting():
    t = Translator("tr")
    t.set_language("en")
    assert t.t("nav.history") == "History"
    assert t.t("status.version", version="1") == "Version 1"


def test_unknown_language_rejected_and_state_kept():
    t = Translator("en")
    with pytest.raises(ValueError):
        t.set_language("de")
    assert t.language == "en"


def test_missing_key_is_visible_not_silent():
    assert Translator("tr").t("no.such.key") == "[no.such.key]"
