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
    assert t.t("nav.history") == "Analyses"
    assert t.t("status.version", version="1") == "Version 1"


def test_unknown_language_rejected_and_state_kept():
    t = Translator("en")
    with pytest.raises(ValueError):
        t.set_language("de")
    assert t.language == "en"


def test_missing_key_is_visible_not_silent():
    assert Translator("tr").t("no.such.key") == "[no.such.key]"


def test_s2_dynamic_key_families_are_complete():
    """Keys built from enum values at runtime (stage/error/sheet/...) exist in both catalogs."""
    from gearinspect.app.importer import ImportErrorCode
    from gearinspect.app.pipeline import DrawingErrorCode, Stage
    from gearinspect.domain.enums import CorrectionKind, Verdict
    from gearinspect.localization import load_catalog
    from gearinspect.parsers.base import UnsupportedCode
    from gearinspect.parsers.pdf_text import PdfErrorCode
    from gearinspect.reporting.excel import SHEET_IDS

    keys = {f"stage.{s.value}" for s in Stage} | {"stage.CANCEL_REQUESTED"}
    keys |= {f"error.{c.value}" for enum in (ImportErrorCode, PdfErrorCode, UnsupportedCode,
                                                           DrawingErrorCode) for c in enum}
    keys |= {"error.CANCELED", "error.INTERNAL_ERROR"}
    keys |= {f"xlsx.sheet.{sid}" for sid in SHEET_IDS}
    keys |= {f"xlsx.correction.{k.value}" for k in CorrectionKind}
    keys |= {f"xlsx.recommend.{v.value}" for v in (Verdict.NOK, Verdict.REVIEW_REQUIRED,
                                                   Verdict.INSUFFICIENT_DATA, Verdict.UNSUPPORTED)}
    keys |= {"xlsx.recommend.MISSING"}
    from gearinspect.parsers.reconcile import ReconcileStatus

    keys |= {f"crosscheck.status.{s.value}" for s in ReconcileStatus}
    from gearinspect.domain.enums import GradeStatus, MatchState, ReasonCode, VerificationState

    keys |= {f"state.{s.value}" for s in VerificationState}
    keys |= {f"match.{s.value}" for s in MatchState}
    keys |= {f"grade.{s.value}" for s in GradeStatus}
    keys |= {f"reason.{c.value}" for c in ReasonCode}
    from gearinspect.app.library import AccessStatus, LibraryAuthority, LibraryCategory, LibraryErrorCode

    keys |= {f"library.category.{c.value}" for c in LibraryCategory}
    keys |= {f"library.authority.{c.value}" for c in LibraryAuthority}
    keys |= {f"library.access.{c.value}" for c in AccessStatus}
    keys |= {f"library.error.{c.value}" for c in LibraryErrorCode}
    for language in ("tr", "en"):
        missing = keys - set(load_catalog(language))
        assert not missing, (language, sorted(missing))


def test_used_translation_keys_exist():
    """Every literal key passed to t(...) in the sources is in the catalogs."""
    import re
    from pathlib import Path

    from gearinspect.localization import load_catalog

    src = Path(__file__).resolve().parents[1] / "src" / "gearinspect"
    pattern = re.compile(r"""\bt\(\s*["']([a-z_]+\.[A-Za-z0-9_.]+)["']""")
    used = {k for p in src.rglob("*.py") for k in pattern.findall(p.read_text(encoding="utf-8"))
            if not k.endswith(".")}  # prefixes are covered by the dynamic-family test
    assert len(used) > 50
    for language in ("tr", "en"):
        assert not used - set(load_catalog(language)), (language, sorted(used - set(load_catalog(language))))
