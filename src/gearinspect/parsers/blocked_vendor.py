"""Vendor adapter routing and the honest template lists.

Gleason (Task 04B): GAMA reports are recognised by LAYOUT in :mod:`.gleason_gama`; a
mere mention of the name (article, catalogue) is UNKNOWN_LAYOUT. The frozen registry
(``registry.py``, part of the Klingelnberg freeze, docs/KLN_READER_FREEZE.md) imports the
name ``GleasonAdapter`` from this module, so the name now refers to the GAMA reader.

Klingelnberg is no longer name-matched (Task 04A): its sheets are recognised by
layout in :mod:`.klingelnberg`, and a mere mention of the name is UNKNOWN_LAYOUT.

``BlockedVendorAdapter`` stays available for vendors that are named but not readable.
"""

from __future__ import annotations

from uuid import UUID

from .base import Extraction, ProbeResult, UnsupportedCode, UnsupportedDocument, VendorAdapter
from .gleason_gama import TEMPLATE_STANDARD, TEMPLATE_WAVINESS_ONLY, GleasonGamaAdapter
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


GleasonAdapter = GleasonGamaAdapter  # name imported by the frozen registry

# Vendor templates validated for production use: none. The Klingelnberg (04A) and Gleason
# GAMA (04B) templates are CANDIDATE readers (independent validation not met).
SUPPORTED_VENDOR_TEMPLATES: tuple[str, ...] = ()
CANDIDATE_VENDOR_TEMPLATES: tuple[str, ...] = ("KLN-DIN3962-CYL", "KLN-DIN3965-BEVEL-T2T", TEMPLATE_STANDARD,
                                               TEMPLATE_WAVINESS_ONLY)
BLOCKED_VENDORS: tuple[str, ...] = ()
