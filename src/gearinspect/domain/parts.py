"""Part identity helpers (05B). Pure functions; no database, no Qt.

A part code is kept exactly as written (``raw``). The normalized form is used only to *find*
possibly identical parts: it never merges parts by itself. A similar code produces a suggestion that
a person must accept or reject.
"""

from __future__ import annotations

import unicodedata
from enum import Enum

# Characters that commonly differ between documents for the same code (spacing, separators).
_SEPARATORS = set(" \t-_./\\")


class ObjectType(str, Enum):
    """Objects that can be linked, labelled or archived."""

    RUN = "RUN"
    PART = "PART"
    DRAWING = "DRAWING"
    DOCUMENT = "DOCUMENT"


class LinkAction(str, Enum):
    LINK = "LINK"
    UNLINK = "UNLINK"


class ArchiveAction(str, Enum):
    ARCHIVE = "ARCHIVE"
    RESTORE = "RESTORE"


class LabelAction(str, Enum):
    ADD = "ADD"
    REMOVE = "REMOVE"


class ValueSource(str, Enum):
    READ = "READ"  # read from a document (with source document)
    ENTERED = "ENTERED"  # typed by a person


def normalize_part_code(raw: str) -> str:
    """Upper-case, compatibility-normalized code without separators. Empty input gives ''."""
    text = unicodedata.normalize("NFKC", raw or "").strip()
    text = "".join(ch for ch in text if ch not in _SEPARATORS)
    # Turkish dotted/dotless i are folded with the rest; this is for search only.
    return text.replace("ı", "i").replace("İ", "I").upper()


def normalize_revision(raw: str) -> str:
    """Revision text for duplicate detection only (case and surrounding spaces ignored)."""
    return " ".join(unicodedata.normalize("NFKC", raw or "").split()).upper()


def _distance_at_most_one(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    if len(a) > len(b):
        a, b = b, a
    i = j = 0
    skipped = False
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
        elif skipped:
            return False
        else:
            skipped = True
            j += 1
    return True


def is_similar_code(a_normalized: str, b_normalized: str) -> bool:
    """Same normalized code, or one character different for codes of at least 5 characters.

    Used only to warn ("possibly the same part"); never to merge.
    """
    if not a_normalized or not b_normalized:
        return False
    if a_normalized == b_normalized:
        return True
    return min(len(a_normalized), len(b_normalized)) >= 5 and _distance_at_most_one(a_normalized, b_normalized)
