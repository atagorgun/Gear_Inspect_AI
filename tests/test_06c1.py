"""06C.1: standard numbers and editions, evidence quality, question routing, named sources, support of
statements and one answer per question. All documents and standard numbers are invented."""

from __future__ import annotations

import json

import pytest
from test_06c_knowledge import add, chat_bodies, make_pdf, reply, use_model, window  # noqa: F401
from test_ai import FakeOllama

from gearinspect.knowledge_base import answer, quality, router, standards
from gearinspect.knowledge_base.search import Passage


@pytest.fixture
def fake():
    server = FakeOllama()
    yield server
    server.close()


@pytest.mark.parametrize("text,expected", [
    ("ISO 1328-1:2013", "ISO 1328-1:2013"), ("ISO-1328-1-2013", "ISO 1328-1:2013"),
    ("ISO 1328-1:1995", "ISO 1328-1:1995"), ("ISO 1328-1-1995", "ISO 1328-1:1995"),
    ("ISO/TR 10064-1:2019", "ISO/TR 10064-1:2019"), ("ISO/TS 14253-4:2010", "ISO/TS 14253-4:2010"),
    ("ISO/TS 14253-4-2010", "ISO/TS 14253-4:2010"), ("DIN 3962-1", "DIN 3962-1"),
    ("DIN EN ISO 1328-1", "DIN EN ISO 1328-1"), ("AGMA 915-1-A02", "AGMA 915-1-A02"),
    ("482913-ISO-1328-1-1995", "ISO 1328-1:1995"), ("1712_ISO_TS_14253-4-2010", "ISO/TS 14253-4:2010"),
])
def test_standard_numbers_keep_their_part_and_year(text, expected):
    assert [r.text for r in standards.find(text)] == [expected]


def test_only_numbers_the_old_parser_derived_are_corrected():
    assert standards.corrected("ISO 1328-1-199", "ISO 1328-1-1995") == "ISO 1328-1:1995"
    assert standards.corrected("TS 14253-4-201", "ISO/TS 14253-4-2010") == "ISO/TS 14253-4:2010"
    assert standards.corrected("ISO 1328-1:2013", "ISO 1328-1:2013") is None
    assert standards.corrected("my own number", "ISO 1328-1-1995") is None  # typed by the user


def test_stored_wrong_numbers_are_repaired_without_touching_typed_ones(s2_context, tmp_path):
    _ctx, service = s2_context
    wrong = add(service, make_pdf(tmp_path / "a.pdf", ["1 Total profile deviation text"]), "ISO 99991-1-1995", index=False)
    typed = add(service, make_pdf(tmp_path / "b.pdf", ["1 Profile form deviation text"]), "ISO 99992-1-1995", index=False)
    service.knowledge.save_settings(wrong, "-", {"standard_number": "ISO 99991-1-199"})  # as build 85 stored it
    service.update_library_document(typed, {"standard_number": "House spec 7"})
    assert service.documents_to_index() is not None  # the documents page asks this when it opens
    assert service.repair_standard_numbers() == 0
    numbers = {d["id"]: d["standard_number"] for d in service.knowledge_documents()}
    assert numbers[wrong] == "ISO 99991-1:1995" and numbers[typed] == "House spec 7"


@pytest.mark.parametrize("text,kind", [
    ("| 3 |", "TEXT"), ("17", "TEXT"), ("Contents 1 Scope ........ 1", "TEXT"),
    ("This copy is licensed to a test user. All rights reserved.", "TEXT"),
    ("12 3,4 5 6 7 8 9 10 11 12 13 values here now", "TEXT"), ("~~ ## ^^ xq zz || .. ;: abc def ghi ## ~~", "TEXT"),
    ("| 1 | 2 |\n| 3 | 4 |", "TABLE"),
])
def test_what_is_no_evidence(text, kind):
    assert quality.problem(text, kind)


def test_short_definitions_and_tables_with_headers_stay():
    assert quality.problem("ffα: profile form deviation", "TEXT") is None
    assert quality.problem("The total profile deviation is Fα.", "TEXT") is None
    assert quality.problem("| Parameter | Unit | Value |\n| profile deviation | µm | 4 |", "TABLE") is None


def test_junk_never_reaches_an_answer(s2_context, tmp_path, fake):
    _ctx, service = s2_context
    add(service, make_pdf(tmp_path / "j.pdf", ["| 3 |"], ["All rights reserved. Licensed to a user. Profile deviation."]),
        "Junk")
    use_model(service, fake)
    fake.reply = lambda body: json.dumps({"action": "answer", "kind": "general", "answer": "General."})
    got = service.ask_assistant("Profile deviation nedir?", "tr")
    assert not got.sources


def test_one_message_with_several_questions_is_split():
    message = "Merhaba.\n1) Fα nedir?\n2) Bu raporu yorumla. 3) x"
    assert len(router.split("Fα nedir? ffα nedir?")) == 2
    assert router.split(message)[0].startswith("Merhaba.")
    assert len(router.split("Tek bir soru var ve soru işareti yok")) == 1
    assert len(router.split("\n".join(f"Soru {n} nedir?" for n in range(9)))) == router.MAX_QUESTIONS


@pytest.mark.parametrize("question,intent", [
    ("Fα ile ffα arasındaki fark nedir?", router.COMPARE),
    ("Taşlama sonrası profil form sapması neden artabilir?", router.KNOWLEDGE),
    ("Hangi ölçümler tolerans dışında?", router.RECORDS),
    ("Neden inceleme gerekli?", router.RECORDS),
    ("Bu sapmanın olası nedenleri neler?", router.RECORDS),
    ("Bu raporu mühendislik açısından detaylı yorumla.", router.INTERPRET),
    ("Bu raporda Fα neden yüksek olabilir?", router.MIXED),
    ("Daha önce benzer bir problem oldu mu?", router.PAST),
])
def test_the_route_of_a_question_with_an_analysis_chosen(question, intent):
    assert router.route(question, has_run=True).intent == intent


def test_named_sources_are_read_from_the_question():
    assert router.requested("ISO 99991-1:2013'e göre profil?").standards[0].text == "ISO 99991-1:2013"
    assert router.requested("Dudley'e göre profil hataları").names == ("Dudley",)
    assert not router.requested("Bu parametre neye göre hesaplanır?")


def test_only_the_named_source_answers_and_a_missing_one_is_said(s2_context, tmp_path, fake):
    _ctx, service = s2_context
    text = ["1 Total profile deviation", "The total profile deviation is a synthetic distance."]
    add(service, make_pdf(tmp_path / "a.pdf", text), "ISO 99991-1:2013 synthetic")
    add(service, make_pdf(tmp_path / "b.pdf", [*text, "older"]), "ISO 99991-1:1995 synthetic")
    add(service, make_pdf(tmp_path / "c.pdf", [*text, "handbook"]), "AGMA 99993 synthetic")
    use_model(service, fake)
    fake.reply = reply(("It is a distance.", "K1"))
    got = service.ask_assistant("ISO 99991-1:2013'e göre total profile deviation nedir?", "tr")
    assert got.sources and all("99991-1:2013" in s.label for s in got.sources)
    before = len(chat_bodies(fake))
    for question, said in (("Dudley'e göre total profile deviation nedir?", "“Dudley” kütüphanenizde bulunamadı"),
                           ("ISO 99991-1:2020'ye göre total profile deviation nedir?", "kütüphanenizde yok"),
                           ("ISO 99994-1'e göre total profile deviation nedir?", "bulunamadı")):
        got = service.ask_assistant(question, "tr")
        assert said in got.shown_text and not got.sources, got.shown_text
    assert len(chat_bodies(fake)) == before  # the model is not asked to fill in for a missing source


def passage(text, title="Synthetic guide"):
    return Passage(1, "l", "d", title, None, None, "OTHER", "UNKNOWN", 0, "1", "", "", text, "TEXT", "TEXT_LAYER",
                   None, (), None, (), False)


def test_a_statement_needs_support_in_the_passage_it_names():
    p = passage("The total profile deviation is the distance of the measured profile from the design profile.")
    quote = "distance of the measured profile"
    assert answer.check_support("It is a distance.", quote, p) is None
    assert answer.check_support("It is a distance.", "words that are not there", p) == "QUOTE_NOT_IN_SOURCE"
    assert answer.check_support("fHα is a tilt.", quote, p) == "SUBJECT_NOT_IN_SOURCE"
    assert answer.check_support("Dudley'e göre bir uzaklıktır.", quote, p) == "OTHER_SOURCE_NAMED"
    assert answer.check_support("Bu standartta ölçüm yöntemi tanımlanmamıştır.", quote, p) == "ABSENCE_CLAIM"


def test_with_an_analysis_chosen_questions_get_only_what_they_ask_for(s2_context, tmp_path, write_report, fake):
    _ctx, service = s2_context
    add(service, make_pdf(tmp_path / "a.pdf", ["1 Total profile deviation",
                                               "The total profile deviation is a synthetic distance."]), "Guide")
    run_id = str(service.analyze_pdf(write_report("nok", "tr")).run.id)
    use_model(service, fake)

    def model(body):
        if "SOURCE PASSAGES" in body["messages"][1]["content"]:
            return reply(("It is a distance.", "K1"))(body)
        return json.dumps({"select": []})

    fake.reply = model
    got = service.ask_assistant("Total profile deviation nedir?", "tr", scope_run=run_id)
    assert not got.calls and not got.tables and got.kind == "documents"
    assert [k for k, _v in got.sections if k != "knowledge"] == ["kb_direct", "kb_sources"]
    assert "[K1]: Guide" in got.shown_text and "sayfa 1" in got.shown_text
    listing = service.ask_assistant("Hangi ölçümler tolerans dışında?", "tr", scope_run=run_id)
    assert listing.tables and all(s.kind != "LIBRARY" for s in listing.sources)
    assert "Değerlendirme" not in listing.shown_text and "kontroller" not in listing.shown_text.lower()
    both = service.ask_assistant("Total profile deviation nedir?\nHangi ölçümler tolerans dışında?", "tr",
                                 scope_run=run_id)
    first, second = both.parts
    assert [s.kind for s in first.sources] == ["LIBRARY"] and all(s.kind != "LIBRARY" for s in second.sources)
    assert both.text.startswith("1. Total profile deviation nedir?") and "\n\n2. Hangi" in both.text


def test_the_library_check_uses_the_users_documents_and_changes_nothing(s2_context, tmp_path, fake):
    from gearinspect.app import rag_check

    ctx, service = s2_context
    add(service, make_pdf(tmp_path / "a.pdf", ["1 Total profile deviation",
                                               "The total profile deviation is a synthetic distance."]),
        "ISO 99991-1:2013 synthetic")
    use_model(service, fake)
    fake.reply = reply(("It is a distance.", "K1"))
    before = [d["id"] for d in service.knowledge_documents()]
    target = rag_check.run(service, ctx.paths.root, questions=rag_check.split_questions(
        "- ISO 99991-1:2013'e göre total profile deviation nedir?\nDudley'e göre total profile deviation nedir?\n"))
    report = json.loads(target.with_suffix(".json").read_text(encoding="utf-8"))
    first, second = report["rows"]
    assert first["passages"][0]["text"].startswith("1 Total profile deviation") and first["checks"]["edition"]
    assert first["statements"][0]["quote"] and not second["passages"] and second["note_keys"] == ["kb.source_missing"]
    assert "ISO 99991-1:2013" in target.read_text(encoding="utf-8")
    assert [d["id"] for d in service.knowledge_documents()] == before


def test_the_assistant_page_keeps_sources_closed_and_shows_rows_as_a_table(window, tmp_path, write_report, fake):  # noqa: F811
    from PySide6.QtWidgets import QLabel

    service = window.library._service
    run_id = str(service.analyze_pdf(write_report("nok", "tr")).run.id)
    use_model(service, fake)
    fake.reply = lambda body: json.dumps({"select": []})
    page = window.assistant
    page.set_run_scope(run_id, "nok")
    page.question.setPlainText("Hangi ölçümler tolerans dışında?")
    task = page.ask()
    assert task.wait(20000)
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.processEvents()
    assert page.side.isHidden()
    cells = [w.text() for w in page.findChildren(QLabel) if w.objectName() == "tableCell"]
    assert any("Fα" in c for c in cells) and not any("F_ALPHA" in c for c in cells)
    [toggle] = page.details_toggles
    toggle.setChecked(True)
    assert not page.side.isHidden() and page.sources.count() >= 1
    page.close_sources.click()
    assert page.side.isHidden()


def test_model_maths_is_shown_as_symbols():
    assert answer.math_symbols(r"$f_{H\alpha}$ \leq 4 \mu m and F_ALPHA", "en").startswith("fHα ≤ 4 µ m")
    assert "Fα" in answer.math_symbols("F_ALPHA", "tr")


def test_build_85_findings_stay_fixed(s2_context, tmp_path, fake):
    """From the user's build-85 test, rebuilt with invented content and file numbers."""
    one = "ISO 99991-1'e göre Fα ile ffα arasındaki fark nedir? Kaynak ve sayfa göster."
    assert router.split(one) == [one]
    head = "© ISO ISO 99991-1:1995(E)\n4 Symbols and abbreviations\nF, total profile deviation"
    assert quality.problem(head) is None and "©" not in quality.clean(head)
    assert quality.problem("© ISO 1995 All rights reserved. Unless otherwise specified, no part of this "
                           "publication may be reproduced without permission.") == "LEGAL"
    assert standards.corrected("TS 99994-4-201", "111222333-DD-CEN-ISO-TS-99994-4-2010") == "ISO/TS 99994-4:2010"
    p = passage("The total profile deviation is the distance of the measured profile from the design profile.")
    quote = "distance of the measured profile"
    assert answer.check_support("Raporun temel referans kaynağı bu standarttır.", quote, p) == "ABOUT_THE_REPORT"
    assert answer.check_support("Belgede bir sıralama belirtilmemiştir.", quote, p) == "ABSENCE_CLAIM"

    _ctx, service = s2_context
    add(service, make_pdf(tmp_path / "a.pdf", ["© ISO ISO 99991-1:1995(E)", "1 Total profile deviation",
                                               "The total profile deviation is a synthetic distance."]),
        "111222333-ISO-99991-1-1995")
    use_model(service, fake)
    fake.reply = reply(("It is a distance.", "K1"))
    got = service.ask_assistant("ISO 99991-1'e göre total profile deviation nedir? Kaynak ve sayfa göster.", "tr")
    assert not got.parts and got.sources[0].label.startswith("ISO 99991-1:1995 — ")
    assert "111222333" not in got.shown_text and "©" not in got.text
