"""Parameter display system (Task 05N): how a catalogue parameter is shown to people.

One table gives, per catalogue id (``parameters.PARAMETERS``):
- the symbol split into normal and subscript segments, so that screen, Excel and text all show the
  same notation: Greek letters, correct case, subscripts (plain text keeps the printed symbol);
- a group (profile, helix, pitch, runout, tooth thickness, dimension, other) for ordering;
- a short Turkish/English description of the meaning.

The names come from ``parameters.ParameterSpec`` (unchanged), and so does the standard. That standard
is the one printed on the report sheet; no edition is added or assumed (R28, decision 2026-12-23).
The symbol printed by the device stays on each observation (``Observation.raw_label``), and the
screens show it next to the catalogue symbol whenever the two differ.

Descriptions are general meanings, not standard clauses. They contain no tolerances, formulas or
acceptance rules. Every entry is ``engineer_reviewed=False`` until a gear engineer checks the
wording (docs/PARAMETER_DISPLAY.md). Database ids never change: this module is display only and has
no UI dependency.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import re
from html import escape

from .parameters import BY_ID, ParameterSpec


class ParameterGroup(StrEnum):
    PROFILE = "PROFILE"
    HELIX = "HELIX"
    PITCH = "PITCH"
    RUNOUT = "RUNOUT"
    TOOTH_THICKNESS = "TOOTH_THICKNESS"
    DIMENSION = "DIMENSION"
    OTHER = "OTHER"


GROUP_ORDER: tuple[ParameterGroup, ...] = tuple(ParameterGroup)

Segments = tuple[tuple[str, bool], ...]  # (text, is_subscript)


@dataclass(frozen=True, slots=True)
class Notation:
    id: str
    segments: Segments
    group: ParameterGroup
    description_en: str
    description_tr: str
    engineer_reviewed: bool = False


def _sym(base: str, sub: str = "", tail: str = "") -> Segments:
    parts = [(base, False)]
    if sub:
        parts.append((sub, True))
    if tail:
        parts.append((tail, False))
    return tuple(parts)


_P, _H, _T, _R = ParameterGroup.PROFILE, ParameterGroup.HELIX, ParameterGroup.PITCH, ParameterGroup.RUNOUT
_S, _D, _O = ParameterGroup.TOOTH_THICKNESS, ParameterGroup.DIMENSION, ParameterGroup.OTHER

_UNCONFIRMED_EN = "Printed by the device; its meaning is not confirmed. Shown as printed, not interpreted."
_UNCONFIRMED_TR = "Cihazın yazdığı bir kalem; anlamı doğrulanmadı. Yorumlanmadan, basıldığı gibi gösterilir."
_GAMA_EN = " Gleason GAMA sheet; the sheet names no standard."
_GAMA_TR = " Gleason GAMA sayfası; sayfada standart adı yok."
_BEVEL_EN = " Bevel gear sheet."
_BEVEL_TR = " Konik dişli sayfası."


def _profile_helix(greek: str, group: ParameterGroup, word_en: str, word_tr: str,
                   ids: tuple[str, str, str, str, str, str]) -> list[Notation]:
    f_total, f_slope, f_form, f_mean, f_var, crown = ids
    return [
        Notation(f_total, _sym("F", greek), group,
                 f"Total {word_en} deviation: distance between two design {word_en}s that enclose the measured "
                 f"{word_en} over the evaluation range.",
                 f"Toplam {word_tr} sapması: değerlendirme aralığında ölçülen {word_tr}i içine alan iki tasarım "
                 f"{word_tr}i arasındaki mesafe."),
        Notation(f_slope, _sym("f", "H" + greek), group,
                 f"{word_en.capitalize()} slope deviation: distance between two design {word_en}s that cross the "
                 f"mean {word_en} line at the ends of the evaluation range (signed).",
                 f"{word_tr.capitalize()} eğim sapması: ortalama {word_tr} çizgisini değerlendirme aralığının "
                 f"uçlarında kesen iki tasarım {word_tr}i arasındaki mesafe (işaretli)."),
        Notation(f_form, _sym("f", "f" + greek), group,
                 f"{word_en.capitalize()} form deviation: distance between two copies of the mean {word_en} line "
                 f"that enclose the measured {word_en} over the evaluation range.",
                 f"{word_tr.capitalize()} biçim sapması: değerlendirme aralığında ölçülen {word_tr}i içine alan, "
                 f"ortalama {word_tr} çizgisinin iki kopyası arasındaki mesafe."),
        Notation(f_mean, _sym("f", "H" + greek + "m"), group,
                 f"Mean of the {word_en} slope deviations of the measured teeth (signed).",
                 f"Ölçülen dişlerin {word_tr} eğim sapmalarının ortalaması (işaretli)."),
        Notation(f_var, (("Var (f", False), ("H" + greek, True), (")", False)), group,
                 f"Variation of the {word_en} slope deviation over the measured teeth, as printed by the device.",
                 f"Ölçülen dişler arasında {word_tr} eğim sapmasının değişimi; cihazın yazdığı gibi."),
        Notation(crown, _sym("C", greek), group,
                 f"{word_en.capitalize()} crowning (modification) as printed by the device.",
                 f"{word_tr.capitalize()} bombesi (modifikasyon); cihazın yazdığı gibi."),
    ]


_FP_MAX = ("Largest single pitch deviation: largest difference between the actual and the theoretical pitch of "
           "two adjacent same-side flanks.",
           "En büyük tekil hatve sapması: komşu iki aynı taraf yanak arasındaki gerçek hatvenin teorik hatveden en "
           "büyük farkı.")
_FU_MAX = ("Largest difference between the single pitch deviations of two adjacent pitches.",
           "Komşu iki hatvenin tekil hatve sapmaları arasındaki en büyük fark.")
_RP = ("Range of the single pitch deviations (largest minus smallest).",
       "Tekil hatve sapmalarının aralığı (en büyük eksi en küçük).")
_FP = ("Total cumulative pitch deviation: largest difference between the cumulative pitch deviations over all "
       "teeth.",
       "Toplam birikimli hatve sapması: tüm dişler boyunca birikimli hatve sapmaları arasındaki en büyük fark.")
_FP_Z8 = ("Cumulative pitch deviation over a sector of z/8 pitches.",
          "z/8 hatvelik bir sektör üzerindeki birikimli hatve sapması.")
_FR = ("Runout: difference between the largest and the smallest radial position of a probe placed in each tooth "
       "space over one revolution.",
       "Salgı: bir turda her diş boşluğuna yerleştirilen probun en büyük ve en küçük radyal konumu arasındaki fark.")
_RS = ("Variation of tooth thickness: largest minus smallest tooth thickness over the measured teeth.",
       "Diş kalınlığı değişimi: ölçülen dişlerdeki en büyük ve en küçük diş kalınlığı arasındaki fark.")

NOTATIONS: tuple[Notation, ...] = (
    *_profile_helix("α", _P, "profile", "profil",
                    ("F_ALPHA", "FH_ALPHA", "FF_ALPHA", "FH_ALPHA_M", "FH_ALPHA_VAR", "C_ALPHA")),
    *_profile_helix("β", _H, "helix", "helis",
                    ("F_BETA", "FH_BETA", "FF_BETA", "FH_BETA_M", "FH_BETA_VAR", "C_BETA")),
    Notation("KLN_KON", _sym("Kon"), _O, _UNCONFIRMED_EN, _UNCONFIRMED_TR),
    Notation("KLN_MFH_BETA", (("Mf", False), ("Hβ", True)), _O, _UNCONFIRMED_EN, _UNCONFIRMED_TR),
    Notation("FP_MAX", _sym("f", "p", " max"), _T, *_FP_MAX),
    Notation("FU_MAX", _sym("f", "u", " max"), _T, *_FU_MAX),
    Notation("RP", _sym("R", "p"), _T, *_RP),
    Notation("FP_TOTAL", _sym("F", "p"), _T, *_FP),
    Notation("FP_Z8", _sym("F", "p", " z/8"), _T, *_FP_Z8),
    Notation("FR", _sym("F", "r"), _R, *_FR),
    Notation("RS", _sym("R", "s"), _S, *_RS),
    Notation("MDK", _sym("M", "dK"), _D, "Dimension over balls, as printed by the device.",
             "Bilyeler üzeri ölçü; cihazın yazdığı gibi."),
    # Gleason GAMA standard involute table: same symbols, kept apart because the sheet names no standard
    Notation("G_FH_ALPHA", _sym("f", "Hα"), _P,
             "Profile slope deviation (signed)." + _GAMA_EN, "Profil eğim sapması (işaretli)." + _GAMA_TR),
    Notation("G_F_ALPHA", _sym("F", "α"), _P, "Total profile deviation." + _GAMA_EN,
             "Toplam profil sapması." + _GAMA_TR),
    Notation("G_FF_ALPHA", _sym("f", "fα"), _P, "Profile form deviation." + _GAMA_EN,
             "Profil biçim sapması." + _GAMA_TR),
    Notation("G_FH_ALPHA_M", _sym("f", "Hαm"), _P, "Mean profile slope deviation (signed)." + _GAMA_EN,
             "Ortalama profil eğim sapması (işaretli)." + _GAMA_TR),
    Notation("G_C_ALPHA", _sym("C", "α"), _O, _UNCONFIRMED_EN + _GAMA_EN, _UNCONFIRMED_TR + _GAMA_TR),
    Notation("G_V_ALPHA_F", _sym("V", "αf"), _O, _UNCONFIRMED_EN + _GAMA_EN, _UNCONFIRMED_TR + _GAMA_TR),
    # bevel gear "Tooth to Tooth" sheet
    Notation("B_FP_MAX", _sym("f", "p", " max"), _T, _FP_MAX[0] + _BEVEL_EN, _FP_MAX[1] + _BEVEL_TR),
    Notation("B_FU_MAX", _sym("f", "u", " max"), _T, _FU_MAX[0] + _BEVEL_EN, _FU_MAX[1] + _BEVEL_TR),
    Notation("B_RP", _sym("R", "p"), _T, _RP[0] + _BEVEL_EN, _RP[1] + _BEVEL_TR),
    Notation("B_FP", _sym("F", "p"), _T, "Total index (cumulative pitch) error over all teeth." + _BEVEL_EN,
             "Tüm dişler boyunca toplam bölüm (birikimli hatve) hatası." + _BEVEL_TR),
    Notation("B_FP_Z8", _sym("F", "p", " z/8"), _T, _FP_Z8[0] + _BEVEL_EN, _FP_Z8[1] + _BEVEL_TR),
    Notation("B_RUNOUT_CALC", _sym("Calculated run out"), _R,
             "Run-out calculated by the device; the sheet marks it as not according to DIN." + _BEVEL_EN,
             "Cihazın hesapladığı salgı; sayfada DIN'e göre olmadığı belirtilir." + _BEVEL_TR),
    Notation("B_FR", _sym("F", "r"), _R, "Pitch line run-out, as printed by the device." + _BEVEL_EN,
             "Hatve çizgisi salgısı; cihazın yazdığı gibi." + _BEVEL_TR),
    Notation("B_RS", _sym("R", "s"), _S, _RS[0] + _BEVEL_EN, _RS[1] + _BEVEL_TR),
)

BY_NOTATION_ID: dict[str, Notation] = {n.id: n for n in NOTATIONS}


@dataclass(frozen=True, slots=True)
class ParameterView:
    """Everything a screen, workbook or prompt needs to show one parameter id."""

    id: str
    known: bool  # False: id not in the catalogue (shown as its id, marked as such)
    segments: Segments
    group: ParameterGroup
    name_en: str | None
    name_tr: str | None
    description_en: str | None
    description_tr: str | None
    standard_ref: str | None  # standard named on the report sheet, as printed; never an assumed edition
    meaning_verified: bool
    engineer_reviewed: bool

    @property
    def symbol(self) -> str:
        """Plain-text symbol (the catalogue symbol as printed by the layout)."""
        return "".join(text for text, _ in self.segments)

    @property
    def symbol_html(self) -> str:
        return "".join(f"<sub>{escape(text)}</sub>" if sub else escape(text) for text, sub in self.segments)

    def name(self, language: str) -> str | None:
        return self.name_tr if language == "tr" else self.name_en

    def description(self, language: str) -> str | None:
        return self.description_tr if language == "tr" else self.description_en


def view(parameter_id: str) -> ParameterView:
    """Display data for ``parameter_id``; an id outside the catalogue stays visible as itself."""
    spec: ParameterSpec | None = BY_ID.get(parameter_id)
    notation = BY_NOTATION_ID.get(parameter_id)
    if spec is None or notation is None:
        return ParameterView(parameter_id, False, ((parameter_id, False),), ParameterGroup.OTHER, None, None,
                             None, None, None, False, False)
    return ParameterView(parameter_id, True, notation.segments, notation.group, spec.name_en, spec.name_tr,
                         notation.description_en, notation.description_tr, spec.standard_ref,
                         spec.meaning_verified, notation.engineer_reviewed)


def sort_key(parameter_id: str) -> tuple[int, int, str]:
    """Order by group, then catalogue order; unknown ids last."""
    v = view(parameter_id)
    order = next((i for i, n in enumerate(NOTATIONS) if n.id == parameter_id), len(NOTATIONS))
    return (GROUP_ORDER.index(v.group) if v.known else len(GROUP_ORDER), order, parameter_id)


def plain_label(parameter_id: str, language: str) -> str:
    """"fHα — Profile slope deviation" (plain text); an unknown id is returned as it is."""
    v = view(parameter_id)
    name = v.name(language)
    return f"{v.symbol} — {name}" if name else v.symbol


def inline_label(parameter_id: str, language: str) -> str:
    """"fHα (Profile slope deviation)" for running text; an unknown id is returned as it is."""
    v = view(parameter_id)
    name = v.name(language)
    return f"{v.symbol} ({name})" if name else v.symbol


_IDS = sorted(BY_NOTATION_ID, key=len, reverse=True)
_ID_PATTERN = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(map(re.escape, _IDS)) + r")(?![A-Za-z0-9_])")


def humanize(text: str, language: str) -> str:
    """Replace catalogue ids in running text (e.g. a stored AI answer) by symbol and name, for display only.

    The stored text is never changed; ids outside the catalogue are left as they are."""
    return _ID_PATTERN.sub(lambda m: inline_label(m.group(1), language), text)


def ids_named(text: str) -> set[str]:
    """Catalogue ids named in ``text``, either as the id or as the label ``humanize`` writes."""
    named = set(_ID_PATTERN.findall(text))
    named |= {i for i in _IDS if inline_label(i, "tr") in text or inline_label(i, "en") in text}
    return named


def with_named_ids(text: str) -> str:
    """``text`` plus the ids it names by label, for checks whose expectations are written with ids."""
    named = ids_named(text)
    return text + "\n" + " ".join(sorted(named)) if named else text
