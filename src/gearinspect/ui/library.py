"""Reference library: import authorized documents with metadata, search them with page citations.

Imported documents are references for the user; they never become rules or limits.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.session import author as session_author
from gearinspect.app.library import AccessStatus, LibraryAuthority, LibraryCategory, LibraryError, LibraryImport
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator

from .art_widgets import EmptyOverlay
from .common import heading, item, percent
from .pdf_viewer import ViewerWindow
from .tasks import BackgroundTask
from .svg_icons import icon
from .theme import tokens
from .widgets import FormDialog, session_label

_log = logging.getLogger(__name__)
DOC_COLUMNS = ("library.col.title", "library.col.standard", "library.col.category", "library.col.edition",
               "library.col.pages", "library.col.status", "library.col.ai", "library.col.added")
HIT_COLUMNS = ("library.col.title", "library.col.edition", "library.col.page", "library.col.clause",
               "library.col.snippet")
ACTIONS = ("view", "search_in", "edit", "toggle_ai", "retry_pages", "reindex", "archive")
MENU_ACTIONS = ("retry_pages", "reindex", "archive")  # behind "More": six buttons do not fit a 1280 px Windows screen


def document_window(owner: QWidget, tr: Translator, service: AnalysisService, document_id: str, page: int,
                    region: str = "", title: str = "") -> ViewerWindow:
    """The stored original at ``page`` (1-based) with the used passage outlined."""
    window = ViewerWindow(tr, service.page_image, service.page_count, title or tr.t("nav.library"), owner.window())
    window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    values = [v for v in region.split(",") if v]
    bbox = dict(zip(("x0", "y0", "x1", "y1"), map(float, values), strict=False)) if len(values) == 4 else None
    window.show()
    window.viewer.show_evidence(document_id, max(page - 1, 0), bbox)
    return window


class LibraryPage(QWidget):
    progressed = Signal(str, int, int)  # from the indexing thread
    documents_changed = Signal()

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._file: Path | None = None
        self._message = ""
        self._query = ""
        self._docs: list[dict[str, Any]] = []
        self._scope: str | None = None  # search inside one document
        self._task: BackgroundTask | None = None
        self._stopped = False  # the user stopped indexing: it waits for "continue"
        self._files: list[Path] = []
        self.viewer_window: ViewerWindow | None = None

        self.heading = heading(QLabel())
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.import_group = QGroupBox()
        self.choose = QPushButton()
        self.choose.clicked.connect(self._choose_file)
        self.file_label = QLabel()
        self.title = QLineEdit()
        self.edition = QLineEdit()
        self.category = QComboBox()
        for c in LibraryCategory:
            self.category.addItem("", c.value)
        self.authority = QComboBox()
        for a in LibraryAuthority:
            self.authority.addItem("", a.value)
        self.access = QComboBox()
        for s in AccessStatus:
            self.access.addItem("", s.value)
        self.imported_by = session_label()  # 05L rev 2: the signed-in user, read-only
        self.note = QLineEdit()
        self.authorized = QCheckBox()
        self.import_button = QPushButton()
        self.import_button.clicked.connect(self.import_selected)
        self._labels = {k: QLabel() for k in ("title", "edition", "category", "authority", "access",
                                              "imported_by", "note")}
        form = QFormLayout()
        form.addRow(self.choose, self.file_label)
        form.addRow(self._labels["title"], self.title)
        form.addRow(self._labels["edition"], self.edition)
        form.addRow(self._labels["category"], self.category)
        form.addRow(self._labels["authority"], self.authority)
        form.addRow(self._labels["access"], self.access)
        form.addRow(self._labels["imported_by"], self.imported_by)
        form.addRow(self._labels["note"], self.note)
        form.addRow(self.authorized)
        form.addRow(self.import_button)
        self.import_group.setLayout(form)

        # 05L: the add form opens on demand; the library and its search fill the page
        self.form_message = QLabel()
        self.form_message.setObjectName("warningBanner")
        self.form_message.setWordWrap(True)
        self.form_message.setVisible(False)
        self.import_dialog = FormDialog(self, "", "", "", lambda: self.import_selected() is not None)
        self.import_dialog.body.addWidget(self.import_group)
        self.import_dialog.body.addWidget(self.form_message)
        self.add_button = QPushButton()
        self.add_button.setObjectName("primary")
        tk = tokens()
        self.add_button.setIcon(icon("file-plus", "#ffffff", None, tk.icon_size))
        self.add_button.clicked.connect(self.open_import_dialog)

        self.docs_table = QTableWidget(0, len(DOC_COLUMNS))
        self.empty_overlay = EmptyOverlay(self.docs_table, "library")
        self.search_box = QLineEdit()
        self.search_box.setClearButtonEnabled(True)
        self.search_box.addAction(icon("search", tk.text_muted, None, tk.icon_size),
                                  QLineEdit.ActionPosition.LeadingPosition)
        self.search_box.returnPressed.connect(self.search)
        self.search_button = QPushButton()
        self.search_button.clicked.connect(self.search)
        self.search_mode = QLabel()
        self.search_mode.setObjectName("muted")
        self.search_mode.setWordWrap(True)
        self.hits_table = QTableWidget(0, len(HIT_COLUMNS))
        for table in (self.docs_table, self.hits_table):
            table.setAlternatingRowColors(True)
            table.setShowGrid(False)
            table.verticalHeader().setVisible(False)
            table.horizontalHeader().setStretchLastSection(True)
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.docs_table.horizontalHeader().setStretchLastSection(False)
        self.actions: dict[str, QPushButton | QAction] = {}
        self.more_button = QPushButton()
        self.more_button.setMenu(QMenu(self.more_button))
        action_row = QHBoxLayout()
        for name in ACTIONS:
            if name in MENU_ACTIONS:
                button = self.more_button.menu().addAction("")
                button.triggered.connect(lambda _c=False, n=name: getattr(self, n + "_selected")())
            else:
                button = QPushButton()
                button.clicked.connect(lambda _c=False, n=name: getattr(self, n + "_selected")())
                action_row.addWidget(button)
            self.actions[name] = button
        action_row.addWidget(self.more_button)
        action_row.addStretch(1)
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(220)
        self.progress_label = QLabel()
        self.progress_label.setObjectName("muted")
        self.progress_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.progress_button = QPushButton()
        self.progress_button.clicked.connect(self._stop_or_continue)
        self.progress_row = QWidget()
        pl = QHBoxLayout(self.progress_row)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.progress_bar)
        pl.addWidget(self.progress_label, 1)
        pl.addWidget(self.progress_button)
        self.progress_row.setVisible(False)
        self.progressed.connect(self._on_progress)
        self.docs_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.docs_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.docs_table.itemSelectionChanged.connect(self._render_actions)
        self.docs_table.cellDoubleClicked.connect(lambda _r, _c: self.view_selected())
        self.hits_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.hits_table.cellDoubleClicked.connect(lambda row, _c: self.open_hit(row))
        self.scope_button = QPushButton()
        self.scope_button.setObjectName("flat")
        self.scope_button.setVisible(False)
        self.scope_button.clicked.connect(self.clear_scope)
        self.message = QLabel()
        self.message.setObjectName("infoBanner")
        self.message.setWordWrap(True)
        self.message.setVisible(False)
        self.notice.setObjectName("warningBanner")  # the library is reference text, never a rule
        search_row = QHBoxLayout()
        search_row.addWidget(self.search_box, 1)
        search_row.addWidget(self.search_button)
        search_row.addWidget(self.scope_button)
        search_row.addSpacing(12)
        search_row.addWidget(self.add_button)
        self.docs_title, self.hits_title = QLabel(), QLabel()
        self.docs_title.setObjectName("sectionTitle")
        self.hits_title.setObjectName("sectionTitle")
        docs_box, hits_box = QWidget(), QWidget()
        self.hits_box = hits_box
        dl = QVBoxLayout(docs_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.docs_title)
        dl.addWidget(self.docs_table, 1)
        self.state_label = QLabel()  # 06C.2: what was read of the selected document
        self.state_label.setObjectName("muted")
        self.state_label.setWordWrap(True)
        self.state_label.setVisible(False)
        dl.addWidget(self.state_label)
        dl.addLayout(action_row)
        hl = QVBoxLayout(hits_box)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self.hits_title)
        hl.addWidget(self.search_mode)
        hl.addWidget(self.hits_table, 1)
        self.split = QSplitter(Qt.Orientation.Vertical)
        self.split.addWidget(hits_box)
        self.split.addWidget(docs_box)
        self.split.setChildrenCollapsible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.addWidget(self.heading)
        layout.addWidget(self.notice)
        layout.addLayout(search_row)
        layout.addWidget(self.split, 1)
        layout.addWidget(self.progress_row)
        layout.addWidget(self.message)
        self._hits: list[Any] = []

    # -- import --------------------------------------------------------------------
    def _choose_file(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, self._tr.t("library.choose"), "", "PDF (*.pdf)")
        if names:
            self.set_files([Path(n) for n in names])

    def open_import_dialog(self) -> int:
        self._set_message("")
        self.imported_by.setText(session_author())
        self.import_dialog.setWindowTitle(self._tr.t("library.import_group"))
        return self.import_dialog.exec()

    def set_file(self, path: Path) -> None:
        self.set_files([path])

    def set_files(self, paths: list[Path]) -> None:
        self._files = list(paths)
        self._file = self._files[0] if self._files else None
        if len(self._files) > 1:
            self.title.clear()  # several files: each keeps its own file name as title
        elif self._file is not None and not self.title.text().strip():
            self.title.setText(self._file.stem)
        self.retranslate()

    def import_selected(self) -> str | None:
        """Add the chosen file(s) with the entered data; reading them continues in the background."""
        t = self._tr.t
        if self._file is None:
            self._set_message(t("library.no_file"))
            return None
        several = len(self._files) > 1
        added: list[str] = []
        problems: list[str] = []
        for path in list(self._files):
            meta = LibraryImport(
                title=path.stem if several else self.title.text(), edition=self.edition.text() or None,
                category=LibraryCategory(self.category.currentData()),
                authority=LibraryAuthority(self.authority.currentData()),
                access_status=AccessStatus(self.access.currentData()), imported_by=session_author(),
                authorized=self.authorized.isChecked(), language=None, note=self.note.text() or None,
            )
            try:
                added.append(self._service.add_library_document(path, meta))
                self._files.remove(path)
            except LibraryError as exc:
                problems.append((f"{path.name}: " if several else "") + t("library.error." + exc.code.value))
            except Exception as exc:  # unreadable file etc.: shown, nothing stored
                _log.exception("library import failed")
                problems.append((f"{path.name}: " if several else "")
                                + t("library.failed", detail=getattr(exc, "code", type(exc).__name__)))
        self._file = self._files[0] if self._files else None
        if not problems:
            self.title.clear()
            self.edition.clear()
            self.note.clear()
            self.authorized.setChecked(False)
        self._set_message("\n".join(problems) if problems else t("library.imported"))
        self.retranslate()
        if added:
            self.documents_changed.emit()
            self._stopped = False
            self.start_indexing()
        return added[0] if added and not problems else None

    # -- background reading --------------------------------------------------------
    def start_indexing(self) -> BackgroundTask | None:
        """Read the documents that still need it, off the UI thread."""
        if self._task is not None or self._stopped or not self._service.documents_to_index():
            return self._task
        holder: list[BackgroundTask] = []
        task = BackgroundTask(lambda: self._service.index_library(
            cancel=lambda: holder[0].cancelled,
            progress=lambda title, done, total: self.progressed.emit(title, done, total)), self)
        holder.append(task)
        task.done.connect(self._indexed)
        self._task = task
        self.progress_bar.setRange(0, 0)
        self.progress_label.setText("")
        self.progress_button.setText(self._tr.t("library.indexing.stop"))
        self.progress_row.setVisible(True)
        task.start()
        return task

    def _on_progress(self, title: str, done: int, total: int) -> None:
        if total:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(done)
            self.progress_label.setText(self._tr.t("library.indexing.page", title=title, done=done, total=total))
        else:
            self.progress_bar.setRange(0, 0)
            self.progress_label.setText(self._tr.t("library.indexing.vectors", n=done))
        self._render_docs()

    def _indexed(self, _result: Any, error: BaseException | None) -> None:
        self._task = None
        if error is not None:
            self._set_message(self._tr.t("library.failed", detail=type(error).__name__))
        problem = getattr(self._service, "embedding_problem", None)
        self.progress_row.setVisible(self._stopped)
        if self._stopped:
            self.progress_button.setText(self._tr.t("library.indexing.continue"))
            self.progress_label.setText(self._tr.t("library.indexing.stopped"))
        elif problem:
            self._set_message(self._tr.t("library.indexing.embedding_problem", reason=problem))
        self._render_docs()
        self.documents_changed.emit()
        if not self._stopped:
            self.start_indexing()  # documents added while it ran

    def _stop_or_continue(self) -> None:
        if self._task is not None:
            self._stopped = True
            self._task.cancel()
        else:
            self._stopped = False
            self.progress_row.setVisible(False)
            self.start_indexing()

    def cancel_tasks(self) -> None:
        if self._task is not None:
            self._stopped = True
            self._task.cancel()

    def wait_for_tasks(self) -> None:
        while self._task is not None:
            if not self._task.wait():
                return

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        self._render_docs()
        self.start_indexing()

    # -- actions on the selected document -------------------------------------------
    def selected_document(self) -> dict[str, Any] | None:
        row = self.docs_table.currentRow()
        selected = self.docs_table.selectionModel().hasSelection()
        return self._docs[row] if selected and 0 <= row < len(self._docs) else None

    def view_selected(self) -> None:
        doc = self.selected_document()
        if doc is not None:
            self._open(doc["document_id"], 1, "", doc["title"])

    def open_hit(self, row: int) -> None:
        if 0 <= row < len(self._hits):
            h = self._hits[row]
            box = getattr(h, "bbox", None)
            document_id = getattr(h, "document_id", None) or next(
                (d["document_id"] for d in self._docs if d["id"] == h.library_id), None)
            if document_id:
                self._open(document_id, h.page_index + 1, ",".join(map(str, box)) if box else "", h.title)

    def _open(self, document_id: str, page: int, region: str, title: str) -> None:
        self.viewer_window = document_window(self, self._tr, self._service, document_id, page, region, title)

    def search_in_selected(self) -> None:
        doc = self.selected_document()
        if doc is not None:
            self._scope = doc["id"]
            self.scope_button.setText(self._tr.t("library.search.scope", title=doc["title"][:40]))
            self.scope_button.setVisible(True)
            self.search_box.setFocus()
            if self.search_box.text().strip():
                self.search()

    def clear_scope(self) -> None:
        self._scope = None
        self.scope_button.setVisible(False)
        if self.search_box.text().strip():
            self.search()

    def toggle_ai_selected(self) -> None:
        doc = self.selected_document()
        if doc is not None:
            self._update(doc["id"], {"ai_enabled": 0 if doc["ai_enabled"] else 1})

    def state_text(self, doc: dict[str, Any]) -> str:
        """Pages, OCR, passages, search vectors, last reading, reasons and possible duplicates."""
        t = self._tr.t
        s = self._service.library_document_state(doc["id"])
        if s is None:
            return ""
        parts = [t("library.state.pages", read=s.read, total=s.pages)]
        if s.ocr:
            parts.append(t("library.state.ocr", n=s.ocr))
        parts.append(t("library.state.passages", n=s.passages))
        if s.vectors is not None:
            parts.append(t("library.state.vectors", n=s.vectors, total=s.passages))
        if s.updated_at:
            parts.append(t("library.state.updated", date=s.updated_at[:16].replace("T", " ")))
        lines = [" · ".join(parts)]
        for reason in s.reasons:
            key = "library.state.reason." + reason
            shown = ", ".join(map(str, s.unread[:12])) + (" …" if len(s.unread) > 12 else "")
            lines.append(t(key, pages=shown) if self._tr.has(key) else t("library.state.reason.OTHER", code=reason))
        if s.duplicates:
            lines.append(t("library.state.duplicate", titles="; ".join(s.duplicates[:3])))
        return "\n".join(lines)

    def retry_pages_selected(self) -> BackgroundTask | None:
        """Read the pages without text again (after OCR was installed); the others stay as they are."""
        doc = self.selected_document()
        if doc is None or self._task is not None:
            return None
        holder: list[BackgroundTask] = []
        task = BackgroundTask(lambda: self._service.retry_unread_pages(
            doc["id"], cancel=lambda: holder[0].cancelled,
            progress=lambda done, total: self.progressed.emit(doc["title"], done, total)), self)
        holder.append(task)

        def finished(result: Any, error: BaseException | None) -> None:
            self._set_message(self._tr.t("library.retry.done", n=result or 0) if error is None
                              else self._tr.t("library.failed", detail=type(error).__name__))
            self._indexed(result, None)

        task.done.connect(finished)
        self._task = task
        self.progress_bar.setRange(0, 0)
        self.progress_button.setText(self._tr.t("library.indexing.stop"))
        self.progress_row.setVisible(True)
        task.start()
        return task

    def reindex_selected(self) -> None:
        doc = self.selected_document()
        if doc is not None:
            self._service.reindex_library_document(doc["id"])
            self._stopped = False
            self._render_docs()
            self.start_indexing()

    def archive_selected(self, confirm: bool = True) -> None:
        doc = self.selected_document()
        if doc is None:
            return
        if confirm and QMessageBox.question(
                self, self._tr.t("library.action.archive"),
                self._tr.t("library.archive_confirm", title=doc["title"])) != QMessageBox.StandardButton.Yes:
            return
        self._update(doc["id"], {"archived": 1})

    def edit_selected(self) -> None:
        dialog = self.edit_dialog()
        if dialog is not None:
            dialog.exec()

    def edit_dialog(self) -> FormDialog | None:
        doc = self.selected_document()
        if doc is None:
            return None
        t = self._tr.t
        fields = {name: QLineEdit(doc[name] or "") for name in ("title", "standard_number", "edition", "brand")}
        combos = {"category": (QComboBox(), LibraryCategory, "library.category."),
                  "authority": (QComboBox(), LibraryAuthority, "library.authority.")}
        form = QFormLayout()
        for name, field in fields.items():
            form.addRow(t("library.field." + name), field)
        for name, (combo, enum, prefix) in combos.items():
            for value in enum:
                combo.addItem(t(prefix + value.value), value.value)
            combo.setCurrentIndex(max(combo.findData(doc[name]), 0))
            form.addRow(t("library.field." + name), combo)

        def save() -> bool:
            changes = {name: field.text().strip() or None for name, field in fields.items()}
            changes["title"] = fields["title"].text().strip()
            changes.update({name: combo.currentData() for name, (combo, _e, _p) in combos.items()})
            try:
                self._update(doc["id"], changes)
            except LibraryError as exc:
                self._set_message(t("library.error." + exc.code.value))
                return False
            return True

        dialog = FormDialog(self, t("library.action.edit"), t("library.save"), t("common.cancel"), save)
        dialog.body.addLayout(form)
        dialog.fields, dialog.combos = fields, {k: v[0] for k, v in combos.items()}
        return dialog

    def _update(self, library_id: str, changes: dict[str, Any]) -> None:
        self._service.update_library_document(library_id, changes)
        self._render_docs()
        self.documents_changed.emit()

    # -- search --------------------------------------------------------------------
    def search(self) -> int:
        self._query = self.search_box.text()
        scope = [self._scope] if self._scope else None
        self._hits = list(self._service.find_passages(self._query, library_ids=scope).passages)
        if not self._hits and self._query.strip():  # documents not yet read into passages: page search
            self._hits = [h for h in self._service.search_library(self._query)
                          if scope is None or h.library_id in scope]
        self._render_hits()
        if self._query.strip() and not self._hits:
            self._set_message(self._tr.t("library.no_hits"))
        else:
            self._set_message("")
        return len(self._hits)

    def _render_hits(self) -> None:
        t = self._tr.t
        self.hits_table.setHorizontalHeaderLabels([t(k) for k in HIT_COLUMNS])
        self.hits_table.setRowCount(len(self._hits))
        self.hits_box.setVisible(bool(self._hits) or bool(self._query.strip()))  # no empty table before a search
        for i, h in enumerate(self._hits):
            text = getattr(h, "text", None)
            snippet = " ".join(text.split())[:200] if text is not None else h.snippet
            clause = getattr(h, "clause", "") or getattr(h, "heading", "")[:40]
            for j, v in enumerate((h.title, h.edition or "—", str(h.page_index + 1), clause or "—", snippet)):
                cell = item(v)
                if j == 4 and text is not None:
                    cell.setToolTip(text[:600])
                self.hits_table.setItem(i, j, cell)
        self.hits_table.resizeColumnsToContents()

    def _status_text(self, d: dict[str, Any]) -> str:
        t = self._tr.t
        if not d["ai_enabled"]:
            return t("library.status.DISABLED")
        status = d["status"] or "PENDING"
        if status == "PROCESSING" and d["page_count"]:
            return f"{t('library.status.PROCESSING')} {percent(100 * d['pages_done'] // d['page_count'])}"
        return t("library.status." + status)

    def _render_docs(self) -> None:
        t = self._tr.t
        current = self.selected_document()
        self._docs = self._service.knowledge_documents()
        self.docs_table.blockSignals(True)
        self.docs_table.setHorizontalHeaderLabels([t(k) for k in DOC_COLUMNS])
        self.docs_table.setRowCount(len(self._docs))
        for i, d in enumerate(self._docs):
            values = (d["title"], d["standard_number"] or "—", t("library.category." + d["category"]),
                      d["edition"] or "—", str(d["page_count"]), self._status_text(d),
                      t("library.ai.on" if d["ai_enabled"] else "library.ai.off"), d["imported_at"][:10])
            tip = "\n".join((t("library.authority." + d["authority"]), t("library.access." + d["access_status"]),
                             d["imported_by"]))
            for j, v in enumerate(values):
                cell = item(v)
                cell.setToolTip(tip)
                self.docs_table.setItem(i, j, cell)
        self.docs_table.resizeColumnsToContents()
        # the title takes the free width
        self.docs_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        if current is not None:
            row = next((i for i, d in enumerate(self._docs) if d["id"] == current["id"]), -1)
            self.docs_table.selectRow(row) if row >= 0 else self.docs_table.clearSelection()
        self.docs_table.blockSignals(False)
        self._render_actions()

    def _render_actions(self) -> None:
        doc = self.selected_document()
        self.more_button.setText(self._tr.t("library.action.more"))
        self.more_button.setEnabled(self.docs_table.currentRow() >= 0 and bool(self.docs_table.selectedItems()))
        for name, button in self.actions.items():
            key = name
            if name == "toggle_ai" and doc is not None and not doc["ai_enabled"]:
                key = "toggle_ai_on"
            button.setText(self._tr.t("library.action." + key))
            button.setEnabled(doc is not None)
        text = self.state_text(doc) if doc is not None and self._task is None else ""
        self.state_label.setText(text)
        self.state_label.setVisible(bool(text))
        self.actions["retry_pages"].setEnabled(doc is not None and doc["status"] == "PARTIAL" and self._task is None)

    def _set_message(self, text: str) -> None:
        self._message = text
        self.message.setText(text)
        self.message.setVisible(bool(text))
        self.form_message.setText(text)  # shown inside the add form while it is open
        self.form_message.setVisible(bool(text))

    def retranslate(self) -> None:
        self.empty_overlay.set_text(self._tr.t("empty.library"))
        t = self._tr.t
        self.heading.setText(t("library.heading"))
        self.notice.setText(t("library.notice"))
        self.notice.setToolTip(t("library.notice_tip"))
        self.import_group.setTitle(t("library.import_group"))
        self.choose.setText(t("library.choose"))
        name = ", ".join(p.name for p in self._files[:3]) + (" …" if len(self._files) > 3 else "")
        self.file_label.setText(t("new.selected", name=name) if self._file else t("new.no_file"))
        for key, label in self._labels.items():
            label.setText(t("library.field." + key))
        for combo, prefix in ((self.category, "library.category."), (self.authority, "library.authority."),
                              (self.access, "library.access.")):
            for i in range(combo.count()):
                combo.setItemText(i, t(prefix + str(combo.itemData(i))))
        self.authorized.setText(t("library.authorized"))
        self.authorized.setToolTip(t("library.authorized"))
        self.import_button.setText(t("library.import"))
        self.import_button.setVisible(False)  # 05L: the dialog's own button imports
        self.import_dialog.buttons.button(self.import_dialog.buttons.StandardButton.Ok).setText(t("library.import"))
        self.import_dialog.buttons.button(self.import_dialog.buttons.StandardButton.Cancel).setText(
            t("common.cancel"))
        self.add_button.setText(t("library.add"))
        self.docs_title.setText(t("library.docs_title"))
        self.hits_title.setText(t("library.hits_title"))
        self.search_box.setPlaceholderText(t("library.search_placeholder"))
        self.search_button.setText(t("library.search"))
        self.search_mode.setText(t("library.mode_fts") if self._service.library_uses_fts()
                                 else t("library.mode_like"))
        self.search_mode.setVisible(False)  # P5: how the search works is not the user's concern
        self.search_box.setToolTip(self.search_mode.text())
        self.message.setText(self._message)
        self.message.setVisible(bool(self._message))
        self._render_docs()
        self._render_hits()
