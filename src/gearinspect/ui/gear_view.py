"""Shared display of drawing gear data and source evidence (Analyses page and Drawings page).

Display only: no value is computed, rounded or decided here.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

from gearinspect.domain.enums import FieldReadState, ReferencePlane, ValueOrigin
from gearinspect.domain.gear_data import KEY_BY_ID, KEY_ORDER, effective_fields, original_of
from gearinspect.domain.models import DrawingInfo, GearDataField
from gearinspect.localization import Translator

NO_VALUE = {FieldReadState.CONFLICT, FieldReadState.UNREADABLE, FieldReadState.UNIT_UNKNOWN}
GEAR_COLUMNS = ("gear.col.sheet", "gear.col.section", "gear.col.parameter", "gear.col.plane",
                "gear.col.printed", "gear.col.value", "gear.col.tolerance", "gear.col.origin",
                "gear.col.read_state", "xlsx.col.verification", "gear.col.original", "gear.col.notes")
RENDER_SCALE = 2.0
CONTEXT_POINTS = 60  # page band shown above/below the evidence region
CONTEXT_LEFT_POINTS = 230  # enough to include the row label to the left of a value
CONTEXT_RIGHT_POINTS = 120


def gear_name(tr: Translator, key: str) -> str:
    k = KEY_BY_ID.get(key)
    if k is None:
        return key
    return k.name_tr if tr.language == "tr" else k.name_en


def gear_value_text(f: GearDataField) -> str:
    if f.read_state in NO_VALUE:
        return "—"
    if f.value is not None:
        unit = {"deg": "°", "1": ""}.get(f.value.unit, f.value.unit)
        return f"{f.value.value} {unit}".strip()
    return f.text_value or "—"


def gear_tolerance_text(tr: Translator, f: GearDataField) -> str:
    if f.tolerance_kind.value == "NONE":
        return "—"
    raw = f.tolerance_raw or f.fit_raw or ""
    return f"{tr.t('tolkind.' + f.tolerance_kind.value)}: {raw}".strip()


def gear_rows(tr: Translator, info: DrawingInfo) -> list[tuple[str, tuple[str, ...]]]:
    """(field id, column texts) of the fields in force, in drawing order."""
    t = tr.t
    sheets = {sh.id: i + 1 for i, sh in enumerate(info.sheets or ())}
    fields = effective_fields(info)
    order = {k: i for i, k in enumerate(KEY_ORDER)}
    fields.sort(key=lambda f: (sheets.get(f.sheet_id, 0), f.section.value != "GEAR_TABLE", order.get(f.key, 999)))
    rows = []
    for f in fields:
        first = original_of(info, f)
        original = "—"
        if first is not None and first.id != f.id:
            original = f"{first.raw_value or '—'} ({t('origin.' + first.origin.value)})"
        sheet = info.sheets[sheets[f.sheet_id] - 1] if info.sheets and f.sheet_id in sheets else None
        sheet_text = str(sheets.get(f.sheet_id, "—"))
        if sheet is not None:
            sheet_text = t("gear.sheet", n=sheet_text, page=sheet.page_index + 1)
        rows.append((str(f.id), (
            sheet_text, t("section." + f.section.value), gear_name(tr, f.key),
            t("plane." + f.plane.value) if f.plane is not ReferencePlane.UNSPECIFIED else "—",
            f"{f.raw_label or ''} {f.raw_value or ''}".strip() or "—", gear_value_text(f),
            gear_tolerance_text(tr, f), t("origin." + f.origin.value),
            t("readstate." + f.read_state.value) if f.origin is ValueOrigin.DIRECT_READ else "—",
            t("state." + f.verification_state.value), original, "; ".join(f.notes))))
    return rows


def gear_summary_lines(tr: Translator, info: DrawingInfo) -> list[str]:
    """Counts, every conflict (open or reviewed) and the scope note."""
    t = tr.t
    sheets = {sh.id: i + 1 for i, sh in enumerate(info.sheets or ())}
    lines = [t("gear.summary", sheets=len(info.sheets or ()), fields=len(effective_fields(info)))]
    superseded = {g.supersedes for g in info.gear_data or () if g.supersedes is not None}
    for c in info.conflicts or ():
        involved = [g for g in info.gear_data or () if g.id in c.field_ids]
        if c.kind.value == "OCR_DISAGREEMENT":
            raws = [r for g in involved for r in g.readings] or [g.raw_value or "—" for g in involved]
        else:
            raws = [f"{g.raw_value or '—'} ({t('section.' + g.section.value)})" for g in involved]
        status = "gear.conflict_reviewed" if superseded & set(c.field_ids) else "gear.conflict_open"
        lines.append(t("gear.conflict", kind=t("conflict." + c.kind.value), parameter=gear_name(tr, c.key),
                       sheet=sheets.get(c.sheet_id, "—") if c.sheet_id else "—",
                       values=" / ".join(raws), status=t(status)))
    lines.append(t("gear.scope_note"))
    return lines


def evidence_crop(png: bytes, ev: dict[str, Any], available_width: int) -> QPixmap:
    """The page image with the evidence region outlined, cropped to its neighbourhood."""
    pixmap = QPixmap()
    pixmap.loadFromData(png, "PNG")
    bbox = ev.get("bbox")
    if not bbox or ev.get("rotation", 0) != 0:
        return pixmap  # highlights on unrotated pages only
    s = RENDER_SCALE
    x0, y0, x1, y1 = (float(bbox[k]) * s for k in ("x0", "y0", "x1", "y1"))
    painter = QPainter(pixmap)
    painter.setPen(QPen(QColor(220, 0, 0), 3))
    painter.drawRect(QRect(int(x0) - 3, int(y0) - 3, int(x1 - x0) + 6, int(y1 - y0) + 6))
    painter.end()
    top = max(0, int(y0 - CONTEXT_POINTS * s))
    height = min(pixmap.height() - top, int((y1 - y0) + 2 * CONTEXT_POINTS * s))
    left = max(0, int(x0 - CONTEXT_LEFT_POINTS * s))
    width = min(pixmap.width() - left, int((x1 - x0) + (CONTEXT_LEFT_POINTS + CONTEXT_RIGHT_POINTS) * s))
    crop = pixmap.copy(left, top, width, height)
    if 100 < available_width < crop.width():  # fit the panel so the highlight is always visible
        crop = crop.scaledToWidth(available_width, Qt.TransformationMode.SmoothTransformation)
    return crop


def evidence_dict(ev: Any) -> dict[str, Any]:
    """Evidence record -> the plain form used for page rendering."""
    bbox = ev.bbox
    return {"document_id": str(ev.document_id), "page_index": ev.page_index, "rotation": ev.rotation,
            "bbox": ({"x0": str(bbox.x0), "y0": str(bbox.y0), "x1": str(bbox.x1), "y1": str(bbox.y1)}
                     if bbox else None)}
