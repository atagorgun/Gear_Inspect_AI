"""Small shared UI helpers (no domain logic)."""

from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QTableWidgetItem

from gearinspect.domain import notation
from gearinspect.domain.quantities import Quantity
from gearinspect.localization import Translator, unit_numbers


# 05L: Turkish screens show decimal numbers with a comma (decision 2026-12-22). This is display
# only: the database, the engine's Decimal arithmetic, exports and Excel files keep their own
# format. The main window sets the language; pages built on their own keep the point.
_number_language = "en"
_DECIMAL = re.compile(r"(?<![\w.,])(-?\d+)\.(\d+)(?!\d|\.\w)")


def set_number_language(language: str) -> None:
    global _number_language
    _number_language = language


def number_language() -> str:
    return _number_language


def num(text: str) -> str:
    """Decimal numbers inside ``text`` in the display convention (``12.5`` -> ``12,5`` in Turkish).

    Version strings (``1.2.3``), dates, times and file names are left as they are.
    """
    if _number_language != "tr" or "." not in text:
        return text
    return _DECIMAL.sub(r"\1,\2", text)


def num_units(text: str) -> str:
    """Like :func:`num` for running text: only numbers followed by a unit."""
    return unit_numbers(text, _number_language)


def percent(value: object, language: str | None = None) -> str:
    """"%85" in Turkish, "85%" in English."""
    return f"%{value}" if (language or _number_language) == "tr" else f"{value}%"


def method_text(tr: Translator, method: str) -> str:
    """How a value was read, in words (the stored method name is for the records)."""
    for prefix, key in (("PDF_TEXT", "text"), ("OCR", "ocr"), ("SYNTHETIC", "fixture")):
        if method.startswith(prefix):
            return tr.t("evidence.method." + key)
    return method


def ocr_reason(tr: Translator, code: str) -> str:
    key = f"ocr.reason.{code}"
    return tr.t(key if tr.has(key) else "ocr.reason.other")


def heading(label: QLabel) -> QLabel:
    font = label.font()
    font.setPointSize(font.pointSize() + 4)
    font.setBold(True)
    label.setFont(font)
    return label


def item(text: str, data: Any = None) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if data is not None:
        it.setData(Qt.ItemDataRole.UserRole, data)
    return it


def um(value: str | None) -> str:
    """Canonical mm text -> exact µm text for display."""
    if value is None:
        return "—"
    return num(format(Quantity.of(value, "mm").to("µm").normalize() + 0, "f"))


def limits_text(bound: dict[str, Any] | None) -> str:
    if not bound:
        return "—"
    lo = um(bound["lower"]["value"]) if bound.get("lower") else "—"
    hi = um(bound["upper"]["value"]) if bound.get("upper") else "—"
    return f"[{lo} … {hi}] µm"


def requirement_text(req: dict[str, Any]) -> str:
    """The requirement exactly as read from the drawing (raw limits, unit; or the rule reference)."""
    if req.get("origin") == "DRAWING_RULE":
        rule = req.get("rule") or {}
        return rule.get("raw_text") or "—"
    lo, hi = req.get("raw_lower") or "—", req.get("raw_upper") or "—"
    return num(f"{lo} … {hi} {req.get('raw_unit') or ''}".strip())


def drawing_summary_text(tr: Any, snap: dict[str, Any]) -> str:
    """Drawing verdict, identity match, differences, missing requirements and grade, as plain text."""
    t = tr.t
    d = snap["drawing"]
    info = d["drawing"]
    report = snap.get("report_info") or {}
    sv = d["scoped_verdict"]
    lines = [
        t("drawing.summary", verdict=t("verdict." + sv["verdict"]),
          overall=t("verdict." + overall_verdict(snap)), report=t("verdict." + snap["scoped_verdict"]["verdict"])),
        t("drawing.identity", part=info.get("part_number_raw") or "—",
          report_part=report.get("part_number_raw") or "—", part_match=t("match." + d["part_match"]),
          revision=info.get("revision_raw") or "—", report_revision=report.get("drawing_revision_raw") or "—",
          revision_match=t("match." + d["revision_match"])),
    ]
    if sv["reason_codes"]:
        lines.append(t("drawing.reasons", reasons="; ".join(t("reason." + c) for c in sv["reason_codes"])))
    if d["differences"]:
        diffs = ", ".join(f"{notation.view(x['parameter_id']).symbol}: {limits_text(x['report_bound'])} ≠ "
                          f"{limits_text(x['drawing_bound'])}"
                          for x in d["differences"])
        lines.append(t("drawing.differences", items=diffs))
    if d["missing_requirements"]:
        names = [notation.view(k).symbol for k in sorted({k.split("|")[0] for k in d["missing_requirements"]},
                                                          key=notation.sort_key)]
        lines.append(t("drawing.missing", items=", ".join(names)))
    g = d.get("grades")
    if g:
        grade_line = t("drawing.grade", status=t("grade." + g["status"]), grade=g["limiting_grade"] or "—",
                       target=g["target_grade"] or "—",
                       rule=f"{g['standard'] or '—'} {g['edition'] or ''}".strip())
        if g["synthetic"]:
            grade_line += " " + t("drawing.grade_synthetic")
        if g["missing_parameters"]:
            grade_line += " " + t("drawing.grade_missing", items=", ".join(g["missing_parameters"]))
        lines.append(grade_line)
    if snap["scoped_verdict"]["verdict"] == "OK" and sv["verdict"] != "OK":
        lines.append(t("drawing.device_ok_note"))
    lines.append(t("drawing.scope_note"))
    return "\n".join(lines)


def overall_verdict(snap: dict[str, Any]) -> str:
    """Same rule as AnalysisRun.overall_verdict, on a stored snapshot."""
    verdicts = [snap["scoped_verdict"]["verdict"]]
    if snap.get("drawing"):
        verdicts.append(snap["drawing"]["scoped_verdict"]["verdict"])
    for v in ("NOK", "REVIEW_REQUIRED", "INSUFFICIENT_DATA"):
        if v in verdicts:
            return v
    return "OK" if all(v == "OK" for v in verdicts) else "INSUFFICIENT_DATA"


# -- 04E verdict layers (display only; the engine's verdicts are shown as stored) -------------------
LIST_LIMIT = 8  # named rows per category before "+n more"


def layer_verdict_text(tr: Any, verdict: str) -> str:
    """A layer's verdict; missing data is named "incomplete" (the user's decision 2026-12-23)."""
    key = "layer.verdict." + verdict
    return tr.t(key) if tr.has(key) else tr.t("verdict." + verdict)


def layer_counts_text(tr: Any, layer: Any) -> str:
    parts = [f"{n} {tr.t('verdict.' + v)}" for v, n in layer.counts.items()]
    return tr.t("layers.counts", counts=" · ".join(parts) or "—")


def _row_text(tr: Any, ref: Any) -> str:
    bits = [tr.t("assistant.fact.tooth", tooth=ref.tooth) if ref.tooth is not None else "",
            tr.t("flank." + ref.flank) if ref.flank and tr.has("flank." + ref.flank) else ""]
    where = ", ".join(b for b in bits if b)
    return f"{notation.view(ref.parameter_id).symbol}" + (f" ({where})" if where else "")


def _named(tr: Any, key: str, refs: tuple[Any, ...]) -> str:
    shown = [_row_text(tr, r) for r in refs[:LIST_LIMIT]]
    if len(refs) > LIST_LIMIT:
        shown.append(tr.t("layers.more", n=len(refs) - LIST_LIMIT))
    return tr.t(key, n=len(refs), items=", ".join(shown))


def _layer_lines(tr: Any, layer: Any) -> list[str]:
    lines = []
    if layer.missing:
        lines.append(tr.t("layers.missing." + layer.scope,
                          items=", ".join(notation.view(p).symbol for p in layer.missing)))
    if not layer.coverage_verified and layer.scope == "REPORT_LIMITS":
        lines.append(tr.t("layers.coverage_unverified"))
    for key, refs in (("layers.unverified", layer.unverified), ("layers.conflicting", layer.conflicting),
                      ("layers.not_comparable", layer.not_comparable)):
        if refs:
            lines.append(_named(tr, key, refs))
    return lines


def layers_text(tr: Any, lay: Any) -> str:
    """The report-limit layer in words, then the drawing layer, the rule and the uncertainty (04E)."""
    t = tr.t
    lines = [t("layers.overall", verdict=layer_verdict_text(tr, lay.overall)),
             t("layers.report", verdict=layer_verdict_text(tr, lay.report.verdict),
               counts=layer_counts_text(tr, lay.report))]
    lines += ["  • " + x for x in _layer_lines(tr, lay.report)]
    if lay.drawing is not None:
        lines.append(t("layers.drawing", verdict=layer_verdict_text(tr, lay.drawing.verdict),
                       counts=layer_counts_text(tr, lay.drawing)))
        lines += ["  • " + x for x in _layer_lines(tr, lay.drawing)]
    else:
        lines.append(t("layers.no_drawing"))
    lines.append(t("layers.per_row"))
    rule_key = "layers.rule." + lay.policy_kind
    lines.append(t(rule_key if tr.has(rule_key) else "layers.rule.UNKNOWN", id=lay.policy_id,
                   version=lay.policy_version))
    total = lay.uncertainty_given + lay.uncertainty_missing
    sources = t("layers.uncertainty_sources", sources=", ".join(lay.uncertainty_sources)) \
        if lay.uncertainty_sources else ""
    lines.append(t("layers.uncertainty", given=lay.uncertainty_given, total=total, sources=sources))
    lines.append(t("layers.company_rule"))
    return "\n".join(lines)


# -- P4: numeric comparison, data state and final decision of one measurement -----------------------
NUMERIC_TONE = {"WITHIN": "ok", "OUTSIDE": "danger", "NOT_READ": "warning"}
FINAL_TONE = {"SUITABLE": "ok", "NOT_SUITABLE": "danger", "REVIEW": "warning", "INSUFFICIENT": "warning"}


def tone_item(cell: QTableWidgetItem | None, tone: str | None) -> None:
    """Colour a table cell's text by state (ok / danger / warning) from the theme in use."""
    if cell is None or tone is None:
        return
    from PySide6.QtGui import QBrush, QColor

    from .theme import tokens

    tk = tokens()
    colour = {"ok": tk.ok_text, "danger": tk.danger_text, "warning": tk.warning_text}[tone]
    cell.setForeground(QBrush(QColor(colour)))


def _um(value: Any) -> str:
    return um(format(value, "f")) if value is not None else "—"


def distance_text(tr: Any, view: Any) -> str:
    """Remaining tolerance (within) or the amount beyond the limit (outside), in µm."""
    if view.remaining is not None:
        return tr.t("measure.remaining", value=_um(view.remaining))
    if view.exceeded is not None:
        return tr.t("measure.exceeded", value=_um(view.exceeded))
    return "—"


def final_tooltip(tr: Any, view: Any) -> str:
    """Why the final decision is what it is: the blockers a person can resolve."""
    from gearinspect.app.measurement_view import blockers

    reasons = [tr.t("blocker." + b) for b in blockers(view)]
    return tr.t("final.tip", final=tr.t("final." + view.final),
                reasons="; ".join(reasons) if reasons else tr.t("final.tip_none"))


def device_info_text(tr: Any, info: Any) -> str:
    """Selected brand, detected brand and model, template, device verdict, program verdict: each apart."""
    from .brand_select import brand_label

    none = tr.t("device.not_stated")
    template = info.template or none
    if info.template and info.template_candidate:
        template = tr.t("device.template_candidate", template=info.template)
    return "\n".join((
        tr.t("device.selected", brand=brand_label(info.selected_brand) if info.selected_brand else tr.t("device.not_chosen")),
        tr.t("device.detected", brand=info.detected_vendor or none, model=info.detected_model or none),
        tr.t("device.template", template=template),
        tr.t("device.verdicts", device=tr.t("device." + info.device_verdict) if info.device_verdict else none,
             program=tr.t("verdict." + info.program_verdict)),
    ))


def numeric_summary_text(tr: Any, summary: Any) -> str:
    return tr.t("measure.summary", within=summary.within, outside=summary.outside,
                not_comparable=summary.not_comparable, pending=summary.pending, total=summary.total)


def feedback_text(tr: Any, key: str, view: Any, **kwargs: Any) -> str:
    """P4: what was saved, the numeric result of the measurement and what its final decision still needs.

    e.g. "Ölçüm doğrulandı. Sayısal değer tolerans içinde. Nihai karar için diş numarası eksik." """
    from gearinspect.app.measurement_view import blockers

    parts = [tr.t(key, **kwargs)]
    if view is not None:
        parts.append(tr.t("feedback.numeric." + view.numeric))
        missing = [tr.t("blocker." + b) for b in blockers(view)]
        parts.append(tr.t("feedback.needs", items=", ".join(missing)) if missing
                     else tr.t("feedback.final", final=tr.t("final." + view.final)))
    parts.append(tr.t("feedback.version", run=kwargs.get("run", "")))
    return " ".join(parts)
