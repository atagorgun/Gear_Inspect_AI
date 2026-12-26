"""Application services used by the UI. The UI never computes verdicts itself."""

from __future__ import annotations

import logging
import re
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Engine

from gearinspect.domain import notation
from gearinspect.domain.comparison import PairComparison, compare_pair
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import DeviceVerdict
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, AnalysisRun, RequirementReview
from gearinspect.ai import explanation, vision
from gearinspect.ai.explanation import Explanation
from gearinspect.ai.ollama import OllamaProvider, parse_endpoint
from gearinspect.ai import profiles as ai_profiles
from gearinspect.ai.outgoing import Anonymizer, Approve, Gate, Unavailable
from gearinspect.ai.provider import AICancelled, AIError, AIProvider, AIStatus
from gearinspect.ai.settings import AISettings
from gearinspect.knowledge_base import answer as knowledge_answer
from gearinspect.knowledge_base import indexer, library_state, standards
from gearinspect.knowledge_base import search as knowledge_search
from gearinspect.localization import Translator
from gearinspect.parsers.reconcile import Reading, ReconcileStatus, reconcile
from gearinspect.ocr import user_settings
from gearinspect.ocr.tesseract import OcrProvider, OcrStatus
from gearinspect.parsers.pdf_text import page_count as pdf_page_count
from gearinspect.parsers.pdf_text import render_page_png
from gearinspect.persistence.database import open_database
from gearinspect.persistence.knowledge_repository import KnowledgeRepository
from gearinspect.persistence.repository import OpenItems, Repository, RunSummary
from gearinspect.domain.parts import (
    PART_FIELD_BY_KEY,
    FieldScope,
    ObjectType,
    ValueSource,
    normalize_part_code,
    normalize_revision,
)
from gearinspect.persistence.drawing_repository import DrawingRepository, DrawingRow
from gearinspect.persistence.parts_repository import (
    PartNote,
    PartRecordError,
    PartsRepository,
    PartSummary,
    PartValue,
    RevisionSummary,
    RunLink,
)

from . import analysis_list, backup, batch, corrections, library, measurement_view, part_card, secret_store
from . import synthetic_demo
from .reference import ReferenceArchive
from .session import author as session_author
from .standard_rules import Geometry, StandardCheck, StandardRules, drawing_geometry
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


def _stored_sources(sources: tuple[Any, ...], context: Any, tr: Translator) -> list[dict[str, Any]]:
    """Sources as kept with a commentary; a library source also keeps edition, place and parameters."""
    out = []
    for s in sources:
        entry = {"id": s.id, "kind": s.kind, "object_id": s.object_id, "label": s.label, "page": s.page}
        if s.kind == "LIBRARY":
            p = context.passages[int(s.id[1:]) - 1]
            symbols = [notation.view(c).symbol for c in p.matched if c in notation.BY_NOTATION_ID]
            entry.update(title=p.title, edition=p.standard if p.standard and ":" in p.standard else p.edition,
                         clause=p.clause or p.heading[:60], parameter=", ".join(dict.fromkeys(symbols)),
                         region=s.region)
        out.append(entry)
    return out


@dataclass(frozen=True, slots=True)
class PartOverview:
    """One row of the parts library list (05D)."""

    part: PartSummary
    name: str | None
    customer: str | None
    revisions: int
    drawings: int
    reports: int
    notes: int


@dataclass(frozen=True, slots=True)
class PartReport:
    """A measurement report (latest run of its correction chain) linked to a part (05D)."""

    run: RunSummary
    link: RunLink
    file_name: str | None
    report_part_number: str | None
    report_revision: str | None
    vendor: str | None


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


# 05K: why a stored commentary did not come from the model, when that is not a failure of the model
SKIP_REASONS = frozenset({"NO_FINDINGS", "AI_UNAVAILABLE", "AI_DISABLED", "AI_LOW_MEMORY", "AI_UNREACHABLE",
                          "AI_MODEL_MISSING", "AI_APPROVAL_REQUIRED", "AI_NOT_APPROVED", "AI_SHARING_FORBIDS",
                          "AI_MODE_FORBIDS", "AI_POLICY_FORBIDS", "AI_POLICY_FORBIDS_HOST"})
FREE_INTERPRETATION_B = 12.0  # billion parameters from which "auto" lets a local model write its own view


class AnalysisService:
    def __init__(self, repository: Repository, paths: DataPaths | None = None, *,
                 ocr: OcrProvider | None = None) -> None:
        self._repo = repository
        self._paths = paths
        self._store = DocumentStore(paths.root) if paths else None
        self._ocr = ocr  # None: OCR disabled (scanned pages -> OCR_UNAVAILABLE)
        self._parts = PartsRepository(repository.engine)
        self.knowledge = KnowledgeRepository(repository.engine)  # 06C
        self._drawings = DrawingRepository(repository.engine)
        self.approve_outgoing: Approve | None = None  # set by the window: shows a text before it is sent
        self._used_providers: deque[Any] = deque(maxlen=8)
        self._model_sizes: dict[tuple[str, str], float] = {}
        self.reference = ReferenceArchive(repository, self._store, paths.root if paths else None)  # 05G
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
                    drawing: Path | None = None, brand: str | None = None) -> JobOutcome:
        if self._store is None:
            raise RuntimeError("document store not configured")
        return analyze_pdf(path, repository=self._repo, store=self._store, cancel=cancel, progress=progress,
                           ocr=self._ocr, drawing=drawing, brand=brand)

    def store_document(self, path: Path, *, cancel: CancelToken | None = None) -> batch.StoreOutcome:
        """05F "store and classify": keep the original once and detect its kind; nothing is read."""
        if self._store is None:
            raise RuntimeError("document store not configured")
        return batch.store_and_classify(path, repository=self._repo, store=self._store, cancel=cancel)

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

    # -- 06C: knowledge base ---------------------------------------------------------------------
    def add_library_document(self, path: Path, meta: library.LibraryImport) -> str:
        """Store a document now; its text is read by ``index_library`` in the background."""
        if self._store is None:
            raise RuntimeError("document store not configured")
        library_id = library.register_document(path, meta, repository=self._repo, store=self._store)
        ref = standards.find(meta.title)
        if ref:
            self.knowledge.save_settings(library_id, meta.imported_by.strip(), {"standard_number": ref[0].text})
        return library_id

    def repair_standard_numbers(self) -> int:
        """Numbers the old parser stored wrongly ("ISO 1328-1-199") are corrected by a new settings
        record; typed values and earlier records stay as they are."""
        originals = {d["id"]: d["title"] for d in self._repo.library_documents()}
        fixed = 0
        for doc in self.knowledge.documents():
            stored = doc["standard_number"]
            right = stored and standards.corrected(stored, originals.get(doc["id"], ""), doc["title"])
            if right:
                self.knowledge.save_settings(doc["id"], "program", {"standard_number": right})
                fixed += 1
        return fixed

    def knowledge_documents(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        return self.knowledge.documents(include_archived=include_archived)

    def update_library_document(self, library_id: str, changes: dict[str, Any]) -> None:
        """Edited metadata, AI use on/off or archive: a new settings record (earlier ones are kept)."""
        if "title" in changes and not str(changes["title"]).strip():
            raise library.LibraryError(library.LibraryErrorCode.TITLE_REQUIRED)
        self.knowledge.save_settings(library_id, session_author() or "-", changes)
        if changes.get("archived"):
            self.knowledge.remove_index(library_id)

    def reindex_library_document(self, library_id: str) -> None:
        self.knowledge.remove_index(library_id)

    def library_document_state(self, library_id: str) -> Any:
        """Pages read, OCR, unread pages, passages, vectors, reasons and possible duplicates."""
        doc = self.knowledge.document(library_id)
        return library_state.state(self.knowledge, doc, self.embedding_provider()) if doc else None

    def retry_unread_pages(self, library_id: str, *, cancel: Callable[[], bool] = lambda: False,
                           progress: Callable[[int, int], None] = lambda _done, _total: None) -> int:
        """Read again only the pages without text (call off the UI thread); how many can be read now."""
        if self._store is None:
            return 0
        return indexer.retry_unread(library_id, knowledge=self.knowledge, repository=self._repo, store=self._store,
                                    ocr=self._ocr, cancel=cancel, progress=progress)

    def documents_to_index(self) -> list[dict[str, Any]]:
        self.repair_standard_numbers()  # also for documents that are already indexed
        return [d for d in self.knowledge.documents() if indexer.needs_indexing(d)]

    def embedding_provider(self) -> Any:
        """The model for searching by meaning, or None (search then uses terms only). It is independent of
        the chat model; a service outside the organisation is never used for it."""
        settings = self.ai_settings()
        if not settings.enabled:
            return None
        if settings.embedding_profile:
            try:
                provider = self._remote(settings.embedding_profile, settings)
            except AIError:
                return None
            place = provider.profile.place
            return provider if place != ai_profiles.EXTERNAL and hasattr(provider, "embed") else None
        if not settings.embedding_model.strip():
            return None
        try:
            return OllamaProvider(settings.endpoint, settings.embedding_model, timeout_s=settings.timeout_s,
                                  keep_alive="2m")
        except AIError:
            return None

    def index_library(self, *, cancel: Callable[[], bool] = lambda: False,
                      progress: Callable[[str, int, int], None] = lambda _title, _done, _total: None) -> list[str]:
        """Read every document that still needs it (call off the UI thread); returns the statuses. Then
        adds missing vectors when an embedding model is set. Can be cancelled and continued later."""
        if self._store is None:
            return []
        statuses = []
        for doc in self.documents_to_index():
            if cancel():
                break
            title = doc["title"]
            try:
                statuses.append(indexer.index_document(
                    doc["id"], knowledge=self.knowledge, repository=self._repo, store=self._store, ocr=self._ocr,
                    cancel=cancel, progress=lambda done, total, t=title: progress(t, done, total)))
            except Exception as exc:  # noqa: BLE001 - one unreadable document must not stop the others
                self.knowledge.set_state(doc["id"], status=indexer.FAILED, page_count=doc["page_count"],
                                         index_version=indexer.INDEX_VERSION, message=type(exc).__name__)
                statuses.append(indexer.FAILED)
        embedder = self.embedding_provider()
        self.embedding_problem = None
        if embedder is not None and not cancel():
            try:
                knowledge_search.embed_missing(self.knowledge, embedder, cancel=cancel,
                                               progress=lambda n: progress("", n, 0))
            except AIError as exc:
                self.embedding_problem = exc.code
        return statuses

    def find_passages(self, query: str, *, library_ids: list[str] | None = None, limit: int = 20,
                      cancel: Callable[[], bool] | None = None) -> Any:
        """Search inside the documents (also those the AI may not use)."""
        return knowledge_search.search(self.knowledge, query, provider=self.embedding_provider(),
                                       library_ids=library_ids, ai_only=False, limit=limit, cancel=cancel)

    def _knowledge_context(self, question: str, *, run: Any = None, part_code: str | None = None,
                           commentary: bool = False, cancel: Callable[[], bool] | None = None,
                           route: Any = None) -> Any:
        try:
            self.repair_standard_numbers()
            return knowledge_answer.gather(question, knowledge=self.knowledge, repository=self._repo,
                                           parts=self._parts, run=run, part_code=part_code,
                                           embedder=self.embedding_provider(), commentary=commentary,
                                           cancel=cancel, route=route)
        except AICancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - the knowledge base never stops an answer or an analysis
            logging.getLogger(__name__).warning("knowledge look-up failed: %s", type(exc).__name__)
            return knowledge_answer.Context()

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

    def page_count(self, document_id: UUID | str) -> int | None:
        """Pages of a stored source document (05L viewer); None if the file is not stored."""
        doc = self._repo.get_document(document_id)
        if doc is None or not doc["stored_path"] or self._store is None:
            return None
        return pdf_page_count(self._store.read(doc["stored_path"]))

    # -- local AI (optional, lazy; never writes results) -----------------------------------
    def ai_settings(self) -> AISettings:
        return AISettings.load(self._paths.root) if self._paths else AISettings()

    def save_ai_settings(self, settings: AISettings) -> None:
        from gearinspect.ai.settings import CONTEXT_CHOICES, KEEP_ALIVE_CHOICES, THREAD_CHOICES, TIMEOUT_RANGE_S

        if self._paths is None:
            raise RuntimeError("data folder not configured")
        if settings.enabled:
            parse_endpoint(settings.endpoint)  # loopback only, refused before saving
        if not TIMEOUT_RANGE_S[0] <= float(settings.timeout_s) <= TIMEOUT_RANGE_S[1]:
            raise AIError("AI_TIMEOUT_OUT_OF_RANGE")
        if settings.keep_alive not in KEEP_ALIVE_CHOICES:
            raise AIError("AI_KEEP_ALIVE_INVALID")
        if settings.context_tokens not in CONTEXT_CHOICES:
            raise AIError("AI_CONTEXT_INVALID")
        if settings.threads not in THREAD_CHOICES:
            raise AIError("AI_THREADS_INVALID")
        for profile_id in (settings.chat_profile, settings.embedding_profile):
            if profile_id:
                ai_profiles.usable(self._profile(profile_id), settings.mode, self.ai_policy())
        settings.save(self._paths.root)

    # -- configured servers (user decision 2026-12-26; docs/AI_PROVIDER_CONFIGURATION.md) ------------
    def ai_policy(self) -> ai_profiles.Policy:
        return ai_profiles.load_policy()

    def ai_profiles(self) -> list[ai_profiles.Profile]:
        return ai_profiles.load_profiles(self._paths.root) if self._paths else []

    def _profile(self, profile_id: str) -> ai_profiles.Profile:
        found = next((p for p in self.ai_profiles() if p.id == profile_id), None)
        if found is None:
            raise AIError("AI_PROFILE_MISSING")
        return found

    def save_ai_profile(self, profile: ai_profiles.Profile, *, secret: str | None = None,
                        proxy_secret: str | None = None) -> bool:
        """Store a profile; a new key goes to the credential manager only. Returns whether the key is
        remembered after the program closes. ``None``: the stored key is kept."""
        if self._paths is None:
            raise RuntimeError("data folder not configured")
        profile = ai_profiles.check(profile)
        remembered = True
        try:
            if secret:
                remembered = secret_store.save(f"profile/{profile.id}", secret, host=profile.host)
            if proxy_secret:
                remembered = secret_store.save(f"proxy/{profile.id}", proxy_secret, host=profile.proxy) and remembered
        except secret_store.SecretError as exc:
            raise AIError("AI_" + exc.code) from exc
        others = [p for p in self.ai_profiles() if p.id != profile.id]
        ai_profiles.save_profiles(self._paths.root, [*others, profile])
        return remembered

    def delete_ai_profile(self, profile_id: str) -> None:
        """Remove a profile and its key; comments made with it stay as they are."""
        if self._paths is None:
            raise RuntimeError("data folder not configured")
        ai_profiles.save_profiles(self._paths.root, [p for p in self.ai_profiles() if p.id != profile_id])
        for kind in ("profile", "proxy"):
            secret_store.delete(f"{kind}/{profile_id}")
        settings = self.ai_settings()
        if profile_id in (settings.chat_profile, settings.embedding_profile):
            replace(settings, chat_profile="" if settings.chat_profile == profile_id else settings.chat_profile,
                    embedding_profile="" if settings.embedding_profile == profile_id
                    else settings.embedding_profile).save(self._paths.root)

    def has_ai_key(self, profile_id: str) -> bool:
        return secret_store.exists(f"profile/{profile_id}")

    def _remote(self, profile: str | ai_profiles.Profile, settings: AISettings, *, secret: str | None = None,
                proxy_secret: str | None = None) -> Any:
        """The client of a profile that the working mode and the policy allow; AIError otherwise."""
        from gearinspect.ai import remote

        chosen = self._profile(profile) if isinstance(profile, str) else profile
        chosen = ai_profiles.usable(chosen, settings.mode, self.ai_policy())
        try:
            key = secret or secret_store.load(f"profile/{chosen.id}", host=chosen.host) or ""
            proxy_key = proxy_secret or (secret_store.load(f"proxy/{chosen.id}", host=chosen.proxy)
                                         if chosen.proxy else None) or ""
        except secret_store.SecretError as exc:
            raise AIError("AI_KEY_FOR_OTHER_HOST") from exc
        return remote.build(chosen, key, proxy_key)

    def test_ai_profile(self, profile: ai_profiles.Profile, mode: str, *, secret: str | None = None,
                        proxy_secret: str | None = None, sample: bool = False,
                        cancel: Callable[[], bool] | None = None) -> tuple[AIStatus, dict[str, Any] | None]:
        """Reach the server of a profile (saved or not); ``sample``: also ask for one fixed sentence.
        No inspection data is sent. Call off the UI thread."""
        try:
            provider = self._remote(profile, replace(self.ai_settings(), mode=mode), secret=secret,
                                    proxy_secret=proxy_secret)
            status = provider.health()
            if not sample or not status.available:
                return status, None
            return status, provider.probe(cancel)
        except AIError as exc:
            return AIStatus(False, profile.name, profile.base_url, model=profile.model or None,
                            reason=str(exc)), None

    def _identifying_terms(self) -> list[tuple[str, str]]:
        """Names in the records that are replaced before a text is sent to a server."""
        from .identifiers import identifying_terms

        return identifying_terms(self._repo.engine, session_author())

    def ai_provider(self, *, vision: bool = False) -> Any:
        """The configured chat model, or None if AI is off, not configured or not allowed. There is no
        fallback from one server to another. Pictures are only read by a model on this computer."""
        try:
            provider = self._chat_provider(vision=vision)
            if provider is not None and not vision:
                self._used_providers.append(provider)
            return provider
        except AIError as exc:  # a configured server says why it is not used
            return Unavailable(exc.code) if self.ai_settings().chat_profile and not vision else None

    def last_ai_use(self) -> dict[str, Any] | None:
        """Time and tokens of the latest answer of this session, or None."""
        return next((dict(p.last_metrics) for p in reversed(self._used_providers) if p.last_metrics), None)

    def _chat_provider(self, *, vision: bool = False) -> AIProvider | None:
        settings = self.ai_settings()
        if not settings.enabled:
            return None
        if settings.chat_profile and not vision:
            provider = self._remote(settings.chat_profile, settings)
            if not provider.model:
                return None
            p = provider.profile
            if p.place == ai_profiles.LOCAL:
                return provider
            names = Anonymizer(self._identifying_terms()) if p.anonymize else None
            return Gate(provider, anonymizer=names, approve=self.approve_outgoing, preview=p.preview)
        model = settings.vision_model if vision else settings.model
        if not model.strip():
            return None
        local = OllamaProvider(settings.endpoint, model, timeout_s=settings.timeout_s,
                               keep_alive=settings.keep_alive, context_tokens=settings.context_tokens,
                               threads=settings.threads)
        local.free_interpretation = settings.interpretation == "free" or (
            settings.interpretation == "auto" and self._local_size(local) >= FREE_INTERPRETATION_B)
        return local

    def _local_size(self, provider: OllamaProvider) -> float:
        """Billions of parameters of the local model as the runtime reports it (0: unknown); asked once."""
        key = (provider.endpoint, provider.model)
        if key not in self._model_sizes:
            try:
                info = next((m for m in provider.installed_models()
                             if m.name in (provider.model, f"{provider.model}:latest")), None)
            except AIError:
                return 0.0
            found = re.fullmatch(r"([\d.]+)\s*B", (info.parameter_size or "") if info else "")
            self._model_sizes[key] = float(found.group(1)) if found else 0.0
        return self._model_sizes[key]

    def ai_label(self) -> tuple[str, str, str]:
        """(place, provider name, model) of the chat model in use; empty model: none."""
        settings = self.ai_settings()
        if settings.chat_profile:
            try:
                p = self._profile(settings.chat_profile)
                return p.place, p.name, p.model
            except AIError:
                return settings.mode, "", ""
        return ai_profiles.LOCAL, "Ollama", settings.model

    def ai_status(self) -> AIStatus:
        """Health check of the chosen chat model's runtime or server (call off the UI thread)."""
        settings = self.ai_settings()
        if not settings.enabled:
            return AIStatus(False, "ollama", settings.endpoint, reason="AI_DISABLED")
        if settings.chat_profile:
            try:
                return self._remote(settings.chat_profile, settings).health()
            except AIError as exc:
                return AIStatus(False, settings.chat_profile, reason=str(exc))
        try:
            provider = OllamaProvider(settings.endpoint, settings.model, timeout_s=settings.timeout_s,
                                      keep_alive=settings.keep_alive, context_tokens=settings.context_tokens,
                                      threads=settings.threads)
        except AIError as exc:
            return AIStatus(False, "ollama", settings.endpoint, reason=exc.code)
        return provider.health()

    def explain(self, run_id: str, language: str, *, cancel: Callable[[], bool] | None = None) -> Explanation:
        """Advisory explanation of a stored run; deterministic text if AI is off or invalid."""
        run = self._repo.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        provider = self.ai_provider()
        with self._model_held(provider):
            return explanation.explain(run, Translator(language), provider, cancel=cancel)

    @contextmanager
    def _model_held(self, provider: Any) -> Iterator[None]:
        """05K: with "unload right after each answer" the model stays loaded for the calls of one
        question only, then the runtime is asked to drop it (no reload between a question's steps)."""
        hold = provider is not None and getattr(provider, "keep_alive", None) == "0" and hasattr(provider, "release")
        if hold:
            provider.keep_alive = "2m"
        try:
            yield
        finally:
            if hold:
                provider.keep_alive = "0"
                provider.release()

    def assistant_available(self) -> bool:
        """06B: the assistant page is usable only when local AI is switched on with a model chosen."""
        settings = self.ai_settings()
        return settings.enabled and bool(self.ai_label()[2].strip())

    def ask_assistant(self, question: str, language: str, *, scope_part: str | None = None,
                      cancel: Callable[[], bool] | None = None, history: tuple[tuple[str, str], ...] = (),
                      scope_run: str | None = None) -> Any:
        """06B: answer a question from read-only tool results (call off the UI thread; nothing is stored).

        The tools open their own read-only connection to the database file; the model never
        reaches this service's writable repository. 05K: ``scope_run`` = the analysis the user is
        looking at (its summary is fetched by the program before the model is asked)."""
        from . import assistant_flow
        from .assistant_data import AssistantData

        if self._paths is None:
            raise RuntimeError("data folder not configured")
        provider = self.ai_provider()
        run = self._repo.get_run(scope_run) if scope_run else None
        tr = Translator(language)
        with AssistantData(self._paths.database_file, language) as data, self._model_held(provider):
            return assistant_flow.reply(
                question, context_of=self._knowledge_context, run_tool=data.run, provider=provider, tr=tr, run=run,
                scope_part=scope_part, scope_run=scope_run, history=history, cancel=cancel,
                previous_of=self.previous_comparison,
                recent=lambda: [(r.created_at[:16].replace("T", " "), r.file_name or r.part_code or r.id[:8],
                                 r.program_verdict) for r in self.recent_analyses(5)])

    def previous_comparison(self, run_id: str) -> Any:
        """The analysis against the previous one of its part: a RunComparison, "NO_PART" or None (nothing earlier)."""
        from gearinspect.knowledge_base.cases import protected_documents

        from . import run_comparison

        def printed(row: Any) -> str | None:
            run = self._repo.get_run(row.id)
            return run.report_info.part_number_raw if run is not None and run.report_info is not None else None

        held_back = protected_documents(self._repo)

        def blocked(row: Any) -> bool:
            run = self._repo.get_run(row.id)
            return run is not None and str(run.document_id) in held_back

        rows = self.analysis_index()
        mine = next((r for r in rows if r.id == str(run_id)), None)
        if mine is None or (mine.part_id is None and not printed(mine)):
            return "NO_PART"
        before = run_comparison.previous_row(rows, mine.id, printed, blocked)
        if before is None:
            return None
        return run_comparison.compare(mine, before, self.measurement_views(mine.id), self.measurement_views(before.id))

    def run_commentaries(self, run_id: str) -> list[Any]:
        """Every stored comment of this analysis version, oldest first (append-only)."""
        from gearinspect.persistence.commentary_repository import CommentaryRepository

        return CommentaryRepository(self._repo.engine).for_run(run_id)

    def analysis_brief(self, run_id: str, language: str) -> tuple[dict[str, list[str]], Any]:
        """P5: the short assessment of one analysis version and the stored comment it came from. Without a
        current comment of this version and language the program writes it now and no comment is returned."""
        from gearinspect.ai import assistant, findings
        from gearinspect.ai.tools import SourceBook

        from .assistant_data import AssistantData

        for c in reversed(self.run_commentaries(run_id)):
            stored = {k: list(v) for k, v in c.sections if k in findings.BRIEF_KEYS}
            if stored and c.language == language and c.prompt_version == assistant.PROMPT_VERSION:
                return stored, c
        if self._paths is None:
            return {}, None
        tr = Translator(language)
        with AssistantData(self._paths.database_file, language) as data:
            _args, summary = data.run("get_run_summary", {"run_id": run_id}, SourceBook())
        brief = findings.brief(summary, tr)
        return {k: [notation.humanize(x, language) for x in v] for k, v in brief.items() if v}, None

    def comment_on_run(self, run_id: str, language: str, *, trigger: str, author: str,
                       cancel: Callable[[], bool] | None = None) -> Any:
        """Ask the local model for an engineering commentary on one analysis and store it (call off the UI
        thread). Always stores one row: the model's checked answer (DONE), or the program's own text with
        the reason the model was not used (SKIPPED: model not available or not enough memory; FAILED:
        answer rejected, time limit). Raises AICancelled when cancelled (nothing stored)."""
        from gearinspect import __version__
        from gearinspect.ai import assistant
        from gearinspect.persistence.commentary_repository import CommentaryRepository

        from .assistant_data import AssistantData

        if self._paths is None:
            raise RuntimeError("data folder not configured")
        if self._repo.get_run(run_id) is None:
            raise ValueError("RUN_NOT_FOUND")
        settings = self.ai_settings()
        # an automatic comment never opens a question for the person: a server that needs approval is skipped
        provider = self.ai_provider()
        if trigger != "MANUAL" and isinstance(provider, Gate):
            provider.ask_nobody()
        tr = Translator(language)
        question = tr.t("commentary.question")
        context = self._knowledge_context(question, run=self._repo.get_run(run_id), commentary=True, cancel=cancel)
        with AssistantData(self._paths.database_file, language) as data, self._model_held(provider):
            answer = assistant.ask(question, scope_part=None, scope_run=run_id, run_tool=data.run,
                                   provider=provider, tr=tr, cancel=cancel, commentary=True)
            answer = knowledge_answer.extend(answer, context, question, provider=provider, tr=tr, cancel=cancel,
                                             commentary=True)
        self.last_commentary_answer = answer  # 05K: the full answer (rejected reply included) for the diagnosis
        digest = None
        if provider is not None:
            try:
                digest = next((m.digest for m in provider.installed_models() if m.name == provider.model), None)
            except AIError:
                digest = None
        reason = answer.fallback_reason
        code = (reason or "").split(":")[0]
        status = "DONE" if answer.origin.startswith("AI:") else (
            "SKIPPED" if code in SKIP_REASONS else "FAILED")
        return CommentaryRepository(self._repo.engine).add(
            run_id=run_id, language=language, trigger=trigger, status=status, reason=reason,
            origin=answer.origin, model=getattr(provider, "model", None), model_digest=digest,
            prompt_version=assistant.PROMPT_VERSION, program_version=__version__, question=question,
            text=answer.text, sections=answer.sections,
            sources=_stored_sources(answer.sources, context, tr),
            settings=self._commentary_settings(settings, provider),
            author=author)

    def _commentary_settings(self, settings: AISettings, provider: Any) -> dict[str, Any]:
        """What a stored comment remembers about the model that wrote it."""
        profile = getattr(provider, "profile", None)
        if profile is None:
            return {"provider": "ollama", "place": ai_profiles.LOCAL, "context_tokens": settings.context_tokens,
                    "threads": settings.threads, "keep_alive": settings.keep_alive,
                    "timeout_s": settings.timeout_s}
        return {"provider": profile.name, "protocol": profile.protocol, "place": profile.place,
                "host": profile.host, "context_tokens": profile.context_tokens, "sharing": profile.sharing,
                "anonymized": profile.anonymize, "timeout_s": profile.timeout_s}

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

    # -- P4: more fields, a tooth number per column, confirming many, the three views --------------
    def correct_observation(self, run_id: str, observation_id: UUID, changes: corrections.Changes, *,
                            author: str, reason: str) -> AnalysisRun:
        return corrections.correct_observation(self._repo, run_id, observation_id, changes, author=author,
                                               reason=reason)[0]

    def assign_tooth(self, run_id: str, observation_ids: list[UUID], tooth: int, *, author: str,
                     reason: str) -> AnalysisRun:
        return corrections.assign_tooth(self._repo, run_id, observation_ids, tooth, author=author, reason=reason)[0]

    def confirm_values(self, run_id: str, observation_ids: list[UUID], *, author: str, reason: str) -> AnalysisRun:
        return corrections.confirm_values(self._repo, run_id, observation_ids, author=author, reason=reason)[0]

    def column_mates(self, run_id: str, observation_id: UUID) -> list[str]:
        run = self._repo.get_run(run_id)
        return [str(o.id) for o in corrections.column_mates(run, observation_id)] if run is not None else []

    def manual_entries(self, run_id: str) -> frozenset[str]:
        """Observations of the run whose value a person entered (not only confirmed)."""
        return corrections.manual_entries(self._repo.corrections_for_runs(self._repo.run_lineage(run_id)))

    def measurement_views(self, run_id: str) -> list[measurement_view.MeasurementView]:
        snap = self._repo.get_run_snapshot(run_id)
        return measurement_view.assess(snap, self.manual_entries(run_id)) if snap is not None else []

    # -- final round: the independent calculation by an approved standard rule ----------------------
    @property
    def standard_rules(self) -> StandardRules:
        return StandardRules(self._repo.engine)

    def active_standard_rules(self, run_id: str) -> list[Any]:
        snap = self._repo.get_run_snapshot(run_id)
        return self.standard_rules.active(synthetic=bool(snap and snap["is_synthetic"]))

    def standard_geometry(self, run_id: str) -> Geometry:
        run = self._repo.get_run(run_id)
        return drawing_geometry(run) if run is not None else Geometry(None, {})

    def check_by_standard(self, run_id: str, rule_sha256: str, **kwargs: Any) -> StandardCheck:
        run = self._repo.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        return self.standard_rules.check(run, rule_sha256, **kwargs)

    def standard_checks(self, run_id: str) -> list[StandardCheck]:
        """Calculations of exactly this analysis version (a correction needs a new calculation)."""
        return self.standard_rules.checks([run_id])

    def _report_context(self, run_id: str, language: str) -> Any:
        """P5: what the reading pages of the workbook need; only a current comment of this version is used."""
        from gearinspect.reporting.report_sheets import ReportContext

        brief, comment = self.analysis_brief(run_id, language)
        rows = self.analysis_index([run_id])
        part_id = rows[0].part_id if rows else None
        overview = self._parts.get_part(part_id) if part_id else None
        return ReportContext(views=self.measurement_views(run_id), brief=brief, comment=comment,
                             part_code=rows[0].part_code if rows else None,
                             part_name=getattr(overview, "name", None), exported_by=session_author(),
                             standard=next(reversed(self.standard_checks(run_id)), None))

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
                          overwrite=overwrite, drawing_document=drawing_ref, requirement_reviews=reviews,
                          report=self._report_context(run_id, language))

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

    # -- analyses list (05E): filters, labels, archive (logged; never deleted) ----------------------
    def analysis_index(self, run_ids: list[str] | None = None) -> list[analysis_list.RunRow]:
        """Every run (or the given ones) as a light list row, newest first. Reads no snapshot."""
        index = self._repo.run_index_rows()
        if run_ids is not None:
            wanted = {str(r) for r in run_ids}
            index = [r for r in index if r["id"] in wanted]
        return analysis_list.build_rows(
            index, roots=self._parts.chain_roots(), links=self._parts.run_links([r["id"] for r in index]),
            labels=self._parts.labels_by_object(ObjectType.RUN), archived=self._parts.archived_ids(ObjectType.RUN))

    def recent_analyses(self, limit: int = 8) -> list[analysis_list.RunRow]:
        """The newest analyses as they stand now: latest version of each, archived ones left out."""
        return [r for r in self.analysis_index() if r.is_latest and not r.archived][:limit]

    def _root(self, run_id: str) -> str:
        return self._parts.chain_roots().get(str(run_id), str(run_id))

    def set_run_archived(self, run_id: str, *, archived: bool, author: str, reason: str) -> None:
        """Hide (or show again) a run's whole correction chain. Logged with name and reason; the run,
        its results and its document are never changed or deleted."""
        if self._repo.get_run_snapshot(run_id) is None:
            raise PartRecordError("RUN_NOT_FOUND", str(run_id))
        root = self._root(run_id)
        if (root in self._parts.archived_ids(ObjectType.RUN)) == archived:
            raise PartRecordError("ALREADY_ARCHIVED" if archived else "NOT_ARCHIVED", root)
        self._parts.set_archived(ObjectType.RUN, root, archived=archived, author=author, reason=reason)

    def set_object_archived(self, object_type: ObjectType, object_id: str, *, archived: bool, author: str,
                            reason: str) -> None:
        """Hide (or show again) a part or a drawing (05E). Logged with name and reason; links, readings and
        analyses that use it are not changed; nothing is deleted."""
        if object_type is ObjectType.RUN:
            self.set_run_archived(object_id, archived=archived, author=author, reason=reason)
            return
        if object_type is ObjectType.PART and self._parts.get_part(object_id) is None:
            raise PartRecordError("PART_NOT_FOUND", object_id)
        if object_type is ObjectType.DRAWING and self._repo.get_document(object_id) is None:
            raise PartRecordError("DRAWING_NOT_FOUND", object_id)
        if (str(object_id) in self._parts.archived_ids(object_type)) == archived:
            raise PartRecordError("ALREADY_ARCHIVED" if archived else "NOT_ARCHIVED", str(object_id))
        self._parts.set_archived(object_type, str(object_id), archived=archived, author=author, reason=reason)

    def archived_ids(self, object_type: ObjectType) -> set[str]:
        return self._parts.archived_ids(object_type)

    def archive_history(self, object_type: ObjectType, object_id: str) -> list[dict[str, Any]]:
        return self._parts.archive_history(object_type, str(object_id))

    def label_names(self) -> list[str]:
        return [name for _id, name in self._parts.all_labels()]

    def run_labels(self, run_id: str) -> list[str]:
        return self._parts.labels_of(ObjectType.RUN, self._root(run_id))

    def set_run_labels(self, run_id: str, names: list[str], *, author: str) -> tuple[list[str], list[str]]:
        """Make the chain's labels exactly `names` (new names create labels). Returns (added, removed).
        Every change is an append-only ADD/REMOVE record with the self-reported name."""
        if not author.strip():
            raise PartRecordError("AUTHOR_REQUIRED")
        root = self._root(run_id)
        wanted = {" ".join(n.split()) for n in names if n.strip()}
        current = set(self._parts.labels_of(ObjectType.RUN, root))
        by_norm = {name.casefold(): (label_id, name) for label_id, name in self._parts.all_labels()}
        cur_norm = {c.casefold() for c in current}
        want_norm = {w.casefold(): w for w in wanted}
        added, removed = [], []
        for norm, name in sorted(want_norm.items()):
            if norm not in cur_norm:
                label_id = by_norm[norm][0] if norm in by_norm else self._parts.create_label(name, created_by=author)
                self._parts.set_label(label_id, ObjectType.RUN, root, on=True, author=author)
                added.append(by_norm[norm][1] if norm in by_norm else name)
        for name in sorted(current, key=str.casefold):
            if name.casefold() not in want_norm:
                self._parts.set_label(by_norm[name.casefold()][0], ObjectType.RUN, root, on=False, author=author)
                removed.append(name)
        return sorted(added, key=str.casefold), sorted(removed, key=str.casefold)

    def run_record_history(self, run_id: str) -> list[dict[str, Any]]:
        """Runs of the correction chain, part links, labels and archive records, oldest first (05E)."""
        root = self._root(run_id)
        roots = self._parts.chain_roots()
        chain = [rid for rid, rt in roots.items() if rt == root] or [str(run_id)]
        events: list[dict[str, Any]] = []
        for summary in self._repo.runs_by_ids(chain):
            events.append({"kind": "RUN", "created_at": summary.created_at, "run_id": summary.id,
                           "program_verdict": summary.program_verdict})
        for c in self._repo.corrections_for_runs(chain):
            events.append({"kind": "CORRECTION", "created_at": c.created_at.isoformat(), "author": c.author,
                           "reason": c.reason, "correction": c.kind.value})
        for rec in self._parts.link_history(root):
            events.append({"kind": "LINK", "created_at": rec["created_at"], "author": rec["author"],
                           "reason": rec.get("reason") or "", "action": rec["action"],
                           "part_id": rec.get("part_id")})
        for rec in self._parts.label_history(ObjectType.RUN, root):
            events.append(dict(rec, kind="LABEL"))
        for rec in self._parts.archive_history(ObjectType.RUN, root):
            events.append(dict(rec, kind="ARCHIVE"))
        return sorted(events, key=lambda e: str(e["created_at"]))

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

    # -- parts library (05D): manual part data, revisions, notes, links ---------------------------
    def part_overview(self) -> list[PartOverview]:
        counts = self._parts.part_counts()
        values = self._parts.part_level_values()
        out = []
        for part in self._parts.list_parts():
            c = counts.get(part.id, {})
            v = values.get(part.id, {})
            out.append(PartOverview(part=part, name=v.get("name"), customer=v.get("customer"),
                                    revisions=c.get("revisions", 0), drawings=c.get("drawings", 0),
                                    reports=c.get("reports", 0), notes=c.get("notes", 0)))
        return out

    def create_part(self, code: str, *, author: str, name: str = "", customer: str = "", revision: str = "",
                    accept_similar: bool = False) -> PartSummary:
        """New part typed by a person (no document needed). Every field but the code is optional."""
        part = self._parts.create_part(code, created_by=author, accept_similar=accept_similar)
        for key, text in (("name", name), ("customer", customer)):
            if text.strip():
                self._parts.set_value(part.id, key, text, author=author)
        if revision.strip():
            self._parts.add_revision(part.id, revision, author=author)
        return part

    def part_values(self, part_id: str) -> dict[tuple[str | None, str], PartValue]:
        return self._parts.current_values(part_id)

    def set_part_value(self, part_id: str, key: str, text: str, *, author: str, revision_id: str | None = None,
                       reason: str = "") -> PartValue:
        return self._parts.set_value(part_id, key, text, author=author, revision_id=revision_id, reason=reason)

    def clear_part_value(self, part_id: str, key: str, *, author: str, reason: str,
                         revision_id: str | None = None) -> PartValue:
        return self._parts.clear_value(part_id, key, author=author, reason=reason, revision_id=revision_id)

    def verify_part_value(self, value_id: str, *, author: str, note: str = "") -> None:
        self._parts.verify_value(value_id, author=author, note=note)

    def part_value_history(self, part_id: str) -> list[dict[str, Any]]:
        return self._parts.value_history(part_id)

    def add_part_note(self, part_id: str, text: str, *, author: str, revision_id: str | None = None) -> PartNote:
        return self._parts.add_note(part_id, text, author=author, revision_id=revision_id)

    def part_notes(self, part_id: str) -> list[PartNote]:
        return self._parts.notes(part_id)

    def part_drawings(self, part_id: str) -> list[tuple[DrawingRow, RunLink]]:
        links = self._parts.drawings_of_part(part_id)
        return [(row, links[row.document_id]) for row in self._drawings.list_drawings()
                if row.document_id in links]

    def part_reports(self, part_id: str) -> list[PartReport]:
        links = self._parts.runs_of_part(part_id)
        return [self._part_report(run, links[run.id]) for run in self._repo.runs_by_ids(list(links))]

    def part_comparison(self, part_id: str, drawing_document_id: str, run_id: str) -> PairComparison:
        """05H: compare a drawing and a report that a person linked to the same part (no verdict).

        Only pairs confirmed through part links are compared; anything else is refused
        (``NOT_SAME_PART``), never guessed from part numbers."""
        drawing_link = self._parts.drawings_of_part(part_id).get(str(drawing_document_id))
        report_link = self._parts.run_links([str(run_id)]).get(str(run_id))
        if drawing_link is None or report_link is None or report_link.part is None \
                or report_link.part.id != part_id:
            raise PartRecordError("NOT_SAME_PART")
        view = self.drawing_view(drawing_document_id)
        run = self._repo.get_run(run_id)
        if view is None or run is None:
            raise PartRecordError("NO_READING")
        return compare_pair(view.info, view.requirements, run.observations, run.report_info,
                            drawing_link_revision=drawing_link.revision.revision_raw if drawing_link.revision else None,
                            report_link_revision=report_link.revision.revision_raw if report_link.revision else None)

    def export_part_workbook(self, part_id: str, path: Path, language: str, *, overwrite: bool = False) -> Path:
        """05I part workbook: values, drawings, reports (verdicts as stored), gear data and the 05H
        comparison of every linked drawing x report pair. Nothing is evaluated here."""
        from gearinspect.reporting.workbooks import PairResult, PartBook, export_part_workbook

        part = self._parts.get_part(part_id)
        if part is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        values = self.part_values(part_id)
        doc_ids = {v.source_document_id for v in values.values() if v.source_document_id}
        names: dict[str, str] = {}
        for doc_id in doc_ids:
            doc = self._repo.get_document(doc_id)
            names[doc_id] = doc["original_name"] if doc else "—"
        drawings = self.part_drawings(part_id)
        reports = sorted(self.part_reports(part_id), key=lambda r: r.run.created_at)
        gear, pairs = [], []
        for row, _link in drawings:
            view = self.drawing_view(row.document_id)
            if view is not None and view.info.gear_data:
                gear.append((row.original_name, view.info))
            for rep in reports:
                report_name = rep.file_name or rep.run.id[:8]
                try:
                    pairs.append(PairResult(row.original_name, report_name,
                                            self.part_comparison(part_id, row.document_id, rep.run.id)))
                except PartRecordError as exc:
                    pairs.append(PairResult(row.original_name, report_name, None, exc.code))
        book = PartBook(part=part, archived=part_id in self._parts.archived_ids(ObjectType.PART),
                        revisions=self._parts.revisions(part_id), values=values, doc_names=names,
                        drawings=drawings, reports=reports, gear=gear, pairs=pairs, notes=self.part_notes(part_id))
        return export_part_workbook(book, path, Translator(language), overwrite=overwrite)

    def export_run_list(self, rows: list[analysis_list.RunRow], filter_lines: list[tuple[str, str]], total: int,
                        path: Path, language: str, *, overwrite: bool = False) -> Path:
        """05I: the analyses list exactly as filtered (one row per run, not per part)."""
        from gearinspect.reporting.workbooks import export_list_workbook

        return export_list_workbook(rows, filter_lines, total, path, Translator(language), overwrite=overwrite)

    def default_book_path(self, stem: str) -> Path:
        from gearinspect.reporting.excel import unique_path

        assert self.exports_dir is not None
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem).strip("._") or "GearInspect"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return unique_path(self.exports_dir, f"{safe}_{stamp}.xlsx")

    def part_statistics_records(self, part_id: str) -> list[Any]:
        """05J: one record per report linked to the part (latest run of each chain), verdicts as listed."""
        from dataclasses import replace

        from gearinspect.analytics.statistics import report_record

        out = []
        for rep in self.part_reports(part_id):
            run = self._repo.get_run(rep.run.id)
            if run is None:
                continue
            rec = report_record(run, revision=rep.link.revision.revision_raw if rep.link.revision else None,
                                vendor=rep.vendor, document_id=str(run.document_id) if run.document_id else None)
            s = rep.run  # the stored list values (a later human disposition included)
            out.append(replace(rec, program_verdict=s.program_verdict, device_verdict=s.device_verdict,
                               human_disposition=s.human_disposition, drawing_verdict=s.drawing_verdict))
        return out

    def _part_report(self, run: RunSummary, link: RunLink | None) -> PartReport:
        snapshot = self._repo.get_run_snapshot(run.id)
        doc_id = (snapshot or {}).get("document_id")
        doc = self._repo.get_document(doc_id) if doc_id else None
        part_no, revision = part_card.report_identity(snapshot)
        return PartReport(run=run, link=link, file_name=doc["original_name"] if doc else None,  # type: ignore[arg-type]
                          report_part_number=part_no, report_revision=revision,
                          vendor=part_card.report_vendor(snapshot))

    def linkable_reports(self, limit: int = 200) -> list[PartReport]:
        """Latest runs of correction chains that are not linked to any part (newest first)."""
        latest = [r for r in self._repo.list_runs(limit * 3)]
        roots = self._parts.chain_roots()
        seen: set[str] = set()
        chains = []
        for run in latest:  # newest first: the first run seen of a chain is its latest
            root = roots.get(run.id, run.id)
            if root not in seen:
                seen.add(root)
                chains.append(run)
        links = self._parts.run_links([r.id for r in chains])
        free = [r for r in chains if links.get(r.id) is None or links[r.id].part is None]
        return [self._part_report(r, None) for r in free[:limit]]

    def link_report(self, run_id: str, part_id: str, *, author: str, revision_id: str | None = None,
                    reason: str = "", accept_mismatch: bool = False) -> None:
        """Link a report's correction chain to a part. A part number or drawing revision printed in the
        report that differs from the chosen one needs the person's confirmation and a reason."""
        part = self._parts.get_part(part_id)
        if part is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        part_no, report_rev = part_card.report_identity(self._repo.get_run_snapshot(run_id))
        mismatch = []
        if part_no and normalize_part_code(part_no) != part.normalized_code:
            mismatch.append("PART_DIFFERS_FROM_REPORT")
        if report_rev and revision_id is not None:
            rev = next((r for r in self._parts.revisions(part_id) if r.id == revision_id), None)
            if rev is not None and normalize_revision(rev.revision_raw) != normalize_revision(report_rev):
                mismatch.append("REVISION_DIFFERS_FROM_REPORT")
        if mismatch and not accept_mismatch:
            raise PartRecordError(mismatch[0], ", ".join(mismatch))
        if mismatch and not reason.strip():
            raise PartRecordError("MISMATCH_REASON_REQUIRED", ", ".join(mismatch))
        self._parts.link_run(run_id, part_id, author=author, revision_id=revision_id, reason=reason)

    def unlink_report(self, run_id: str, *, author: str, reason: str) -> None:
        self._parts.unlink_run(run_id, author=author, reason=reason)

    def drawing_import_plan(self, document_id: str, part_id: str) -> tuple[str | None, list[part_card.ImportRow]]:
        """(target revision id, offered values) for taking values from a drawing linked to the part."""
        link = self._parts.drawings_of_part(part_id).get(str(document_id))
        if link is None:
            raise PartRecordError("DRAWING_NOT_OF_PART", str(document_id))
        view = self.drawing_view(document_id)
        if view is None:
            raise PartRecordError("DRAWING_HAS_NO_READING", str(document_id))
        revision_id = link.revision.id if link.revision else None
        return revision_id, part_card.import_plan(view.info, self._parts.current_values(part_id), revision_id)

    def apply_drawing_import(self, document_id: str, part_id: str, *, author: str) -> int:
        """Record every ADD row of the plan (READ, source: the drawing; a value a person typed on the
        drawing page stays ENTERED). Existing values are never replaced. Returns the number added."""
        revision_id, rows = self.drawing_import_plan(document_id, part_id)
        added = 0
        for row in rows:
            if row.action != "ADD" or row.value_text is None:
                continue
            scope_rev = revision_id if PART_FIELD_BY_KEY[row.key].scope is FieldScope.REVISION else None
            self._parts.set_value(part_id, row.key, row.value_text, author=author, revision_id=scope_rev,
                                  source=ValueSource.ENTERED if row.entered_on_drawing else ValueSource.READ,
                                  source_document_id=str(document_id))
            added += 1
        return added

    def part_history(self, part_id: str) -> list[dict[str, Any]]:
        """Part, revision, value, verification, note and link records of the part, oldest first."""
        part = self._parts.get_part(part_id)
        if part is None:
            return []
        events: list[dict[str, Any]] = [{"kind": "PART", "created_at": part.created_at, "author": part.created_by,
                                         "text": part.raw_code}]
        for rev in self._parts.revisions(part_id):
            events.append({"kind": "REVISION", "created_at": rev.created_at, "text": rev.revision_raw,
                           "source": rev.source})
        events += self._parts.value_history(part_id)
        for note in self._parts.notes(part_id):
            events.append({"kind": "NOTE", "created_at": note.created_at, "author": note.author,
                           "text": note.text, "revision_id": note.revision_id})
        events += [dict(e, kind="LINK") for e in self._parts.link_records_of_part(part_id)]
        return sorted(events, key=lambda e: e["created_at"])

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
