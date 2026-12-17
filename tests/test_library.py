"""S4 reference library: authorized import, metadata, FTS5 search with citations, LIKE fallback."""

from __future__ import annotations

import pytest

from gearinspect.app import library
from gearinspect.app.library import (
    AccessStatus,
    LibraryAuthority,
    LibraryCategory,
    LibraryError,
    LibraryErrorCode,
    LibraryImport,
    fts_match,
    query_terms,
)
from gearinspect.synthetic.drawing_generator import drawing_scenario, render_drawing


def _meta(**kw) -> LibraryImport:
    base = dict(title="Synthetic note", category=LibraryCategory.OTHER, authority=LibraryAuthority.INFORMATIVE,
                access_status=AccessStatus.INTERNAL, imported_by="Tester", authorized=True, edition="2026")
    base.update(kw)
    return LibraryImport(**base)


@pytest.fixture
def pdf(tmp_path):
    d, _r = drawing_scenario("grade", "tr")
    path = tmp_path / "doc.pdf"
    path.write_bytes(render_drawing(d))
    return path


def test_import_requires_explicit_authorization_and_stores_nothing_otherwise(s2_context, pdf):
    ctx, service = s2_context
    for meta, code in ((_meta(authorized=False), LibraryErrorCode.NOT_AUTHORIZED),
                       (_meta(title=" "), LibraryErrorCode.TITLE_REQUIRED),
                       (_meta(imported_by=""), LibraryErrorCode.IMPORTER_REQUIRED)):
        with pytest.raises(LibraryError) as exc:
            service.import_library_document(pdf, meta)
        assert exc.value.code is code
    assert service.library_documents() == []
    assert ctx.repository.find_document_by_sha256(__import__("hashlib").sha256(pdf.read_bytes()).hexdigest()) is None


def test_import_keeps_metadata_and_original_and_refuses_duplicates(s2_context, pdf):
    ctx, service = s2_context
    library_id = service.import_library_document(pdf, _meta())
    docs = service.library_documents()
    assert len(docs) == 1 and docs[0]["id"] == library_id
    doc = docs[0]
    assert (doc["title"], doc["edition"], doc["category"], doc["authority"], doc["access_status"],
            doc["imported_by"], doc["page_count"]) == ("Synthetic note", "2026", "OTHER", "INFORMATIVE",
                                                      "INTERNAL", "Tester", 1)
    stored = ctx.repository.get_document(doc["document_id"])
    assert stored["source_kind"] == "AUTHORIZED"
    with pytest.raises(LibraryError) as exc:
        service.import_library_document(pdf, _meta())
    assert exc.value.code is LibraryErrorCode.DUPLICATE


def test_search_returns_page_citations(s2_context, pdf):
    _ctx, service = s2_context
    service.import_library_document(pdf, _meta())
    hits = service.search_library("GI-SYNTH-RULES-1")
    assert len(hits) == 1
    hit = hits[0]
    assert hit.title == "Synthetic note" and hit.edition == "2026" and hit.page_index == 0
    assert "GI-SYNTH-RULES-1" in hit.snippet and hit.source == "PDF_TEXT_LAYER"
    assert service.search_library("synthetic f_alpha")  # all terms, case-insensitive
    assert service.search_library("does-not-occur-anywhere") == []
    assert service.search_library("   ") == []


@pytest.mark.parametrize("query", ['F_ALPHA" OR x', "NEAR(a b)", "a*", "-x", "^col:1", '"', "%", "_", "\\"])
def test_user_text_is_never_fts_syntax(s2_context, pdf, query):
    _ctx, service = s2_context
    service.import_library_document(pdf, _meta())
    service.search_library(query)  # never raises: terms are quoted


def test_query_helpers():
    assert query_terms('F_ALPHA" OR (x)') == ["F_ALPHA", "OR", "x"]
    assert fts_match(['a"b', "c"]) == '"a""b" "c"'
    assert len(query_terms(" ".join(f"w{i}" for i in range(20)))) == library.MAX_TERMS


def test_like_fallback_when_fts5_is_unavailable(s2_context, pdf, monkeypatch):
    ctx, service = s2_context
    service.import_library_document(pdf, _meta())
    monkeypatch.setattr(type(ctx.repository), "has_fts", lambda self: False)
    hits = service.search_library("GI-SYNTH-RULES-1")
    assert hits and "[GI-SYNTH-RULES-1]" in hits[0].snippet
    assert service.search_library("100%") == []  # wildcard characters are literal
    assert not service.library_uses_fts()


def test_library_rows_are_append_only(s2_context, pdf):
    ctx, service = s2_context
    service.import_library_document(pdf, _meta())
    for table in ("library_documents", "library_pages"):
        with ctx.engine.begin() as conn, pytest.raises(Exception):
            conn.exec_driver_sql(f"UPDATE {table} SET id = id")  # noqa: S608 - fixed table names
        with ctx.engine.begin() as conn, pytest.raises(Exception):
            conn.exec_driver_sql(f"DELETE FROM {table}")  # noqa: S608


def test_imported_document_is_never_a_rule(s2_context, pdf):
    from gearinspect.rules.registry import default_registry

    _ctx, service = s2_context
    before = default_registry().validated_rules
    service.import_library_document(pdf, _meta(category=LibraryCategory.STANDARD,
                                               authority=LibraryAuthority.NORMATIVE,
                                               access_status=AccessStatus.LICENSED))
    assert default_registry().validated_rules == before == ()


def test_no_text_document_is_refused(s2_context, tmp_path):
    from gearinspect.synthetic.generator import render_scanned, scenario

    _ctx, service = s2_context
    scanned = tmp_path / "scan.pdf"
    scanned.write_bytes(render_scanned(scenario("ok", "en"), dpi=60))
    service._ocr = None  # no OCR engine: nothing searchable
    with pytest.raises(LibraryError) as exc:
        service.import_library_document(scanned, _meta())
    assert exc.value.code is LibraryErrorCode.NO_TEXT
    assert service.library_documents() == []
