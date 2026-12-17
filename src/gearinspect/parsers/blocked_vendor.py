"""Vendor adapters that are BLOCKED until their layout is implemented and validated.

Gleason: no layout is implemented yet (Task 04B), so none is guessed. A document
that mentions the vendor name is routed to this adapter only to give an explicit,
honest outcome: VENDOR_TEMPLATE_NOT_VALIDATED. No values are extracted.

Klingelnberg is no longer name-matched (Task 04A): its sheets are recognised by
layout in :mod:`.klingelnberg`, and a mere mention of the name is UNKNOWN_LAYOUT.
"""

from __future__ import annotations

from uuid import UUID

from .base import Extraction, ProbeResult, UnsupportedCode, UnsupportedDocument, VendorAdapter
from .pdf_text import PdfText


class BlockedVendorAdapter(VendorAdapter):
    vendor_name: str
    version = "0-blocked"

    def probe(self, pdf: PdfText) -> ProbeResult:
        needle = self.vendor_name.casefold()
        if any(needle in w.text.casefold() for p in pdf.pages for w in p.words):
            return ProbeResult(True, layout=None, vendor=self.vendor_name)
        return ProbeResult(False)

    def extract(self, pdf: PdfText, document_id: UUID) -> Extraction:
        raise UnsupportedDocument(
            UnsupportedCode.VENDOR_TEMPLATE_NOT_VALIDATED,
            f"no authorized {self.vendor_name} sample has been validated; reading is blocked",
        )


class GleasonAdapter(BlockedVendorAdapter):
    """Gleason (GINA/GAMA report candidates, versions unknown) - BLOCKED."""

    adapter_id = "gleason"
    vendor_name = "Gleason"


# Vendor templates validated for production use: none. The Klingelnberg templates of
# Task 04A are CANDIDATE readers (independent validation not met), never listed here.
SUPPORTED_VENDOR_TEMPLATES: tuple[str, ...] = ()
CANDIDATE_VENDOR_TEMPLATES: tuple[str, ...] = ("KLN-DIN3962-CYL", "KLN-DIN3965-BEVEL-T2T")
BLOCKED_VENDORS: tuple[str, ...] = (GleasonAdapter.vendor_name,)
