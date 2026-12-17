"""Vendor adapters that are BLOCKED until authorized, legible sample PDFs exist.

No Klingelnberg or Gleason layout is known to this project (docs/DECISIONS.md
open blockers), so none is implemented or guessed. A document that mentions a
vendor name is routed to that vendor's adapter only to give an explicit,
honest outcome: VENDOR_TEMPLATE_NOT_VALIDATED. No values are extracted. A
document that mentions both vendors matches two adapters and is reported as
AMBIGUOUS_LAYOUT by the registry.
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


class KlingelnbergAdapter(BlockedVendorAdapter):
    adapter_id = "klingelnberg"
    vendor_name = "Klingelnberg"


class GleasonAdapter(BlockedVendorAdapter):
    """Gleason (GINA/GAMA report candidates, versions unknown) - BLOCKED."""

    adapter_id = "gleason"
    vendor_name = "Gleason"


# Adapters with a validated template. Only the SYNTHETIC format so far.
SUPPORTED_VENDOR_TEMPLATES: tuple[str, ...] = ()
BLOCKED_VENDORS: tuple[str, ...] = (KlingelnbergAdapter.vendor_name, GleasonAdapter.vendor_name)
