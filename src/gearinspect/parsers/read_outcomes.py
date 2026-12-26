"""Why a report could not be read, as distinct outcomes (Task 04F).

Six situations are kept apart (user decision 2026-12-24):

=============================  ===================================================  ==========
Situation                      Code                                                 Run saved?
=============================  ===================================================  ==========
Unsupported report template    ``UNKNOWN_LAYOUT`` (existing code, kept for history)  no
Insufficient image quality     ``IMAGE_QUALITY_INSUFFICIENT``                        no
OCR could not run              ``OCR_UNAVAILABLE`` (existing)                        no
Measurement table not found    ``TABLE_NOT_FOUND``                                   no
Values partly readable         (no failure) the run is saved; :func:`reading_summary`  yes
Report of another brand        ``BRAND_MISMATCH`` (existing, ``parsers.devices``)     no
=============================  ===================================================  ==========
"""

from __future__ import annotations

from enum import StrEnum

from .base import UnsupportedDocument


class ReadCode(StrEnum):
    IMAGE_QUALITY_INSUFFICIENT = "IMAGE_QUALITY_INSUFFICIENT"
    TABLE_NOT_FOUND = "TABLE_NOT_FOUND"


class ReadFailure(UnsupportedDocument):
    """A recognised report whose values cannot be read at all (fail closed: nothing is saved)."""

    def __init__(self, code: ReadCode, detail: str = "") -> None:
        Exception.__init__(self, f"{code}: {detail}" if detail else str(code))
        self.code = code  # type: ignore[assignment]
        self.detail = detail
