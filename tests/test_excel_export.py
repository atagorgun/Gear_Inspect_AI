"""S2: XLSX export (T29 formula safety, T33 bilingual, verdict roundtrip, atomic write)."""

from __future__ import annotations

import re

import pytest

openpyxl = pytest.importorskip("openpyxl")

from gearinspect.localization import Translator  # noqa: E402
from gearinspect.reporting.excel import (  # noqa: E402
    RESULT_ID_HEADER,
    SHEET_IDS,
    technical_sheets,
    PARAMETER_ID_HEADER,
    VERDICT_CODE_HEADER,
    DocumentRef,
    build_workbook,
    default_export_name,
    export_run,
    is_formula_like,
    unique_path,
    verify_workbook,
)
from gearinspect.synthetic import report_format as fmt  # noqa: E402
from gearinspect.synthetic.generator import SyntheticReport, row  # noqa: E402

MISSING_KEY = re.compile(r"\[[a-z_]+\.[A-Za-z0-9_.]+\]")  # Translator marks missing keys as [key]


def _cells(wb):
    for ws in wb.worksheets:
        for r in ws.iter_rows():
            for c in r:
                yield ws, c


def _run(s2_context, write_report, name="nok", language="en"):
    _, service = s2_context
    return service, service.analyze_pdf(write_report(name, language)).run


@pytest.mark.parametrize("language", ["tr", "en"])
def test_export_has_all_sheets_and_no_missing_labels_T33(s2_context, write_report, tmp_path, language):
    service, run = _run(s2_context, write_report)
    run = service.correct_value(str(run.id), run.observations[0].id, raw_value="9.6", raw_unit="µm",
                                decimal_separator=".", author="Synthetic Tester", reason="checked")
    path = service.export_excel(str(run.id), tmp_path / f"out_{language}.xlsx", language)
    wb = openpyxl.load_workbook(path)
    t = Translator(language)
    assert [ws.title for ws in technical_sheets(wb)] == [f"{sid} {t.t('xlsx.sheet.' + sid)}"[:31] for sid in SHEET_IDS]
    texts = [str(c.value) for _, c in _cells(wb) if c.value is not None]
    assert not [x for x in texts if MISSING_KEY.search(x)], "untranslated labels in workbook"
    joined = "\n".join(texts)
    assert t.t("xlsx.no_standard") in joined and t.t("xlsx.geometry_na") in joined
    assert "Synthetic Tester" in joined and "12.4" in joined and "9.6" in joined  # old and new values kept
    assert t.t("history.synthetic") in joined
    assert "SYN-0001" in joined
    if language == "tr":
        assert "Özet" in technical_sheets(wb)[0].title and "Ölçümler" in technical_sheets(wb)[2].title


def test_turkish_and_english_exports_hold_same_values_T33(s2_context, write_report, tmp_path):
    service, run = _run(s2_context, write_report, "nok", "de")
    machine = {}
    for language in ("tr", "en"):
        wb = openpyxl.load_workbook(service.export_excel(str(run.id), tmp_path / f"{language}.xlsx", language))
        ws = technical_sheets(wb)[2]
        header = [c.value for c in ws[1]]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        raw_col = header.index(Translator(language).t("results.col.raw"))
        exact_col = header.index(Translator(language).t("xlsx.col.exact_mm"))
        machine[language] = [(r[0], r[header.index(VERDICT_CODE_HEADER)], r[raw_col], r[exact_col]) for r in rows]
    assert machine["tr"] == machine["en"]
    assert [m[2] for m in machine["en"]] == ["12,4", "8", "10", "-12"]  # original text retained
    assert [m[3] for m in machine["en"]] == ["0.0124", "0.008", "0.010", "-0.012"]


def test_verdict_roundtrip_and_nonconformity_sheet(s2_context, write_report, tmp_path):
    service, run = _run(s2_context, write_report, "missing")
    path = service.export_excel(str(run.id), tmp_path / "x.xlsx", "en")
    verify_workbook(path, run)
    wb = openpyxl.load_workbook(path)
    ws = technical_sheets(wb)[2]
    header = [c.value for c in ws[1]]
    assert header[0] == RESULT_ID_HEADER
    codes = {r[0]: r[header.index(VERDICT_CODE_HEADER)] for r in ws.iter_rows(min_row=2, values_only=True)}
    assert codes == {str(r.id): r.verdict.value for r in run.results}
    nonconf = [r for r in technical_sheets(wb)[3].iter_rows(min_row=2, values_only=True)]
    # 05N: people read the symbol and name (subscripts as rich text); the id stays in the machine column
    assert any("fHα — Profile slope deviation" in r for r in nonconf)
    assert any("Fβ — Total helix deviation" in r for r in nonconf)
    assert not any("FH_ALPHA" in r or "F_BETA" in r for r in nonconf)
    ids = {r[header.index(PARAMETER_ID_HEADER)] for r in ws.iter_rows(min_row=2, values_only=True)}
    assert ids == {r.parameter_id for r in run.results}
    summary = {r[0]: r[1] for r in technical_sheets(wb)[0].iter_rows(values_only=True)}
    t = Translator("en")
    assert summary[t.t("xlsx.program_verdict")].endswith("[INSUFFICIENT_DATA]")
    assert summary[t.t("xlsx.device_verdict")].endswith("[OK]")  # device verdict kept separately
    assert summary[t.t("xlsx.human_disposition")] == t.t("disposition.PENDING")


def test_tampered_workbook_fails_verification(s2_context, write_report, tmp_path):
    service, run = _run(s2_context, write_report)
    path = service.export_excel(str(run.id), tmp_path / "x.xlsx", "en")
    wb = openpyxl.load_workbook(path)
    ws = technical_sheets(wb)[2]
    col = [c.value for c in ws[1]].index(VERDICT_CODE_HEADER) + 1
    ws.cell(row=2, column=col).value = "OK"
    wb.save(path)
    with pytest.raises(ValueError):
        verify_workbook(path, run)


@pytest.mark.parametrize("text", ["=1+1", "+1", "-2+3", "@SUM(A1)", "\t=1", "\r=1", "\n=1", " =1",
                                  "＝1+1", "＋1", "－1", "＠SUM(A1)", "=HYPERLINK(\"x\")"])
def test_formula_like_detection(text):
    assert is_formula_like(text)


@pytest.mark.parametrize("text", ["F_ALPHA", "12.4", "a=b", "µm", ""])
def test_plain_text_is_not_formula_like(text):
    assert not is_formula_like(text)


def test_formula_injection_is_written_as_literal_text_T29(s2_context, write_report, tmp_path):
    ctx, service = s2_context
    report = SyntheticReport(rows=[row("=1+1", "MAG", "8", "R", "8", fmt.ABSENT, "10"),
                                   row("@SUM(A1)", "MAG", "8", "L", "8", fmt.ABSENT, "10")],
                             mandatory=("=1+1",), overall="OK", part="+CMD|calc")
    src = write_report(report)
    evil = src.with_name("=HYPERLINK(1).pdf")
    evil.write_bytes(src.read_bytes())
    run = service.analyze_pdf(evil).run
    run = service.correct_value(str(run.id), run.observations[0].id, raw_value="9", raw_unit="µm",
                                decimal_separator=".", author="-2+3", reason="\t=cmd")
    path = service.export_excel(str(run.id), tmp_path / "inj.xlsx", "en")
    wb = openpyxl.load_workbook(path)
    risky = [(ws.title, c) for ws, c in _cells(wb) if isinstance(c.value, str) and is_formula_like(c.value)]
    assert risky, "fixture must contain formula-like text"
    for _, c in risky:
        assert c.data_type == "s" and c.quotePrefix
    assert all(c.data_type != "f" for _, c in _cells(wb))
    values = {c.value for _, c in risky}
    # The reason is stored trimmed ("\t=cmd" -> "=cmd").
    assert {"=1+1", "@SUM(A1)", "-2+3", "=cmd", "+CMD|calc", "=HYPERLINK(1).pdf"} <= values


def test_no_overwrite_unique_names_and_atomic_write(s2_context, write_report, tmp_path, monkeypatch):
    service, run = _run(s2_context, write_report)
    target = tmp_path / "out.xlsx"
    service.export_excel(str(run.id), target, "en")
    before = target.read_bytes()
    with pytest.raises(FileExistsError):
        service.export_excel(str(run.id), target, "en")
    assert target.read_bytes() == before
    # A failing check must leave neither a partial file nor a temp file behind.
    import gearinspect.reporting.excel as excel

    def broken(path, run):
        raise ValueError("simulated verification failure")

    monkeypatch.setattr(excel, "verify_workbook", broken)
    other = tmp_path / "other.xlsx"
    with pytest.raises(ValueError):
        service.export_excel(str(run.id), other, "en")
    assert not other.exists()
    with pytest.raises(ValueError):
        service.export_excel(str(run.id), target, "en", overwrite=True)
    assert target.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".xlsx") == ["out.xlsx"]
    # Default names are safe, marked synthetic and never collide.
    name = default_export_name(run, "tr")
    assert name.startswith("SYNTHETIC_") and re.fullmatch(r"[A-Za-z0-9_.-]+", name)
    (tmp_path / name).write_bytes(b"x")
    assert unique_path(tmp_path, name).name != name
    first = service.default_export_path(str(run.id), "tr")
    assert first.parent == service.exports_dir and not first.exists()


def test_floats_are_refused():
    from gearinspect.reporting.excel import _put

    ws = openpyxl.Workbook().active
    with pytest.raises(TypeError):
        _put(ws, 1, 1, 0.1)


def test_build_workbook_for_s1_demo_run(s2_context):
    _, service = s2_context
    run = service.run_synthetic_demo()  # no stored file, no report info
    wb = build_workbook(run, Translator("tr"), document=DocumentRef(None, None, None), corrections=[])
    texts = [str(c.value) for _, c in _cells(wb) if c.value is not None]
    assert not [x for x in texts if MISSING_KEY.search(x)]


def test_export_to_unwritable_target_leaves_no_temp(s2_context, write_report, tmp_path):
    service, run = _run(s2_context, write_report)
    target = tmp_path / "dir_instead_of_file.xlsx"
    target.mkdir()
    with pytest.raises(OSError):
        export_run(run, target, Translator("en"), document=DocumentRef(None, None, None), corrections=[],
                   overwrite=True)
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp.xlsx")] == []


def test_repeated_looks_keep_the_literal_text_mark_and_number_formats():
    """The report sheets copy a cell's look; the copy must not turn later text into a formula."""
    from decimal import Decimal

    from gearinspect.reporting.report_sheets import _Sheet

    ws = openpyxl.Workbook().active
    s = _Sheet(ws, (20, 20, 20), "000000")
    for r, value in enumerate(("plain", "=1+1", "plain again", "=2+2"), start=1):
        s.cell(r, 1, value)
    assert [bool(ws.cell(row=r, column=1).quotePrefix) for r in range(1, 5)] == [False, True, False, True]
    assert all(ws.cell(row=r, column=1).data_type == "s" for r in range(1, 5))
    for r in (1, 2):
        s.cell(r, 2, Decimal("1.5"), number="0.0##")
        s.cell(r, 3, 80, number='0"%"')
    assert [ws.cell(row=2, column=c).number_format for c in (2, 3)] == ["0.0##", '0"%"']
