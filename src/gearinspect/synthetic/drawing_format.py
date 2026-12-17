"""Definition of the SYNTHETIC test drawing format ``GI-SYNTH-DRW-1``.

An invented format for development and tests only; it imitates no real
drawing standard, title-block template or company layout. Page 1 carries:
marker, format line, labelled title-block lines (part, revision, units, gear
type, optional tolerance basis, optional notes) and a requirement table that
ends with ``END-OF-REQUIREMENTS``.

Table columns: parameter, kind (MAG/SGN/ABS as in GI-SYNTH-1), flank, lower,
upper, unit, method (``-`` = not stated) and basis: ``TABLE`` = the printed
limits apply; ``RULE`` = the limits are to be taken from the tolerance basis
(standard | edition | grade). Gear types are printed as machine codes.
"""

from __future__ import annotations

from . import report_format as report_fmt

MARKER = "GEARINSPECT SYNTHETIC TEST DRAWING - NOT REAL DATA"
FORMAT_ID = "GI-SYNTH-DRW-1"
FORMAT_LINE = f"Format: {FORMAT_ID}"
END_MARKER = "END-OF-REQUIREMENTS"
ABSENT = "-"
BASIS_TABLE, BASIS_RULE = "TABLE", "RULE"
BASIS_SEPARATOR = " | "

COLUMNS = ("parameter", "kind", "flank", "lower", "upper", "unit", "method", "basis")
COLUMN_X = {"parameter": 40, "kind": 120, "flank": 165, "lower": 215, "upper": 275, "unit": 335,
            "method": 385, "basis": 460}
TABLE_TOP = 220

LANGUAGES: dict[str, dict[str, object]] = {
    "en": {
        "decimal_separator": ".",
        "headers": {"parameter": "Parameter", "kind": "Kind", "flank": "Flank", "lower": "Lower", "upper": "Upper",
                    "unit": "Unit", "method": "Method", "basis": "Basis"},
        "part": "Part", "revision": "Revision", "units": "Units", "gear_type": "Gear type",
        "basis": "Tolerance basis", "note": "Note", "page": "Page",
    },
    "de": {
        "decimal_separator": ",",
        "headers": {"parameter": "Parameter", "kind": "Art", "flank": "Flanke", "lower": "Unten", "upper": "Oben",
                    "unit": "Einheit", "method": "Methode", "basis": "Basis"},
        "part": "Teil", "revision": "Index", "units": "Einheiten", "gear_type": "Verzahnungsart",
        "basis": "Toleranzbasis", "note": "Hinweis", "page": "Seite",
    },
    "tr": {
        "decimal_separator": ",",
        "headers": {"parameter": "Parametre", "kind": "Tür", "flank": "Yanak", "lower": "Alt", "upper": "Üst",
                    "unit": "Birim", "method": "Yöntem", "basis": "Esas"},
        "part": "Parça", "revision": "Revizyon", "units": "Birimler", "gear_type": "Dişli türü",
        "basis": "Tolerans esası", "note": "Not", "page": "Sayfa",
    },
}
for _code, _lang in LANGUAGES.items():
    _lang["flanks"] = report_fmt.LANGUAGES[_code]["flanks"]

KINDS = report_fmt.KINDS
