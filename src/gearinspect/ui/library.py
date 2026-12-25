"""Reference library: import authorized documents with metadata, search them with page citations.

Imported documents are references for the user; they never become rules or limits.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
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
from .common import heading, item
from .svg_icons import icon
from .theme import tokens
from .widgets import FormDialog, session_label

_log = logging.getLogger(__name__)
DOC_COLUMNS = ("library.col.title", "library.col.edition", "library.col.category", "library.col.authority",
               "library.col.access", "library.col.pages", "library.col.imported_by")
HIT_COLUMNS = ("library.col.title", "library.col.edition", "library.col.page", "library.col.source",
               "library.col.snippet")


class LibraryPage(QWidget):
    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._file: Path | None = None
        self._message = ""
        self._query = ""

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
        self.message = QLabel()
        self.message.setObjectName("infoBanner")
        self.message.setWordWrap(True)
        self.message.setVisible(False)
        self.notice.setObjectName("warningBanner")  # the library is reference text, never a rule
        search_row = QHBoxLayout()
        search_row.addWidget(self.search_box, 1)
        search_row.addWidget(self.search_button)
        search_row.addSpacing(12)
        search_row.addWidget(self.add_button)
        self.docs_title, self.hits_title = QLabel(), QLabel()
        self.docs_title.setObjectName("sectionTitle")
        self.hits_title.setObjectName("sectionTitle")
        docs_box, hits_box = QWidget(), QWidget()
        dl = QVBoxLayout(docs_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.docs_title)
        dl.addWidget(self.docs_table, 1)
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
        layout.addWidget(self.message)
        self._hits: list[Any] = []

    # -- import --------------------------------------------------------------------
    def _choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, self._tr.t("library.choose"), "", "PDF (*.pdf)")
        if name:
            self.set_file(Path(name))

    def open_import_dialog(self) -> int:
        self._set_message("")
        self.imported_by.setText(session_author())
        self.import_dialog.setWindowTitle(self._tr.t("library.import_group"))
        return self.import_dialog.exec()

    def set_file(self, path: Path) -> None:
        self._file = path
        if not self.title.text().strip():
            self.title.setText(path.stem)
        self.retranslate()

    def import_selected(self) -> str | None:
        t = self._tr.t
        if self._file is None:
            self._set_message(t("library.no_file"))
            return None
        meta = LibraryImport(
            title=self.title.text(), edition=self.edition.text() or None,
            category=LibraryCategory(self.category.currentData()),
            authority=LibraryAuthority(self.authority.currentData()),
            access_status=AccessStatus(self.access.currentData()), imported_by=session_author(),
            authorized=self.authorized.isChecked(), language=None, note=self.note.text() or None,
        )
        try:
            library_id = self._service.import_library_document(self._file, meta)
        except LibraryError as exc:
            self._set_message(t("library.error." + exc.code.value))
            return None
        except Exception as exc:  # unreadable file etc.: shown, nothing stored
            _log.exception("library import failed")
            self._set_message(t("library.failed", detail=getattr(exc, "code", type(exc).__name__)))
            return None
        self._file = None
        self.title.clear()
        self.edition.clear()
        self.note.clear()
        self.authorized.setChecked(False)
        self._set_message(t("library.imported"))
        self.retranslate()
        return library_id

    # -- search --------------------------------------------------------------------
    def search(self) -> int:
        self._query = self.search_box.text()
        self._hits = self._service.search_library(self._query)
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
        for i, h in enumerate(self._hits):
            for j, v in enumerate((h.title, h.edition or "—", str(h.page_index + 1), h.source, h.snippet)):
                self.hits_table.setItem(i, j, item(v))
        self.hits_table.resizeColumnsToContents()

    def _render_docs(self) -> None:
        t = self._tr.t
        docs = self._service.library_documents()
        self.docs_table.setHorizontalHeaderLabels([t(k) for k in DOC_COLUMNS])
        self.docs_table.setRowCount(len(docs))
        for i, d in enumerate(docs):
            values = (d["title"], d["edition"] or "—", t("library.category." + d["category"]),
                      t("library.authority." + d["authority"]), t("library.access." + d["access_status"]),
                      str(d["page_count"]), d["imported_by"])
            for j, v in enumerate(values):
                self.docs_table.setItem(i, j, item(v))
        self.docs_table.resizeColumnsToContents()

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
        self.file_label.setText(t("new.selected", name=self._file.name) if self._file else t("new.no_file"))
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
