"""Gear-table labels (EN/DE/TR) and value / unit / tolerance parsing for drawings (Task 04C).

Pure functions, no PDF or OCR access. Nothing here contains a reference value, a
tolerance or a standard formula: labels map printed names to catalogue keys, and a
printed value is parsed exactly (Decimal from text) or left unread.

Unit rules:
* a unit printed with the value wins; a "Units" row of the same table gives the unit of
  LENGTH values printed without one (note ``UNIT_FROM_UNITS_ROW``);
* a module printed without a unit is taken in mm, the unit of the metric module
  (note ``MODULE_IN_MM``);
* "ul" (unitless, as printed by some CAD tables) is accepted only for counts and ratios;
* an angle without a printed unit stays unread (``UNIT_UNKNOWN``) unless a symbol glyph
  follows the number (see ``symbol_suffix``; note ``SYMBOL_GLYPH_ASSUMED_DEGREE``);
* nothing is inferred from magnitude.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace
from decimal import Decimal

from gearinspect.domain.enums import FieldReadState, LimitType, ReferencePlane, RequirementScope, ToleranceKind
from gearinspect.domain.gear_data import ANGLE, COUNT, KEY_BY_ID, LENGTH, RATIO, TEXT
from gearinspect.domain.models import Bound
from gearinspect.domain.quantities import EXACT, Quantity, QuantityError, parse_decimal

N, T, U = ReferencePlane.NORMAL, ReferencePlane.TRANSVERSE, ReferencePlane.UNSPECIFIED


def normalize_label(text: str) -> str:
    """Case-folded, accent-free, punctuation-free text with single spaces (for label matching)."""
    s = text.replace("ß", "ss").replace("ı", "i").replace("İ", "i")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = re.sub(r"[.:;,()\[\]/\\_*\"'`]+", " ", s)
    return " ".join(s.split())


@dataclass(frozen=True, slots=True)
class LabelEntry:
    tokens: tuple[str, ...]
    key: str
    plane: ReferencePlane
    needs_diameter_mark: bool = False  # e.g. "Outside" alone is a diameter only with a Ø mark


def _e(phrase: str, key: str, plane: ReferencePlane = U, mark: bool = False) -> LabelEntry:
    return LabelEntry(tuple(normalize_label(phrase).split()), key, plane, mark)


LABELS: tuple[LabelEntry, ...] = (
    # number of teeth
    _e("number of teeth", "teeth"), _e("no of teeth", "teeth"), _e("teeth number", "teeth"),
    _e("zähnezahl", "teeth"), _e("anzahl der zähne", "teeth"), _e("diş sayısı", "teeth"),
    # module
    _e("module", "module"), _e("modul", "module"), _e("modül", "module"),
    _e("normal module", "module", N), _e("transverse module", "module", T),
    _e("normalmodul", "module", N), _e("stirnmodul", "module", T),
    _e("normal modül", "module", N), _e("alın modülü", "module", T),
    # pressure angle
    _e("pressure angle", "pressure_angle"), _e("normal pressure angle", "pressure_angle", N),
    _e("transverse pressure angle", "pressure_angle", T), _e("eingriffswinkel", "pressure_angle"),
    _e("normaleingriffswinkel", "pressure_angle", N), _e("stirneingriffswinkel", "pressure_angle", T),
    _e("basınç açısı", "pressure_angle"), _e("normal basınç açısı", "pressure_angle", N),
    _e("alın basınç açısı", "pressure_angle", T), _e("kavrama açısı", "pressure_angle"),
    # helix
    _e("helix angle", "helix_angle"), _e("schrägungswinkel", "helix_angle"), _e("helis açısı", "helix_angle"),
    _e("helix direction", "helix_hand"), _e("hand of helix", "helix_hand"), _e("helix hand", "helix_hand"),
    _e("flankenrichtung", "helix_hand"), _e("steigungsrichtung", "helix_hand"), _e("helis yönü", "helix_hand"),
    # profile shift
    _e("profile shift", "profile_shift"), _e("profile shift coefficient", "profile_shift"),
    _e("addendum modification coefficient", "profile_shift"), _e("unit correction", "profile_shift"),
    _e("profilverschiebung", "profile_shift"), _e("profilverschiebungsfaktor", "profile_shift"),
    _e("profil kaydırma", "profile_shift"), _e("profil kaydırma katsayısı", "profile_shift"),
    _e("profil kaydırma faktörü", "profile_shift"),
    # face width
    _e("face width", "face_width"), _e("tooth width", "face_width"), _e("zahnbreite", "face_width"),
    _e("diş genişliği", "face_width"),
    # diameters
    _e("pitch diameter", "pitch_diameter"), _e("pitch circle diameter", "pitch_diameter"),
    _e("reference diameter", "pitch_diameter"), _e("pitch", "pitch_diameter", mark=True),
    _e("teilkreisdurchmesser", "pitch_diameter"), _e("teilkreis", "pitch_diameter", mark=True),
    _e("bölüm dairesi çapı", "pitch_diameter"), _e("bölüm çapı", "pitch_diameter"),
    _e("outside diameter", "outside_diameter"), _e("outer diameter", "outside_diameter"),
    _e("tip diameter", "outside_diameter"), _e("outside", "outside_diameter", mark=True),
    _e("kopfkreisdurchmesser", "outside_diameter"), _e("kopfkreis", "outside_diameter", mark=True),
    _e("diş üstü çapı", "outside_diameter"), _e("diş üstü dairesi çapı", "outside_diameter"),
    _e("root diameter", "root_diameter"), _e("root", "root_diameter", mark=True),
    _e("fusskreisdurchmesser", "root_diameter"), _e("fusskreis", "root_diameter", mark=True),
    _e("diş dibi çapı", "root_diameter"), _e("diş dibi dairesi çapı", "root_diameter"),
    _e("base diameter", "base_diameter"), _e("base circle diameter", "base_diameter"),
    _e("grundkreisdurchmesser", "base_diameter"), _e("temel daire çapı", "base_diameter"),
    _e("bore diameter", "bore_diameter"), _e("bore", "bore_diameter", mark=True),
    _e("bohrungsdurchmesser", "bore_diameter"), _e("bohrung", "bore_diameter", mark=True),
    _e("delik çapı", "bore_diameter"),
    # over pins / balls, span
    _e("dimension over wires", "over_pins_dimension"), _e("dimension over pins", "over_pins_dimension"),
    _e("measurement over pins", "over_pins_dimension"), _e("measurement over wires", "over_pins_dimension"),
    _e("mass über rollen", "over_pins_dimension"), _e("diametrales rollenmass", "over_pins_dimension"),
    _e("rollenmass", "over_pins_dimension"), _e("pim üstü ölçü", "over_pins_dimension"),
    _e("pim üzeri ölçü", "over_pins_dimension"),
    _e("wire diameter", "pin_diameter"), _e("pin diameter", "pin_diameter"),
    _e("measuring pin diameter", "pin_diameter"), _e("messrollendurchmesser", "pin_diameter"),
    _e("rollendurchmesser", "pin_diameter"), _e("pim çapı", "pin_diameter"), _e("ölçüm pimi çapı", "pin_diameter"),
    _e("dimension over balls", "over_balls_dimension"), _e("measurement over balls", "over_balls_dimension"),
    _e("mass über kugeln", "over_balls_dimension"), _e("diametrales kugelmass", "over_balls_dimension"),
    _e("kugelmass", "over_balls_dimension"), _e("bilya üstü ölçü", "over_balls_dimension"),
    _e("bilye üstü ölçü", "over_balls_dimension"),
    _e("ball diameter", "ball_diameter"), _e("messkugeldurchmesser", "ball_diameter"),
    _e("kugeldurchmesser", "ball_diameter"), _e("bilya çapı", "ball_diameter"), _e("bilye çapı", "ball_diameter"),
    _e("span measurement", "span_dimension"), _e("span dimension", "span_dimension"),
    _e("base tangent length", "span_dimension"), _e("chordal dimension", "span_dimension"),
    _e("zahnweite", "span_dimension"), _e("dişler üzerinden ölçü", "span_dimension"),
    _e("number of teeth spanned", "span_teeth"), _e("span teeth", "span_teeth"),
    _e("teeth spanned", "span_teeth"), _e("chordal dimension teeth", "span_teeth"),
    _e("messzähnezahl", "span_teeth"), _e("ölçülen diş sayısı", "span_teeth"),
    # tooth thickness
    _e("tooth thickness", "tooth_thickness"), _e("zahndicke", "tooth_thickness"),
    _e("diş kalınlığı", "tooth_thickness"),
    _e("chordal thickness", "chordal_tooth_thickness"), _e("chordal tooth thickness", "chordal_tooth_thickness"),
    _e("sehnenzahndicke", "chordal_tooth_thickness"), _e("kordal diş kalınlığı", "chordal_tooth_thickness"),
    _e("chordal addendum", "chordal_height"), _e("chordal height", "chordal_height"),
    _e("sehnenhöhe", "chordal_height"), _e("kordal yükseklik", "chordal_height"),
    # quality, tolerances, material
    _e("quality", "quality_grade"), _e("gear quality", "quality_grade"), _e("quality grade", "quality_grade"),
    _e("accuracy grade", "quality_grade"), _e("verzahnungsqualität", "quality_grade"),
    _e("qualität", "quality_grade"), _e("dişli kalitesi", "quality_grade"), _e("kalite sınıfı", "quality_grade"),
    _e("tolerances", "general_tolerance"), _e("general tolerances", "general_tolerance"),
    _e("general tolerance", "general_tolerance"), _e("allgemeintoleranzen", "general_tolerance"),
    _e("allgemeintoleranz", "general_tolerance"), _e("genel toleranslar", "general_tolerance"),
    _e("genel tolerans", "general_tolerance"),
    _e("material", "material"), _e("werkstoff", "material"), _e("malzeme", "material"),
    _e("hardness", "hardness"), _e("härte", "hardness"), _e("sertlik", "hardness"),
    _e("heat treatment", "heat_treatment"), _e("wärmebehandlung", "heat_treatment"),
    _e("ısıl işlem", "heat_treatment"),
    _e("surface roughness", "surface_roughness"), _e("oberflächenrauheit", "surface_roughness"),
    _e("rauheit", "surface_roughness"), _e("yüzey pürüzlülüğü", "surface_roughness"),
    _e("units", "units"), _e("unit", "units"), _e("einheit", "units"), _e("einheiten", "units"),
    _e("birim", "units"), _e("birimler", "units"),
    _e("gear type", "gear_form"), _e("type of gear", "gear_form"), _e("verzahnungsart", "gear_form"),
    _e("zahnradart", "gear_form"), _e("dişli türü", "gear_form"), _e("dişli tipi", "gear_form"),
)

# Printed marks of a diameter next to a label or before a number.
DIAMETER_MARKS = frozenset({"ø", "Ø", "⌀", "∅"})
# Tokens that may follow a label before the value: symbols, unit hints.
_LABEL_SUFFIX = re.compile(r"^(\(?[zZ]\)?|[øØ⌀∅]|\[(mm|°|deg)\]|\((mm|°|deg)\)|:)$")

_FORMS = {"spur": "SPUR", "stirnrad": "SPUR", "geradverzahnt": "SPUR", "düz": "SPUR", "duz": "SPUR",
          "helical": "HELICAL", "schrägverzahnt": "HELICAL", "schragverzahnt": "HELICAL", "helisel": "HELICAL",
          "bevel": "BEVEL", "kegelrad": "BEVEL", "konik": "BEVEL"}
_BODIES = {"internal": "INTERNAL", "innen": "INTERNAL", "iç": "INTERNAL", "ic": "INTERNAL",
           "external": "EXTERNAL", "aussen": "EXTERNAL", "außen": "EXTERNAL", "dış": "EXTERNAL", "dis": "EXTERNAL"}
_HANDS = {"left": "LEFT", "links": "LEFT", "sol": "LEFT", "right": "RIGHT", "rechts": "RIGHT", "sağ": "RIGHT",
          "sag": "RIGHT"}


def match_label(tokens: list[str]) -> tuple[LabelEntry, int] | None:
    """Longest label at the start of ``tokens`` (normalized words): (entry, words used)."""
    best: tuple[LabelEntry, int] | None = None
    norm = [normalize_label(t) for t in tokens]
    flat: list[tuple[str, int]] = []  # a printed word may normalize to several tokens ("Teeth(Z)")
    for i, n in enumerate(norm):
        for part in n.split():
            flat.append((part, i))
    for entry in LABELS:
        k = len(entry.tokens)
        if len(flat) >= k and tuple(p for p, _ in flat[:k]) == entry.tokens:
            used = flat[k - 1][1] + 1
            # the label must end on a printed word boundary (or the word goes on with a symbol: "Teeth(Z)")
            rest = [p for p, i in flat[k:] if i == flat[k - 1][1]]
            if rest and any(p not in ("z", "mm", "deg") for p in rest):
                continue
            if best is None or k > len(best[0].tokens):
                best = (entry, used)
    return best


def is_label_suffix(text: str) -> bool:
    return bool(_LABEL_SUFFIX.match(text.strip()))


# -- values ---------------------------------------------------------------------------------
_NUM = r"[+\-−]?\d+(?:[.,]\d+)?(?![\d])"
_UNIT = r"mm|µm|μm|um|deg|°|˚|º|ul"
_VALUE_RE = re.compile(rf"^(?P<dia>[øØ⌀∅])?\s*(?P<num>{_NUM})\s*(?P<unit>{_UNIT})?(?![A-Za-z])\s*(?P<rest>.*)$")
_PREFIX_LIMIT = re.compile(rf"^(?P<word>max\.?|min\.?|maks\.?|≤|≥|<=|>=)\s*(?P<num>{_NUM})\s*(?P<unit>{_UNIT})?$",
                           re.IGNORECASE)
_LIMITS_RE = re.compile(rf"^(?P<a>{_NUM})\s*(?:\.\.\.|…| - | – )\s*(?P<b>{_NUM})\s*(?P<unit>{_UNIT})?$")
_SYM_TOL = re.compile(rf"^(?:±|\+/-|\+-|\+/−)\s*(?P<t>\d+(?:[.,]\d+)?)\s*(?P<unit>{_UNIT})?(?P<tail>.*)$")
_ASYM_TOL = re.compile(rf"^(?P<a>[+\-−]\d+(?:[.,]\d+)?)\s*(?P<ua>{_UNIT})?\s*/?\s*(?P<b>[+\-−]\d+(?:[.,]\d+)?)\s*"
                       rf"(?P<ub>{_UNIT})?$")
_ONE_SIDED = re.compile(r"^(?P<word>max\.?|min\.?|maks\.?)$", re.IGNORECASE)
_FIT = re.compile(r"^(?P<fit>[A-Za-z]{1,2}\d{1,2})$")
_DEGREE_VARIANTS = {"˚": "DEGREE_SYMBOL_VARIANT", "º": "DEGREE_SYMBOL_VARIANT"}


@dataclass(frozen=True, slots=True)
class ParsedValue:
    read_state: FieldReadState
    value: Quantity | None = None
    text_value: str | None = None
    raw_unit: str | None = None
    tolerance_kind: ToleranceKind = ToleranceKind.NONE
    tolerance_raw: str | None = None
    tol_lower: Quantity | None = None
    tol_upper: Quantity | None = None
    limits: Bound | None = None
    fit_raw: str | None = None
    standard_raw: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    def comparable(self) -> object:
        """What two readings must share to agree (nominal, unit, tolerance, text)."""
        if self.read_state in (FieldReadState.UNREADABLE, FieldReadState.UNIT_UNKNOWN):
            return None
        q = (lambda x: None if x is None else (x.value.normalize(), x.unit))
        lim = None if self.limits is None else (q(self.limits.lower), q(self.limits.upper))
        return (q(self.value), self.text_value, self.tolerance_kind.value, q(self.tol_lower), q(self.tol_upper),
                lim, self.fit_raw)


def _number(text: str, notes: list[str]) -> Decimal:
    text = text.replace("−", "-")
    if "," in text:
        notes.append("DECIMAL_COMMA")
        return parse_decimal(text, decimal_separator=",")
    return parse_decimal(text)


def _unit_of(printed: str | None, kind: str, key: str, units_row: str | None, symbol_suffix: bool,
             notes: list[str]) -> str | None:
    """Canonical-able unit for a value of ``kind``; None = unknown (value stays unread)."""
    if printed in _DEGREE_VARIANTS:
        notes.append(_DEGREE_VARIANTS[printed])
        printed = "deg"
    if kind in (COUNT, RATIO):
        return "1" if printed in (None, "ul") else None
    if printed == "ul":
        return None
    if kind == LENGTH:
        if printed in ("mm", "µm", "μm", "um"):
            return printed
        if printed is not None:
            return None
        if units_row in ("mm",):
            notes.append("UNIT_FROM_UNITS_ROW")
            return "mm"
        if key == "module":
            notes.append("MODULE_IN_MM")
            return "mm"
        return None
    if kind == ANGLE:
        if printed in ("deg", "°"):
            return "deg"
        if printed is None and symbol_suffix:
            notes.append("SYMBOL_GLYPH_ASSUMED_DEGREE")
            return "deg"
        return None
    return None


def parse_value(raw: str, key: str, *, units_row: str | None = None, symbol_suffix: bool = False,
                diameter_mark: bool = False) -> ParsedValue:
    """Parse one printed value of catalogue key ``key`` exactly; unreadable stays unread."""
    kind = KEY_BY_ID[key].kind
    text = " ".join(raw.split())
    if not text:
        return ParsedValue(FieldReadState.UNREADABLE)
    if kind == TEXT:
        return _parse_text(text, key)
    notes: list[str] = []
    if diameter_mark:
        notes.append("DIAMETER_MARK")
    try:
        m = _PREFIX_LIMIT.match(text)
        if m:
            unit = _unit_of(m["unit"], kind, key, units_row, symbol_suffix, notes)
            if unit is None:
                return ParsedValue(FieldReadState.UNIT_UNKNOWN, raw_unit=m["unit"], notes=tuple(notes))
            q = Quantity.of(_number(m["num"], notes), unit)
            upper = m["word"].lower().startswith(("max", "maks", "≤", "<"))
            bound = Bound(limit_type=LimitType.UPPER_ONLY if upper else LimitType.LOWER_ONLY,
                          upper=q if upper else None, lower=None if upper else q,
                          source=RequirementScope.DRAWING_REQUIREMENTS)
            return ParsedValue(FieldReadState.READ, raw_unit=m["unit"], tolerance_kind=ToleranceKind.MAX if upper
                               else ToleranceKind.MIN, tolerance_raw=text, limits=bound, notes=tuple(notes))
        m = _LIMITS_RE.match(text)
        if m:
            unit = _unit_of(m["unit"], kind, key, units_row, symbol_suffix, notes)
            if unit is None:
                return ParsedValue(FieldReadState.UNIT_UNKNOWN, raw_unit=m["unit"], notes=tuple(notes))
            a, b = Quantity.of(_number(m["a"], notes), unit), Quantity.of(_number(m["b"], notes), unit)
            if not a.value < b.value:
                return ParsedValue(FieldReadState.UNREADABLE, notes=tuple(notes) + ("LIMITS_NOT_ASCENDING",))
            return ParsedValue(FieldReadState.READ, raw_unit=m["unit"], tolerance_kind=ToleranceKind.LIMITS,
                               tolerance_raw=text, limits=Bound(limit_type=LimitType.INTERVAL, lower=a, upper=b,
                                                                source=RequirementScope.DRAWING_REQUIREMENTS),
                               notes=tuple(notes))
        m = _VALUE_RE.match(text)
        if not m:
            return ParsedValue(FieldReadState.UNREADABLE, notes=tuple(notes))
        if m["dia"]:
            notes.append("DIAMETER_MARK")
        rest = m["rest"].strip()
        if rest[:1] in (".", ",", "/"):
            return ParsedValue(FieldReadState.UNREADABLE, notes=tuple(notes) + ("MALFORMED_NUMBER",))
        printed = m["unit"]
        if printed is None and rest:
            tail = _SYM_TOL.match(rest) or _ASYM_TOL.match(rest)
            tail_unit = tail and (tail.groupdict().get("unit") or tail.groupdict().get("ub")
                                  or tail.groupdict().get("ua"))
            if tail_unit:
                printed = tail_unit
                notes.append("UNIT_AFTER_TOLERANCE")
        unit = _unit_of(printed, kind, key, units_row, symbol_suffix, notes)
        if unit is None:
            return ParsedValue(FieldReadState.UNIT_UNKNOWN, raw_unit=m["unit"], notes=tuple(notes))
        number = _number(m["num"], notes)
        if kind == COUNT and (number != number.to_integral_value() or number <= 0):
            return ParsedValue(FieldReadState.UNREADABLE, notes=tuple(notes) + ("COUNT_NOT_POSITIVE_INTEGER",))
        nominal = Quantity.of(number, unit)
        parsed = _with_tolerance(nominal, rest, printed, kind, key, units_row, notes)
        return replace(parsed, notes=tuple(dict.fromkeys(parsed.notes)))
    except (QuantityError, ValueError):
        return ParsedValue(FieldReadState.UNREADABLE, notes=tuple(notes))


def _with_tolerance(nominal: Quantity, rest: str, printed_unit: str | None, kind: str, key: str,
                    units_row: str | None, notes: list[str]) -> ParsedValue:
    if not rest:
        return ParsedValue(FieldReadState.READ, value=nominal, raw_unit=printed_unit, notes=tuple(notes))
    if not any(c.isalnum() or c in "±+-−" for c in rest):
        # stray marks after the number ("0)"): not a tolerance; the reading is not trusted
        return ParsedValue(FieldReadState.UNREADABLE, notes=tuple(notes) + ("TRAILING_MARKS",))
    tol_unit_default = printed_unit
    m = _SYM_TOL.match(rest)
    if m and not m["tail"].strip():
        unit = _unit_of(m["unit"] or tol_unit_default, kind, key, units_row, False, notes)
        if unit is None:
            return _unparsed(nominal, rest, printed_unit, notes)
        t = Quantity.of(_number(m["t"], notes), unit)
        lo, hi = Quantity(EXACT.minus(t.value), t.unit), t
        return _bounded(nominal, ToleranceKind.SYMMETRIC, rest, lo, hi, printed_unit, notes)
    m = _ASYM_TOL.match(rest)
    if m:
        unit = _unit_of(m["ua"] or m["ub"] or tol_unit_default, kind, key, units_row, False, notes)
        if unit is None:
            return _unparsed(nominal, rest, printed_unit, notes)
        a, b = Quantity.of(_number(m["a"], notes), unit), Quantity.of(_number(m["b"], notes), unit)
        lo, hi = (a, b) if a.value <= b.value else (b, a)
        return _bounded(nominal, ToleranceKind.ASYMMETRIC, rest, lo, hi, printed_unit, notes)
    m = _ONE_SIDED.match(rest)
    if m:
        upper = m["word"].lower().startswith(("max", "maks"))
        bound = Bound(limit_type=LimitType.UPPER_ONLY if upper else LimitType.LOWER_ONLY,
                      upper=nominal if upper else None, lower=None if upper else nominal,
                      source=RequirementScope.DRAWING_REQUIREMENTS)
        return ParsedValue(FieldReadState.READ, raw_unit=printed_unit,
                           tolerance_kind=ToleranceKind.MAX if upper else ToleranceKind.MIN, tolerance_raw=rest,
                           limits=bound, notes=tuple(notes))
    m = _FIT.match(rest)
    if m:
        return ParsedValue(FieldReadState.READ, value=nominal, raw_unit=printed_unit,
                           tolerance_kind=ToleranceKind.FIT_CODE, tolerance_raw=rest, fit_raw=m["fit"],
                           notes=tuple(notes) + ("FIT_CODE_NOT_EVALUATED",))
    if not any(c.isdigit() for c in rest):
        # letters after the number that are no unit, limit word or fit code: the reading is not trusted
        return ParsedValue(FieldReadState.UNREADABLE, notes=tuple(notes) + ("UNRECOGNISED_SUFFIX",))
    return _unparsed(nominal, rest, printed_unit, notes)


def _unparsed(nominal: Quantity, rest: str, printed_unit: str | None, notes: list[str]) -> ParsedValue:
    return ParsedValue(FieldReadState.READ, value=nominal, raw_unit=printed_unit,
                       tolerance_kind=ToleranceKind.UNPARSED, tolerance_raw=rest,
                       notes=tuple(notes) + ("TOLERANCE_UNPARSED",))


def _bounded(nominal: Quantity, kind: ToleranceKind, raw: str, lo: Quantity, hi: Quantity,
             printed_unit: str | None, notes: list[str]) -> ParsedValue:
    if lo.unit != nominal.unit or hi.unit != nominal.unit:
        return _unparsed(nominal, raw, printed_unit, notes + ["TOLERANCE_UNIT_MISMATCH"])
    limits = Bound(limit_type=LimitType.INTERVAL, lower=Quantity(EXACT.add(nominal.value, lo.value), nominal.unit),
                   upper=Quantity(EXACT.add(nominal.value, hi.value), nominal.unit),
                   source=RequirementScope.DRAWING_REQUIREMENTS)
    return ParsedValue(FieldReadState.READ, value=nominal, raw_unit=printed_unit, tolerance_kind=kind,
                       tolerance_raw=raw, tol_lower=lo, tol_upper=hi, limits=limits, notes=tuple(notes))


_GENERAL_STD = re.compile(r"\b(ISO\s*2768\s*-?\s*[A-Za-z]{1,2}|DIN\s*ISO\s*2768\s*-?\s*[A-Za-z]{1,2}|ISO\s*8015)\b",
                          re.IGNORECASE)


def _parse_text(text: str, key: str) -> ParsedValue:
    norm = normalize_label(text)
    if key == "gear_form":
        words = norm.split()
        form = next((_FORMS[w] for w in words if w in _FORMS), None)
        body = next((_BODIES[w] for w in words if w in _BODIES), None)
        notes = (f"GEAR_BODY:{body}",) if body else ()
        if form is None:
            return ParsedValue(FieldReadState.READ, text_value=None, notes=notes + ("GEAR_FORM_UNRECOGNISED",))
        return ParsedValue(FieldReadState.READ, text_value=form, notes=notes)
    if key == "helix_hand":
        hand = next((_HANDS[w] for w in norm.split() if w in _HANDS), None)
        return ParsedValue(FieldReadState.READ if hand else FieldReadState.UNREADABLE, text_value=hand)
    if key == "general_tolerance":
        std = _GENERAL_STD.search(text)
        m = _SYM_TOL.match(text)
        if m:
            unit_text = m["unit"]
            if unit_text not in ("mm", "µm", "μm", "um"):
                return ParsedValue(FieldReadState.READ, text_value=text, tolerance_kind=ToleranceKind.GENERAL,
                                   tolerance_raw=text, standard_raw=std.group(0) if std else None,
                                   notes=("GENERAL_TOLERANCE_UNIT_UNKNOWN", "NOT_APPLIED_TO_GEAR_DEVIATIONS"))
            notes: list[str] = []
            t = Quantity.of(_number(m["t"], notes), unit_text)
            return ParsedValue(FieldReadState.READ, text_value=text, tolerance_kind=ToleranceKind.GENERAL,
                               tolerance_raw=text, tol_lower=Quantity(EXACT.minus(t.value), t.unit), tol_upper=t,
                               standard_raw=std.group(0) if std else None,
                               notes=tuple(notes) + ("NOT_APPLIED_TO_GEAR_DEVIATIONS",))
        return ParsedValue(FieldReadState.READ, text_value=text, tolerance_kind=ToleranceKind.GENERAL,
                           tolerance_raw=text, standard_raw=std.group(0) if std else None,
                           notes=("NOT_APPLIED_TO_GEAR_DEVIATIONS",))
    if key == "quality_grade":
        std = re.search(r"\b(ISO|DIN|AGMA|ANSI/AGMA|JIS|GOST)\s*[\w\-.: ]*?\d[\w\-.:]*", text)
        return ParsedValue(FieldReadState.READ, text_value=text, standard_raw=std.group(0).strip() if std else None)
    if key == "units":
        return ParsedValue(FieldReadState.READ, text_value=norm)
    return ParsedValue(FieldReadState.READ, text_value=text)


# -- captions -------------------------------------------------------------------------------
CAPTION_START = re.compile(r"^\s*(figure|fig\.?|abbildung|abb\.?|şekil|sekil|resim)\s*\d+", re.IGNORECASE)
_CAPTION_MENTIONS = (
    ("module", re.compile(r"(?:module|modul|modül)\s*(?:m\s*=?\s*)?(\d+(?:[.,]\d+)?)", re.IGNORECASE)),
    ("teeth", re.compile(r"(\d+)\s*(?:teeth|zähne|zähnen|dişli|diş)\b", re.IGNORECASE)),
)


def caption_mentions(text: str) -> list[tuple[str, str]]:
    """Gear parameters named in a caption: [(key, raw number)] (other sources than the drawing)."""
    out: list[tuple[str, str]] = []
    for key, rx in _CAPTION_MENTIONS:
        for m in rx.finditer(text):
            out.append((key, m.group(1)))
    return out


def label_name(key: str) -> str:
    return KEY_BY_ID[key].name_en


__all__ = [
    "CAPTION_START",
    "DIAMETER_MARKS",
    "LABELS",
    "LabelEntry",
    "ParsedValue",
    "caption_mentions",
    "is_label_suffix",
    "match_label",
    "normalize_label",
    "parse_value",
]
