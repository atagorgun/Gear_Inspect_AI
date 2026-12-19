"""Part card helpers (05D): take values from a linked drawing, report identity of a run.

Pure functions over already-read data; nothing here reads a PDF, runs OCR or evaluates anything.
A drawing value is offered to a part only when it is usable as read (no conflict, readable, unit
known), is not a program calculation, and means the same quantity as the part field (module and
pressure angle: normal plane; an unstated plane only on a drawing that itself states straight teeth).
An existing different part value is never replaced by a drawing value: it is shown as a difference.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gearinspect.domain.enums import FieldReadState, GearType, ReferencePlane, ValueOrigin
from gearinspect.domain.gear_data import effective_fields
from gearinspect.domain.models import DrawingInfo, GearDataField
from gearinspect.domain.parts import (
    PART_FIELD_BY_KEY,
    FieldScope,
    PartValueError,
    parse_part_value,
    same_part_value,
)
from gearinspect.persistence.parts_repository import PartValue

# drawing gear-data key -> part field key
DRAWING_KEYS = {
    "part_name": "name",
    "teeth": "teeth",
    "module": "module",
    "pressure_angle": "pressure_angle",
    "helix_angle": "helix_angle",
    "profile_shift": "profile_shift",
    "face_width": "face_width",
    "material": "material",
    "quality_grade": "quality_grade",
}
# gear type stated by the drawing -> (gear_type, gear_body, tooth_form); None = not stated by it
GEAR_TYPE_FIELDS: dict[GearType, tuple[str | None, str | None, str | None]] = {
    GearType.SPUR_EXTERNAL: ("CYLINDRICAL", "EXTERNAL", "STRAIGHT"),
    GearType.HELICAL_EXTERNAL: ("CYLINDRICAL", "EXTERNAL", "HELICAL"),
    GearType.SPUR_INTERNAL: ("CYLINDRICAL", "INTERNAL", "STRAIGHT"),
    GearType.HELICAL_INTERNAL: ("CYLINDRICAL", "INTERNAL", "HELICAL"),
    GearType.INVOLUTE_SPLINE: ("INVOLUTE_SPLINE", None, None),
    GearType.BEVEL: ("BEVEL", None, None),
}
_STRAIGHT = (GearType.SPUR_EXTERNAL, GearType.SPUR_INTERNAL)
_UNUSABLE = (FieldReadState.CONFLICT, FieldReadState.UNREADABLE, FieldReadState.UNIT_UNKNOWN)
_PLANE_KEYS = ("module", "pressure_angle")


@dataclass(frozen=True, slots=True)
class ImportRow:
    """One offered value. action: ADD (part has no value), SAME, DIFFERENT (kept, shown only) or
    SKIPPED (``reason`` says why: plane, several values, not readable ...)."""

    key: str  # part field key
    value_text: str | None
    action: str
    reason: str = ""
    entered_on_drawing: bool = False  # a person typed it on the drawing page: stored as ENTERED
    current: str | None = None


def _value_text(f: GearDataField) -> str | None:
    if f.value is not None:
        return str(f.value.value)
    return f.text_value or None


def import_plan(info: DrawingInfo, current: dict[tuple[str | None, str], PartValue],
                revision_id: str | None) -> list[ImportRow]:
    """What taking values from this drawing into the part (and revision) would do."""
    candidates: dict[str, list[tuple[str | None, bool, str]]] = {}
    for f in effective_fields(info) if info.gear_data is not None else ():
        key = DRAWING_KEYS.get(f.key)
        if key is None or f.origin is ValueOrigin.CALCULATED:
            continue
        reason = ""
        if f.read_state in _UNUSABLE or _value_text(f) is None:
            reason = "NOT_USABLE"
        elif f.key in _PLANE_KEYS and f.plane is ReferencePlane.TRANSVERSE:
            reason = "TRANSVERSE_PLANE"
        elif f.key in _PLANE_KEYS and f.plane is ReferencePlane.UNSPECIFIED and info.gear_type not in _STRAIGHT:
            reason = "PLANE_NOT_STATED"
        candidates.setdefault(key, []).append((_value_text(f), f.origin is ValueOrigin.USER_ENTERED, reason))
    stated = GEAR_TYPE_FIELDS.get(info.gear_type)
    if stated is not None:
        for key, value in zip(("gear_type", "gear_body", "tooth_form"), stated, strict=True):
            if value is not None:
                candidates.setdefault(key, []).append((value, False, ""))
    rows: list[ImportRow] = []
    for key in PART_FIELD_BY_KEY:
        found = candidates.get(key)
        if not found:
            continue
        slot = (None if PART_FIELD_BY_KEY[key].scope is FieldScope.PART else revision_id, key)
        have = current.get(slot)
        have_text = have.value_text if have is not None else None
        usable = [(v, entered) for v, entered, reason in found if not reason]
        if not usable:
            rows.append(ImportRow(key, found[0][0], "SKIPPED", found[0][2], current=have_text))
            continue
        try:
            values = [(parse_part_value(key, v or ""), entered) for v, entered in usable]
        except PartValueError as exc:
            rows.append(ImportRow(key, usable[0][0], "SKIPPED", exc.code, current=have_text))
            continue
        if any(not same_part_value(key, values[0][0], v) for v, _ in values[1:]):
            rows.append(ImportRow(key, None, "SKIPPED", "SEVERAL_VALUES", current=have_text))
            continue
        value, entered = values[0]
        if have_text is None:
            action = "ADD"
        elif same_part_value(key, have_text, value):
            action = "SAME"
        else:
            action = "DIFFERENT"
        rows.append(ImportRow(key, value, action, entered_on_drawing=entered, current=have_text))
    return rows


def report_identity(snapshot: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """(part number, drawing revision) as printed in a stored run's report, if any."""
    info = (snapshot or {}).get("report_info") or {}
    part = (info.get("part_number_raw") or "").strip() or None
    revision = (info.get("drawing_revision_raw") or "").strip() or None
    return part, revision


def report_vendor(snapshot: dict[str, Any] | None) -> str | None:
    info = (snapshot or {}).get("report_info") or {}
    return info.get("vendor") or None
