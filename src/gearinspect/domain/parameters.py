"""Catalogue of gear measurement parameters read from real report layouts (Task 04A).

One entry per PHYSICAL meaning in one standard/report context. Parameters that
share a printed symbol but differ in meaning or standard are separate entries:
e.g. the cylindrical-gear pitch deviations of a DIN 3962 sheet (``FP_MAX``) and
the bevel-gear pitch deviations of a DIN 3965 "Tooth to Tooth" sheet
(``B_FP_MAX``) are never merged. The printed symbol is kept per observation
(``Observation.raw_label``); this table only gives a stable id, the symbol as
printed by the layout, the value kind and the standard named on the sheet.

The catalogue contains NO tolerances, formulas or acceptance rules: limits
always come from the report (or, later, from validated rules).
"""

from __future__ import annotations

from dataclasses import dataclass

from .enums import ValueKind


@dataclass(frozen=True, slots=True)
class ParameterSpec:
    id: str
    symbol: str  # symbol as printed by the layout (Unicode)
    name_en: str
    name_tr: str
    value_kind: ValueKind
    standard_ref: str | None  # standard named on the report sheet; None = not stated
    meaning_verified: bool = True  # False: printed item whose meaning is not confirmed


_S = ValueKind.SIGNED_DEVIATION
_M = ValueKind.NONNEGATIVE_MAGNITUDE
_A = ValueKind.ABSOLUTE_DIMENSION
_U = ValueKind.UNKNOWN
DIN3962 = "DIN 3962"
DIN3965 = "DIN 3965"

PARAMETERS: tuple[ParameterSpec, ...] = (
    # -- cylindrical gear, profile (DIN 3962 sheet "Stirnrad Profil/Flankenlinie")
    ParameterSpec("F_ALPHA", "Fα", "Total profile deviation", "Toplam profil sapması", _M, DIN3962),
    ParameterSpec("FH_ALPHA", "fHα", "Profile slope deviation", "Profil eğim sapması", _S, DIN3962),
    ParameterSpec("FF_ALPHA", "ffα", "Profile form deviation", "Profil biçim sapması", _M, DIN3962),
    ParameterSpec("FH_ALPHA_M", "fHαm", "Mean profile slope deviation", "Ortalama profil eğim sapması", _S,
                  DIN3962),
    ParameterSpec("FH_ALPHA_VAR", "Var (fHα)", "Variation of profile slope deviation",
                  "Profil eğim sapması değişimi", _M, DIN3962),
    ParameterSpec("C_ALPHA", "Cα", "Crowning (profile modification)", "Bombe (profil modifikasyonu)", _S,
                  DIN3962),
    # -- cylindrical gear, helix / flank line
    ParameterSpec("F_BETA", "Fβ", "Total helix deviation", "Toplam helis sapması", _M, DIN3962),
    ParameterSpec("FH_BETA", "fHβ", "Helix slope deviation", "Helis eğim sapması", _S, DIN3962),
    ParameterSpec("FF_BETA", "ffβ", "Helix form deviation", "Helis biçim sapması", _M, DIN3962),
    ParameterSpec("FH_BETA_M", "fHβm", "Mean helix slope deviation", "Ortalama helis eğim sapması", _S, DIN3962),
    ParameterSpec("FH_BETA_VAR", "Var (fHβ)", "Variation of helix slope deviation",
                  "Helis eğim sapması değişimi", _M, DIN3962),
    ParameterSpec("C_BETA", "Cβ", "Crowning (helix modification)", "Bombe (helis modifikasyonu)", _S, DIN3962),
    ParameterSpec("KLN_KON", "Kon", "Printed item 'Kon' (meaning not confirmed)", "Basılı 'Kon' (anlamı doğrulanmadı)",
                  _U, None, meaning_verified=False),
    ParameterSpec("KLN_MFH_BETA", "MfHβ", "Printed item 'MfHβ' (meaning not confirmed)",
                  "Basılı 'MfHβ' (anlamı doğrulanmadı)", _U, None, meaning_verified=False),
    # -- cylindrical gear, pitch and runout (DIN 3962 sheet "Stirnrad Teilung")
    ParameterSpec("FP_MAX", "fp max", "Max. single pitch deviation", "En büyük tekil hatve sapması", _M, DIN3962),
    ParameterSpec("FU_MAX", "fu max", "Max. adjacent pitch difference", "En büyük komşu hatve farkı", _M, DIN3962),
    ParameterSpec("RP", "Rp", "Range of pitch deviation", "Hatve sapması aralığı", _M, DIN3962),
    ParameterSpec("FP_TOTAL", "Fp", "Total cumulative pitch deviation", "Toplam birikimli hatve sapması", _M,
                  DIN3962),
    ParameterSpec("FP_Z8", "Fp z/8", "Cumulative pitch deviation over z/8", "z/8 üzerinde birikimli hatve sapması",
                  _M, DIN3962),
    ParameterSpec("FR", "Fr", "Runout", "Salgı", _M, DIN3962),
    ParameterSpec("RS", "Rs", "Variation of tooth thickness", "Diş kalınlığı değişimi", _M, DIN3962),
    ParameterSpec("MDK", "MdK", "Dimension over balls", "Bilyeler üzeri ölçü", _A, None),
    # -- Gleason GAMA standard involute table (Task 04B). The sheet names no standard, so the
    #    entries are kept apart from the DIN 3962 ones although the symbols look the same.
    ParameterSpec("G_FH_ALPHA", "fHα", "GAMA: profile slope deviation", "GAMA: profil eğim sapması", _S, None),
    ParameterSpec("G_F_ALPHA", "Fα", "GAMA: total profile deviation", "GAMA: toplam profil sapması", _M, None),
    ParameterSpec("G_FF_ALPHA", "ffα", "GAMA: profile form deviation", "GAMA: profil biçim sapması", _M, None),
    ParameterSpec("G_FH_ALPHA_M", "fHαm", "GAMA: mean profile slope deviation",
                  "GAMA: ortalama profil eğim sapması", _S, None),
    ParameterSpec("G_C_ALPHA", "Cα", "GAMA: printed item 'Cα' (crowning presumed, not confirmed)",
                  "GAMA: basılı 'Cα' (bombe olduğu varsayılır, doğrulanmadı)", _U, None, meaning_verified=False),
    ParameterSpec("G_V_ALPHA_F", "Vαf", "GAMA: printed item 'Vαf' (meaning not confirmed)",
                  "GAMA: basılı 'Vαf' (anlamı doğrulanmadı)", _U, None, meaning_verified=False),
    # -- bevel gear, "Tooth to Tooth" sheet (DIN 3965)
    ParameterSpec("B_FP_MAX", "fp max", "Bevel: max. single pitch deviation", "Konik: en büyük tekil hatve sapması",
                  _M, DIN3965),
    ParameterSpec("B_FU_MAX", "fu max", "Bevel: max. adjacent pitch difference", "Konik: en büyük komşu hatve farkı",
                  _M, DIN3965),
    ParameterSpec("B_RP", "Rp", "Bevel: range of pitch error", "Konik: hatve hatası aralığı", _M, DIN3965),
    ParameterSpec("B_FP", "Fp", "Bevel: total index error", "Konik: toplam bölüm hatası", _M, DIN3965),
    ParameterSpec("B_FP_Z8", "Fp z/8", "Bevel: total index error over z/8", "Konik: z/8 üzerinde toplam bölüm hatası",
                  _M, DIN3965),
    ParameterSpec("B_RUNOUT_CALC", "Calculated run out", "Bevel: calculated run out (not acc. to DIN)",
                  "Konik: hesaplanan salgı (DIN'e göre değil)", _M, None),
    ParameterSpec("B_FR", "Fr", "Bevel: pitch line run out", "Konik: hatve çizgisi salgısı", _M, DIN3965),
    ParameterSpec("B_RS", "Rs", "Bevel: variation of tooth thickness", "Konik: diş kalınlığı değişimi", _M, DIN3965),
)

BY_ID: dict[str, ParameterSpec] = {p.id: p for p in PARAMETERS}


def spec(parameter_id: str) -> ParameterSpec | None:
    return BY_ID.get(parameter_id)
