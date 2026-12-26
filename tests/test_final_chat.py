"""Final round: each kind of question gets its own kind of answer; patterns between teeth; previous analysis.
Synthetic reports only."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from gearinspect.ai import findings as fm
from gearinspect.ai import focus as fc
from gearinspect.app import run_comparison as rc
from gearinspect.app.config import DataPaths
from gearinspect.app.services import AnalysisService, create_context
from gearinspect.knowledge_base import router
from gearinspect.localization import Translator
from gearinspect.synthetic.generator import render, scenario

TR, EN = Translator("tr"), Translator("en")


@pytest.fixture
def two_runs(tmp_path):
    ctx = create_context(DataPaths(tmp_path / "data"))
    service = AnalysisService(ctx.repository, ctx.paths)
    ids = []
    for key in ("ok", "nok"):
        (tmp_path / f"{key}.pdf").write_bytes(render(scenario(key, "tr")))
        ids.append(str(service.analyze_pdf(tmp_path / f"{key}.pdf").run.id))
    return service, ids


def ask(service, run_id, question, language="tr"):
    return service.ask_assistant(question, language, scope_run=run_id)


def test_a_short_question_gets_a_short_answer_without_records(two_runs):
    service, (_ok, nok) = two_runs
    a = ask(service, nok, "Fα nedir?")
    assert a.kind == "definition" and a.text.startswith("Fα — Toplam profil sapması") and a.sources == ()
    assert "µm" not in a.text and len(a.shown_text) < 300 and "standarttan alıntı değildir" in a.text
    b = ask(service, nok, "What is the difference between Fα and ffα?", "en")
    [(key, header, rows)] = b.tables
    assert key == "definitions" and len(header) == 3 and [r[0] for r in rows] == ["Fα", "ffα"]


def test_why_top_and_teeth_questions_are_answered_directly(two_runs):
    service, (_ok, nok) = two_runs
    assert ask(service, nok, "Bu parça neden uygunsuz?").shown_text.startswith(
        "Programın kararı uygun değil, çünkü 2 ölçüm limitini aşıyor")
    top = ask(service, nok, "En kritik 5 ölçümü göster")
    assert top.tables[0][0] == "table" and [r[2] for r in top.tables[0][2]] == ["8"] * 4  # rows, not parameters
    teeth = ask(service, nok, "Hangi dişlerde problem var?")
    assert teeth.shown_text.startswith("Tolerans dışı ölçümü olan dişler: diş 8 (2 ölçüm).")
    assert teeth.tables[0][2] == (("8", "2 / 4", "%124", "Fα (Toplam profil sapması), sağ yanak"),)
    assert "Profil ölçümleri toleransın" not in teeth.shown_text


def test_production_question_names_general_checks_and_no_cause(two_runs):
    service, (_ok, nok) = two_runs
    a = ask(service, nok, "Hangi üretim parametrelerini kontrol etmeliyim?")
    keys = [k for k, _v in a.sections]
    assert "process_checks" in keys and "hypotheses" not in keys and "table" not in keys
    assert "tezgâh ayarının kontrolü" in a.shown_text and "mühendis tarafından incelenmedi" in a.shown_text


def test_previous_analysis_of_the_same_part(two_runs):
    service, (ok, nok) = two_runs
    a = ask(service, nok, "Bu ölçümü önceki ölçümle karşılaştır")
    assert a.kind == "previous" and "0 → 2" in a.shown_text and "UYGUN (OK) → UYGUN DEĞİL (NOK)" in a.shown_text
    assert ("Fα", "%80", "%124", "+44 puan") in a.tables[0][2]
    assert "farklı iş parçalarına ait olabilir" in a.shown_text and "8 → 12.4 µm" in a.shown_text
    assert {s.object_id for s in a.sources} == {ok, nok} and "nok.pdf" not in a.shown_text
    first = ask(service, ok, "Compare with the previous measurement", "en")
    assert first.kind == "previous" and "No earlier analysis" in first.text and first.tables == ()


def _row(**kw):
    base = {"id": "a", "root_id": "a", "is_latest": True, "created_at": "2026-01-01", "is_synthetic": False,
            "archived": False, "part_id": None, "program_verdict": "OK", "file_name": "f"}
    return SimpleNamespace(**{**base, **kw})


def test_which_analysis_is_the_previous_one():
    now = _row(id="n", root_id="n", created_at="2026-05-01", part_id="P")
    older = _row(id="o", root_id="o", created_at="2026-03-01", part_id="P")
    rows = [now, older, _row(id="x", root_id="x", created_at="2026-04-01", part_id="Q"),  # another part
            _row(id="y", root_id="n", created_at="2026-04-02", part_id="P", is_latest=False),  # its own first version
            _row(id="z", root_id="z", created_at="2026-04-03", part_id="P", archived=True),
            _row(id="s", root_id="s", created_at="2026-04-04", part_id="P", is_synthetic=True),
            _row(id="l", root_id="l", created_at="2026-06-01", part_id="P")]  # later
    assert rc.previous_row(rows, "n", lambda r: None) is older
    assert rc.previous_row(rows, "n", lambda r: None, blocked=lambda r: r.id == "o") is None
    printed = {"a1": "AB-12 3", "a2": "ab-123", "a3": None}
    rows = [_row(id=k, root_id=k, created_at=f"2026-0{i}-01") for i, k in ((1, "a2"), (2, "a3"), (3, "a1"))]
    got = rc.previous_row(rows, "a1", lambda r: printed[r.id])
    assert got is None or got.id == "a2"
    assert rc.previous_row(rows, "a3", lambda r: printed[r.id]) is None  # an unknown part is never guessed


# -- patterns between teeth -------------------------------------------------------------------------------
def _tol(values, parameter="FH_ALPHA", flank="LEFT"):
    ranking = [{"rank": i, "parameter": parameter, "flank": flank, "tooth": t, "value": f"{v} µm", "limits": "-10 µm … 10 µm",
                "limit_used_percent": abs(v) * 10, "excess": None, "remaining": "1 µm", "verified": True}
               for i, (t, v) in enumerate(values, 1)]
    return {"tolerance": {"ranking": ranking, "counts": {}}, "run": {}}


def test_direction_is_an_observation_and_needs_three_teeth():
    ids = lambda s: {f.id: f.text for f in fm.findings(s, 5, TR)}  # noqa: E731
    same = ids(_tol([(1, -6), (9, -5), (17, -7)]))
    assert "aynı yönde: fHα sol yanak (−)" in same["same_direction"] and "kanıtlamaz" in same["same_direction"]
    assert "diş 9 %50, diş 17 %70" in same["tooth_spread"]
    mixed = ids(_tol([(1, -6), (9, 5), (17, 7)]))
    assert "mixed_direction" in mixed and "same_direction" not in mixed
    assert not {"same_direction", "mixed_direction", "tooth_spread"} & set(ids(_tol([(1, -6), (9, -5)])))
    assert not {"same_direction", "mixed_direction"} & set(ids(_tol([(1, 0), (9, -5), (17, -7)])))  # zero has none
    assert "same_direction" not in ids(_tol([(1, 6), (9, 5), (17, 7)], "F_ALPHA"))  # unsigned deviation


def test_drawing_and_report_difference_is_said():
    s = _tol([(1, -6)])
    s["run"] = {"program_verdict": "OK", "drawing_verdict": "NOK"}
    [d] = [f for f in fm.findings(s, 5, EN) if f.id == "drawing_differs"]
    assert "do not lead to the same result" in d.text and d.core
    s["run"]["drawing_verdict"] = "OK"
    assert not [f for f in fm.findings(s, 5, EN) if f.id == "drawing_differs"]


# -- what is asked -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("question,expected", [
    ("Hangi dişlerde problem var?", {fc.TOOTH}), ("Which teeth are bad?", {fc.TOOTH}),
    ("Hangi üretim parametrelerini kontrol etmeliyim?", {fc.PRODUCTION}),
    ("Which machine settings should I check?", {fc.PRODUCTION}),
])
def test_focus(question, expected):
    assert fc.focus(question) == expected


def test_gear_and_tooth_thickness_are_not_a_tooth_question():
    assert fc.TOOTH not in fc.focus("Bu dişli raporunu yorumla") | fc.focus("Diş kalınlığı değişimi nedir?")
    assert fc.PARAM in fc.focus("En kritik parametreler hangileri?") and fc.NEAR in fc.focus("en kritik 3 ölçüm")


def test_follow_up_keeps_the_subject():
    first = "Dudley'e göre profil hatalarının nedenleri nelerdir?"
    got = router.route("Peki helis?", previous=first)
    assert got.intent == router.KNOWLEDGE and got.request.names == ("Dudley",)
    ids = {c.id for c in got.concepts}
    assert "CAUSE" in ids and not any("ALPHA" in i or i == "PROFILE" for i in ids)
    assert router.route("Önceki soruyu tekrarla", has_run=True).intent != router.PREVIOUS
    assert router.route("Bu ölçümü önceki ölçümle karşılaştır").intent != router.PREVIOUS  # no analysis in view


@pytest.mark.parametrize(("question", "needs"), [
    ("raporu detaylı yorumla", True), ("En kritik 5 ölçümü göster", True), ("Bu parça neden uygunsuz?", True),
    ("Hangi dişlerde problem var?", True), ("Bu ölçümü önceki ölçümle karşılaştır", True),
    ("Show the most critical measurements", True), ("Hangi parçalar uygunsuz?", False), ("Kaç analiz var?", False),
    ("SYN-0001 raporunu yorumla", False), ("Fα nedir?", False), ("ISO 1328-1:2013 özetle", False), ("Merhaba", False)])
def test_a_question_about_one_analysis_is_recognised(question, needs):
    assert router.needs_one_analysis(question) is needs


def test_without_a_chosen_analysis_the_assistant_asks_which_one(two_runs):
    service, (ok, nok) = two_runs
    a = service.ask_assistant("raporu detaylı yorumla", "tr")
    assert a.kind == "which" and a.calls == () and a.sources == ()  # no model, nothing picked by the program
    assert "Hangi analizi" in a.text and "nok.pdf" in a.text and "ok.pdf" in a.text and nok not in a.text
    service.set_run_archived(ok, archived=True, author="Ada", reason="synthetic")
    assert [r.id for r in service.recent_analyses()] == [nok]
    assert service.ask_assistant("nok.pdf raporunu yorumla", "tr").kind != "which"
