"""Definition of the SYNTHETIC test report format ``GI-SYNTH-1``.

This is an invented format for development and tests only. It deliberately
does not imitate any vendor (Klingelnberg, Gleason, ...) layout. Every
document of this format carries the marker line below.

Layout (page coordinates in points, top-left origin):
* page 1 header lines: marker, ``Format: GI-SYNTH-1``, part, overall device
  result, mandatory parameters, optionally the drawing revision the part was
  measured against (S4); every page has ``<Page> i/N``;
* a table with one header row per page and the columns in ``COLUMNS``;
* the last table row is followed by the ``END-OF-TABLE`` line.

The ``Kind`` column states the value semantics explicitly (MAG = non-negative
magnitude, SGN = signed deviation, ABS = absolute dimension), so the parser
never infers semantics from parameter names.
"""

from __future__ import annotations

MARKER = "GEARINSPECT SYNTHETIC TEST REPORT - NOT REAL DATA"
FORMAT_ID = "GI-SYNTH-1"
FORMAT_LINE = f"Format: {FORMAT_ID}"
END_MARKER = "END-OF-TABLE"

COLUMNS = ("parameter", "kind", "tooth", "flank", "value", "lower", "upper", "unit", "result")
# x position (points) where each column's text starts.
COLUMN_X = {"parameter": 40, "kind": 120, "tooth": 160, "flank": 205, "value": 255,
            "lower": 315, "upper": 380, "unit": 445, "result": 495}

LANGUAGES: dict[str, dict[str, object]] = {
    "en": {
        "decimal_separator": ".",
        "headers": {"parameter": "Parameter", "kind": "Kind", "tooth": "Tooth", "flank": "Flank",
                    "value": "Actual", "lower": "Lower", "upper": "Upper", "unit": "Unit",
                    "result": "Result"},
        "drawing_revision": "Drawing rev", "part": "Part", "overall": "Overall", "mandatory": "Mandatory", "page": "Page",
        "flanks": {"L": "LEFT", "R": "RIGHT", "B": "BOTH", "-": "NA"},
        "results": {"OK": "OK", "NOK": "NOK"},
    },
    "de": {
        "decimal_separator": ",",
        "headers": {"parameter": "Parameter", "kind": "Art", "tooth": "Zahn", "flank": "Flanke",
                    "value": "Istwert", "lower": "Unten", "upper": "Oben", "unit": "Einheit",
                    "result": "Ergebnis"},
        "drawing_revision": "Zeichnungsindex", "part": "Teil", "overall": "Gesamt", "mandatory": "Pflicht", "page": "Seite",
        "flanks": {"li": "LEFT", "re": "RIGHT", "bd": "BOTH", "-": "NA"},
        "results": {"i.O.": "OK", "n.i.O.": "NOK"},
    },
    "tr": {
        "decimal_separator": ",",
        "headers": {"parameter": "Parametre", "kind": "Tür", "tooth": "Diş", "flank": "Yanak",
                    "value": "Ölçülen", "lower": "Alt", "upper": "Üst", "unit": "Birim",
                    "result": "Sonuç"},
        "drawing_revision": "Resim rev.", "part": "Parça", "overall": "Genel", "mandatory": "Zorunlu", "page": "Sayfa",
        "flanks": {"sol": "LEFT", "sağ": "RIGHT", "iki": "BOTH", "-": "NA"},
        "results": {"UYGUN": "OK", "RET": "NOK"},
    },
}

KINDS = {"MAG": "NONNEGATIVE_MAGNITUDE", "SGN": "SIGNED_DEVIATION", "ABS": "ABSOLUTE_DIMENSION"}
ABSENT = "-"  # an empty limit cell (no limit printed)
ALL_TEETH = "*"  # tooth column value for an all-teeth summary row
