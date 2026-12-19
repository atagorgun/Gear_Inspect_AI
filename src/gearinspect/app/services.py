"""Application services used by the UI. The UI never computes verdicts itself."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Engine

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import DeviceVerdict
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, AnalysisRun, RequirementReview
from gearinspect.ai import explanation, vision
from gearinspect.ai.explanation import Explanation
from gearinspect.ai.ollama import OllamaProvider, parse_endpoint
from gearinspect.ai.provider import AIError, AIStatus
from gearinspect.ai.settings import AISettings
from gearinspect.localization import Translator
from gearinspect.parsers.reconcile import Reading, ReconcileStatus, reconcile
from gearinspect.ocr import user_settings
from gearinspect.ocr.tesseract import OcrProvider, OcrStatus
from gearinspect.parsers.pdf_text import render_page_png
from gearinspect.persistence.database import open_database
from gearinspect.persistence.repository import OpenItems, Repository, RunSummary
from gearinspect.domain.parts import ValueSource, normalize_part_code, normalize_revision
from gearinspect.persistence.drawing_repository import DrawingRepository, DrawingRow
from gearinspect.persistence.parts_repository import PartRecordError, PartsRepository, RevisionSummary, RunLink

from . import backup, corrections, library, synthetic_demo
from .config import DataPaths
from .importer import DocumentStore
from .drawings import (
    DrawingView,
    confirm_drawing_requirement,
    confirm_drawing_value,
    confirm_gear_value,
    confirm_requirement,
    correct_drawing_value,
    correct_gear_value,
    drawing_view,
)
from .pipeline import (
    CancelToken,
    DrawingOutcome,
    JobOutcome,
    JobStatus,
    Stage,
    analyze_pdf,
    attach_drawing,
    read_drawing,
)


@dataclass
class AppContext:
    paths: DataPaths
    engine: Engine
    repository: Repository


def create_context(paths: DataPaths) -> AppContext:
    """Create the data folders, open/migrate the database and wire services."""
    paths.ensure()
    engine = open_database(paths.database_file, paths.root / "backups")
    return AppContext(paths=paths, engine=engine, repository=Repository(engine))


class AnalysisService:
    def __init__(self, repository: Repository, paths: DataPaths | None = None, *,
                 ocr: OcrProvider | None = None) -> None:
        self._repo = repository
        self._paths = paths
        self._store = DocumentStore(paths.root) if paths else None
        self._ocr = ocr  # None: OCR disabled (scanned pages -> OCR_UNAVAILABLE)
        self._parts = PartsRepository(repository.engine)
        self._drawings = DrawingRepository(repository.engine)
        if isinstance(ocr, OcrProvider) and paths is not None and ocr.configured_program is None:
            ocr.set_configured_program(user_settings.load_program(paths.root))

    @property
    def ocr(self) -> OcrProvider | None:
        return self._ocr

    def ocr_program(self) -> Path | None:
        """The tesseract program chosen in Settings (None: automatic discovery)."""
        return getattr(self._ocr, "configured_program", None)

    def set_ocr_program(self, program: Path | None) -> None:
        """Remember a user-chosen tesseract(.exe) (None: back to automatic discovery)."""
        if self._paths is None or not isinstance(self._ocr, OcrProvider):
            raise RuntimeError("OCR or data folder not configured")
        if program is not None and not Path(program).is_file():
            raise FileNotFoundError(str(program))
        user_settings.save_program(self._paths.root, Path(program) if program else None)
        self._ocr.set_configured_program(Path(program) if program else None)

    def ocr_status(self) -> OcrStatus | None:
        """Lazy: starts the OCR program only to read its version/languages, once."""
        return self._ocr.status() if self._ocr is not None else None

    @property
    def repository(self) -> Repository:
        return self._repo

    @property
    def exports_dir(self) -> Path | None:
        return self._paths.root / "exports" if self._paths else None

    def analyze_pdf(self, path: Path, *, cancel: CancelToken | None = None,
                    progress: Callable[[Stage], None] = lambda _s: None,
                    drawing: Path | None = None) -> JobOutcome:
        if self._store is None:
            raise RuntimeError("document store not configured")
        return analyze_pdf(path, repository=self._repo, store=self._store, cancel=cancel, progress=progress,
                           ocr=self._ocr, drawing=drawing)

    def attach_drawing(self, run_id: str | UUID, drawing: Path, *, cancel: CancelToken | None = None,
                       progress: Callable[[Stage], None] = lambda _s: None) -> JobOutcome:
        """Evaluate a drawing against an existing run; creates a new run, the old one is unchanged."""
        if self._store is None:
            raise RuntimeError("document store not configured")
        return attach_drawing(run_id, drawing, repository=self._repo, store=self._store, cancel=cancel,
                              progress=progress, ocr=self._ocr)

    def confirm_requirement(self, run_id: str | UUID, requirement_id: UUID, *, author: str,
                            reason: str) -> tuple[AnalysisRun, RequirementReview]:
        return confirm_requirement(self._repo, run_id, requirement_id, author=author, reason=reason)

    def correct_gear_value(self, run_id: str | UUID, **kwargs: Any) -> tuple[AnalysisRun, Any]:
        return correct_gear_value(self._repo, run_id, **kwargs)

    def confirm_gear_value(self, run_id: str | UUID, field_id: UUID, *, author: str,
                           reason: str) -> tuple[AnalysisRun, Any]:
        return confirm_gear_value(self._repo, run_id, field_id, author=author, reason=reason)

    def gear_data_reviews(self, drawing_document_id: UUID | str) -> list[Any]:
        return self._repo.gear_data_reviews(drawing_document_id)

    def requirement_reviews(self, run_ids: list[str]) -> list[RequirementReview]:
        return self._repo.requirement_reviews_for_runs(run_ids)

    # -- reference library (S4; references only, never rules) -------------------------------
    def import_library_document(self, path: Path, meta: library.LibraryImport) -> str:
        if self._store is None:
            raise RuntimeError("document store not configured")
        return library.import_document(path, meta, repository=self._repo, store=self._store, ocr=self._ocr)

    def library_documents(self) -> list[dict[str, Any]]:
        return self._repo.library_documents()

    def search_library(self, query: str, limit: int = 50) -> list[library.LibraryHit]:
        return library.search(query, repository=self._repo, limit=limit)

    def library_uses_fts(self) -> bool:
        return self._repo.has_fts()

    def get_run(self, run_id: str) -> AnalysisRun | None:
        return self._repo.get_run(run_id)

    def page_image(self, document_id: UUID | str, page_index: int, scale: float = 2.0) -> bytes | None:
        """PNG of a stored source page, or None if the run has no stored file (e.g. demo)."""
        doc = self._repo.get_document(document_id)
        if doc is None or not doc["stored_path"] or self._store is None:
            return None
        return render_page_png(self._store.read(doc["stored_path"]), page_index, scale=scale)

    # -- local AI (optional, lazy; never writes results) -----------------------------------
    def ai_settings(self) -> AISettings:
        return AISettings.load(self._paths.root) if self._paths else AISettings()

    def save_ai_settings(self, settings: AISettings) -> None:
        if self._paths is None:
            raise RuntimeError("data folder not configured")
        if settings.enabled:
            parse_endpoint(settings.endpoint)  # loopback only, refused before saving
        settings.save(self._paths.root)

    def ai_provider(self, *, vision: bool = False) -> OllamaProvider | None:
        """Provider for the configured local model, or None if AI is off / not configured."""
        settings = self.ai_settings()
        model = settings.vision_model if vision else settings.model
        if not settings.enabled or not model.strip():
            return None
        try:
            return OllamaProvider(settings.endpoint, model, timeout_s=settings.timeout_s,
                                  keep_alive=settings.keep_alive)
        except AIError:
            return None

    def ai_status(self) -> AIStatus:
        """Health check of the local runtime (short localhost request; call off the UI thread)."""
        settings = self.ai_settings()
        if not settings.enabled:
            return AIStatus(False, "ollama", settings.endpoint, reason="AI_DISABLED")
        try:
            provider = OllamaProvider(settings.endpoint, settings.model, timeout_s=settings.timeout_s)
        except AIError as exc:
            return AIStatus(False, "ollama", settings.endpoint, reason=exc.code)
        return provider.health()

    def explain(self, run_id: str, language: str, *, cancel: Callable[[], bool] | None = None) -> Explanation:
        """Advisory explanation of a stored run; deterministic text if AI is off or invalid."""
        run = self._repo.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        return explanation.explain(run, Translator(language), self.ai_provider(), cancel=cancel)

    def cross_check_value(self, run_id: str, observation_id: UUID, *,
                          cancel: Callable[[], bool] | None = None) -> tuple[Reading | None, ReconcileStatus]:
        """Read the value region again with the local vision model and compare (display only, nothing saved)."""
        provider = self.ai_provider(vision=True)
        if provider is None:
            raise AIError("AI_DISABLED")
        run = self._repo.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        obs = run.observation(observation_id)
        ev = next((e for e in obs.evidence if e.bbox is not None), None)
        if ev is None or run.document_id is None:
            return None, ReconcileStatus.NO_READING
        page = self.page_image(run.document_id, ev.page_index, scale=4.0)
        if page is None:
            return None, ReconcileStatus.NO_READING
        sep = "," if obs.raw_value and "," in obs.raw_value else "."
        reading = vision.read_region(provider, vision.crop_png(page, ev.bbox, scale=4.0), decimal_separator=sep,
                                     unit_hint=obs.raw_unit, evidence=None, cancel=cancel)
        if reading is None:
            return None, ReconcileStatus.NO_READING
        return reading, reconcile(obs, [reading])[1]

    def correct_value(self, run_id: str, observation_id: UUID, **kwargs: str) -> AnalysisRun:
        return corrections.correct_value(self._repo, run_id, observation_id, **kwargs)[0]

    def confirm_value(self, run_id: str, observation_id: UUID, **kwargs: str) -> AnalysisRun:
        return corrections.confirm_value(self._repo, run_id, observation_id, **kwargs)[0]

    def export_excel(self, run_id: str, path: Path, language: str, *, overwrite: bool = False) -> Path:
        from gearinspect.reporting.excel import DocumentRef, export_run  # lazy: heavy import

        run = self._repo.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        doc = self._repo.get_document(run.document_id) if run.document_id else None
        ref = DocumentRef(doc["sha256"] if doc else None, doc["original_name"] if doc else None,
                          doc["source_kind"] if doc else None)
        lineage = self._repo.run_lineage(run.id)
        history = self._repo.corrections_for_runs(lineage)
        drawing_ref = None
        if run.drawing is not None:
            ddoc = self._repo.get_document(run.drawing.drawing.document_id)
            drawing_ref = DocumentRef(ddoc["sha256"] if ddoc else None, ddoc["original_name"] if ddoc else None,
                                      ddoc["source_kind"] if ddoc else None)
        reviews = self._repo.requirement_reviews_for_runs(lineage) if run.drawing is not None else None
        return export_run(run, path, Translator(language), document=ref, corrections=history,
                          overwrite=overwrite, drawing_document=drawing_ref, requirement_reviews=reviews)

    def default_export_path(self, run_id: str, language: str) -> Path:
        from gearinspect.reporting.excel import default_export_name, unique_path

        run = self._repo.get_run(run_id)
        assert run is not None and self.exports_dir is not None
        return unique_path(self.exports_dir, default_export_name(run, language))

    def run_synthetic_demo(self) -> AnalysisRun:
        """Evaluate the SYNTHETIC demo dataset and store it marked as synthetic."""
        doc = synthetic_demo.demo_document()
        existing = self._repo.find_document_by_sha256(doc.sha256)
        if existing is None:
            self._repo.add_document(doc)
            doc_id = doc.id
        else:
            doc_id = UUID(existing["id"])
        run = analyze_report_limits(
            synthetic_demo.demo_observations(doc_id),
            policy=NOMINAL_ONLY_POLICY,
            coverage=synthetic_demo.demo_coverage(),
            device_verdict=DeviceVerdict.NOK,
            is_synthetic=True,
            document_id=doc_id,
        )
        self._repo.save_run(run)
        return run

    def recent_runs(self, limit: int = 50) -> list[RunSummary]:
        return self._repo.list_runs(limit)

    # -- 05B: parts foundation, backup and restore ---------------------------------------------
    @property
    def parts(self) -> PartsRepository:
        return self._parts

    def run_part_links(self, run_ids: list[str]) -> dict[str, RunLink]:
        """Current part link per run (absent = not linked to a part)."""
        return self._parts.run_links(run_ids)

    # -- drawings page (05C): no run, no verdict ------------------------------------------------
    def read_drawing(self, path: Path, *, cancel: CancelToken | None = None,
                     progress: Callable[[Stage], None] = lambda _s: None, reread: bool = False) -> DrawingOutcome:
        if self._store is None:
            raise RuntimeError("document store not configured")
        return read_drawing(path, repository=self._repo, store=self._store, ocr=self._ocr, cancel=cancel,
                            progress=progress, reread=reread)

    def reread_drawing(self, document_id: str | UUID, *, cancel: CancelToken | None = None,
                       progress: Callable[[Stage], None] = lambda _s: None) -> DrawingOutcome:
        """Read the stored original again (e.g. after OCR was installed); the new reading is added."""
        doc = self._repo.get_document(document_id)
        if doc is None or not doc["stored_path"] or self._store is None:
            return DrawingOutcome(JobStatus.FAILED, "DOCUMENT_NOT_STORED")
        return self.read_drawing(self._store.path_for(doc["stored_path"]), cancel=cancel, progress=progress,
                                 reread=True)

    def list_drawings(self) -> list[DrawingRow]:
        return self._drawings.list_drawings()

    def drawing_view(self, document_id: str | UUID) -> DrawingView | None:
        return drawing_view(self._repo, self._drawings, document_id)

    def drawing_readings(self, document_id: str | UUID) -> list[Any]:
        return self._drawings.readings(document_id)

    def drawing_decisions(self, document_id: str | UUID) -> list[Any]:
        return self._repo.drawing_review_history(document_id)

    def drawing_links(self, document_ids: list[str] | None = None) -> dict[str, RunLink]:
        return self._parts.drawing_links(document_ids)

    def confirm_drawing_requirement(self, document_id: str | UUID, requirement_id: UUID, *, author: str,
                                    reason: str) -> RequirementReview:
        return confirm_drawing_requirement(self._repo, self._drawings, document_id, requirement_id,
                                           author=author, reason=reason)

    def correct_drawing_value(self, document_id: str | UUID, **kwargs: Any) -> Any:
        return correct_drawing_value(self._repo, self._drawings, document_id, **kwargs)

    def confirm_drawing_value(self, document_id: str | UUID, field_id: UUID, *, author: str, reason: str) -> Any:
        return confirm_drawing_value(self._repo, self._drawings, document_id, field_id, author=author,
                                     reason=reason)

    def add_drawing_revision(self, document_id: str | UUID, part_id: str, revision_text: str, *,
                             author: str) -> RevisionSummary:
        """Add a revision to a part from the drawings page. Exactly the text read from this drawing is
        recorded as READ (source: this drawing); any other text as ENTERED by the person."""
        view = self.drawing_view(document_id)
        read = (view.info.revision_raw or "").strip() if view is not None else ""
        text = revision_text.strip()
        if read and text == read:
            return self._parts.add_revision(part_id, text, author=author, source=ValueSource.READ,
                                            source_document_id=str(document_id))
        return self._parts.add_revision(part_id, text, author=author)

    def link_drawing(self, document_id: str | UUID, part_id: str, *, author: str, revision_id: str | None = None,
                     reason: str = "", accept_mismatch: bool = False) -> None:
        """Link a drawing to a part (and optionally a revision; none is chosen automatically).

        If the part number or revision read from the drawing differs from the chosen one, the link is
        refused unless the person confirms the mismatch with a reason (the reading may be wrong, or the
        drawing may belong elsewhere: a person decides, never the program)."""
        view = self.drawing_view(document_id)
        part = self._parts.get_part(part_id)
        if part is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        mismatch = []
        if view is not None and (view.info.part_number_raw or "").strip():
            if normalize_part_code(view.info.part_number_raw or "") != part.normalized_code:
                mismatch.append("PART_DIFFERS_FROM_DRAWING")
        if view is not None and revision_id is not None and (view.info.revision_raw or "").strip():
            rev = next((r for r in self._parts.revisions(part_id) if r.id == revision_id), None)
            if rev is not None and normalize_revision(rev.revision_raw) != normalize_revision(view.info.revision_raw or ""):
                mismatch.append("REVISION_DIFFERS_FROM_DRAWING")
        if mismatch and not accept_mismatch:
            raise PartRecordError(mismatch[0], ", ".join(mismatch))
        if mismatch and not reason.strip():
            raise PartRecordError("MISMATCH_REASON_REQUIRED", ", ".join(mismatch))
        self._parts.link_drawing(str(document_id), part_id, author=author, revision_id=revision_id, reason=reason)

    def unlink_drawing(self, document_id: str | UUID, *, author: str, reason: str) -> None:
        self._parts.unlink_drawing(str(document_id), author=author, reason=reason)

    def drawing_link_history(self, document_id: str | UUID) -> list[dict[str, Any]]:
        return self._parts.drawing_link_history(str(document_id))

    @property
    def data_root(self) -> Path | None:
        return self._paths.root if self._paths else None

    def create_backup(self, cancel: Any = None) -> backup.BackupResult:
        if self._paths is None:
            raise backup.BackupError("BACKUP_NO_DATABASE")
        from . import runtime

        return backup.create_backup(self._paths, app_version=runtime.version_text(), cancel=cancel)

    def verify_backup(self, folder: Path) -> backup.VerifyReport:
        return backup.verify_backup(Path(folder))

    def restore_backup(self, folder: Path, target: Path | None = None) -> backup.RestoreReport:
        """Verified copy into a new folder; the active data folder is not changed."""
        if self._paths is None:
            raise backup.BackupError("BACKUP_NO_DATABASE")
        return backup.restore_backup(Path(folder), target or backup.default_restore_target(self._paths.root),
                                     active_root=self._paths.root)

    def open_items(self, limit: int = 10) -> OpenItems:
        """Home dashboard counts and the most recent runs waiting for a person (read-only)."""
        return self._repo.open_items(limit)

    def run_snapshot(self, run_id: str) -> dict[str, Any] | None:
        return self._repo.get_run_snapshot(run_id)
