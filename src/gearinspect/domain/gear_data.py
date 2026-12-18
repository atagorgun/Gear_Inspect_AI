"""Gear data of a drawing: key catalogue, corrections, consistency checks (Task 04C).

Rules:
* Values read from the drawing, values calculated by the program and values entered
  by a person are separate fields (``GearDataField.origin``). A correction is a NEW
  USER_ENTERED field that ``supersedes`` the read one; the read field is never changed.
* A calculated value is never presented as read. The only calculation is the spur-gear
  relation d = m * z (pitch diameter = module x number of teeth), used as a consistency
  check and, when the drawing gives no pitch diameter, as a CALCULATED field. It runs only
  when the drawing itself states a spur gear or a helix angle of 0.
* Conflicts are listed, never resolved: no source wins silently.
* A general dimensional tolerance is never applied to gear deviations (profile, helix,
  pitch); nothing here derives tolerances from a standard.
* Drawing and report are compared only after a person confirmed they belong to the same
  part (``identity_confirmed``); nothing is matched automatically.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from uuid import UUID

from .enums import (
    DrawingConflictKind,
    FieldReadState,
    ReferencePlane,
    ValueOrigin,
    VerificationState,
)
from .models import DrawingConflict, DrawingInfo, DrawingSheet, GearDataField, Observation
from .quantities import EXACT, Quantity
from .serialization import to_jsonable

LENGTH, ANGLE, COUNT, RATIO, TEXT = "length", "angle", "count", "ratio", "text"


@dataclass(frozen=True, slots=True)
class GearKey:
    key: str
    kind: str  # LENGTH / ANGLE / COUNT / RATIO / TEXT
    name_en: str
    name_tr: str
    has_plane: bool = False  # module / pressure angle: normal or transverse


GEAR_KEYS: tuple[GearKey, ...] = (
    GearKey("part_number", TEXT, "Part number", "Parça numarası"),
    GearKey("part_name", TEXT, "Part name", "Parça adı"),
    GearKey("revision", TEXT, "Revision", "Revizyon"),
    GearKey("gear_form", TEXT, "Gear type", "Dişli türü"),
    GearKey("gear_body", TEXT, "Internal / external", "İç / dış"),
    GearKey("teeth", COUNT, "Number of teeth", "Diş sayısı"),
    GearKey("module", LENGTH, "Module", "Modül", has_plane=True),
    GearKey("pressure_angle", ANGLE, "Pressure angle", "Basınç açısı", has_plane=True),
    GearKey("helix_angle", ANGLE, "Helix angle", "Helis açısı"),
    GearKey("helix_hand", TEXT, "Helix direction", "Helis yönü"),
    GearKey("profile_shift", RATIO, "Profile shift coefficient", "Profil kaydırma katsayısı"),
    GearKey("face_width", LENGTH, "Face width", "Diş genişliği"),
    GearKey("pitch_diameter", LENGTH, "Pitch (reference) diameter", "Bölüm dairesi çapı"),
    GearKey("outside_diameter", LENGTH, "Outside (tip) diameter", "Diş üstü çapı"),
    GearKey("root_diameter", LENGTH, "Root diameter", "Diş dibi çapı"),
    GearKey("base_diameter", LENGTH, "Base diameter", "Temel daire çapı"),
    GearKey("bore_diameter", LENGTH, "Bore diameter", "Delik çapı"),
    GearKey("over_pins_dimension", LENGTH, "Dimension over pins/wires", "Pim üstü ölçü"),
    GearKey("pin_diameter", LENGTH, "Pin/wire diameter", "Ölçüm pimi çapı"),
    GearKey("over_balls_dimension", LENGTH, "Dimension over balls", "Bilya üstü ölçü"),
    GearKey("ball_diameter", LENGTH, "Ball diameter", "Bilya çapı"),
    GearKey("span_dimension", LENGTH, "Span measurement W", "Dişler üzerinden ölçü W"),
    GearKey("span_teeth", COUNT, "Number of teeth spanned", "Ölçülen diş sayısı"),
    GearKey("tooth_thickness", LENGTH, "Tooth thickness", "Diş kalınlığı"),
    GearKey("chordal_tooth_thickness", LENGTH, "Chordal tooth thickness", "Kordal diş kalınlığı"),
    GearKey("chordal_height", LENGTH, "Chordal height (addendum)", "Kordal yükseklik"),
    GearKey("quality_grade", TEXT, "Gear quality grade", "Dişli kalite sınıfı"),
    GearKey("general_tolerance", TEXT, "General tolerance", "Genel tolerans"),
    GearKey("material", TEXT, "Material", "Malzeme"),
    GearKey("hardness", TEXT, "Hardness", "Sertlik"),
    GearKey("heat_treatment", TEXT, "Heat treatment", "Isıl işlem"),
    GearKey("surface_roughness", TEXT, "Surface roughness", "Yüzey pürüzlülüğü"),
    GearKey("units", TEXT, "Units", "Birimler"),
    GearKey("diameter_dimension", LENGTH, "Diameter dimension on a view (not assigned)",
            "Görünüşteki çap ölçüsü (atanmadı)"),
    GearKey("caption", TEXT, "Figure caption (document text)", "Şekil açıklaması (doküman metni)"),
)
KEY_BY_ID: dict[str, GearKey] = {k.key: k for k in GEAR_KEYS}
KEY_ORDER: dict[str, int] = {k.key: i for i, k in enumerate(GEAR_KEYS)}

SPUR_CHECK_NOTE = "SPUR_PITCH_DIAMETER_EQUALS_MODULE_TIMES_TEETH"
_UNUSABLE_STATES = frozenset({FieldReadState.CONFLICT, FieldReadState.UNREADABLE, FieldReadState.UNIT_UNKNOWN})


def field_slot(info: DrawingInfo, f: GearDataField) -> str:
    """Stable address of a value on a drawing: page, drawing on the page, section, key, plane.

    Used to re-apply a correction to a later reading of the same document.
    """
    sheet = sheet_of(info, f.sheet_id)
    where = f"p{sheet.page_index}s{sheet.index_on_page}" if sheet is not None else "p?s?"
    return f"{where}|{f.section.value}|{f.key}|{f.plane.value}"


def sheet_of(info: DrawingInfo, sheet_id: UUID | None) -> DrawingSheet | None:
    for s in info.sheets or ():
        if s.id == sheet_id:
            return s
    return None


def effective_fields(info: DrawingInfo) -> list[GearDataField]:
    """Fields in force: a user entry replaces the field it supersedes (latest entry wins).

    Read fields that were corrected stay in ``info.gear_data`` unchanged; they are only
    hidden here.
    """
    fields = list(info.gear_data or ())
    latest: dict[UUID, GearDataField] = {}
    for f in fields:
        if f.supersedes is not None:
            prev = latest.get(f.supersedes)
            if prev is None or (f.created_at, str(f.id)) >= (prev.created_at, str(prev.id)):  # type: ignore[operator]
                latest[f.supersedes] = f
    shadowed = set(latest)
    out = []
    for f in fields:
        if f.id in shadowed:
            continue
        if f.supersedes is not None and latest.get(f.supersedes) is not f:
            continue
        out.append(f)
    return sorted(out, key=lambda f: (str(f.sheet_id), KEY_ORDER.get(f.key, 999), f.plane.value))


def original_of(info: DrawingInfo, f: GearDataField) -> GearDataField | None:
    """The first field of the chain ``f`` replaced: the value as originally read (or entered)."""
    by_id = {g.id: g for g in info.gear_data or ()}
    current, seen = f, set()
    while current.supersedes is not None and current.supersedes in by_id and current.id not in seen:
        seen.add(current.id)
        current = by_id[current.supersedes]
    return None if current is f else current


def add_user_entry(info: DrawingInfo, entry: GearDataField) -> DrawingInfo:
    """New DrawingInfo with a person's correction or confirmation appended and derived values
    (calculated fields, geometry conflicts) recomputed from the values now in force. Nothing
    read is changed or removed."""
    if entry.origin is not ValueOrigin.USER_ENTERED and entry.supersedes is None:
        raise ValueError("only a person's correction or confirmation can be added")
    if entry.supersedes is not None and not any(g.id == entry.supersedes for g in info.gear_data or ()):
        raise ValueError("superseded field not found")
    if entry.sheet_id is not None and sheet_of(info, entry.sheet_id) is None:
        raise ValueError("sheet not found")
    return refresh_derived(replace(info, gear_data=tuple(info.gear_data or ()) + (entry,)))


def field_signature(f: GearDataField | None) -> str | None:
    """What a field says (state, printed text, value): equal signatures = the same reading."""
    if f is None:
        return None
    return f"{f.origin.value}|{f.read_state.value}|{f.raw_value}|{f.value}|{f.text_value}|{f.tolerance_raw}"


def apply_corrections(info: DrawingInfo,
                      corrections: Iterable[tuple[str, GearDataField, str | None]]) -> DrawingInfo:
    """Re-apply earlier decisions ``(slot, entry, replaced_signature)`` of the same document.

    A decision is applied only when its slot exists in this reading (same page, drawing,
    section, key, plane) and the field now in that slot says exactly what the replaced field
    said; otherwise it is not applied (a decision about one reading is never reused for
    another). An entry for a value the drawing did not give (no replaced field) is applied
    when the slot is still empty.
    """
    out = info
    for slot, entry, replaced in corrections:
        target = next((f for f in effective_fields(out) if field_slot(out, f) == slot), None)
        if target is None:
            if replaced is None and entry.supersedes is None:
                sheet = _sheet_for_slot(out, slot)
                if sheet is not None:
                    out = add_user_entry(out, replace(entry, sheet_id=sheet.id))
            continue
        if field_signature(target) != replaced:
            continue
        out = add_user_entry(out, replace(entry, sheet_id=target.sheet_id, supersedes=target.id))
    return out


def _sheet_for_slot(info: DrawingInfo, slot: str) -> DrawingSheet | None:
    where = slot.split("|", 1)[0]
    return next((s for s in info.sheets or () if f"p{s.page_index}s{s.index_on_page}" == where), None)


# -- derived values -----------------------------------------------------------------------
def _usable(f: GearDataField | None) -> bool:
    return f is not None and f.value is not None and f.read_state not in _UNUSABLE_STATES


def refresh_derived(info: DrawingInfo) -> DrawingInfo:
    """Recompute CALCULATED fields and geometry conflicts from the fields in force."""
    base = tuple(f for f in info.gear_data or () if f.origin is not ValueOrigin.CALCULATED)
    kept_conflicts = tuple(c for c in info.conflicts or ()
                           if c.kind is not DrawingConflictKind.GEOMETRY_INCONSISTENT)
    tmp = replace(info, gear_data=base)
    calculated, conflicts = spur_consistency(tmp)
    return replace(info, gear_data=base + tuple(calculated), conflicts=kept_conflicts + tuple(conflicts))


def spur_consistency(info: DrawingInfo) -> tuple[list[GearDataField], list[DrawingConflict]]:
    """Spur gear: pitch diameter d = m * z (exact Decimal arithmetic).

    Runs per drawing sheet and only on gear-table values (captions are other sources).
    """
    calculated: list[GearDataField] = []
    conflicts: list[DrawingConflict] = []
    eff = [f for f in effective_fields(info) if f.section.value in ("GEAR_TABLE", "TITLE_BLOCK")]
    for sheet in info.sheets or ():
        mine = [f for f in eff if f.sheet_id == sheet.id]

        def one(key: str) -> GearDataField | None:
            found = [f for f in mine if f.key == key]
            return found[0] if len(found) == 1 else None

        form, helix = one("gear_form"), one("helix_angle")
        spur = (form is not None and form.text_value == "SPUR") or (
            _usable(helix) and helix.value is not None and helix.value.value == 0)  # type: ignore[union-attr]
        if not spur:
            continue
        teeth, module, pitch = one("teeth"), one("module"), one("pitch_diameter")
        if not (_usable(teeth) and _usable(module)):
            continue
        assert teeth is not None and module is not None and teeth.value is not None and module.value is not None
        if module.plane is ReferencePlane.NORMAL and not (form is not None and form.text_value == "SPUR"):
            continue  # normal module with only a helix-angle reading: keep it simple, no check
        d = Quantity(EXACT.multiply(module.value.value, teeth.value.value), "mm")
        used = (module.id, teeth.id)
        if pitch is None:
            calculated.append(GearDataField(
                key="pitch_diameter", sheet_id=sheet.id, section=module.section, origin=ValueOrigin.CALCULATED,
                read_state=FieldReadState.READ, value=d, raw_value=None, derived_from=used,
                verification_state=VerificationState.CANDIDATE, notes=(SPUR_CHECK_NOTE,)))
        elif _usable(pitch):
            assert pitch.value is not None
            if pitch.value.value != d.value:  # numeric comparison: 44 equals 44.0
                conflicts.append(DrawingConflict(
                    key="pitch_diameter", kind=DrawingConflictKind.GEOMETRY_INCONSISTENT,
                    field_ids=(pitch.id, *used), sheet_id=sheet.id,
                    detail=f"d={pitch.value} m*z={d}"))
    return calculated, conflicts


# -- drawing vs. measurement report -----------------------------------------------------
# Drawing gear-data keys that name the same printed quantity as a report parameter. Only
# entries whose meaning is stated by both documents are listed (the parameter catalogue
# names MDK "Dimension over balls").
REPORT_LINKS: dict[str, str] = {"over_balls_dimension": "MDK"}


@dataclass(frozen=True, slots=True)
class ReportComparison:
    identity_confirmed: bool
    conflicts: tuple[DrawingConflict, ...]
    compared_keys: tuple[str, ...]


def compare_with_report(info: DrawingInfo, observations: Iterable[Observation], *,
                        identity_confirmed: bool) -> ReportComparison:
    """Tolerance differences between drawing and report for linked quantities.

    Without a person's confirmation that both documents belong to the same part nothing is
    compared (``identity_confirmed=False`` gives an empty result, never a guess).
    """
    if not identity_confirmed:
        return ReportComparison(False, (), ())
    obs = list(observations)
    conflicts: list[DrawingConflict] = []
    compared: list[str] = []
    for f in effective_fields(info):
        param = REPORT_LINKS.get(f.key)
        if param is None:
            continue
        for o in (o for o in obs if o.parameter_id == param):
            compared.append(f.key)
            drawing_limits = _limits_key(f.limits)
            report_limits = _limits_key(o.report_bound)
            nominal_differs = (f.value is not None and o.nominal is not None and f.value != o.nominal)
            if (drawing_limits is not None and report_limits is not None and drawing_limits != report_limits) \
                    or nominal_differs:
                conflicts.append(DrawingConflict(
                    key=f.key, kind=DrawingConflictKind.TOLERANCE_DIFFERENCE, field_ids=(f.id,),
                    sheet_id=f.sheet_id,
                    detail=f"drawing nominal={f.value} limits={drawing_limits}; "
                           f"report {param} nominal={o.nominal} limits={report_limits}"))
    return ReportComparison(True, tuple(conflicts), tuple(dict.fromkeys(compared)))


def _limits_key(bound: object) -> object:
    if bound is None:
        return None
    return to_jsonable((bound.lower, bound.upper))  # type: ignore[attr-defined]


__all__ = [
    "GEAR_KEYS",
    "KEY_BY_ID",
    "REPORT_LINKS",
    "ReportComparison",
    "add_user_entry",
    "apply_corrections",
    "compare_with_report",
    "effective_fields",
    "field_signature",
    "field_slot",
    "original_of",
    "refresh_derived",
    "spur_consistency",
]
