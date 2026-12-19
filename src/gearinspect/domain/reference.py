"""05G Reference Data Archive: pure rules (no I/O).

The archive keeps real documents with hand-checked reference values for later reader validation.
Nothing here evaluates a part: a declared OK/NOK label is metadata only and never reaches a device,
program or human verdict.

Splits are assigned per GROUP (related documents of one part, repeat measurements, copies), so
related documents cannot leak between the development and the validation sets:

* a new group starts UNASSIGNED; the first assignment may choose any split;
* INDEPENDENT or HOLDOUT -> DEVELOPMENT is allowed with a reason, logged and irreversible
  (the documents have been seen during development; they can never become validation data again);
* DEVELOPMENT -> INDEPENDENT/HOLDOUT is refused (T42);
* INDEPENDENT <-> HOLDOUT and any split -> UNASSIGNED are refused (no quiet re-shuffling);
* two groups may only be joined when their splits are equal or one of them is UNASSIGNED.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum


class Split(StrEnum):
    UNASSIGNED = "UNASSIGNED"
    DEVELOPMENT = "DEVELOPMENT"
    INDEPENDENT = "INDEPENDENT"
    HOLDOUT = "HOLDOUT"


PROTECTED_SPLITS = frozenset({Split.INDEPENDENT, Split.HOLDOUT})


class ValueLayer(StrEnum):
    READER = "READER"  # reader output, with the reader version
    CORRECTION = "CORRECTION"  # a person's correction (not yet a reference)
    VERIFIED = "VERIFIED"  # explicitly verified reference value (verifier, date, reason)


class RefDocType(StrEnum):
    REPORT = "REPORT"
    DRAWING = "DRAWING"
    OTHER = "OTHER"


class DeclaredLabel(StrEnum):
    """The OK/NOK the source of the document declares. Metadata only (T48)."""

    OK = "OK"
    NOK = "NOK"


class LinkKind(StrEnum):
    RELATED = "RELATED"  # related documents of one part (report + drawing, two reports ...)
    REPEAT = "REPEAT"  # repeat measurement of the same part
    POSSIBLE_COPY = "POSSIBLE_COPY"  # a person marked "possibly the same document"


class ValueAction(StrEnum):
    SET = "SET"
    CLEAR = "CLEAR"  # the slot is empty again (the earlier rows stay)


class ReferenceRecordError(ValueError):
    """Refused input; ``code`` is a stable reason code (translated in the UI)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def split_change_refusal(old: Split, new: Split) -> str | None:
    """None if ``old`` -> ``new`` is allowed, otherwise the stable refusal code."""
    if old is new:
        return "SPLIT_UNCHANGED"
    if new is Split.UNASSIGNED:
        return "SPLIT_UNASSIGN_REFUSED"
    if old is Split.UNASSIGNED:
        return None
    if old is Split.DEVELOPMENT:
        return "SPLIT_DEV_TO_PROTECTED_REFUSED"
    if new is Split.DEVELOPMENT:
        return None  # protected -> development: allowed with a reason, irreversible
    return "SPLIT_PROTECTED_SWAP_REFUSED"


def is_irreversible(old: Split, new: Split) -> bool:
    return old in PROTECTED_SPLITS and new is Split.DEVELOPMENT


def joined_split(a: Split, b: Split) -> Split:
    """Split of a group made of two groups; ReferenceRecordError if they cannot share one."""
    if a is b or b is Split.UNASSIGNED:
        return a
    if a is Split.UNASSIGNED:
        return b
    raise ReferenceRecordError("SPLIT_MISMATCH", f"{a}/{b}")


def is_blind(split: Split) -> bool:
    """Blind entry: reader output and program results are not shown while entering reference values."""
    return split in PROTECTED_SPLITS


@dataclass(frozen=True, slots=True)
class ValueKey:
    """One reference slot of a document. ``page`` counts from 1 (as in the validation CSVs)."""

    parameter: str
    page: int | None = None
    case: str = ""
    flank: str = ""  # "L", "R" or "" (not flank-specific)
    tooth: str = ""

    def as_tuple(self) -> tuple[str, int, str, str, str]:
        return (self.parameter, self.page or 0, self.case, self.flank, self.tooth)


@dataclass(frozen=True, slots=True)
class ValueEntry:
    value: str
    lower: str = ""
    upper: str = ""
    unit: str = ""
    status: str = ""  # expected row status: OK / NOK / NO_LIMIT / "" (not stated)


FLANKS = ("", "L", "R")
ROW_STATUSES = ("", "OK", "NOK", "NO_LIMIT")
TEXT_PARAMETERS = frozenset({"material"})  # drawing columns whose value is text, not a number


def _decimal_text(text: str, code: str) -> str:
    t = text.strip()
    if not t:
        return ""
    if "," in t:  # never guess a decimal separator
        raise ReferenceRecordError(code, t)
    try:
        Decimal(t)
    except InvalidOperation:
        raise ReferenceRecordError(code, t) from None
    return t


def validate_value(key: ValueKey, entry: ValueEntry) -> tuple[ValueKey, ValueEntry]:
    """Normalised key and entry, or ReferenceRecordError. Numbers are kept as written (Decimal-parsable)."""
    parameter = key.parameter.strip()
    if not parameter:
        raise ReferenceRecordError("PARAMETER_REQUIRED")
    if key.page is not None and key.page < 1:
        raise ReferenceRecordError("PAGE_INVALID", str(key.page))
    flank = key.flank.strip().upper()
    if flank not in FLANKS:
        raise ReferenceRecordError("FLANK_INVALID", key.flank)
    tooth = key.tooth.strip()
    if tooth and not tooth.isdigit():
        raise ReferenceRecordError("TOOTH_INVALID", tooth)
    status = entry.status.strip().upper()
    if status not in ROW_STATUSES:
        raise ReferenceRecordError("STATUS_INVALID", entry.status)
    if parameter in TEXT_PARAMETERS:
        value = " ".join(entry.value.split())
        if not value:
            raise ReferenceRecordError("VALUE_REQUIRED")
    else:
        value = _decimal_text(entry.value, "VALUE_NOT_NUMBER")
        if not value:
            raise ReferenceRecordError("VALUE_REQUIRED")
    lower = _decimal_text(entry.lower, "LIMIT_NOT_NUMBER")
    upper = _decimal_text(entry.upper, "LIMIT_NOT_NUMBER")
    if lower and upper and Decimal(lower) > Decimal(upper):
        raise ReferenceRecordError("LIMITS_REVERSED", f"{lower} > {upper}")
    return (ValueKey(parameter, key.page, key.case.strip(), flank, tooth),
            ValueEntry(value, lower, upper, entry.unit.strip(), status))


def seal_manifest(entries: Iterable[Mapping[str, object]]) -> tuple[str, str]:
    """Canonical JSON of the sealed items and its SHA-256. Entries are sorted by item id."""
    rows = sorted((dict(e) for e in entries), key=lambda e: str(e["item_id"]))
    text = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def manifest_differences(sealed: list[Mapping[str, object]], current: list[Mapping[str, object]]) -> list[str]:
    """Item ids whose sealed entry differs from the current one (added, removed or changed)."""
    a = {str(e["item_id"]): json.dumps(e, sort_keys=True) for e in sealed}
    b = {str(e["item_id"]): json.dumps(e, sort_keys=True) for e in current}
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
