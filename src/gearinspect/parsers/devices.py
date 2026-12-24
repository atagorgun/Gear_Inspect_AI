"""Measuring-device brands and the reader that belongs to each (Task 04D-1, decision 2026-12-23).

The user chooses the brand of the measuring device before a new analysis. Only the readers of that
brand (plus the SYNTHETIC test format, which is always marked synthetic) may read the report; the
program never switches to another brand by itself. When the report matches the layout of a
different brand, the analysis stops with ``BRAND_MISMATCH`` so the user can correct the choice.

A brand without a reader is listed honestly as having none (``ReaderState.NONE``): its reports can be
kept in the Reference Data Archive, but nothing is read from them. A reader is added only after real
sample reports of that brand have been seen (CLAUDE.md rule 1: no invented vendor layouts).

This module routes only. The frozen reader modules (``docs/KLN_READER_FREEZE.md``) are not changed:
the selected adapters are handed to ``registry.detect``, which already accepts an adapter tuple.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from .base import VendorAdapter
from .pdf_text import PdfText
from .blocked_vendor import GleasonAdapter
from .gleason_gama import PARSER_VERSION as GLEASON_VERSION
from .gleason_gama import TEMPLATE_STANDARD, TEMPLATE_WAVINESS_ONLY
from .gleason_gama import VENDOR_NAME as GLEASON_VENDOR
from .klingelnberg import PARSER_VERSION as KLINGELNBERG_VERSION
from .klingelnberg import KlingelnbergAdapter
from .klingelnberg import TEMPLATE_BEVEL, TEMPLATE_CYL
from .klingelnberg import VENDOR_NAME as KLINGELNBERG_VENDOR
from .synthetic_adapter import SyntheticAdapter
from .template_reader import PARSER_VERSION as TEMPLATE_VERSION
from .template_reader import adapter_factory, templates_of


class DeviceBrand(StrEnum):
    """Stable ids (stored in analyses and archive metadata); never translated."""

    KLINGELNBERG = "KLINGELNBERG"
    GLEASON = "GLEASON"
    HOEFLER = "HOEFLER"
    WENZEL = "WENZEL"


class ReaderState(StrEnum):
    CANDIDATE = "CANDIDATE"  # a reader exists; not production-validated (independent validation open)
    NONE = "NONE"  # no reader: no real sample report seen yet


# Outcome codes of a brand-routed analysis (``JobOutcome.code``; translated as ``error.<code>``).
BRAND_NO_READER = "BRAND_NO_READER"
BRAND_MISMATCH = "BRAND_MISMATCH"
BRAND_UNKNOWN = "BRAND_UNKNOWN"


@dataclass(frozen=True, slots=True)
class BrandProfile:
    brand: DeviceBrand
    display_name: str  # the maker's name as written by the maker (not translated)
    reader_state: ReaderState
    vendor_names: tuple[str, ...]  # ``ProbeResult.vendor`` values that belong to this brand
    reader_versions: tuple[str, ...]  # versions of the readers, for display and provenance
    templates: tuple[str, ...]  # layouts the readers recognise (empty: none)
    factories: tuple[Callable[[], VendorAdapter], ...]  # readers of the brand (empty: none)

    @property
    def has_reader(self) -> bool:
        return self.reader_state is not ReaderState.NONE and bool(self.factories)


PROFILES: dict[DeviceBrand, BrandProfile] = {
    # The frozen reader first (its layouts, unchanged), then the JSON templates of the vendor (Task 04F).
    DeviceBrand.KLINGELNBERG: BrandProfile(
        DeviceBrand.KLINGELNBERG, "Klingelnberg", ReaderState.CANDIDATE, (KLINGELNBERG_VENDOR,),
        (KLINGELNBERG_VERSION, TEMPLATE_VERSION),
        (TEMPLATE_CYL, TEMPLATE_BEVEL, *(t.id for t in templates_of(KLINGELNBERG_VENDOR))),
        (KlingelnbergAdapter, adapter_factory(KLINGELNBERG_VENDOR))),
    DeviceBrand.GLEASON: BrandProfile(
        DeviceBrand.GLEASON, "Gleason", ReaderState.CANDIDATE, (GLEASON_VENDOR,), (GLEASON_VERSION,),
        (TEMPLATE_STANDARD, TEMPLATE_WAVINESS_ONLY), (GleasonAdapter,)),
    DeviceBrand.HOEFLER: BrandProfile(DeviceBrand.HOEFLER, "Höfler", ReaderState.NONE, (), (), (), ()),
    DeviceBrand.WENZEL: BrandProfile(DeviceBrand.WENZEL, "Wenzel", ReaderState.NONE, (), (), (), ()),
}

BRANDS: tuple[DeviceBrand, ...] = tuple(PROFILES)


def profile(brand: DeviceBrand | str) -> BrandProfile:
    """Profile of ``brand``; ValueError for an unknown id (never a guess)."""
    return PROFILES[DeviceBrand(brand)]


def parse_brand(value: DeviceBrand | str | None) -> DeviceBrand | None:
    """The brand for a stored or given id; None for an empty value or an id that is not a brand."""
    if value is None or value == "":
        return None
    try:
        return DeviceBrand(value)
    except ValueError:
        return None


def adapters_for(brand: DeviceBrand | str) -> tuple[VendorAdapter, ...]:
    """Readers allowed for ``brand``: its own readers and the SYNTHETIC test format (marked synthetic)."""
    p = profile(brand)
    return (SyntheticAdapter(), *(factory() for factory in p.factories))


def brand_of_vendor(vendor: str | None) -> DeviceBrand | None:
    """Brand whose reader reports ``vendor`` (``ProbeResult.vendor``); None if no brand claims it."""
    if not vendor:
        return None
    for p in PROFILES.values():
        if vendor in p.vendor_names:
            return p.brand
    return None


def all_adapters() -> tuple[VendorAdapter, ...]:
    """Every reader of every brand (and the SYNTHETIC format): used only to recognise a report's
    brand (``BRAND_MISMATCH``) and by callers that choose no brand; never to read another brand."""
    return (SyntheticAdapter(), *(factory() for p in PROFILES.values() for factory in p.factories))


def diagnose(brand: DeviceBrand | str, pdf: PdfText) -> tuple[str, ...]:
    """For each layout the brand's readers know: how far the report got (stable codes).

    Template readers explain themselves (``diagnose``); for the frozen readers only their
    public page tests are called (no change to them)."""
    out: list[str] = []
    for factory in profile(brand).factories:
        adapter = factory()
        explain = getattr(adapter, "diagnose", None)
        if callable(explain):
            out += list(explain(pdf))
            continue
        matched = adapter.probe(pdf).matched
        if isinstance(adapter, KlingelnbergAdapter):
            from .klingelnberg import classify_page

            kinds = {classify_page(p) for p in pdf.pages} - {None}
            state = "RECOGNISED" if matched else ("PAGES_OF_DIFFERENT_LAYOUTS" if kinds else "TITLE_NOT_FOUND")
            out.append(f"{TEMPLATE_CYL}|{TEMPLATE_BEVEL}:{state}")
        else:
            layouts = "|".join(profile(brand).templates) if brand == DeviceBrand.GLEASON else adapter.adapter_id
            out.append(f"{layouts}:{'RECOGNISED' if matched else 'LAYOUT_NOT_FOUND'}")
    return tuple(out)
