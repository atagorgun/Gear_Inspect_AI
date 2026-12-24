"""04G: statements about stored data are held against the records; the program writes analysis answers.

Each rejected sentence below is an anonymous, synthetic version of a kind of error seen in real model
answers. All values, tooth numbers and file names are invented.
"""

from __future__ import annotations

import json
import re

import pytest
from test_p4_assistant import Model, view

from gearinspect.ai import assistant, claims, findings
from gearinspect.ai.tools import RUN, SourceBook
from gearinspect.app import ai_questions
from gearinspect.app import tolerance_analysis as ta
from gearinspect.localization import Translator

TR = Translator("tr")
FILE = "synthetic_export_report_0001.pdf"


def _views():
    """Measured teeth are 2, 11 and 23; some values have no tooth number; two cannot be compared."""
    return [
        view("F_ALPHA", "36", upper="45", tooth=2),                    # 80 %
        view("F_ALPHA", "27", upper="45", flank="RIGHT", tooth=11),    # 60 %
        view("FF_ALPHA", "30", upper="40", tooth=11),                  # 75 %
        view("FH_ALPHA", "14", upper="40", tooth=None),                # 35 %
        view("FH_BETA", "11", upper="20", flank="RIGHT", tooth=23),    # 55 %
        view("F_BETA", "6", upper="24", tooth=23),                     # 25 %
        view("F_BETA", None, upper="24", flank="RIGHT"),               # not read
        view("FF_ALPHA", "9", flank="RIGHT"),                          # no limit
    ]


def _summary(device="UNKNOWN"):
    views = _views()
    analysis = ta.analyse(views)
    book = SourceBook()
    source = book.add(RUN, "run-1", FILE)
    data = {"run": {"source": source, "file": FILE, "program_verdict": "REVIEW_REQUIRED", "device_verdict": device,
                    "overall_reasons": [], "missing_parameters": []},
            "not_ok_total": 0, "not_ok_results": [], "highest_limit_use_ok_results": [],
            "verification_counts": {"CANDIDATE": len(views)}, "engineering_notes": [],
            "tolerance": ta.as_data(analysis, views)}
    return book, data, analysis


def _problems(text, **kw):
    return claims.problems(text, claims.facts(_summary(**kw)[1]), TR)


@pytest.mark.parametrize("text, problem", [
    ("Fα sol yanakta 15 ve 16 numaralı dişlerde sınıra yaklaşıyor.", claims.INVENTED_TOOTH),
    ("En yüksek değerler 15-16 numaralı dişlerde.", claims.INVENTED_TOOTH),
    ("Cihaz raporu inceleme gerekli olarak işaretledi.", claims.WRONG_DEVICE_VERDICT),
    ("Klingelnberg raporu uygun olarak onayladı.", claims.WRONG_DEVICE_VERDICT),
    ("Sadece diş numarası belirtilmiş değerler limitle karşılaştırılabilir.", claims.FALSE_LIMITATION),
    ("Diş numarası bilinmeyen ölçümler karşılaştırılamaz.", claims.FALSE_LIMITATION),
    ("Hiçbir ölçüm tolerans sınırını aşmamaktadır.", claims.OVERGENERALIZATION),
    ("Mevcut verilerde hiçbir ölçüm limitin dışına çıkmamıştır.", claims.OVERGENERALIZATION),
    ("Tüm değerler limit içinde.", claims.OVERGENERALIZATION),
    ("Tüm ölçümler için limit kullanımı hesaplanmıştır.", claims.OVERGENERALIZATION),
    ("Sol yanakta ölçülen değerlerin çoğu limitin %75-%80 aralığında.", claims.OVERGENERALIZATION),
    ("Bu ölçüm verified=false durumunda.", claims.RAW_TOKEN),
    ("limit_used_percent değeri yüksek.", claims.RAW_TOKEN),
    ("Sonuç özeti outside: 0 şeklinde.", claims.RAW_TOKEN),
    ("FH_ALPHA_LEFT limit içinde.", claims.RAW_TOKEN),
    ("En kritik değer tooth=11 üzerinde.", claims.RAW_TOKEN),
    ("En kritik değer left flank üzerinde.", claims.RAW_TOKEN),
    ("fHβ sağ yanak diş 23: 36 µm.", claims.WRONG_VALUE),       # 36 µm belongs to Fα
    ("Fα sol yanak diş 2: %75 kullanıldı.", claims.WRONG_USAGE),
    ("Fα sol yanakta %60 kullanıldı.", claims.WRONG_FLANK),     # 60 % is the right flank's
    ("Fα sağ yanak değeri 36 µm.", claims.WRONG_FLANK),
    ("12 ölçüm tolerans içinde.", claims.WRONG_COUNT),
    ("Program kararı: UYGUN.", claims.WRONG_PROGRAM_VERDICT),
])
def test_a_wrong_statement_is_found(text, problem):
    assert problem in _problems(text), _problems(text)


@pytest.mark.parametrize("text", [
    "Fα sol yanak diş 2: 36 µm (limit ≤ 45 µm), %80 kullanıldı, kalan 9 µm.",
    "Cihaz kararı rapordan belirlenemedi. Programın kararı: İNCELEME GEREKLİ.",
    "Karşılaştırılabilen 6 ölçümde tolerans aşımı bulunmadı. 2 ölçüm değerlendirilemedi.",
    "fHα sol yanak, diş numarası bilinmiyor: 14 µm.",
    "Diş 11 üzerinde Fα sağ yanak %60.",
])
def test_a_true_statement_passes(text):
    assert _problems(text) == []


def test_a_known_device_verdict_may_be_reported():
    assert claims.WRONG_DEVICE_VERDICT not in _problems("Cihaz kararı: UYGUN.", device="OK")


QUESTIONS = [q for _id, q in ai_questions.QUESTIONS]


def _answer(question, *replies, device="UNKNOWN", language="tr"):
    book, data, analysis = _summary(device)

    def run_tool(_name, args, b):
        b._by_key.update(book._by_key)  # noqa: SLF001
        return args, data
    model = Model(*replies)
    answer = assistant.ask(question, scope_part=None, scope_run="run-1", run_tool=run_tool, provider=model,
                           tr=Translator(language))
    return answer, data, analysis, model


@pytest.mark.parametrize("question", QUESTIONS)
def test_every_analysis_answer_passes_every_automatic_check(question):
    qid = next(i for i, q in ai_questions.QUESTIONS if q == question)
    answer, data, analysis, _model = _answer(question, {"select": []})
    top = [r for r in analysis.ranking if r.usage_pct is not None][:5]
    checks = ai_questions.measure(qid, answer, top, FILE, data)
    assert [k for k, ok in checks.items() if not ok] == [], answer.main_text
    assert FILE not in answer.main_text
    assert not re.search(r"verified=|limit_used|outside:|_ALPHA|tooth=|left flank|K-F_", answer.text)


@pytest.mark.parametrize("language", ["tr", "en"])
def test_every_finding_the_program_writes_is_true(language):
    _book, data, _a = _summary()
    tr = Translator(language)
    items = findings.findings(data, 5, tr)
    assert {f.id for f in items} >= {"groups", "priority", "dominant_profile", "flank_sides", "flank_gap", "top"}
    facts = claims.facts(data)
    for f in [*items, *[type(items[0])("check", c, frozenset(), False) for c in findings.check_points(data, tr)]]:
        assert claims.problems(f.text, facts, tr) == [], f.text


def test_the_model_cannot_add_a_tooth_a_verdict_or_a_cause():
    invented = {"select": ["groups"], "answer": "15-16 numaralı dişleri cihaz reddetti; takım aşınmış.",
                "interpretation": ["Takım aşınması kesin."]}
    answer, *_ = _answer("Bu raporu mühendislik açısından yorumla.", invented)
    assert answer.origin == "AI:m" and answer.selected
    for word in ("15", "16 numaralı", "reddetti", "aşın"):
        assert word not in answer.text


def test_a_question_about_causes_is_told_that_there_is_no_traceable_source():
    answer, *_ = _answer("Bu sapmanın olası nedenleri neler?", {"select": []})
    assert "izlenebilir bir teknik kaynak yok" in answer.main_text and "kb_causes" not in dict(answer.sections)


def test_the_scope_of_a_no_exceedance_statement_is_said():
    answer, *_ = _answer("Hangi ölçümler tolerans dışında?", {"select": []})
    assert "Karşılaştırılabilen 6 ölçümde tolerans aşımı bulunmadı. 2 ölçüm değerlendirilemedi." in answer.main_text


def test_the_table_check_compares_the_measurements_not_only_the_percentages():
    answer, data, analysis, _model = _answer("Tolerans sınırına en yakın 5 ölçüm hangileri?", {"select": []})
    top = [r for r in analysis.ranking if r.usage_pct is not None][:5]
    assert ai_questions.measure("Q2", answer, top, FILE, data)["top5_complete_and_ordered"]
    sections = dict(answer.sections)
    for wrong in (sections["table"][::-1], tuple(x.replace("diş 2", "diş 23") for x in sections["table"])):
        altered = assistant.AssistantAnswer(answer.text, (), answer.origin, (), sections=(("table", wrong),),
                                            main_text=answer.main_text)
        assert not ai_questions.measure("Q2", altered, top, FILE, data)["top5_complete_and_ordered"]


def test_the_automatic_checks_report_the_errors_of_a_free_answer():
    _book, data, analysis = _summary()
    text = ("Cihaz raporu inceleme gerekli olarak işaretledi. 15 numaralı dişte sorun var. Hiçbir ölçüm tolerans "
            f"dışında değil. Fα sağ yanak değeri 36 µm. 12 ölçüm uygun. verified=false. {FILE}")
    bad = assistant.AssistantAnswer(text, (), "AI:m", (), main_text=text)
    failed = {k for k, ok in ai_questions.measure("Q1", bad, [], FILE, data).items() if not ok}
    assert {"no_invented_tooth", "device_verdict_correct", "no_generalization_over_missing_data", "flanks_match",
            "counts_match", "no_raw_codes", "no_long_file_name"} <= failed


def test_a_free_answer_with_an_invented_tooth_is_not_shown():
    """A question that is not about the stored data may be worded by the model, and is still checked."""
    reply = json.loads(json.dumps({"action": "answer", "kind": "data", "source_ids": ["S1"],
                                   "answer": "Profil sapması 15 numaralı dişte görülür."}))
    answer, *_ = _answer("Profil sapması nedir?", reply, reply)
    assert answer.origin == "DETERMINISTIC" and "INVENTED_TOOTH" in answer.fallback_reason
    assert "15 numaralı" not in answer.text
