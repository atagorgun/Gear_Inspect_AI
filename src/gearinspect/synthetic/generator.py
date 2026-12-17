"""Generate SYNTHETIC ``GI-SYNTH-1`` PDFs for tests and manual trials.

Usage::

    python -m gearinspect.synthetic OUT.pdf [--language en|de|tr] [--scenario NAME]

The numbers are illustrative fixtures (from docs/TEST_PLAN.md), not standard
tolerances or vendor data.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from . import report_format as fmt
from .pdf_writer import TextItem, build_image_pdf, build_pdf

ROW_HEIGHT = 16
TABLE_TOP = 150
ROWS_PER_PAGE = 30


@dataclass(frozen=True)
class Row:
    """Cells as printed (strings). Use fmt.ABSENT for an empty limit."""

    parameter: str
    kind: str
    tooth: str
    flank: str
    value: str
    lower: str
    upper: str
    unit: str
    result: str

    def cells(self) -> dict[str, str]:
        return {c: getattr(self, c) for c in fmt.COLUMNS}


@dataclass
class SyntheticReport:
    language: str = "en"
    part: str = "SYN-0001"
    overall: str = "NOK"
    mandatory: tuple[str, ...] = ("F_ALPHA", "F_BETA", "FH_ALPHA")
    rows: list[Row] = field(default_factory=list)
    include_end_marker: bool = True
    format_line: str = fmt.FORMAT_LINE
    rows_per_page: int = ROWS_PER_PAGE
    extra_lines: list[str] = field(default_factory=list)  # free text after the header
    drawing_revision: str | None = None  # S4: printed only when set (older examples unchanged)


def _localize_number(text: str, language: str) -> str:
    sep = fmt.LANGUAGES[language]["decimal_separator"]
    return text.replace(".", sep) if sep == "," else text


def row(parameter: str, kind: str, tooth: str, flank: str, value: str, lower: str, upper: str,
        unit: str = "µm", result: str = "OK") -> Row:
    """Build a row from language-neutral values (decimal point, EN flank/result codes)."""
    return Row(parameter, kind, tooth, flank, value, lower, upper, unit, result)


def localize_row(r: Row, language: str) -> Row:
    lang = fmt.LANGUAGES[language]
    flank_codes = {v: k for k, v in lang["flanks"].items()}  # type: ignore[union-attr]
    result_codes = {v: k for k, v in lang["results"].items()}  # type: ignore[union-attr]
    en_flanks = fmt.LANGUAGES["en"]["flanks"]
    flank = flank_codes.get(en_flanks.get(r.flank, ""), r.flank)  # type: ignore[union-attr]
    return Row(
        r.parameter, r.kind, r.tooth, flank,
        _localize_number(r.value, language),
        r.lower if r.lower == fmt.ABSENT else _localize_number(r.lower, language),
        r.upper if r.upper == fmt.ABSENT else _localize_number(r.upper, language),
        r.unit, result_codes.get(r.result, r.result),
    )


def render(report: SyntheticReport, *, fake_encryption: bool = False) -> bytes:
    lang = fmt.LANGUAGES[report.language]
    chunks = [report.rows[i:i + report.rows_per_page]
              for i in range(0, len(report.rows), report.rows_per_page)] or [[]]
    pages: list[list[TextItem]] = []
    for index, chunk in enumerate(chunks):
        items: list[TextItem] = []
        if index == 0:
            items += [
                TextItem(40, 30, fmt.MARKER, 11),
                TextItem(40, 48, report.format_line),
                TextItem(40, 62, f"{lang['part']}: {report.part}"),
                TextItem(40, 76, f"{lang['overall']}: {report.overall}"),
                TextItem(40, 90, f"{lang['mandatory']}: {' '.join(report.mandatory)}"),
            ]
            extra_top = 104
            if report.drawing_revision is not None:
                items.append(TextItem(40, 104, f"{lang['drawing_revision']}: {report.drawing_revision}"))
                extra_top = 116
            for j, line in enumerate(report.extra_lines):
                items.append(TextItem(40, extra_top + 12 * j, line))
        items.append(TextItem(480, 810, f"{lang['page']} {index + 1}/{len(chunks)}"))
        headers = lang["headers"]
        for col in fmt.COLUMNS:
            items.append(TextItem(fmt.COLUMN_X[col], TABLE_TOP, headers[col]))  # type: ignore[index]
        y = TABLE_TOP + ROW_HEIGHT
        for r in chunk:
            for col, text in r.cells().items():
                if text:
                    items.append(TextItem(fmt.COLUMN_X[col], y, text))
            y += ROW_HEIGHT
        if index == len(chunks) - 1 and report.include_end_marker:
            items.append(TextItem(40, y + 4, fmt.END_MARKER))
        pages.append(items)
    return build_pdf(pages, title=f"SYNTHETIC {fmt.FORMAT_ID}", fake_encryption=fake_encryption)


def scenario(name: str, language: str = "en") -> SyntheticReport:
    """Named fixture scenarios. Values are illustrative only."""
    base = [
        row("F_ALPHA", "MAG", "8", "R", "12.4", fmt.ABSENT, "10", result="NOK"),
        row("F_ALPHA", "MAG", "8", "L", "8", fmt.ABSENT, "10"),
        row("F_BETA", "MAG", "8", "R", "10", fmt.ABSENT, "10"),
        row("FH_ALPHA", "SGN", "8", "L", "-12", "-10", "10", result="NOK"),
    ]
    ok_rows = [
        row("F_ALPHA", "MAG", "8", "R", "8", fmt.ABSENT, "10"),
        row("F_ALPHA", "MAG", "8", "L", "7.5", fmt.ABSENT, "10"),
        row("F_BETA", "MAG", "8", "R", "10", fmt.ABSENT, "10"),
        row("FH_ALPHA", "SGN", "8", "L", "-9", "-10", "10"),
    ]
    scenarios = {
        "nok": SyntheticReport(rows=base, overall="NOK"),
        "ok": SyntheticReport(rows=ok_rows, overall="OK"),
        "disagreement": SyntheticReport(
            rows=[row("F_ALPHA", "MAG", "8", "R", "12.4", fmt.ABSENT, "10", result="OK")] + ok_rows[1:],
            overall="OK"),
        "missing": SyntheticReport(rows=ok_rows[:2], overall="OK"),
    }
    report = scenarios[name]
    report.language = language
    report.rows = [localize_row(r, language) for r in report.rows]
    lang = fmt.LANGUAGES[language]
    report.overall = {"OK": list(lang["results"])[0], "NOK": list(lang["results"])[1]}[report.overall]  # type: ignore[arg-type]
    return report


SCENARIOS = ("ok", "nok", "disagreement", "missing")

# Ready-made example files (examples/ folder and the Windows package):
# expected program verdict -> scenario. All are SYNTHETIC, not real data.
EXAMPLES = (("OK", "ok"), ("NOK", "nok"), ("INSUFFICIENT_DATA", "missing"), ("REVIEW_REQUIRED", "disagreement"))
EXAMPLE_LANGUAGES = ("tr", "en", "de")


# Simulated scans (image only, no text layer) for the OCR path. Their program
# verdict is never OK: OCR values are candidates until a person confirms them.
SCANNED_EXAMPLES = (("ok", "de"), ("nok", "tr"), ("ok", "en"))
SCAN_DPI = 200


def render_scanned(report: SyntheticReport, *, dpi: int = SCAN_DPI) -> bytes:
    """Image-only PDF of the report (rendered by PDFium, grayscale)."""
    import pypdfium2 as pdfium  # lazy: only needed for scanned fixtures

    pdf = pdfium.PdfDocument(render(report))
    try:
        images = []
        for page in pdf:
            image = page.render(scale=dpi / 72, grayscale=True).to_pil().convert("L")
            images.append((image.width, image.height, image.tobytes()))
    finally:
        pdf.close()
    return build_image_pdf(images, title=f"SYNTHETIC SCANNED {fmt.FORMAT_ID}")


def scanned_example_name(name: str, language: str) -> str:
    return f"SYNTHETIC_SCANNED_{name.upper()}_{language.upper()}.pdf"


def example_name(expected: str, language: str) -> str:
    return f"SYNTHETIC_{expected}_{language.upper()}.pdf"


def example_files() -> dict[str, bytes]:
    """File name -> PDF bytes for every example (deterministic)."""
    return {example_name(expected, lang): render(scenario(name, lang))
            for expected, name in EXAMPLES for lang in EXAMPLE_LANGUAGES}


def scanned_example_files() -> dict[str, bytes]:
    """File name -> image-only PDF bytes (depends on the PDFium version, not byte-stable)."""
    return {scanned_example_name(name, lang): render_scanned(scenario(name, lang))
            for name, lang in SCANNED_EXAMPLES}


def write_examples(directory: Path, *, overwrite: bool = False) -> list[Path]:
    from .drawing_generator import drawing_example_files  # drawing examples (S4) use this module

    directory.mkdir(parents=True, exist_ok=True)
    (directory / "scanned").mkdir(exist_ok=True)
    (directory / "drawings").mkdir(exist_ok=True)
    written = []
    files = {**example_files(), **{f"scanned/{k}": v for k, v in scanned_example_files().items()},
             **{f"drawings/{k}": v for k, v in drawing_example_files().items()}}
    for file_name, data in files.items():
        target = directory / file_name
        with open(target, "wb" if overwrite else "xb") as fh:
            fh.write(data)
        written.append(target)
    return written


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m gearinspect.synthetic",
                                description="Write SYNTHETIC GI-SYNTH-1 test PDFs (not real data).")
    p.add_argument("output", nargs="?", help="PDF file to write (never overwritten)")
    p.add_argument("--language", choices=sorted(fmt.LANGUAGES), default="en")
    p.add_argument("--scenario", choices=SCENARIOS, default="nok")
    p.add_argument("--examples", metavar="DIR", help="write all ready-made example PDFs into DIR")
    p.add_argument("--overwrite", action="store_true", help="with --examples: replace existing example files")
    args = p.parse_args(argv)
    if args.examples:
        files = write_examples(Path(args.examples), overwrite=args.overwrite)
        print(f"{len(files)} SYNTHETIC example PDFs written to {args.examples}")
        return 0
    if not args.output:
        p.error("output file or --examples DIR is required")
    data = render(scenario(args.scenario, args.language))
    with open(args.output, "xb") as fh:  # never overwrite an existing file
        fh.write(data)
    print(f"SYNTHETIC test PDF written: {args.output} ({len(data)} bytes)")
    return 0
