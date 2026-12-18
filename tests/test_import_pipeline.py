"""S2: immutable hash-based import and the analysis pipeline (T11, T24, T31)."""

from __future__ import annotations

import hashlib

import pytest

from gearinspect.app import importer
from gearinspect.app.importer import DocumentImportError, DocumentStore, ImportErrorCode, relative_document_path
from gearinspect.app.pipeline import CancelToken, JobStatus, Stage
from gearinspect.domain.enums import SourceKind, Verdict
from gearinspect.synthetic.pdf_writer import TextItem, build_pdf


def _docs(ctx):
    root = ctx.paths.root / "documents"
    return sorted(p for p in root.rglob("*") if p.is_file())


def test_import_end_to_end_synthetic(s2_context, write_report):
    ctx, service = s2_context
    path = write_report("nok", "tr")
    stages = []
    out = service.analyze_pdf(path, progress=stages.append)
    assert out.status is JobStatus.DONE and out.code is None
    assert stages == [Stage.VALIDATING, Stage.READING_PDF, Stage.DETECTING_FORMAT, Stage.STORING,
                      Stage.EXTRACTING, Stage.EVALUATING, Stage.SAVING]
    run = out.run
    assert run.is_synthetic and run.document_id == out.document_id
    assert run.scoped_verdict.verdict is Verdict.NOK
    assert run.report_info.adapter_id == "synthetic-gi-synth-1"
    doc = ctx.repository.get_document(out.document_id)
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    assert doc["sha256"] == sha and doc["source_kind"] == SourceKind.SYNTHETIC.value
    assert doc["stored_path"] == relative_document_path(sha)
    # Original bytes are preserved under the hash, independent of the source file.
    path.unlink()
    assert (ctx.paths.root / doc["stored_path"]).read_bytes() == data
    stored = ctx.repository.get_run(run.id)
    assert stored == run


def test_duplicate_hash_reuses_original_and_allows_new_run_T11(s2_context, write_report):
    ctx, service = s2_context
    path = write_report("ok")
    first = service.analyze_pdf(path)
    copy = path.with_name("renamed copy.pdf")
    copy.write_bytes(path.read_bytes())
    second = service.analyze_pdf(copy)
    assert second.status is JobStatus.DONE and second.reused_document
    assert second.document_id == first.document_id and second.run.id != first.run.id
    assert len(_docs(ctx)) == 1
    assert len(ctx.repository.list_runs()) == 2


def test_tampered_stored_original_is_detected(s2_context, write_report):
    ctx, service = s2_context
    path = write_report("ok")
    out = service.analyze_pdf(path)
    stored = ctx.paths.root / ctx.repository.get_document(out.document_id)["stored_path"]
    stored.write_bytes(b"%PDF-1.4 tampered")
    again = service.analyze_pdf(path)
    assert again.status is JobStatus.FAILED and again.code == ImportErrorCode.STORED_FILE_MISMATCH
    assert len(ctx.repository.list_runs()) == 1


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"not a pdf at all", "NOT_A_PDF"),
        (b"%PDF-1.4\nbroken", "CORRUPT_PDF"),
    ],
)
def test_invalid_files_fail_closed_and_store_nothing_T24(s2_context, tmp_path, content, code):
    ctx, service = s2_context
    path = tmp_path / "bad.pdf"
    path.write_bytes(content)
    out = service.analyze_pdf(path)
    assert out.status is JobStatus.FAILED and out.code == code and out.run is None
    assert _docs(ctx) == [] and ctx.repository.list_runs() == []


def test_encrypted_pdf_fails_closed_T24(s2_context, write_report):
    ctx, service = s2_context
    out = service.analyze_pdf(write_report("ok", fake_encryption=True))
    assert out.status is JobStatus.FAILED and out.code == "ENCRYPTED_PDF"
    assert ctx.repository.list_runs() == []


def test_missing_and_oversized_files(s2_context, tmp_path):
    _, service = s2_context
    out = service.analyze_pdf(tmp_path / "nope.pdf")
    assert out.status is JobStatus.FAILED and out.code == "FILE_NOT_FOUND"
    big = tmp_path / "big.pdf"
    big.write_bytes(b"%PDF-1.4\n" + b"0" * 100)
    with pytest.raises(DocumentImportError) as err:
        importer.read_source(big, max_bytes=50)
    assert err.value.code is ImportErrorCode.FILE_TOO_LARGE


@pytest.mark.parametrize(
    ("items", "code", "stored"),
    [
        ([TextItem(40, 40, "Unknown gear report"), TextItem(40, 60, "fa 8 10")], "UNKNOWN_LAYOUT", True),
        ([TextItem(40, 40, "KLINGELNBERG measuring report")], "UNKNOWN_LAYOUT", True),  # name only (04A)
        ([TextItem(40, 40, "GLEASON measuring report")], "UNKNOWN_LAYOUT", True),  # name only (04B)
        ([], "OCR_UNAVAILABLE", True),  # no OCR engine configured in this service (S3)
    ],
)
def test_unsupported_documents_keep_original_but_produce_no_run(s2_context, tmp_path, items, code, stored):
    ctx, service = s2_context
    path = tmp_path / "doc.pdf"
    path.write_bytes(build_pdf([items]))
    out = service.analyze_pdf(path)
    assert out.status is JobStatus.FAILED and out.code == code and out.run is None
    assert ctx.repository.list_runs() == []
    assert (len(_docs(ctx)) == 1) is stored
    doc = ctx.repository.get_document(out.document_id)
    assert doc["source_kind"] == SourceKind.AUTHORIZED.value  # user import, not synthetic


@pytest.mark.parametrize("stage", [s for s in Stage if s not in (Stage.SAVING, Stage.RUNNING_OCR,
                                                        Stage.READING_DRAWING)])  # OCR: test_ocr.py; drawing: test_drawings.py
def test_cancel_at_each_stage_leaves_no_run_T31(s2_context, write_report, stage):
    ctx, service = s2_context
    token = CancelToken()

    def progress(s):
        if s is stage:
            token.cancel()

    out = service.analyze_pdf(write_report("ok"), cancel=token, progress=progress)
    assert out.status is JobStatus.CANCELED and out.code == "CANCELED" and out.run is None
    assert ctx.repository.list_runs() == []
    staging = ctx.paths.root / "documents" / ".staging"
    assert not staging.exists() or list(staging.iterdir()) == []


def test_cancel_before_start(s2_context, write_report):
    ctx, service = s2_context
    token = CancelToken()
    token.cancel()
    out = service.analyze_pdf(write_report("ok"), cancel=token)
    assert out.status is JobStatus.CANCELED and _docs(ctx) == []


def test_database_failure_removes_new_file(s2_context, write_report, monkeypatch):
    ctx, service = s2_context

    def boom(_doc):
        raise RuntimeError("simulated database failure")

    monkeypatch.setattr(ctx.repository, "add_document", boom)
    with pytest.raises(RuntimeError):
        service.analyze_pdf(write_report("ok"))
    assert _docs(ctx) == []


def test_store_path_cannot_escape_data_root(tmp_path):
    store = DocumentStore(tmp_path)
    with pytest.raises(ValueError):
        store.path_for("../outside.pdf")


def test_page_image_for_stored_document(s2_context, write_report):
    _, service = s2_context
    out = service.analyze_pdf(write_report("nok", "de"))
    assert service.page_image(out.document_id, 0, scale=1.0).startswith(b"\x89PNG")
    assert service.page_image("00000000-0000-4000-8000-00000000dead", 0) is None
