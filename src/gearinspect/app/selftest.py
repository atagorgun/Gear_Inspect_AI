"""Installation self-test: ``GearInspect.exe --self-test [--report FILE]``.

Exercises the real functions of the installed program, using a temporary
data folder (the user's data folder is never touched unless --data-dir is
given): bundled resources, database migration, every SYNTHETIC example PDF
(expected verdict from its file name), page rendering, a value correction,
Excel export in TR and EN, the SYNTHETIC drawing examples, the reference library
and the Qt window with a background analysis job.
All of it runs with the network guard on; any blocked attempt fails the test.
Writes a JSON report and returns 0 only if every check passed.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from gearinspect import __version__

from . import offline_guard, runtime

_log = logging.getLogger(__name__)
EXPECTED_EXAMPLES = 12


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    seconds: float = 0.0


@dataclass
class Report:
    version: str
    version_text: str
    frozen: bool
    python: str
    platform: str
    data_dir: str
    checks: list[Check] = field(default_factory=list)
    blocked_network_attempts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks) and not self.blocked_network_attempts

    def to_json(self) -> str:
        data = asdict(self)
        data["ok"] = self.ok
        return json.dumps(data, indent=2, ensure_ascii=False)


def _run(report: Report, name: str, fn: Callable[[], str | None]) -> bool:
    start = time.perf_counter()
    try:
        detail = fn() or ""
        ok = True
    except Exception as exc:  # each check reports its own failure; the rest still run
        detail = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=6)}"
        ok = False
        _log.error("self-test check %s failed: %s", name, detail)
    report.checks.append(Check(name, ok, detail, round(time.perf_counter() - start, 3)))
    return ok


def _examples(workdir: Path) -> list[Path]:
    folder = runtime.examples_dir()
    if folder is None:
        if runtime.is_frozen():
            raise FileNotFoundError("examples folder missing next to GearInspect.exe")
        from gearinspect.synthetic.generator import write_examples  # source checkout without examples

        return sorted(write_examples(workdir / "examples"))
    return sorted(folder.glob("SYNTHETIC_*.pdf"))


def run_self_test(data_dir: Path | None = None) -> Report:
    tmp = None
    if data_dir is None:
        tmp = tempfile.TemporaryDirectory(prefix="gearinspect-selftest-")
        data_dir = Path(tmp.name) / "data"
    report = Report(__version__, runtime.version_text(), runtime.is_frozen(), sys.version.split()[0],
                    platform.platform(), str(data_dir))
    try:
        with offline_guard.guarded() as attempts:
            _checks(report, Path(data_dir))
        report.blocked_network_attempts = list(attempts)
    finally:
        if tmp is not None:
            try:
                tmp.cleanup()
            except OSError:  # Windows may still hold a file briefly; leftovers are harmless temp files
                _log.warning("could not remove self-test temp folder %s", tmp.name)
    return report


def _checks(report: Report, data_dir: Path) -> None:
    from gearinspect.localization import SUPPORTED_LANGUAGES, load_catalog

    from .config import DataPaths
    from .services import AnalysisService, create_context

    state: dict[str, Any] = {}

    def resources() -> str:
        catalogs = {lang: load_catalog(lang) for lang in SUPPORTED_LANGUAGES}
        if len({frozenset(c) for c in catalogs.values()}) != 1:
            raise AssertionError("translation catalogs differ")
        from importlib.resources import files

        font = files("gearinspect.synthetic").joinpath("fonts", "LiberationSans-Regular.ttf")
        if len(font.read_bytes()) < 100_000:
            raise AssertionError("bundled font missing")
        from gearinspect.persistence.database import head_revision

        head = head_revision()
        if runtime.is_frozen():
            lic = runtime.licenses_dir()
            if lic is None or not (lic / "THIRD_PARTY_NOTICES.txt").is_file():
                raise FileNotFoundError("licenses/THIRD_PARTY_NOTICES.txt missing")
        return f"{len(catalogs['tr'])} translation keys, migrations head {head}"

    def database() -> str:
        ctx = create_context(DataPaths(data_dir))
        state["ctx"] = ctx
        from gearinspect.ocr.tesseract import OcrProvider

        state["service"] = AnalysisService(ctx.repository, ctx.paths,
                                           ocr=OcrProvider(install_dir=runtime.install_dir()))
        from gearinspect.persistence.database import current_revision

        return f"schema {current_revision(ctx.engine)}"

    def examples() -> str:
        service = state["service"]
        pdfs = _examples(data_dir.parent)
        if len(pdfs) != EXPECTED_EXAMPLES:
            raise AssertionError(f"expected {EXPECTED_EXAMPLES} example PDFs, found {len(pdfs)}")
        lines = []
        for pdf in pdfs:
            expected = pdf.stem.removeprefix("SYNTHETIC_").rsplit("_", 1)[0]
            out = service.analyze_pdf(pdf)
            if out.run is None:
                raise AssertionError(f"{pdf.name}: {out.status} {out.code}")
            got = out.run.scoped_verdict.verdict.value
            if got != expected or not out.run.is_synthetic:
                raise AssertionError(f"{pdf.name}: expected {expected}, got {got}")
            state.setdefault("runs", []).append(out.run)
            lines.append(f"{pdf.name}={got}")
        return "; ".join(lines)

    def rendering() -> str:
        run = state["runs"][0]
        png = state["service"].page_image(run.document_id, 0, scale=1.0)
        if not png or not png.startswith(b"\x89PNG"):
            raise AssertionError("page image not rendered")
        return f"{len(png)} bytes PNG"

    def correction() -> str:
        service = state["service"]
        run = next(r for r in state["runs"] if r.scoped_verdict.verdict.value == "NOK")
        new = service.correct_value(str(run.id), run.observations[0].id, raw_value="9.5", raw_unit="µm",
                                    decimal_separator=".", author="self-test", reason="installation self-test")
        if new.parent_run_id != run.id or service.get_run(str(run.id)) != run:
            raise AssertionError("correction did not create a separate run")
        state["corrected"] = new
        return f"new run {str(new.id)[:8]} -> {new.scoped_verdict.verdict.value}"

    def excel() -> str:
        service = state["service"]
        out = []
        for lang in ("tr", "en"):
            path = service.export_excel(str(state["corrected"].id), data_dir / "exports" / f"selftest_{lang}.xlsx",
                                        lang)
            out.append(f"{path.name} {path.stat().st_size} bytes")
        return "; ".join(out)

    def ocr() -> str:
        """Scanned example via OCR when Tesseract is present; its absence is reported, not a failure."""
        service = state["service"]
        status = service.ocr_status()
        if status is None or not status.available:
            reason = status.reason if status is not None else "OCR_NOT_CONFIGURED"
            return f"OCR not available ({reason}); scanned PDFs are reported as OCR_UNAVAILABLE"
        scanned = sorted((_examples(data_dir.parent)[0].parent / "scanned").glob("SYNTHETIC_SCANNED_*.pdf"))
        if not scanned:
            raise FileNotFoundError("examples/scanned missing")
        out = service.analyze_pdf(scanned[0])
        if out.run is None:
            raise AssertionError(f"{scanned[0].name}: {out.status} {out.code}")
        verdict = out.run.scoped_verdict.verdict.value
        verified = [o for o in out.run.observations if o.verification_state.value == "VERIFIED"]
        if verdict == "OK" or verified:
            raise AssertionError(f"OCR values must stay unconfirmed: verdict {verdict}, verified {len(verified)}")
        return f"Tesseract {status.version}: {scanned[0].name}={verdict}, {len(out.run.observations)} candidates"

    def explanation() -> str:
        run = next(r for r in state["runs"] if r.scoped_verdict.verdict.value == "NOK")
        text = state["service"].explain(str(run.id), "tr")
        if text.source != "DETERMINISTIC" or not text.summary or not text.issues:
            raise AssertionError(f"unexpected explanation source {text.source}")
        return f"deterministic explanation, {len(text.issues)} issues (local AI is off by default)"

    def drawings() -> str:
        """Every SYNTHETIC drawing example with its report: report, drawing and overall verdicts."""
        from gearinspect.synthetic.drawing_generator import (
            DRAWING_EXAMPLES,
            EXPECTED_VERDICTS,
            drawing_example_files,
            drawing_example_stem,
        )

        folder = _examples(data_dir.parent)[0].parent / "drawings"
        if not folder.is_dir():
            if runtime.is_frozen():
                raise FileNotFoundError("examples/drawings missing next to GearInspect.exe")
            folder = data_dir.parent / "drawing_examples"
            folder.mkdir(parents=True, exist_ok=True)
            for name, data in drawing_example_files().items():
                (folder / name).write_bytes(data)
        lines = []
        for name, lang in DRAWING_EXAMPLES:
            stem = drawing_example_stem(name, lang)
            out = state["service"].analyze_pdf(folder / f"{stem}_REPORT.pdf", drawing=folder / f"{stem}_DRAWING.pdf")
            if out.run is None or out.run.drawing is None:
                raise AssertionError(f"{stem}: {out.status} {out.code}")
            got = (out.run.scoped_verdict.verdict.value, out.run.drawing.scoped_verdict.verdict.value)
            if got != EXPECTED_VERDICTS[name]:
                raise AssertionError(f"{stem}: expected {EXPECTED_VERDICTS[name]}, got {got}")
            state.setdefault("drawing_runs", []).append(out.run)
            lines.append(f"{stem}={got[0]}/{got[1]}->{out.run.overall_verdict.value}")
        return "; ".join(lines)

    def library() -> str:
        """Reference library: import with authorization, search with page citation (FTS5 or fallback)."""
        from .library import AccessStatus, LibraryAuthority, LibraryCategory, LibraryImport

        service = state["service"]
        pdf = _examples(data_dir.parent)[0]
        service.import_library_document(pdf, LibraryImport(
            title="self-test", category=LibraryCategory.OTHER, authority=LibraryAuthority.INFORMATIVE,
            access_status=AccessStatus.INTERNAL, imported_by="self-test", authorized=True))
        hits = service.search_library("SYNTHETIC")
        if not hits:
            raise AssertionError("library search found nothing")
        mode = "FTS5" if service.library_uses_fts() else "LIKE fallback"
        return f"{len(hits)} hit(s), page {hits[0].page_index + 1}, {mode}"

    def standard_rules() -> str:
        """The rule engine with the invented example rule (no rule of a real standard is shipped)."""
        from . import standard_rules as sr

        service = state["service"]
        run = next(r for r in state["runs"] if r.scoped_verdict.verdict.value == "NOK")
        added = service.standard_rules.import_file(sr.template(), author="self-test")
        service.standard_rules.approve(added.rule.sha256, author="self-test", confirmed=True)
        check = service.check_by_standard(str(run.id), added.rule.sha256, gear_type="SPUR_EXTERNAL", grade=5,
                                          inputs={"mn": "2.5", "d": "100"}, author="self-test")
        if check.verdict != "NOK" or not check.rows:
            raise AssertionError(f"unexpected standard check {check.verdict}")
        return f"synthetic rule approved and used, {len(check.rows)} rows"

    def ai_servers() -> str:
        """Every server protocol loads, certificates are checked, the key store works. No server is contacted:
        the only address is a closed port of this computer, which must end as "not reachable"."""
        from dataclasses import replace

        from gearinspect.ai import profiles, remote
        from gearinspect.ai.http_client import tls_context
        from gearinspect.ai.provider import AIError

        from . import secret_store

        if not tls_context().check_hostname:
            raise AssertionError("certificates are not checked")
        name = f"selftest/{os.getpid()}"
        try:
            kept = secret_store.save(name, "self-test-value", host="127.0.0.1")
            key = secret_store.load(name, host="127.0.0.1")
        finally:
            secret_store.delete(name)
        if key != "self-test-value" or secret_store.exists(name):
            raise AssertionError("key store does not give back or delete a key")
        for kind in profiles.KINDS:
            profile = profiles.check(replace(profiles.new_profile(kind, "self-test"), model="none", timeout_s=5.0,
                                             place=profiles.LOCAL, base_url="http://127.0.0.1:9"))
            try:
                remote.build(profile, key).generate_json("s", "q", {"type": "object", "properties": {}})
            except AIError as exc:
                if exc.code != "AI_UNREACHABLE":
                    raise
            else:
                raise AssertionError(f"{kind}: an answer without a server")
        return (f"{len(profiles.KINDS)} server types, {len(profiles.PROTOCOLS)} protocols; "
                f"key store: {'Windows Credential Manager' if kept else 'this session only'}")

    def gui() -> str:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from gearinspect.localization import Translator
        from gearinspect.ui.main_window import MainWindow

        app = QApplication.instance() or QApplication(sys.argv[:1])
        window = MainWindow(Translator("tr"), state["service"], data_dir=str(data_dir), schema_version="self-test")
        window.show()
        page = window.new_analysis
        page.brand.set_brand("KLINGELNBERG")  # 04D-1: a brand is chosen before an analysis
        page.start_analysis(_examples(data_dir.parent)[0])
        page.wait_for_job(60000)
        app.processEvents()
        if page.running or "[" not in page.result_label.text():
            raise AssertionError(f"background job did not finish: {page.result_label.text()!r}")
        window.nav.setCurrentRow(2)
        window.history.results_table.selectRow(0)
        app.processEvents()
        viewer = window.history.viewer  # 05L: the evidence page in the document viewer
        if viewer.document_id is None or viewer.snapshot().isNull():
            raise AssertionError("evidence page not shown")
        title = window.windowTitle()
        window.close()
        return f"platform {app.platformName()}, title {title!r}"

    for name, fn in (("resources", resources), ("database", database), ("examples", examples),
                     ("page_rendering", rendering), ("correction", correction), ("excel_export", excel),
                     ("ocr", ocr), ("explanation", explanation), ("drawings", drawings), ("library", library),
                     ("standard_rules", standard_rules), ("ai_servers", ai_servers), ("gui", gui)):
        if not _run(report, name, fn) and name in ("database",):
            break
    if "ctx" in state:
        state["ctx"].engine.dispose()


def main(data_dir: str | None, report_file: str | None) -> int:
    report = run_self_test(Path(data_dir) if data_dir else None)
    text = report.to_json()
    if report_file:
        Path(report_file).write_text(text, encoding="utf-8")
    if sys.stdout is not None:  # the windowed package has no console
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="backslashreplace")
        print(text)
    return 0 if report.ok else 1
