"""Package P2: parameter display system (05N) and verdict layers (04E). Synthetic data only."""

from __future__ import annotations

import re
from pathlib import Path

import openpyxl
from gearinspect.reporting.excel import technical_sheets
import pytest
from PySide6.QtCore import Qt
from openpyxl.cell.rich_text import CellRichText, TextBlock

from gearinspect.app import verdict_layers
from gearinspect.domain import notation, parameters
from gearinspect.domain.serialization import to_jsonable
from gearinspect.localization import Translator
from gearinspect.reporting.excel import PARAMETER_ID_HEADER

DRAWINGS = Path(__file__).resolve().parents[1] / "examples" / "drawings"


@pytest.fixture()
def qapp():
    from PySide6 import QtWidgets

    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _page(service, language="tr"):
    from gearinspect.ui.history import HistoryPage

    page = HistoryPage(Translator(language), service)
    page.retranslate()
    page.reload()
    return page


# -- 05N: catalogue ---------------------------------------------------------------------------------


def test_every_catalogue_parameter_has_one_notation_matching_the_printed_symbol():
    assert set(notation.BY_NOTATION_ID) == set(parameters.BY_ID)
    for spec in parameters.PARAMETERS:
        v = notation.view(spec.id)
        assert v.known and v.symbol == spec.symbol, spec.id  # the layout's symbol, not a new one
        assert v.name("tr") == spec.name_tr and v.name("en") == spec.name_en
        assert v.description("tr") and v.description("en")
        assert v.standard_ref == spec.standard_ref  # as printed on the sheet; no edition added
        assert not v.engineer_reviewed  # wording awaits a gear engineer (docs/PARAMETER_DISPLAY.md)


def test_descriptions_carry_no_values_clauses_or_editions():
    for n in notation.NOTATIONS:
        for text in (n.description_en, n.description_tr):
            assert not re.search(r"\d", text.replace("z/8", "")), (n.id, text)  # no invented numbers
            assert "ISO" not in text and "§" not in text, (n.id, text)


def test_unconfirmed_items_are_not_interpreted():
    for pid in ("KLN_KON", "KLN_MFH_BETA", "G_C_ALPHA", "G_V_ALPHA_F"):
        v = notation.view(pid)
        assert not v.meaning_verified and v.group is notation.ParameterGroup.OTHER
        assert "not confirmed" in (v.description("en") or "") and "doğrulanmadı" in (v.description("tr") or "")


def test_symbols_have_real_subscripts_and_groups():
    assert notation.view("FH_ALPHA").symbol_html == "f<sub>Hα</sub>"
    assert notation.view("FH_BETA_VAR").symbol_html == "Var (f<sub>Hβ</sub>)"
    assert notation.view("FP_MAX").symbol_html == "f<sub>p</sub> max"
    assert notation.view("F_ALPHA").group is notation.ParameterGroup.PROFILE
    assert notation.view("F_BETA").group is notation.ParameterGroup.HELIX
    assert notation.view("B_FP").group is notation.ParameterGroup.PITCH
    assert notation.view("FR").group is notation.ParameterGroup.RUNOUT
    assert notation.view("RS").group is notation.ParameterGroup.TOOTH_THICKNESS
    order = sorted(["FR", "F_BETA", "FP_MAX", "F_ALPHA", "UNKNOWN_X"], key=notation.sort_key)
    assert order == ["F_ALPHA", "F_BETA", "FP_MAX", "FR", "UNKNOWN_X"]


def test_unknown_id_stays_visible_and_unexplained():
    v = notation.view("FP_SINGLE")  # synthetic drawing id, not in the catalogue
    assert not v.known and v.symbol == "FP_SINGLE" and v.name("tr") is None and v.description("en") is None
    assert notation.plain_label("FP_SINGLE", "tr") == "FP_SINGLE"


def test_running_text_shows_symbol_and_name_and_is_recognised_back():
    text = "FH_ALPHA diş 8; G_FH_ALPHA; FP_Z8; FP_SINGLE; xFH_ALPHA"
    shown = notation.humanize(text, "tr")
    assert shown.startswith("fHα (Profil eğim sapması) diş 8; fHα (GAMA: profil eğim sapması); Fp z/8 (")
    assert "FP_SINGLE" in shown and "xFH_ALPHA" in shown  # unknown ids and word parts untouched
    assert {"FH_ALPHA", "G_FH_ALPHA", "FP_Z8"} <= notation.ids_named(shown)


# -- 05N: screens, Excel ----------------------------------------------------------------------------


def test_analysis_detail_shows_symbol_name_group_and_device_symbol(s2_context, write_report, qapp):
    from gearinspect.ui import param_display

    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    page = _page(service, "tr")
    page.select_run(str(run.id))
    table = page.results_table
    first = [table.item(i, 0) for i in range(table.rowCount())]
    texts = [i.text() for i in first]
    assert all("_" not in t.split(" (cihazda")[0] for t in texts)  # no catalogue id as the name
    assert "Fα — Toplam profil sapması" in texts[0]
    assert "<sub>α</sub>" in first[0].data(param_display.HTML_ROLE)
    tip = first[0].toolTip()
    assert "DIN" not in tip or "baskı yılı varsayılmaz" in tip
    assert "Katalog kimliği: F_ALPHA" in tip and "mühendis incelemesi bekliyor" in tip
    groups = [table.item(i, 1).text() for i in range(table.rowCount())]
    assert groups == sorted(groups, key=["Profil", "Helis (yanak çizgisi)"].index)  # grouped
    assert isinstance(table.itemDelegateForColumn(0), param_display.SymbolDelegate)


def test_excel_parameter_cells_are_rich_text_and_the_id_stays_in_a_machine_column(s2_context, write_report,
                                                                                tmp_path):
    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "en")).run
    path = service.export_excel(str(run.id), tmp_path / "x.xlsx", "en")
    ws = technical_sheets(openpyxl.load_workbook(path, rich_text=True))[2]
    header = [c.value for c in ws[1]]
    cells = [ws.cell(row=r, column=2).value for r in range(2, ws.max_row + 1)]
    rich = [c for c in cells if isinstance(c, CellRichText)]
    assert rich and all(any(isinstance(b, TextBlock) and b.font.vertAlign == "subscript" for b in c) for c in rich)
    assert "Fα — Total profile deviation" in [str(c) for c in cells]
    ids = [ws.cell(row=r, column=header.index(PARAMETER_ID_HEADER) + 1).value for r in range(2, ws.max_row + 1)]
    assert set(ids) == {r.parameter_id for r in run.results}


def test_reference_archive_shows_symbols_and_stores_the_id(s2_context, qapp):
    from gearinspect.ui.reference_page import ReferencePage

    _, service = s2_context
    page = ReferencePage(Translator("tr"), service)
    page.retranslate()
    index = page.v_parameter.findData("FH_ALPHA")
    assert index > 0 and page.v_parameter.itemText(index) == "fHα — Profil eğim sapması"
    page.v_parameter.setCurrentIndex(index)
    assert page._form_key().parameter == "FH_ALPHA"  # noqa: SLF001 - the stored key is unchanged
    page.v_parameter.setCurrentText("SOMETHING_TYPED")
    assert page._form_key().parameter == "SOMETHING_TYPED"  # noqa: SLF001


def test_statistics_table_shows_symbols(s2_context, write_report, qapp):
    from gearinspect.ui import param_display
    from gearinspect.ui.parts import PartsPage

    _, service = s2_context
    part = service.create_part("SYN-0001", author="Test Engineer", revision="B")
    rev = service.parts.revisions(part.id)[0]
    for name in ("nok", "ok"):
        run = service.analyze_pdf(write_report(name, "tr")).run
        service.parts.link_run(str(run.id), part.id, author="Test Engineer", revision_id=rev.id)
    page = PartsPage(Translator("tr"), service)
    page.retranslate()
    page.refresh()
    page.select_part(part.id)
    tab = page.statistics
    names = [tab.table.item(i, 0).text() for i in range(tab.table.rowCount())]
    assert names and all("_" not in n for n in names)
    assert "Fα — Toplam profil sapması" in names
    assert "<sub>" in tab.table.item(0, 0).data(param_display.HTML_ROLE)
    assert tab.table.item(0, 0).data(Qt.ItemDataRole.UserRole) in {p.parameter_id for p in tab.stats.parameters}


# -- 04E: verdict layers ----------------------------------------------------------------------------


def test_missing_measurement_names_the_gap_and_leaves_every_row_its_own_verdict(s2_context, write_report):
    _, service = s2_context
    run = service.analyze_pdf(write_report("missing", "en")).run
    snap = to_jsonable(run)
    lay = verdict_layers.layers(snap)
    assert lay.report.verdict == "INSUFFICIENT_DATA" and lay.report.incomplete
    # the two measured rows keep their own OK; the gap is named, never turned into review of the others
    assert lay.report.counts == {"OK": 2}
    assert set(lay.report.missing) == set(run.scoped_verdict.missing_parameters) and lay.report.missing
    assert lay.overall == run.overall_verdict.value  # same rule as the engine
    assert lay.policy_kind == "NOMINAL_ONLY" and lay.nominal_only
    assert lay.uncertainty_given == 0 and lay.uncertainty_missing == 2


def test_layers_name_unverified_conflicting_and_not_comparable_rows():
    obs = [{"id": f"o{i}", "tooth": i, "flank": "LEFT", "value": "0.001", "uncertainty": None} for i in range(4)]
    results = [
        {"observation_id": "o0", "parameter_id": "F_ALPHA", "verdict": "OK", "reason_codes": ["WITHIN_LIMIT"]},
        {"observation_id": "o1", "parameter_id": "F_BETA", "verdict": "REVIEW_REQUIRED",
         "reason_codes": ["WITHIN_LIMIT", "UNVERIFIED_VALUE"]},
        {"observation_id": "o2", "parameter_id": "FH_ALPHA", "verdict": "REVIEW_REQUIRED",
         "reason_codes": ["LIMIT_EXCEEDED", "DEVICE_DISAGREEMENT"]},
        {"observation_id": "o3", "parameter_id": "FR", "verdict": "INSUFFICIENT_DATA",
         "reason_codes": ["MISSING_REQUIREMENT"]},
    ]
    snap = {"observations": obs, "results": results, "device_verdict": "OK", "human_disposition": "PENDING",
            "scoped_verdict": {"verdict": "REVIEW_REQUIRED", "scope": "REPORT_LIMITS", "missing_parameters": [],
                               "reason_codes": ["DEVICE_DISAGREEMENT"], "policy_id": "NOMINAL_ONLY",
                               "policy_version": "1", "nominal_only": True},
            "policy": {"id": "NOMINAL_ONLY", "version": "1", "kind": "NOMINAL_ONLY"}}
    lay = verdict_layers.layers(snap)
    assert lay.report.counts == {"OK": 1, "REVIEW_REQUIRED": 2, "INSUFFICIENT_DATA": 1}
    assert [r.parameter_id for r in lay.report.unverified] == ["F_BETA"]
    assert [r.parameter_id for r in lay.report.conflicting] == ["FH_ALPHA"]
    assert [r.parameter_id for r in lay.report.not_comparable] == ["FR"]
    assert lay.report.coverage_verified and lay.drawing is None and lay.overall == "REVIEW_REQUIRED"


def test_overall_matches_the_engine_for_every_scenario(s2_context, write_report):
    _, service = s2_context
    for name in ("ok", "nok", "disagreement", "missing"):
        run = service.analyze_pdf(write_report(name, "en")).run
        assert verdict_layers.layers(to_jsonable(run)).overall == run.overall_verdict.value, name


def test_four_separate_cards_and_the_layer_text(s2_context, write_report, qapp):
    _, service = s2_context
    run = service.analyze_pdf(write_report("missing", "tr")).run
    page = _page(service, "tr")
    page.select_run(str(run.id))
    cards = page.cards
    assert list(cards) == ["device", "program", "drawing", "human"]
    assert cards["program"].value.text() == "EKSİK"  # incomplete is named, not called OK or NOK
    assert "Ölçümler: 2 UYGUN (OK)" in cards["program"].note.text()
    assert cards["drawing"].value.text() == "Resim yok" and "eklenmedi" in cards["drawing"].note.text()
    assert cards["human"].value.text() == "BEKLİYOR"
    text = page.layers_text.text()
    assert "Eksik zorunlu ölçümler:" in text
    assert "eksik bir ölçüm diğer ölçümlerin kararını değiştirmez" in text
    assert "Karar kuralı: nominal karşılaştırma" in text and "NOMINAL_ONLY sürüm 1" in text
    assert "Bilinmeyen belirsizlik sıfır sayılmaz" in text and "açık karar" in text


def test_drawing_layer_is_its_own_card(s2_context, qapp):
    _, service = s2_context
    run = service.analyze_pdf(DRAWINGS / "SYNTHETIC_MISSING_EN_REPORT.pdf").run
    out = service.attach_drawing(str(run.id), DRAWINGS / "SYNTHETIC_MISSING_EN_DRAWING.pdf")
    new = out.run
    page = _page(service, "en")
    page.select_run(str(new.id))
    assert new.drawing is not None
    assert page.cards["drawing"].value.text() != "—"
    assert page.cards["drawing"].note.text().startswith("Scope: drawing requirements")
    lay = verdict_layers.layers(service.run_snapshot(str(new.id)))
    assert lay.drawing is not None and lay.overall == new.overall_verdict.value
    assert "Drawing:" in page.layers_text.text()
