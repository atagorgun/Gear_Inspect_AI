"""Generate SYNTHETIC ``GI-SYNTH-DRW-1`` drawing PDFs and matching report scenarios.

All values are invented test fixtures (docs/TEST_PLAN.md style), not taken from
any real drawing, standard or vendor. Usage::

    python -m gearinspect.synthetic.drawing_generator OUT.pdf --scenario stricter --language tr
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import drawing_format as fmt
from .generator import SyntheticReport, scenario
from .pdf_writer import TextItem, build_pdf

ROW_HEIGHT = 16


@dataclass(frozen=True)
class ReqRow:
    parameter: str
    kind: str
    flank: str  # EN codes L/R/B/- (localized when rendered)
    lower: str
    upper: str
    unit: str = "µm"
    method: str = fmt.ABSENT
    basis: str = fmt.BASIS_TABLE


@dataclass
class SyntheticDrawing:
    language: str = "en"
    part: str | None = "SYN-0001"
    revision: str | None = "B"
    units: str = "µm"
    gear_type: str = "HELICAL_EXTERNAL"
    basis: str | None = None  # "standard | edition | grade"
    notes: list[str] = field(default_factory=list)
    rows: list[ReqRow] = field(default_factory=list)
    include_end_marker: bool = True


def _num(text: str, language: str) -> str:
    if text == fmt.ABSENT:
        return text
    sep = fmt.LANGUAGES[language]["decimal_separator"]
    return text.replace(".", sep) if sep == "," else text


def render_drawing(drawing: SyntheticDrawing) -> bytes:
    lang = fmt.LANGUAGES[drawing.language]
    flanks = {v: k for k, v in lang["flanks"].items()}  # type: ignore[union-attr]
    en_flanks = fmt.LANGUAGES["en"]["flanks"]
    items = [TextItem(40, 30, fmt.MARKER, 11), TextItem(40, 48, fmt.FORMAT_LINE)]
    y = 62
    fields = [("part", drawing.part), ("revision", drawing.revision), ("units", drawing.units),
              ("gear_type", drawing.gear_type), ("basis", drawing.basis)]
    for key, value in fields:
        if value is not None:
            items.append(TextItem(40, y, f"{lang[key]}: {value}"))
            y += 14
    for note in drawing.notes:
        items.append(TextItem(40, y, f"{lang['note']}: {note}"))
        y += 14
    for col in fmt.COLUMNS:
        items.append(TextItem(fmt.COLUMN_X[col], fmt.TABLE_TOP, lang["headers"][col]))  # type: ignore[index]
    y = fmt.TABLE_TOP + ROW_HEIGHT
    for r in drawing.rows:
        cells = {"parameter": r.parameter, "kind": r.kind,
                 "flank": flanks.get(en_flanks.get(r.flank, ""), r.flank),  # type: ignore[union-attr]
                 "lower": _num(r.lower, drawing.language), "upper": _num(r.upper, drawing.language),
                 "unit": r.unit, "method": r.method, "basis": r.basis}
        for col, text in cells.items():
            if text:
                items.append(TextItem(fmt.COLUMN_X[col], y, text))
        y += ROW_HEIGHT
    if drawing.include_end_marker:
        items.append(TextItem(40, y + 4, fmt.END_MARKER))
    items.append(TextItem(480, 810, f"{lang['page']} 1/1"))
    return build_pdf([items], title=f"SYNTHETIC {fmt.FORMAT_ID}")


SYNTH_BASIS = "GI-SYNTH-RULES-1 | 2026 | S3"
_TABLE_ROWS = [
    ReqRow("F_ALPHA", "MAG", "B", fmt.ABSENT, "15"),
    ReqRow("F_BETA", "MAG", "B", fmt.ABSENT, "12"),
    ReqRow("FH_ALPHA", "SGN", "B", "-13", "13"),
]


def drawing_scenario(name: str, language: str = "en") -> tuple[SyntheticDrawing, SyntheticReport]:
    """A drawing and the report it is checked against. Values are illustrative only.

    * ``override``  report NOK (F_ALPHA 12.4 > 10), drawing allows 15 -> report NOK, drawing row OK (T07)
    * ``stricter``  device/report OK, drawing upper 7 for F_ALPHA -> drawing NOK (T08)
    * ``rev_unknown`` report states no drawing revision -> review (T09)
    * ``rev_mismatch`` report measured against revision A, drawing B -> review (T09)
    * ``conflict``  two different limits for the same characteristic -> review, no looser pick (T36)
    * ``missing``   drawing requires FP_SINGLE that the report does not contain -> no OK (T16)
    * ``grade``     limits from the synthetic rule set (grade S3) + achieved grade (T19)
    * ``unsupported_standard`` basis names a standard edition without a validated rule (T13)
    * ``method``    drawing states a method the report does not confirm -> review
    * ``unverified`` one row states its unit differently from the title block -> candidate, review until
      a person confirms the requirement as read
    """
    report_name = "nok" if name == "override" else "ok"
    report = scenario(report_name, language)
    report.drawing_revision = "B"
    rows = list(_TABLE_ROWS)
    drawing = SyntheticDrawing(language=language, rows=rows)
    if name == "override":
        pass
    elif name == "stricter":
        drawing.rows = [ReqRow("F_ALPHA", "MAG", "B", fmt.ABSENT, "7")] + rows[1:]
    elif name == "rev_unknown":
        report.drawing_revision = None
    elif name == "rev_mismatch":
        report.drawing_revision = "A"
    elif name == "conflict":
        drawing.rows = rows + [ReqRow("F_ALPHA", "MAG", "R", fmt.ABSENT, "9")]
    elif name == "missing":
        drawing.rows = rows + [ReqRow("FP_SINGLE", "MAG", "B", fmt.ABSENT, "6")]
    elif name == "grade":
        drawing.basis = SYNTH_BASIS
        drawing.rows = [replace(r, lower=fmt.ABSENT, upper=fmt.ABSENT, basis=fmt.BASIS_RULE) for r in rows]
    elif name == "unsupported_standard":
        # A real standard name, but no edition-specific validated rule exists: nothing is computed.
        drawing.basis = "ISO 1328-1 | 2013 | 6"
        drawing.rows = [replace(rows[0], lower=fmt.ABSENT, upper=fmt.ABSENT, basis=fmt.BASIS_RULE)] + rows[1:]
    elif name == "method":
        drawing.rows = [replace(rows[0], method="M2")] + rows[1:]
    elif name == "unverified":
        drawing.rows = [replace(rows[0], upper="0.010", unit="mm")] + rows[1:]
    else:
        raise KeyError(name)
    drawing.notes = [f"SYNTHETIC scenario {name}"]
    return drawing, report


DRAWING_SCENARIOS = ("override", "stricter", "rev_unknown", "rev_mismatch", "conflict", "missing", "grade",
                     "unsupported_standard", "method", "unverified")

# Example pairs for examples/drawings: scenario, language -> (expected report-limit verdict,
# expected drawing verdict). The overall verdict is the more severe of the two.
DRAWING_EXAMPLES = (("override", "tr"), ("stricter", "en"), ("rev_unknown", "de"), ("conflict", "tr"),
                    ("missing", "en"), ("grade", "tr"), ("unverified", "en"))
EXPECTED_VERDICTS = {
    "override": ("NOK", "OK"),
    "stricter": ("OK", "NOK"),
    "rev_unknown": ("OK", "REVIEW_REQUIRED"),
    "rev_mismatch": ("OK", "REVIEW_REQUIRED"),
    "conflict": ("OK", "REVIEW_REQUIRED"),
    "missing": ("OK", "INSUFFICIENT_DATA"),
    "grade": ("OK", "NOK"),
    "unsupported_standard": ("OK", "INSUFFICIENT_DATA"),
    "method": ("OK", "REVIEW_REQUIRED"),
    "unverified": ("OK", "REVIEW_REQUIRED"),
}


def drawing_example_stem(name: str, language: str) -> str:
    return f"SYNTHETIC_{name.upper()}_{language.upper()}"


def drawing_example_files() -> dict[str, bytes]:
    """File name -> PDF bytes: a drawing and its report per example (deterministic)."""
    from .generator import render

    files: dict[str, bytes] = {}
    for name, lang in DRAWING_EXAMPLES:
        drawing, report = drawing_scenario(name, lang)
        stem = drawing_example_stem(name, lang)
        files[f"{stem}_DRAWING.pdf"] = render_drawing(drawing)
        files[f"{stem}_REPORT.pdf"] = render(report)
    return files


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m gearinspect.synthetic.drawing_generator",
                                description="Write a SYNTHETIC drawing and its report (not real data).")
    p.add_argument("output", help="drawing PDF to write; the report is written next to it (_REPORT.pdf)")
    p.add_argument("--scenario", choices=DRAWING_SCENARIOS, default="stricter")
    p.add_argument("--language", choices=sorted(fmt.LANGUAGES), default="en")
    args = p.parse_args(argv)
    from .generator import render

    drawing, report = drawing_scenario(args.scenario, args.language)
    out = Path(args.output)
    report_path = out.with_name(out.stem + "_REPORT.pdf")
    for path, data in ((out, render_drawing(drawing)), (report_path, render(report))):
        with open(path, "xb") as fh:  # never overwrite
            fh.write(data)
    print(f"SYNTHETIC drawing {out} and report {report_path} written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
