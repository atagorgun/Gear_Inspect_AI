"""05G Reference Data Archive page: upload, filters, list, preview, metadata, groups, values, seals, export.

Reference data is kept apart from inspection work: a declared OK/NOK label is metadata only, and
values entered here never change a run, a verdict or a part.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QScrollArea,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.session import author as session_author
from gearinspect.app.batch import BatchMode, QueueItem
from gearinspect.app.reference import DRAWING_COLUMNS, ItemFilter, possible_duplicates
from gearinspect.app.services import AnalysisService
from gearinspect.domain import notation
from gearinspect.domain.parameters import PARAMETERS
from gearinspect.domain.reference import (
    FLANKS,
    ROW_STATUSES,
    DeclaredLabel,
    LinkKind,
    RefDocType,
    ReferenceRecordError,
    Split,
    ValueEntry,
    ValueKey,
    ValueLayer,
    is_blind,
)
from gearinspect.localization import Translator
from gearinspect.parsers.devices import BRANDS, parse_brand, profile
from gearinspect.persistence.reference_repository import ReferenceItem

from .art_widgets import EmptyOverlay
from . import param_display
from .batch_panel import BatchPanel
from .brand_select import brand_label
from .svg_icons import icon
from .theme import tokens
from .widgets import DetailHeader, ListDetail
from .common import heading, item

LIST_COLUMNS = ("reference.col.file", "reference.col.type", "reference.col.brand", "reference.col.part", "reference.col.split",
                "reference.col.label", "reference.col.verified", "reference.col.note")
VALUE_COLUMNS = ("reference.vcol.layer", "reference.vcol.parameter", "reference.vcol.page", "reference.vcol.case",
                 "reference.vcol.flank", "reference.vcol.tooth", "reference.vcol.value", "reference.vcol.lower",
                 "reference.vcol.upper", "reference.vcol.unit", "reference.vcol.status", "reference.vcol.source")
META_KEYS = ("part_code", "part_revision", "source_note", "licence_note")  # 04D-1: brand is a choice
ANY = "__any__"
NOT_SET = ""


class ReferencePage(QWidget):
    changed = Signal()  # documents stored (disk usage)

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._archive = service.reference
        self._items: list[ReferenceItem] = []
        self._dups: dict[str, list[str]] = {}
        self._selected: str | None = None
        self._shown: list[Any] = []
        self._message: tuple[str, dict[str, Any]] | None = None

        self.heading = heading(QLabel())
        self.intro = QLabel()
        self.intro.setObjectName("muted")
        self.intro.setWordWrap(True)
        self.upload = BatchPanel(tr, service)
        self.upload.title_key = "reference.upload_title"
        self.upload.set_mode(BatchMode.STORE_ONLY)
        self.upload.after_factory = self._register_step
        self.upload.table.setMinimumHeight(70)  # the list below needs the room at 1366 x 768
        self.upload.finished.connect(lambda _items: (self.refresh(), self.changed.emit()))

        # filters and list
        self.search = QLineEdit()
        self.search.textChanged.connect(lambda _t: self.refresh())
        self.split_filter = QComboBox()
        self.type_filter = QComboBox()
        self.label_filter = QComboBox()
        self.brand_filter = QComboBox()
        for combo in (self.split_filter, self.type_filter, self.brand_filter, self.label_filter):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        self.export_button = QPushButton()
        self.export_button.clicked.connect(self._export_clicked)
        self.count_label = QLabel()
        self.table = QTableWidget(0, len(LIST_COLUMNS))
        self.empty_overlay = EmptyOverlay(self.table, "archive")
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.message = QLabel()
        self.message.setWordWrap(True)

        # detail: document
        self.thumb = QLabel()
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setMinimumSize(120, 160)
        self.doc_info = QLabel()
        self.doc_info.setWordWrap(True)
        self.doc_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.doc_type = QComboBox()
        self.vendor = QComboBox()  # 04D-1: device brand (older free-text values are kept and shown)
        self.declared = QComboBox()
        self.meta_edits = {k: QLineEdit() for k in META_KEYS}
        self.label_note = QLabel()
        self.label_note.setObjectName("muted")
        self.label_note.setWordWrap(True)
        self.save_meta_button = QPushButton()
        self.save_meta_button.clicked.connect(self._save_meta_clicked)
        self.meta_form = QFormLayout()
        # explicit labels: addRow("", widget) creates no label item, so the translated texts were never shown
        self.meta_form.addRow(QLabel(), self.doc_type)
        self.meta_form.addRow(QLabel(), self.vendor)
        for k in META_KEYS:
            self.meta_form.addRow(QLabel(), self.meta_edits[k])
        self.meta_form.addRow(QLabel(), self.declared)
        doc_tab = QWidget()
        doc_layout = QHBoxLayout(doc_tab)
        left = QVBoxLayout()
        left.addWidget(self.thumb)
        left.addWidget(self.doc_info)
        left.addStretch(1)
        right = QVBoxLayout()
        right.addLayout(self.meta_form)
        right.addWidget(self.label_note)
        right.addWidget(self.save_meta_button, 0, Qt.AlignmentFlag.AlignLeft)
        right.addStretch(1)
        doc_layout.addLayout(left)
        doc_layout.addLayout(right, 1)

        # detail: group and split
        self.group_info = QLabel()
        self.group_info.setWordWrap(True)
        self.split_combo = QComboBox()
        self.split_reason = QLineEdit()
        self.split_button = QPushButton()
        self.split_button.clicked.connect(self._split_clicked)
        self.split_rules = QLabel()
        self.split_rules.setObjectName("muted")
        self.split_rules.setWordWrap(True)
        self.link_target = QComboBox()
        self.link_kind = QComboBox()
        self.link_button = QPushButton()
        self.link_button.clicked.connect(self._link_clicked)
        self.dup_info = QLabel()
        self.dup_info.setWordWrap(True)
        group_tab = QWidget()
        group_layout = QVBoxLayout(group_tab)
        group_layout.addWidget(self.group_info)
        split_row = QHBoxLayout()
        for w in (self.split_combo, self.split_reason, self.split_button):
            split_row.addWidget(w)
        group_layout.addLayout(split_row)
        group_layout.addWidget(self.split_rules)
        group_layout.addWidget(self.dup_info)
        link_row = QHBoxLayout()
        for w in (self.link_target, self.link_kind, self.link_button):
            link_row.addWidget(w)
        group_layout.addLayout(link_row)
        group_layout.addStretch(1)

        # detail: values
        self.blind_note = QLabel()
        self.blind_note.setObjectName("muted")
        self.blind_note.setWordWrap(True)
        self.reader_button = QPushButton()
        self.reader_button.clicked.connect(self._reader_clicked)
        self.values_table = QTableWidget(0, len(VALUE_COLUMNS))
        self.values_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.values_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.values_table.verticalHeader().setVisible(False)
        self.values_table.itemSelectionChanged.connect(self._value_selected)
        self.v_layer = QComboBox()
        self.v_parameter = QComboBox()
        self.v_parameter.setEditable(True)
        self.v_parameter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.v_parameter.setMinimumContentsLength(10)  # long "symbol — name" entries must not widen the page
        self._fill_parameters()
        self.v_page = QSpinBox()
        self.v_page.setRange(0, 9999)
        self.v_case = QLineEdit()
        self.v_flank = QComboBox()
        self.v_flank.addItems(list(FLANKS))
        self.v_tooth = QLineEdit()
        self.v_value = QLineEdit()
        self.v_lower = QLineEdit()
        self.v_upper = QLineEdit()
        self.v_unit = QComboBox()
        self.v_unit.setEditable(True)
        self.v_unit.addItems(["", "um", "mm", "deg", "1"])
        self.v_status = QComboBox()
        self.v_status.addItems(list(ROW_STATUSES))
        self.v_reason = QLineEdit()
        self.save_value_button = QPushButton()
        self.save_value_button.clicked.connect(self._save_value_clicked)
        self.clear_value_button = QPushButton()
        self.clear_value_button.clicked.connect(self._clear_value_clicked)
        self.value_form = QFormLayout()
        row_a = QHBoxLayout()
        for w in (self.v_layer, self.v_parameter, self.v_page, self.v_case, self.v_flank, self.v_tooth):
            row_a.addWidget(w)
        row_b = QHBoxLayout()
        for w in (self.v_value, self.v_lower, self.v_upper, self.v_unit, self.v_status):
            row_b.addWidget(w)
        row_c = QHBoxLayout()
        row_c.addWidget(self.v_reason, 1)
        row_c.addWidget(self.save_value_button)
        row_c.addWidget(self.clear_value_button)
        self.slot_label, self.entry_label, self.reason_label = QLabel(), QLabel(), QLabel()
        self.value_form.addRow(self.slot_label, row_a)
        self.value_form.addRow(self.entry_label, row_b)
        self.value_form.addRow(self.reason_label, row_c)
        values_tab = QWidget()
        values_layout = QVBoxLayout(values_tab)
        top = QHBoxLayout()
        top.addWidget(self.blind_note, 1)
        top.addWidget(self.reader_button)
        values_layout.addLayout(top)
        values_layout.addWidget(self.values_table, 1)
        values_layout.addLayout(self.value_form)

        # detail: seals
        self.seal_split = QComboBox()
        self.seal_note = QLineEdit()
        self.seal_button = QPushButton()
        self.seal_button.clicked.connect(self._seal_clicked)
        self.seals_table = QTableWidget(0, 4)
        self.seals_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.seals_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.seals_table.verticalHeader().setVisible(False)
        self.check_seal_button = QPushButton()
        self.check_seal_button.clicked.connect(self._check_seal_clicked)
        seals_tab = QWidget()
        seals_layout = QVBoxLayout(seals_tab)
        seal_row = QHBoxLayout()
        for w in (self.seal_split, self.seal_note, self.seal_button):
            seal_row.addWidget(w)
        seals_layout.addLayout(seal_row)
        seals_layout.addWidget(self.seals_table, 1)
        seals_layout.addWidget(self.check_seal_button, 0, Qt.AlignmentFlag.AlignLeft)

        self.detail = QTabWidget()
        for tab in (doc_tab, group_tab, values_tab, seals_tab):
            self.detail.addTab(tab, "")

        search_row = QHBoxLayout()
        search_row.addWidget(self.search, 1)
        search_row.addWidget(self.export_button)
        filters = QHBoxLayout()
        for w in (self.split_filter, self.type_filter, self.brand_filter, self.label_filter):
            w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(6)  # 04D-1: four filters (brand added) in the same width as three
            filters.addWidget(w, 1)
        list_box = QWidget()
        list_layout = QVBoxLayout(list_box)
        list_layout.setContentsMargins(0, 8, 0, 0)
        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_selected)
        search_row.addWidget(self.open_button)
        list_layout.addLayout(search_row)
        list_layout.addLayout(filters)
        list_layout.addWidget(self.count_label)
        list_layout.addWidget(self.table, 1)
        self.table.cellActivated.connect(lambda _r, _c: self.open_selected())
        self.table.cellDoubleClicked.connect(lambda _r, _c: self.open_selected())
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        tk = tokens()
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", tk.text_muted, None, tk.icon_size), QLineEdit.ActionPosition.LeadingPosition)
        # 05L: the archive list and the upload queue are separate tabs; an item opens in its own screen
        self.list_tabs = QTabWidget()
        self.list_tabs.setDocumentMode(True)
        self.list_tabs.addTab(list_box, "")
        self.list_tabs.addTab(self.upload, "")
        self.upload.table.setMinimumHeight(0)
        self.detail.setDocumentMode(True)
        detail_scroll = QScrollArea()  # the detail tabs scroll instead of widening the page (Windows fonts)
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        detail_scroll.setWidget(self.detail)
        self.detail_header = DetailHeader()
        self.detail_header.back.connect(self.show_list)
        detail_screen = QWidget()
        dl = QVBoxLayout(detail_screen)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.detail_header)
        dl.addWidget(detail_scroll, 1)
        self.screens = ListDetail(self.list_tabs, detail_screen)
        self.message.setObjectName("infoBanner")
        self.message.setVisible(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.addWidget(self.heading)
        layout.addWidget(self.intro)
        layout.addWidget(self.screens, 1)
        layout.addWidget(self.message)
        self.retranslate()

    # -- helpers ---------------------------------------------------------------------------------
    def _author(self) -> str:
        return session_author()  # 05L rev 2: the signed-in user

    def _need_author(self) -> bool:
        if self._author():
            return False
        self._set_message("session.no_user")
        return True

    def _set_message(self, key: str, **kwargs: Any) -> None:
        self._message = (key, kwargs)
        self.message.setText(self._tr.t(key, **kwargs))
        self.message.setVisible(True)

    def _error(self, exc: ReferenceRecordError) -> str:
        self._set_message("reference.error." + exc.code, detail=exc.detail)
        return exc.code

    def _current(self) -> ReferenceItem | None:
        return next((i for i in self._items if i.id == self._selected), None)

    def _fill_vendor(self, current: str | None) -> None:
        """Brand choices; an older free-text value stays selectable so saving never drops it."""
        t = self._tr.t
        self.vendor.blockSignals(True)
        self.vendor.clear()
        self.vendor.addItem(t("reference.not_set"), NOT_SET)
        for b in BRANDS:
            self.vendor.addItem(profile(b).display_name, b.value)
        if current and parse_brand(current) is None:
            self.vendor.addItem(t("reference.vendor_legacy", text=current), current)
        self.vendor.setCurrentIndex(max(self.vendor.findData(current or NOT_SET), 0))
        self.vendor.blockSignals(False)

    # -- upload (05F queue in "store only" mode, then registered here) ---------------------------
    def _register_step(self) -> Any:
        if self._need_author():
            return None
        author, archive = self._author(), self._archive
        brand = self.upload.brand.brand()  # 04D-1: optional brand label for the new entries

        def register(it: QueueItem) -> QueueItem:
            from dataclasses import replace

            _item_id, existed = archive.register(it.document_id or "", author=author,
                                                 brand=brand.value if brand is not None else None)
            return replace(it, note="IN_ARCHIVE_ALREADY" if existed else "ADDED_TO_ARCHIVE")

        return register

    def add_paths(self, paths: list[Path]) -> int:
        return self.upload.add_paths(paths)

    # -- list --------------------------------------------------------------------------------------
    def current_filter(self) -> ItemFilter:
        def data(combo: QComboBox) -> str | None:
            value = combo.currentData()
            return None if value in (None, ANY) else str(value)

        split = data(self.split_filter)
        return ItemFilter(text=self.search.text(), split=Split(split) if split else None,
                          doc_type=data(self.type_filter), label=data(self.label_filter),
                          vendor=data(self.brand_filter))

    def refresh(self) -> None:
        everything = self._archive.items()
        self._dups = possible_duplicates(everything)
        flt = self.current_filter()
        self._items = [i for i in everything if flt.matches(i)]
        t = self._tr.t
        self.table.setRowCount(len(self._items))
        for r, it in enumerate(self._items):
            part = " ".join(x for x in (it.meta.get("part_code"), it.meta.get("part_revision")) if x)
            note = t("reference.possible_duplicate") if it.id in self._dups else ""
            values = (it.file_name, t("reference.type." + it.meta["doc_type"]) if it.meta.get("doc_type") else "—",
                      brand_label(it.meta.get("vendor")) or "—", part or "—", t("reference.split." + it.split.value),
                      it.meta.get("declared_label") or "—", str(it.value_counts.get(ValueLayer.VERIFIED.value, 0)),
                      note)
            for c, v in enumerate(values):
                self.table.setItem(r, c, item(v, it.id if c == 0 else None))
        self.count_label.setText(t("reference.count", shown=len(self._items), total=len(everything)))
        self.export_button.setEnabled(bool(self._items))
        self.link_target.clear()
        for other in everything:
            self.link_target.addItem(other.file_name, other.id)
        rows = [r for r, it in enumerate(self._items) if it.id == self._selected]
        if rows:
            self.table.blockSignals(True)
            self.table.selectRow(rows[0])
            self.table.blockSignals(False)
        else:
            self._selected = None
        self._render_detail()
        self._render_seals()

    def select_item(self, item_id: str) -> None:
        self._selected = item_id
        self.refresh()
        self.open_selected()

    # -- list / detail screens (05L) ---------------------------------------------------------------
    def open_selected(self) -> None:
        if self._current() is not None:
            self.screens.show_detail()

    def show_list(self) -> None:
        self.screens.show_list()

    def _selection_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        self._selected = self._items[rows[0].row()].id if rows else None
        self._render_detail()

    # -- detail ------------------------------------------------------------------------------------
    def _render_detail(self) -> None:
        t = self._tr.t
        cur = self._current()
        self.detail.setEnabled(cur is not None)
        if cur is None:
            self.doc_info.setText(t("reference.no_selection"))
            self.detail_header.set(t("reference.no_selection"))
            self.thumb.clear()
            self._shown = []
            self.values_table.setRowCount(0)
            self.group_info.setText("")
            self.dup_info.setText("")
            return
        self.detail_header.set(cur.file_name, t("reference.split." + cur.split.value))
        png = self._archive.thumbnail(cur)
        if png:
            pixmap = QPixmap()
            pixmap.loadFromData(png)
            self.thumb.setPixmap(pixmap)
        else:
            self.thumb.setText(t("reference.no_preview"))
        detected = self._archive.detected(cur)
        self.doc_info.setText(t("reference.doc_info", name=cur.file_name, sha=cur.sha256[:16],
                                size=f"{cur.size_bytes / 1024:.0f}", added=cur.added_at[:19].replace("T", " "),
                                by=cur.created_by,
                                detected=" · ".join(x for x in (detected["vendor"], detected["layout"]) if x) or "—",
                                runs=detected["runs"]))
        self.doc_type.setCurrentIndex(max(self.doc_type.findData(cur.meta.get("doc_type") or NOT_SET), 0))
        self.declared.setCurrentIndex(max(self.declared.findData(cur.meta.get("declared_label") or NOT_SET), 0))
        self._fill_vendor(cur.meta.get("vendor"))
        for k, edit in self.meta_edits.items():
            edit.setText(cur.meta.get(k) or "")
        members = [i for i in self._archive.items() if i.group_id == cur.group_id]
        self.group_info.setText(t("reference.group_info", split=t("reference.split." + cur.split.value),
                                  count=len(members), names=", ".join(m.file_name for m in members)))
        self.split_combo.setCurrentIndex(max(self.split_combo.findData(cur.split.value), 0))
        dups = [i.file_name for i in self._archive.items() if i.id in self._dups.get(cur.id, ())]
        self.dup_info.setText(t("reference.dup_info", names=", ".join(dups)) if dups else "")
        blind = is_blind(cur.split)
        self.blind_note.setText(t("reference.blind_note" if blind else "reference.layers_note"))
        values = self._archive.records.current_values(cur.id)
        shown = [v for v in values if not (blind and v.layer is ValueLayer.READER)]
        self._shown = shown
        self.values_table.setRowCount(len(shown))
        for r, v in enumerate(shown):
            e = v.entry
            assert e is not None
            source = (v.reader_version or "") if v.layer is ValueLayer.READER else \
                f"{v.author} · {v.created_at[:10]}" + (f" · {v.reason}" if v.reason else "")
            cells = (t("reference.layer." + v.layer.value), self._parameter_label(v.key.parameter), str(v.key.page or ""), v.key.case,
                     v.key.flank, v.key.tooth, e.value, e.lower, e.upper, e.unit, e.status, source)
            for c, text in enumerate(cells):
                self.values_table.setItem(r, c, item(text))
        hidden = len(values) - len(shown)
        if hidden:
            self.blind_note.setText(self.blind_note.text() + " " + t("reference.hidden_count", count=hidden))

    def _value_selected(self) -> None:
        rows = self.values_table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        if not 0 <= row < len(self._shown):
            return
        layer, key = self._shown[row].layer.value, self._shown[row].key
        index = self.v_parameter.findData(key.parameter)
        if index >= 0:
            self.v_parameter.setCurrentIndex(index)
        else:
            self.v_parameter.setCurrentText(key.parameter)
        self.v_page.setValue(key.page or 0)
        self.v_case.setText(key.case)
        self.v_flank.setCurrentText(key.flank)
        self.v_tooth.setText(key.tooth)
        texts = [self.values_table.item(row, c).text() for c in range(6, 11)]
        self.v_value.setText(texts[0])
        self.v_lower.setText(texts[1])
        self.v_upper.setText(texts[2])
        self.v_unit.setCurrentText(texts[3])
        self.v_status.setCurrentText(texts[4])
        if layer != ValueLayer.READER.value:
            self.v_layer.setCurrentIndex(max(self.v_layer.findData(layer), 0))

    # -- actions -------------------------------------------------------------------------------------
    def save_meta(self, values: dict[str, str | None], *, author: str | None = None) -> str | None:
        cur = self._current()
        if cur is None:
            return "NO_ITEM"
        try:
            self._archive.records.set_meta(cur.id, values, author=self._author() if author is None else author)
        except ReferenceRecordError as exc:
            return self._error(exc)
        self._set_message("reference.saved")
        self.refresh()
        return None

    def _save_meta_clicked(self) -> None:
        if self._need_author():
            return
        values: dict[str, str | None] = {k: e.text() for k, e in self.meta_edits.items()}
        values["doc_type"] = self.doc_type.currentData() or None
        values["vendor"] = self.vendor.currentData() or None
        values["declared_label"] = self.declared.currentData() or None
        self.save_meta(values)

    def set_split(self, split: Split, reason: str = "", *, author: str | None = None) -> str | None:
        cur = self._current()
        if cur is None:
            return "NO_ITEM"
        try:
            irreversible = self._archive.set_split(cur.id, split, author=self._author() if author is None else author,
                                                   reason=reason)
        except ReferenceRecordError as exc:
            return self._error(exc)
        self._set_message("reference.split_done_irreversible" if irreversible else "reference.split_done")
        self.split_reason.clear()
        self.refresh()
        return None

    def _split_clicked(self) -> None:
        if not self._need_author():
            self.set_split(Split(self.split_combo.currentData()), self.split_reason.text())

    def link(self, other_id: str, kind: LinkKind, *, author: str | None = None) -> str | None:
        cur = self._current()
        if cur is None:
            return "NO_ITEM"
        try:
            self._archive.join(cur.id, other_id, kind, author=self._author() if author is None else author)
        except ReferenceRecordError as exc:
            return self._error(exc)
        self._set_message("reference.linked")
        self.refresh()
        return None

    def _link_clicked(self) -> None:
        if not self._need_author() and self.link_target.currentData():
            self.link(self.link_target.currentData(), LinkKind(self.link_kind.currentData()))

    def import_reader(self, *, author: str | None = None) -> str | None:
        cur = self._current()
        if cur is None:
            return "NO_ITEM"
        try:
            n = self._archive.import_reader_values(cur.id, author=self._author() if author is None else author)
        except ReferenceRecordError as exc:
            return self._error(exc)
        self._set_message("reference.reader_imported", count=n)
        self.refresh()
        return None

    def _reader_clicked(self) -> None:
        if not self._need_author():
            self.import_reader()

    def save_value(self, layer: ValueLayer, key: ValueKey, entry: ValueEntry | None, reason: str = "", *,
                   author: str | None = None) -> str | None:
        cur = self._current()
        if cur is None:
            return "NO_ITEM"
        try:
            self._archive.records.add_value(cur.id, layer, key, entry, reason=reason,
                                            author=self._author() if author is None else author)
        except ReferenceRecordError as exc:
            return self._error(exc)
        self._set_message("reference.value_saved" if entry is not None else "reference.value_cleared")
        self.refresh()
        return None

    # -- parameter field (05N): symbol and name shown, the catalogue id stored ------------------
    def _fill_parameters(self) -> None:
        current = self._parameter_key() if self.v_parameter.count() else ""
        self.v_parameter.blockSignals(True)
        self.v_parameter.clear()
        self.v_parameter.addItem("", "")
        for p in PARAMETERS:
            self.v_parameter.addItem(param_display.text(self._tr, p.id), p.id)
            self.v_parameter.setItemData(self.v_parameter.count() - 1, param_display.tooltip(self._tr, p.id),
                                         Qt.ItemDataRole.ToolTipRole)
        for column in DRAWING_COLUMNS:
            self.v_parameter.addItem(column, column)
        index = self.v_parameter.findData(current)
        if index >= 0:
            self.v_parameter.setCurrentIndex(index)
        else:
            self.v_parameter.setCurrentText(current)
        self.v_parameter.blockSignals(False)

    def _parameter_key(self) -> str:
        """The stored key: the catalogue id of a listed entry, or the text typed by the user."""
        text = self.v_parameter.currentText().strip()
        index = self.v_parameter.findText(text)
        return str(self.v_parameter.itemData(index)) if index >= 0 and text else text

    def _parameter_label(self, key: str) -> str:
        return param_display.text(self._tr, key) if notation.view(key).known else key

    def _form_key(self) -> ValueKey:
        return ValueKey(self._parameter_key(), self.v_page.value() or None, self.v_case.text(),
                        self.v_flank.currentText(), self.v_tooth.text())

    def _save_value_clicked(self) -> None:
        if self._need_author():
            return
        entry = ValueEntry(self.v_value.text(), self.v_lower.text(), self.v_upper.text(), self.v_unit.currentText(),
                           self.v_status.currentText())
        self.save_value(ValueLayer(self.v_layer.currentData()), self._form_key(), entry, self.v_reason.text())

    def _clear_value_clicked(self) -> None:
        if not self._need_author():
            self.save_value(ValueLayer(self.v_layer.currentData()), self._form_key(), None, self.v_reason.text())

    def seal(self, split: Split, note: str = "", *, author: str | None = None) -> str | None:
        try:
            _seal_id, digest = self._archive.seal(split, author=self._author() if author is None else author,
                                                  note=note)
        except ReferenceRecordError as exc:
            return self._error(exc)
        self._set_message("reference.sealed", sha=digest[:16])
        self.seal_note.clear()
        self._render_seals()
        return None

    def _seal_clicked(self) -> None:
        if not self._need_author():
            self.seal(Split(self.seal_split.currentData()), self.seal_note.text())

    def _render_seals(self) -> None:
        t = self._tr.t
        seals = list(reversed(self._archive.records.seals()))
        self.seals_table.setRowCount(len(seals))
        for r, s in enumerate(seals):
            cells = (s["created_at"][:19].replace("T", " "), t("reference.split." + s["split"]), s["author"],
                     s["manifest_sha256"][:16])
            for c, text in enumerate(cells):
                self.seals_table.setItem(r, c, item(text, s["id"] if c == 0 else None))
        self.check_seal_button.setEnabled(bool(seals))

    def check_seal(self, seal_id: str) -> list[str] | str:
        try:
            changed = self._archive.check_seal(seal_id)
        except ReferenceRecordError as exc:
            return self._error(exc)
        self._set_message("reference.seal_changed" if changed else "reference.seal_unchanged", count=len(changed))
        return changed

    def _check_seal_clicked(self) -> None:
        rows = self.seals_table.selectionModel().selectedRows()
        row = rows[0].row() if rows else 0
        cell = self.seals_table.item(row, 0)
        if cell is not None:
            self.check_seal(cell.data(Qt.ItemDataRole.UserRole))

    def export(self, folder: Path) -> Path | str:
        """Export the listed (filtered) items as one ZIP into ``folder``."""
        try:
            result = self._archive.export_zip([i.id for i in self._items], folder)
        except ReferenceRecordError as exc:
            return self._error(exc)
        except OSError as exc:
            self._set_message("reference.export_failed", detail=str(exc))
            return "EXPORT_FAILED"
        self._set_message("reference.exported", path=str(result.path), items=result.items,
                          rows=result.measurement_rows, drawings=result.drawing_rows, skipped=len(result.skipped_rows))
        return result.path

    def _export_clicked(self) -> None:
        name = QFileDialog.getExistingDirectory(self, self._tr.t("reference.export"))
        if name:
            self.export(Path(name))

    # -- texts ---------------------------------------------------------------------------------------
    def retranslate(self) -> None:
        self.empty_overlay.set_text(self._tr.t("empty.reference"))
        t = self._tr.t
        self._fill_parameters()
        self.heading.setText(t("nav.reference"))
        self.intro.setText(t("reference.intro"))
        self.intro.setToolTip(t("reference.intro_tip"))
        self.search.setPlaceholderText(t("reference.search"))
        self.export_button.setText(t("reference.export"))
        self.export_button.setToolTip(t("reference.export_tip"))

        def fill(combo: QComboBox, entries: list[tuple[str, str]]) -> None:
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for data, text in entries:
                combo.addItem(text, data)
            combo.setCurrentIndex(max(combo.findData(current), 0))
            combo.blockSignals(False)

        splits = [(s.value, t("reference.split." + s.value)) for s in Split]
        fill(self.split_filter, [(ANY, t("reference.filter.all_splits")), *splits])
        types = [(d.value, t("reference.type." + d.value)) for d in RefDocType]
        fill(self.type_filter, [(ANY, t("reference.filter.all_types")), (NOT_SET, t("reference.not_set")), *types])
        labels = [(d.value, d.value) for d in DeclaredLabel]
        fill(self.label_filter, [(ANY, t("reference.filter.all_labels")), (NOT_SET, t("reference.not_set")), *labels])
        brands = [(b.value, profile(b).display_name) for b in BRANDS]
        fill(self.brand_filter, [(ANY, t("reference.filter.all_brands")), (NOT_SET, t("reference.not_set")), *brands])
        fill(self.doc_type, [(NOT_SET, t("reference.not_set")), *types])
        self._fill_vendor(self.vendor.currentData())
        fill(self.declared, [(NOT_SET, t("reference.not_set")), *labels])
        fill(self.split_combo, [s for s in splits if s[0] != Split.UNASSIGNED.value])
        fill(self.seal_split, [s for s in splits if s[0] != Split.UNASSIGNED.value])
        fill(self.link_kind, [(k.value, t("reference.link." + k.value)) for k in LinkKind])
        fill(self.v_layer, [(ValueLayer.VERIFIED.value, t("reference.layer.VERIFIED")),
                            (ValueLayer.CORRECTION.value, t("reference.layer.CORRECTION"))])
        rows = (("reference.meta.doc_type", self.doc_type), ("reference.meta.vendor", self.vendor),
                *((f"reference.meta.{k}", e) for k, e in
                                                              self.meta_edits.items()),
                ("reference.meta.declared_label", self.declared))
        for n, (key, _w) in enumerate(rows):
            label = self.meta_form.itemAt(n, QFormLayout.ItemRole.LabelRole)
            if label is not None and isinstance(label.widget(), QLabel):
                label.widget().setText(t(key))
        self.label_note.setText(t("reference.label_note"))
        self.save_meta_button.setText(t("reference.save_meta"))
        self.split_reason.setPlaceholderText(t("reference.split_reason"))
        self.split_button.setText(t("reference.set_split"))
        self.split_rules.setText(t("reference.split_rules"))
        self.link_button.setText(t("reference.link_button"))
        self.reader_button.setText(t("reference.import_reader"))
        self.slot_label.setText(t("reference.form.slot"))
        self.entry_label.setText(t("reference.form.entry"))
        self.reason_label.setText(t("reference.form.reason"))
        for w, key in ((self.v_case, "reference.vcol.case"), (self.v_tooth, "reference.vcol.tooth"),
                       (self.v_value, "reference.vcol.value"), (self.v_lower, "reference.vcol.lower"),
                       (self.v_upper, "reference.vcol.upper"), (self.v_reason, "reference.reason_placeholder")):
            w.setPlaceholderText(t(key))
        self.v_page.setSpecialValueText(t("reference.page_none"))
        self.v_page.setPrefix(t("reference.page_prefix"))
        self.save_value_button.setText(t("reference.save_value"))
        self.clear_value_button.setText(t("reference.clear_value"))
        self.seal_note.setPlaceholderText(t("reference.seal_note"))
        self.seal_button.setText(t("reference.seal"))
        self.check_seal_button.setText(t("reference.check_seal"))
        self.seals_table.setHorizontalHeaderLabels([t(k) for k in ("reference.scol.date", "reference.col.split",
                                                                   "reference.scol.author", "reference.scol.sha")])
        self.table.setHorizontalHeaderLabels([t(k) for k in LIST_COLUMNS])
        self.table.resizeColumnsToContents()  # headers never cut
        self.values_table.setHorizontalHeaderLabels([t(k) for k in VALUE_COLUMNS])
        for i, key in enumerate(("reference.tab.document", "reference.tab.group", "reference.tab.values",
                                 "reference.tab.seals")):
            self.detail.setTabText(i, t(key))
        self.upload.retranslate()
        self.upload.setTitle("")
        self.list_tabs.setTabText(0, t("reference.tab_list"))
        self.list_tabs.setTabText(1, t("reference.upload_title"))
        self.open_button.setText(t("history.open"))
        self.detail_header.back_button.setText(t("nav.reference"))
        if self._message is not None:
            self.message.setText(t(self._message[0], **self._message[1]))
        self.refresh()
