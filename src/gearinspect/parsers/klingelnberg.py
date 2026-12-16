"""Klingelnberg adapter - BLOCKED until authorized, legible sample PDFs exist.

No Klingelnberg layout is known to this project (docs/DECISIONS.md open
blockers), so none is implemented or guessed. A document that mentions the
vendor name is routed here only to give an explicit, honest outcome:
VENDOR_TEMPLATE_NOT_VALIDATED. No values are extracted.
"""

from __future__ import annotations

from uuid import UUID

from .base import Extraction, ProbeResult, UnsupportedCode, UnsupportedDocument, VendorAdapter
from .pdf_text import PdfText

VENDOR_NAME = "Klingelnberg"


class KlingelnbergAdapter(VendorAdapter):
    adapter_id = "klingelnberg"
    version = "0-blocked"

    def probe(self, pdf: PdfText) -> ProbeResult:
        needle = VENDOR_NAME.casefold()
        if any(needle in w.text.casefold() for p in pdf.pages for w in p.words):
            return ProbeResult(True, layout=None, vendor=VENDOR_NAME)
        return ProbeResult(False)

    def extract(self, pdf: PdfText, document_id: UUID) -> Extraction:
        raise UnsupportedDocument(
            UnsupportedCode.VENDOR_TEMPLATE_NOT_VALIDATED,
            "no authorized Klingelnberg sample has been validated; reading is blocked",
        )
