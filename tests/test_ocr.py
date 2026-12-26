"""S3: OCR fallback (Tesseract), OCR trust policy and storage of the original OCR output.

Most tests use a deterministic fake engine that "reads" exactly the words of
the synthetic report, so they run everywhere (also on CI without Tesseract).
Tests marked ``needs_tesseract`` use the real program and are skipped if it is
not installed. All documents are SYNTHETIC.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text

from gearinspect.app.pipeline import CancelToken, JobStatus, Stage, analyze_pdf
from gearinspect.domain.enums import ReasonCode, SourceKind, Verdict, VerificationState
from gearinspect.ocr.tesseract import (
    ENV_VAR,
    OcrError,
    OcrPage,
    OcrProvider,
    OcrSettings,
    OcrStatus,
    TesseractEngine,
    _candidates,
    parse_tsv,
)
from gearinspect.parsers.ocr_fallback import OCR_METHOD, apply_ocr, page_from_ocr, settings_key
from gearinspect.parsers.pdf_text import PageText, Word, extract_text
from gearinspect.synthetic.generator import render, render_scanned, scenario

ROOT = Path(__file__).resolve().parents[1]
_REAL = OcrProvider()
needs_tesseract = pytest.mark.skipif(not _REAL.status().available,
                                     reason="Tesseract with eng+deu+tur is not installed")

TSV_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


# -- fake engine: reads the text layer of the same synthetic report ---------------
def _tsv_from_words(words, dpi, *, replace_text=None, conf="96.5"):
    replace_text = replace_text or {}
    scale = Decimal(dpi) / Decimal(72)
    lines = [TSV_HEADER, "1\t1\t0\t0\t0\t0\t0\t0\t2480\t3508\t-1\t"]
    keys: dict[Decimal, int] = {}
    for w in words:
        line = keys.setdefault(w.top, len(keys) + 1)
        left, top = int(w.x0 * scale), int(w.top * scale)
        width, height = int((w.x1 - w.x0) * scale), int((w.bottom - w.top) * scale)
        lines.append(f"5\t1\t1\t1\t{line}\t1\t{left}\t{top}\t{width}\t{height}\t{conf}\t"
                     f"{replace_text.get(w.text, w.text)}")
    return "\n".join(lines) + "\n"


@dataclass
class FakeEngine:
    source_pdf: bytes  # the text version of the scanned report
    replace_text: dict[str, str] = field(default_factory=dict)
    calls: int = 0
    fail: bool = False
    name: str = "tesseract"
    on_call: object = None

    def recognize(self, png, settings, *, cancel=None, timeout=0):  # noqa: ARG002
        self.calls += 1
        if self.on_call:
            self.on_call()
        if cancel and cancel():
            from gearinspect.ocr.tesseract import OcrCancelled
            raise OcrCancelled
        if self.fail:
            raise OcrError("OCR_ENGINE_FAILED", "simulated")
        words = extract_text(self.source_pdf).pages[0].words
        tsv = _tsv_from_words(words, settings.dpi, replace_text=self.replace_text)
        return OcrPage(parse_tsv(tsv), tsv, settings.dpi)


@dataclass
class FakeProvider:
    engine_obj: FakeEngine | None
    settings: OcrSettings = field(default_factory=OcrSettings)

    def status(self, refresh=False):  # noqa: ARG002
        if self.engine_obj is None:
            return OcrStatus(False, reason="OCR_ENGINE_NOT_FOUND")
        return OcrStatus(True, version="5.3.4-fake", languages=("deu", "eng", "tur"))

    def engine(self):
        return self.engine_obj


def _scanned(tmp_path, name="ok", language="en"):
    report = scenario(name, language)
    path = tmp_path / f"scan_{name}_{language}.pdf"
    path.write_bytes(render_scanned(report, dpi=72))  # low dpi: fast; the fake engine ignores pixels
    return path, render(report)


def _analyze(ctx, path, provider, **kw):
    from gearinspect.app.importer import DocumentStore

    return analyze_pdf(path, repository=ctx.repository, store=DocumentStore(ctx.paths.root), ocr=provider, **kw)


# -- TSV parsing and coordinates ----------------------------------------------------
def test_parse_tsv_keeps_words_confidence_and_lines():
    tsv = "\n".join([
        TSV_HEADER,
        "1\t1\t0\t0\t0\t0\t0\t0\t100\t100\t-1\t",
        "4\t1\t1\t1\t1\t0\t10\t10\t80\t12\t-1\t",
        "5\t1\t1\t1\t1\t1\t10\t10\t30\t12\t96.5\tF_ALPHA",
        "5\t1\t1\t1\t1\t2\t50\t11\t20\t12\t41\t12,4",
        "5\t1\t1\t1\t1\t3\t80\t11\t5\t12\t95\t ",  # empty word
        "5\t1\t1\t1\t2\t1\t10\t40\t30\t12\t-1\tnoise",  # negative confidence: not a word
        "5\t1\t1\t1\t2\t2\tx\t40\t30\t12\t90\tbroken",  # malformed number
        "5\t1\t2\t1\t1\t1\t10\t70\t30\t12\t100\tµm",
    ])
    words = parse_tsv(tsv)
    assert [w.text for w in words] == ["F_ALPHA", "12,4", "µm"]
    assert [w.confidence for w in words] == [Decimal("0.965"), Decimal("0.41"), Decimal("1")]
    assert words[0].line_key == words[1].line_key == (1, 1, 1) and words[2].line_key == (2, 1, 1)


def test_ocr_coordinates_are_pdf_points_top_left():
    page = PageText(0, Decimal(595), Decimal(842), 0, ())
    ocr = OcrPage(parse_tsv(TSV_HEADER + "\n5\t1\t1\t1\t1\t1\t300\t600\t150\t60\t90\tX\n"), "", 300)
    word = page_from_ocr(page, ocr).words[0]
    assert (word.x0, word.top, word.x1, word.bottom) == (Decimal("72.00"), Decimal("144.00"),
                                                         Decimal("108.00"), Decimal("158.40"))
    assert word.confidence == Decimal("0.9") and page_from_ocr(page, ocr).source == OCR_METHOD


def test_ocr_lines_use_engine_grouping():
    # Tops differ by more than the text-layer tolerance but the engine says one line.
    words = (Word("a", Decimal(10), Decimal(100), Decimal(20), Decimal(110), Decimal("0.9"), (1, 1, 1)),
             Word("b", Decimal(30), Decimal(104), Decimal(40), Decimal(114), Decimal("0.9"), (1, 1, 1)),
             Word("c", Decimal(10), Decimal(102), Decimal(20), Decimal(112), Decimal("0.9"), (1, 1, 2)))
    lines = PageText(0, Decimal(595), Decimal(842), 0, words, OCR_METHOD).lines()
    assert [line.text for line in lines] == ["a b", "c"]


# -- pipeline -------------------------------------------------------------------------
def test_text_layer_pdf_never_runs_ocr(s2_context, write_report):
    ctx, _ = s2_context
    engine = FakeEngine(b"")
    out = _analyze(ctx, write_report("ok"), FakeProvider(engine))
    assert out.status is JobStatus.DONE and out.run.scoped_verdict.verdict is Verdict.OK
    assert engine.calls == 0
    assert ctx.repository.ocr_pages(out.document_id) == {}


def test_scanned_report_values_are_candidates_never_ok(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path, "ok", "en")
    stages = []
    out = _analyze(ctx, path, FakeProvider(FakeEngine(text_pdf)), progress=stages.append)
    assert out.status is JobStatus.DONE, out.code
    assert Stage.RUNNING_OCR in stages
    run = out.run
    # Every value was read correctly by the (fake) OCR, yet nothing is trusted.
    assert run.scoped_verdict.verdict is not Verdict.OK
    assert run.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED
    assert not run.coverage.coverage_verified
    assert {"OCR_SOURCE", "OCR_COVERAGE_UNVERIFIED"} <= set(run.report_info.coverage_notes)
    for obs, result in zip(run.observations, run.results, strict=True):
        assert obs.verification_state is VerificationState.CANDIDATE
        assert ReasonCode.UNVERIFIED_VALUE in result.reason_codes
        for ev in obs.evidence:
            assert ev.extraction_method == OCR_METHOD
            assert ev.confidence == Decimal("0.965") and ev.bbox is not None
    assert ctx.repository.get_document(out.document_id)["source_kind"] == SourceKind.SYNTHETIC.value


def test_original_ocr_output_is_stored_and_reused(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path, "nok", "tr")
    engine = FakeEngine(text_pdf)
    provider = FakeProvider(engine)
    first = _analyze(ctx, path, provider)
    stored = ctx.repository.ocr_pages(first.document_id)
    assert list(stored) == [0]
    record = stored[0]
    assert record.settings_key == settings_key("5.3.4-fake", provider.settings)
    assert record.tsv.startswith(TSV_HEADER) and "sağ" in record.tsv
    assert record.mean_confidence == Decimal("0.965") and record.word_count > 20
    assert record.image_sha256 and len(record.image_sha256) == 64
    second = _analyze(ctx, path, provider)  # same document + settings: no new OCR run
    assert engine.calls == 1 and second.status is JobStatus.DONE
    assert second.run.id != first.run.id
    assert [o.raw_value for o in second.run.observations] == [o.raw_value for o in first.run.observations]
    with ctx.engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM ocr_pages")).scalar() == 1


def test_changed_ocr_settings_run_ocr_again(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    engine = FakeEngine(text_pdf)
    _analyze(ctx, path, FakeProvider(engine))
    _analyze(ctx, path, FakeProvider(engine, OcrSettings(dpi=400)))
    assert engine.calls == 2
    out = _analyze(ctx, path, FakeProvider(engine, OcrSettings(dpi=400)))
    assert engine.calls == 2 and out.status is JobStatus.DONE


def test_ocr_pages_table_is_append_only(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    _analyze(ctx, path, FakeProvider(FakeEngine(text_pdf)))
    for statement in ("UPDATE ocr_pages SET tsv = 'x'", "DELETE FROM ocr_pages"):
        with pytest.raises(Exception, match="append-only"), ctx.engine.begin() as conn:
            conn.execute(text(statement))


@pytest.mark.parametrize(("misread", "expected_raw"), [
    ({"7.5": "7.9"}, "7.9"),  # a plausible digit confusion stays as read: a candidate, not a fact
    ({"7.5": "7,5"}, "7,5"),  # wrong decimal separator: unreadable
    ({"7.5": "7.S"}, "7.S"),  # letter for digit: unreadable
    ({"-9": "~9"}, "~9"),  # sign lost: unreadable
])
def test_ocr_confusions_never_lead_to_ok(s2_context, tmp_path, misread, expected_raw):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    out = _analyze(ctx, path, FakeProvider(FakeEngine(text_pdf, replace_text=misread)))
    assert out.status is JobStatus.DONE
    raws = [o.raw_value for o in out.run.observations]
    assert expected_raw in raws  # original OCR text kept
    assert out.run.scoped_verdict.verdict is not Verdict.OK


def test_unit_confusion_is_not_corrected(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    out = _analyze(ctx, path, FakeProvider(FakeEngine(text_pdf, replace_text={"µm": "mm"})))
    # µm read as mm: 1000x larger, still in limit numerically -> but only a candidate.
    assert all(o.raw_unit == "mm" for o in out.run.observations)
    assert all(o.verification_state is VerificationState.CANDIDATE for o in out.run.observations)
    assert out.run.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED


def test_human_confirmation_is_required_per_value(s2_context, tmp_path):
    from gearinspect.app import corrections

    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    run = _analyze(ctx, path, FakeProvider(FakeEngine(text_pdf))).run
    first = run.observations[0]
    new_run, _ = corrections.confirm_value(ctx.repository, run.id, first.id, author="Test", reason="checked scan")
    confirmed = new_run.observations[0]
    assert confirmed.verification_state is VerificationState.HUMAN_VERIFIED
    assert all(o.verification_state is VerificationState.CANDIDATE for o in new_run.observations[1:])
    assert new_run.scoped_verdict.verdict is not Verdict.OK  # other rows + coverage still unverified
    assert ctx.repository.get_run(run.id).observations[0].verification_state is VerificationState.CANDIDATE


def test_ocr_unavailable_keeps_other_functions(s2_context, tmp_path, write_report):
    ctx, _ = s2_context
    path, _ = _scanned(tmp_path)
    out = _analyze(ctx, path, FakeProvider(None))
    assert out.status is JobStatus.FAILED and out.code == "OCR_UNAVAILABLE" and out.run is None
    assert out.document_id is not None  # original kept for later
    ok = _analyze(ctx, write_report("ok"), FakeProvider(None))
    assert ok.status is JobStatus.DONE and ok.run.scoped_verdict.verdict is Verdict.OK


def test_ocr_engine_failure_is_explicit(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    out = _analyze(ctx, path, FakeProvider(FakeEngine(text_pdf, fail=True)))
    assert out.status is JobStatus.FAILED and out.code == "NO_TEXT_LAYER" and out.run is None
    assert "OCR_ENGINE_FAILED:p1" in out.warnings
    assert ctx.repository.ocr_pages(out.document_id) == {}


def test_cancel_during_ocr_leaves_no_run_T31(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    token = CancelToken()
    engine = FakeEngine(text_pdf, on_call=token.cancel)
    out = _analyze(ctx, path, FakeProvider(engine), cancel=token)
    assert out.status is JobStatus.CANCELED and out.run is None
    assert ctx.repository.list_runs() == []


def test_cancel_at_ocr_stage_T31(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _scanned(tmp_path)
    token = CancelToken()
    engine = FakeEngine(text_pdf)

    def progress(stage):
        if stage is Stage.RUNNING_OCR:
            token.cancel()

    out = _analyze(ctx, path, FakeProvider(engine), cancel=token, progress=progress)
    assert out.status is JobStatus.CANCELED and engine.calls == 0
    assert ctx.repository.list_runs() == []


def test_rotated_scanned_page_is_not_ocr_read():
    pdf = extract_text(render_scanned(scenario("ok"), dpi=72))
    rotated = replace(pdf, pages=(replace(pdf.pages[0], rotation=90),))
    outcome = apply_ocr(b"", rotated, FakeEngine(b""), "x", OcrSettings())
    assert "OCR_ROTATED_PAGE_UNSUPPORTED:p1" in outcome.warnings and not outcome.used_ocr


def test_scanned_examples_are_image_only_and_labelled():
    folder = ROOT / "examples" / "scanned"
    files = sorted(folder.glob("*.pdf"))
    assert len(files) == 3
    for path in files:
        assert path.name.startswith("SYNTHETIC_SCANNED_")
        data = path.read_bytes()
        assert b"SYNTHETIC SCANNED" in data  # document title
        assert not extract_text(data).has_text  # no text layer: only OCR can read it


# -- discovery and process handling ------------------------------------------------------
def test_discovery_order_prefers_env_then_bundled(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "custom" / "tesseract"))
    cands = _candidates(tmp_path / "install")
    assert cands[0].source == "env" and cands[1].source == "bundled"
    assert cands[1].program.parent == tmp_path / "install" / "ocr" / "tesseract"
    assert cands[1].tessdata == tmp_path / "install" / "ocr" / "tesseract" / "tessdata"


def test_missing_engine_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "nope.exe"))
    monkeypatch.setenv("PATH", str(tmp_path))
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):  # Windows: a really installed Tesseract
        monkeypatch.setenv(var, str(tmp_path))
    status = OcrProvider(install_dir=tmp_path).status()
    assert not status.available and status.reason == "OCR_ENGINE_NOT_FOUND"


@pytest.mark.skipif(sys.platform == "win32", reason="uses a POSIX shell script as a fake program")
def test_engine_process_is_killed_on_cancel_and_timeout(tmp_path):
    script = tmp_path / "slow-tesseract"
    script.write_text("#!/bin/sh\nsleep 30\n")  # the sleeping child keeps the pipe open
    script.chmod(0o755)
    engine = TesseractEngine(script)
    import time

    started = time.monotonic()
    with pytest.raises(OcrError) as err:
        engine._run(["x"], timeout=0.3)
    assert err.value.code == "OCR_TIMEOUT"
    from gearinspect.ocr.tesseract import OcrCancelled

    with pytest.raises(OcrCancelled):
        engine._run(["x"], timeout=30, cancel=lambda: True)
    assert time.monotonic() - started < 20  # never waits for the full 30 s


@pytest.mark.skipif(sys.platform == "win32", reason="uses a POSIX shell script as a fake program")
def test_engine_failure_message(tmp_path):
    script = tmp_path / "bad-tesseract"
    script.write_text("#!/bin/sh\necho 'Error opening data file' >&2\nexit 1\n")
    script.chmod(0o755)
    with pytest.raises(OcrError) as err:
        TesseractEngine(script)._run(["x"], timeout=10)
    assert err.value.code == "OCR_ENGINE_FAILED" and "data file" in str(err.value)


# -- real Tesseract -------------------------------------------------------------------------
@needs_tesseract
def test_real_tesseract_status():
    status = _REAL.status()
    assert status.version and {"eng", "deu", "tur"} <= set(status.languages)


@needs_tesseract
@pytest.mark.parametrize("example", ["SYNTHETIC_SCANNED_OK_EN.pdf", "SYNTHETIC_SCANNED_OK_DE.pdf",
                                     "SYNTHETIC_SCANNED_NOK_TR.pdf"])
def test_real_ocr_on_scanned_examples_is_never_ok(s2_context, example):
    ctx, _ = s2_context
    out = _analyze(ctx, ROOT / "examples" / "scanned" / example, OcrProvider())
    # The layout may be recognised or not, depending on OCR quality; either way no OK.
    if out.status is JobStatus.DONE:
        assert out.run.scoped_verdict.verdict is not Verdict.OK
        assert all(o.verification_state is not VerificationState.VERIFIED for o in out.run.observations)
        assert all(e.extraction_method == OCR_METHOD and e.confidence is not None
                   for o in out.run.observations for e in o.evidence)
    else:
        assert out.code in ("UNKNOWN_LAYOUT", "NO_TEXT_LAYER")
    stored = ctx.repository.ocr_pages(out.document_id)
    assert stored and stored[0].tsv.startswith("level\t")


# -- user-selected program (Settings) ---------------------------------------------------------
def _fake_tesseract(folder, langs=("eng", "deu", "tur")):
    """A small script that answers --version / --list-langs like Tesseract (POSIX only)."""
    folder.mkdir(parents=True, exist_ok=True)
    prog = folder / "tesseract"
    listing = "\\n".join(langs)
    prog.write_text(f"#!/bin/sh\nif [ \"$1\" = --version ]; then echo 'tesseract 9.9-user'; exit 0; fi\n"
                    f"printf 'List of available languages (3):\\n{listing}\\n'\n")
    prog.chmod(0o755)
    return prog


@pytest.mark.skipif(sys.platform == "win32", reason="fake program is a shell script")
def test_user_selected_program_is_tried_first_and_remembered(s2_context, tmp_path, monkeypatch):
    from gearinspect.app.services import AnalysisService
    from gearinspect.ocr import user_settings
    from gearinspect.ocr.tesseract import OcrProvider

    monkeypatch.delenv("GEARINSPECT_TESSERACT", raising=False)
    ctx, _ = s2_context
    prog = _fake_tesseract(tmp_path / "My Tools" / "Tesseract-OCR")
    service = AnalysisService(ctx.repository, ctx.paths, ocr=OcrProvider())
    assert service.ocr_program() is None
    service.set_ocr_program(prog)
    status = service.ocr_status()
    assert status.available and status.source == "user" and status.version == "9.9-user"
    assert user_settings.load_program(ctx.paths.root) == prog
    # A new start (new service/provider) remembers the choice.
    again = AnalysisService(ctx.repository, ctx.paths, ocr=OcrProvider())
    assert again.ocr_program() == prog and again.ocr_status().source == "user"
    # Back to automatic discovery.
    again.set_ocr_program(None)
    assert again.ocr_program() is None and user_settings.load_program(ctx.paths.root) is None
    assert again.ocr_status().source != "user"


@pytest.mark.skipif(sys.platform == "win32", reason="fake program is a shell script")
def test_unusable_user_program_falls_back_to_automatic_discovery(tmp_path, monkeypatch):
    from gearinspect.ocr.tesseract import OcrProvider

    auto = _fake_tesseract(tmp_path / "auto")
    monkeypatch.setenv("GEARINSPECT_TESSERACT", str(auto))
    bad = _fake_tesseract(tmp_path / "bad", langs=("eng",))
    provider = OcrProvider(configured_program=bad)
    status = provider.status()
    assert status.available and status.source == "env" and status.configured_unusable == "OCR_LANGUAGE_MISSING"
    provider.set_configured_program(tmp_path / "missing" / "tesseract")
    status = provider.status()
    assert status.available and status.configured_unusable == "OCR_CONFIGURED_PROGRAM_NOT_FOUND"


def test_choosing_a_missing_file_is_refused(s2_context, tmp_path):
    from gearinspect.app.services import AnalysisService
    from gearinspect.ocr.tesseract import OcrProvider

    ctx, _ = s2_context
    service = AnalysisService(ctx.repository, ctx.paths, ocr=OcrProvider())
    with pytest.raises(FileNotFoundError):
        service.set_ocr_program(tmp_path / "nope.exe")
    assert service.ocr_program() is None


def test_no_machine_specific_tesseract_path_in_sources():
    src = Path(__file__).resolve().parents[1] / "src" / "gearinspect"
    for path in src.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "C:\\\\Users" not in text and "C:/Users" not in text, path
