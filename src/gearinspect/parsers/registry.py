"""Format detection: exactly one adapter must recognise a document."""

from __future__ import annotations

from dataclasses import dataclass

from gearinspect.synthetic import report_format as fmt

from .base import ProbeResult, UnsupportedCode, VendorAdapter
from .blocked_vendor import GleasonAdapter
from .klingelnberg import KlingelnbergAdapter
from .pdf_text import PdfText
from .synthetic_adapter import SyntheticAdapter


def default_adapters() -> tuple[VendorAdapter, ...]:
    return (SyntheticAdapter(), KlingelnbergAdapter(), GleasonAdapter())


@dataclass(frozen=True, slots=True)
class Detection:
    adapter: VendorAdapter | None
    probe: ProbeResult | None
    unsupported: UnsupportedCode | None
    synthetic_marker: bool  # document declares itself synthetic (keeps it out of production data)


def detect(pdf: PdfText, adapters: tuple[VendorAdapter, ...] | None = None) -> Detection:
    adapters = adapters if adapters is not None else default_adapters()
    marker = bool(pdf.pages) and any(line.text == fmt.MARKER for line in pdf.pages[0].lines())
    if not pdf.has_text:
        return Detection(None, None, UnsupportedCode.NO_TEXT_LAYER, marker)
    matches = [(a, r) for a in adapters if (r := a.probe(pdf)).matched]
    if not matches:
        return Detection(None, None, UnsupportedCode.UNKNOWN_LAYOUT, marker)
    if len(matches) > 1:
        return Detection(None, None, UnsupportedCode.AMBIGUOUS_LAYOUT, marker)
    adapter, result = matches[0]
    return Detection(adapter, result, None, marker)
