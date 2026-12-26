"""06C.2: reading order, standard names, program-made sentence ids, honest results. Synthetic documents only."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from gearinspect.app import rag_check
from gearinspect.app.services import AnalysisService
from gearinspect.knowledge_base import answer, indexer, router, scope, standards, terms
from gearinspect.knowledge_base.search import Passage
from gearinspect.localization import Translator
from gearinspect.ocr.tesseract import OcrSettings
from gearinspect.synthetic.pdf_writer import TextItem, build_image_pdf, build_pdf
from test_06c_knowledge import (  # noqa: F401 - fixtures
    FakeTesseract, add, chat_bodies, fake, found, make_pdf, render_scan, use_model)

LEFT = ["5 Profile deviations", "The total profile deviation is the distance", "between two design profiles that",
        "enclose the measured profile in the", "evaluation range of the tooth flank.", "5.1 Slope",
        "The profile slope deviation is caused", "by a wrong pressure angle of the tool", "or by the machine setting."]
RIGHT = ["6 Helix deviations", "The total helix deviation is measured", "along the face width of the gear on",
         "both flanks and is influenced by the", "alignment of the workpiece axis when", "it is clamped.", "6.1 Form",
         "The helix form deviation shows feed", "marks and waviness of the flank."]


def two_columns(path, *, head="Synthetic gear guide with a title across both columns of this page"):
    items = [TextItem(60, 50, head)] if head else []
    for i, (a, b) in enumerate(zip(LEFT, RIGHT, strict=True)):
        items += [TextItem(50, 90 + 16 * i, a), TextItem(320, 90 + 16 * i, b)]
    path.write_bytes(build_pdf([items]))
    return path


# -- reading ---------------------------------------------------------------------------------------------
def test_two_columns_are_read_one_after_the_other(s2_context, tmp_path):
    _ctx, service = s2_context
    library_id = add(service, two_columns(tmp_path / "c.pdf"), "Two columns")
    rows = service.knowledge._rows("SELECT * FROM kb_chunks WHERE library_id = ? ORDER BY id", (library_id,))  # noqa: SLF001
    text = "\n".join(r["text"] for r in rows)
    assert "distance between two design profiles that enclose the measured profile" in text
    assert "measured along the face width of the gear on both flanks" in text
    assert text.index("machine setting") < text.index("6 Helix") and "distance The total helix" not in text
    assert {r["clause"] for r in rows} >= {"5", "5.1", "6", "6.1"}
    # a sub-clause is also found by the title above it, without claiming that title as its own
    sub = next(r for r in rows if r["clause"] == "6.1")
    assert sub["norm"].startswith("helix deviations") and not sub["text"].startswith("6 ")


def test_a_list_of_values_in_two_places_is_not_two_columns(s2_context, tmp_path):
    _ctx, service = s2_context
    lines = [TextItem(50, 60 + 16 * i, f"Parameter number {i}") for i in range(12)]
    lines += [TextItem(330, 60 + 16 * i, f"{i}.5 mm") for i in range(12)]
    (tmp_path / "v.pdf").write_bytes(build_pdf([lines]))
    library_id = add(service, tmp_path / "v.pdf", "Values")
    text = service.knowledge.page_texts(library_id)[0][1]
    assert "Parameter number 3 3.5 mm" in text


def test_running_heads_are_left_out_and_the_printed_page_number_is_kept(s2_context, tmp_path):
    _ctx, service = s2_context
    body = "The total profile deviation of page {} is a synthetic distance of the flank."
    pages = [[TextItem(60, 30, "Synthetic licence line of this document"), TextItem(60, 200, body.format(n)),
              TextItem(60, 815, f"© ISO 2099 – All rights reserved {n + 4}")] for n in range(1, 6)]
    (tmp_path / "h.pdf").write_bytes(build_pdf(pages))
    library_id = add(service, tmp_path / "h.pdf", "Heads")
    rows = service.knowledge._rows("SELECT * FROM kb_chunks WHERE library_id = ? AND page_index = 4",  # noqa: SLF001
                                   (library_id,))
    assert rows and all("licence line" not in r["text"] and "©" not in r["text"] for r in rows)
    assert {r["printed_page"] for r in rows} == {"9"}


def test_an_index_of_an_older_version_is_rebuilt_from_the_stored_file(s2_context, tmp_path):
    _ctx, service = s2_context
    path = two_columns(tmp_path / "c.pdf")
    library_id = add(service, path, "Two columns")
    path.unlink()  # the program has its own copy
    service.knowledge.set_state(library_id, index_version=1)
    assert [d["id"] for d in service.documents_to_index()] == [library_id]
    service.index_library()
    assert service.documents_to_index() == [] and found(service, "total helix deviation")
    assert service.knowledge.state(library_id)["index_version"] == indexer.INDEX_VERSION


def test_document_state_unread_pages_and_retry_with_ocr(s2_context, tmp_path):
    ctx, service = s2_context
    text = make_pdf(tmp_path / "t.pdf", ["Total profile deviation"])
    scan = render_scan(text)
    (tmp_path / "scan.pdf").write_bytes(build_image_pdf([scan, scan]))
    no_ocr = AnalysisService(ctx.repository, ctx.paths, ocr=None)
    library_id = add(no_ocr, tmp_path / "scan.pdf", "Scanned")
    state = no_ocr.library_document_state(library_id)
    assert state.pages == 2 and state.read == 0 and state.unread == (1, 2) and "UNREAD_PAGES" in state.reasons
    assert no_ocr.retry_unread_pages(library_id) == 0
    status = SimpleNamespace(available=True, version="0.0-fake")
    ocr = SimpleNamespace(status=lambda: status, engine=FakeTesseract, settings=OcrSettings())
    with_ocr = AnalysisService(ctx.repository, ctx.paths, ocr=ocr)
    assert with_ocr.retry_unread_pages(library_id) == 2
    state = with_ocr.library_document_state(library_id)
    assert (state.read, state.ocr, state.unread) == (2, 2, ()) and state.passages == 2 and state.updated_at
    assert with_ocr.knowledge.document(library_id)["status"] in indexer.USABLE


def test_copies_are_shown_and_never_deleted(s2_context, tmp_path):
    _ctx, service = s2_context
    body = ["1 Total profile deviation",
            "The total profile deviation is a long synthetic sentence about flanks."]
    a = add(service, make_pdf(tmp_path / "a.pdf", body), "Guide")
    b = add(service, make_pdf(tmp_path / "b.pdf", [*body, ""], ["x"]), "Guide copy")
    add(service, make_pdf(tmp_path / "c.pdf", ["2 Runout", "Runout is something else in this synthetic document."]), "Other")
    assert service.library_document_state(a).duplicates == ("Guide copy",)
    assert service.library_document_state(b).duplicates == ("Guide",)
    assert len(service.knowledge_documents()) == 3
    assert len(found(service, "total profile deviation")) == 1  # the same text is not shown twice


# -- standard names ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,shown,key,year", [
    ("DIN ISO 1328-1:2018", "DIN ISO 1328-1:2018", ("ISO", "1328-1"), "2018"),
    ("TS EN ISO 14253-1:2017", "TS EN ISO 14253-1:2017", ("ISO", "14253-1"), "2017"),
    ("BS EN ISO/TS 14253-4", "BS EN ISO/TS 14253-4", ("ISO/TS", "14253-4"), None),
    ("ANSI/AGMA 2015-1-A01", "ANSI/AGMA 2015-1-A01", ("AGMA", "2015-1"), "2001"),
    ("AGMA 2000-A88", "AGMA 2000-A88", ("AGMA", "2000"), "1988"),
    ("ANSI/AGMA ISO 1328-1-B14", "ANSI/AGMA ISO 1328-1-B14", ("ISO", "1328-1"), "2014"),
    ("DIN 3962-1:1978", "DIN 3962-1:1978", ("DIN", "3962-1"), "1978"),
])
def test_bodies_adoptions_and_years(text, shown, key, year):
    [ref] = standards.find(text)
    assert (ref.text, ref.key, ref.year) == (shown, key, year)


def test_different_documents_and_editions_are_never_the_same():
    def one(text):
        return standards.find(text)[0]

    assert one("ISO 1328-1:1995").year != one("ISO 1328-1:2013").year
    assert one("ISO 14253-1").key != one("ISO/TS 14253-4").key and one("TS 14253-4").key != one("ISO 14253-1").key
    assert one("DIN ISO 1328-1").adoption_of(one("ISO 1328-1")) and not one("DIN 3962-1").adoption_of(one("ISO 1328-1"))
    assert standards.find("en 1500 mikron ve en 200 parça") == []


def test_an_adoption_is_used_as_a_candidate_and_said(s2_context, tmp_path):
    _ctx, service = s2_context
    add(service, make_pdf(tmp_path / "a.pdf", ["1 Total profile deviation", "It is a synthetic distance of the flank."]),
        "DIN ISO 99991-1:2018 synthetic")
    for question in ("ISO 99991-1'e göre toplam profil sapması nedir?", "99991-1'e göre toplam profil sapması nedir?"):
        got = scope.resolve(service.knowledge, router.requested(question))
        assert got.ids and [k for k, _v in got.notes] == ["kb.source_candidate"], question
    assert scope.resolve(service.knowledge, router.requested("ISO 99991-1:2013'e göre?")).missing
    direct = scope.resolve(service.knowledge, router.requested("DIN ISO 99991-1:2018'e göre?"))
    assert direct.ids and not direct.notes


# -- sentence ids -----------------------------------------------------------------------------------------------
def passage(text, **kw):
    return Passage(1, "l", "d", kw.pop("title", "Synthetic guide"), None, None, "OTHER", "UNKNOWN", 0, "1", "", "",
                   text, "TEXT", "TEXT_LAYER", None, (), None, kw.pop("matched", ()), False)


class Model:
    model = "m"
    name = "m"

    def __init__(self, *replies):
        self.replies, self.prompts, self.schemas = list(replies), [], []

    def context_window(self):
        return 4096

    def generate_json(self, _system, prompt, schema, *, cancel=None):
        self.prompts.append(prompt)
        self.schemas.append(schema)
        return self.replies.pop(0)


TEXT = ("The total profile deviation is the distance of the measured profile. "
        "A poor surface finish is often caused by a worn grinding wheel.")


def test_the_program_fetches_the_quote_of_the_cited_sentence():
    model = Model({"statements": [{"text": "Kötü yüzey bitkisi aşınmış taşlama taşından kaynaklanır. [K1.2]",
                                   "sentences": ["K1.2"]}]})
    got, problem, dropped = answer.model_statements("Neden?", (passage(TEXT),), model, Translator("tr"))
    assert problem is None and dropped == 0
    assert got[0].quote == "A poor surface finish is often caused by a worn grinding wheel." and got[0].sentences == ("K1.2",)
    assert got[0].text == "Kötü yüzey kalitesi aşınmış taşlama taşından kaynaklanır."
    assert model.schemas[0]["properties"]["statements"]["items"]["properties"]["sentences"]["items"]["enum"] == ["K1.1", "K1.2"]
    assert "surface finish = yüzey kalitesi" in model.prompts[0]


def test_ids_are_stable_and_an_unknown_id_is_never_used():
    p = passage(TEXT)
    assert answer.sentences(p) == answer.sentences(p) and len(answer.sentences(p)) == 2
    model = Model({"statements": [{"text": "It is a distance.", "sentences": ["K7.1"]}]},
                  {"statements": [{"text": "It is a distance.", "sentences": ["K1.1"]}]})
    rejected = []
    got, problem, dropped = answer.model_statements("?", (p,), model, Translator("en"), rejected=rejected)
    assert len(got) == 1 and problem is None and dropped == 1 and rejected == ["?:SENTENCE_UNKNOWN"]
    assert "sentence ids that do not exist" in model.prompts[1]  # asked once more, with the reason


def test_after_two_rejections_nothing_unverified_is_shown():
    bad = {"statements": [{"text": "The limit is 12 µm.", "sentences": ["K1.1"]}]}
    model = Model(bad, bad)
    got, problem, dropped = answer.model_statements("?", (passage(TEXT),), model, Translator("en"))
    assert (got, problem, dropped) == ([], "AI_ANSWER_REJECTED:UNSUPPORTED", 2) and len(model.prompts) == 2


def test_the_reader_gets_the_source_text_when_the_model_fails(s2_context, tmp_path, fake):  # noqa: F811
    _ctx, service = s2_context
    add(service, make_pdf(tmp_path / "a.pdf", ["1 Total profile deviation", "It is a synthetic distance of the flank."]), "Guide")
    use_model(service, fake)
    fake.reply = lambda body: json.dumps({"statements": [{"text": "Sınır 12 µm.", "sentences": ["K1.1"]}]})
    got = service.ask_assistant("Total profile deviation nedir?", "tr")
    assert "doğrulanamadığı için gösterilmedi" in got.shown_text and "synthetic distance" in got.shown_text
    assert "12 µm" not in got.text
    fake.reply = lambda body: json.dumps({"statements": []})
    before = len(chat_bodies(fake))
    got = service.ask_assistant("Total profile deviation nedir?", "tr")
    assert "doğrudan yanıtlamıyor" in got.shown_text and len(chat_bodies(fake)) == before + 1  # "not here" is an answer


def test_a_profile_that_forbids_passages_gets_none():
    model = Model()
    model.shares = lambda level: False
    assert answer.model_statements("?", (passage(TEXT),), model, Translator("en"))[1] == "AI_SHARING_FORBIDS"
    assert model.prompts == []


# -- glossary ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("tr,other", [
    ("yüzey pürüzlülüğü", "Oberflächenrauheit"), ("taşlama yanığı", "grinding burn"), ("temas izi", "Tragbild"),
    ("diş boşluğu", "backlash"), ("bilya üstü ölçü", "dimension over balls"), ("uç rahatlatma", "Kopfrücknahme"),
    ("titreşim", "chatter"), ("taşlama payı", "stock allowance"), ("karar kuralı", "decision rule"),
])
def test_turkish_terms_reach_english_and_german_text(tr, other):
    wanted = [c for c in terms.concepts(tr) if c.specific]
    assert terms.matched(wanted, terms.normalize(f"A text about {other} here."))


# -- the check itself ------------------------------------------------------------------------------------------------
def test_an_empty_result_counts_as_a_failure(s2_context, tmp_path, fake):  # noqa: F811
    ctx, service = s2_context
    add(service, make_pdf(tmp_path / "a.pdf", ["1 Total profile deviation", "It is a synthetic distance of the flank."]), "Guide")
    use_model(service, fake)
    fake.reply = lambda body: json.dumps({"statements": []})
    target = rag_check.run(service, ctx.paths.root, questions=[
        "Toplam profil sapması nedir?", "Salgı nedir?", "ISO 99999-1'e göre salgı nedir?"])
    report = json.loads(target.with_suffix(".json").read_text(encoding="utf-8"))
    one, two, three = report["rows"]
    assert one["checks"]["found"] and one["checks"]["answered"] is False
    assert two["checks"] == {"found": False}
    assert three["checks"] == {"not_found": True}  # saying that the named source is missing is right
    assert report["measures"]["found"] == [1, 2] and "Sonuç: 1/3" in target.read_text(encoding="utf-8")
