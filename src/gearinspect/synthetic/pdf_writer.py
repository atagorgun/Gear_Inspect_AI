"""Minimal deterministic PDF writer for SYNTHETIC test fixtures (no dependencies).

Writes text only. The font is Liberation Sans (SIL OFL 1.1, metric-compatible
with Helvetica/Arial), embedded as a glyph subset so that every viewer and the
evidence page images draw the Turkish letters. Characters are encoded with
WinAnsi plus a /Differences table for the Turkish letters that WinAnsi lacks
(ğ Ğ ş Ş ı İ), so text extraction yields correct Unicode.
Output bytes depend only on the input (no timestamps), so hashes are stable.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from .ttf_subset import TrueTypeFont

PAGE_WIDTH = 595  # A4 portrait in points
PAGE_HEIGHT = 842

# Codes 0x80-0x85 are reassigned (their WinAnsi glyphs are not needed).
_TURKISH = {"ğ": (0x80, "gbreve"), "Ğ": (0x81, "Gbreve"), "ş": (0x82, "scedilla"),
            "Ş": (0x83, "Scedilla"), "ı": (0x84, "dotlessi"), "İ": (0x85, "Idotaccent")}
_DIFFERENCES = "[128 " + " ".join("/" + name for _, name in _TURKISH.values()) + "]"
FONT_FILE = "LiberationSans-Regular.ttf"
FONT_NAME = "GISYNA+LiberationSans"  # subset tag (6 capitals) + PostScript name


def _code_to_char(code: int) -> str | None:
    for ch, (c, _name) in _TURKISH.items():
        if c == code:
            return ch
    try:
        return bytes([code]).decode("cp1252")
    except UnicodeDecodeError:
        return None


@cache
def _font() -> tuple[bytes, list[int], object]:
    """(subset font file, widths for codes 32..255, metrics) - computed once."""
    font = TrueTypeFont(files("gearinspect.synthetic").joinpath("fonts", FONT_FILE).read_bytes())
    chars = {code: _code_to_char(code) for code in range(32, 256)}
    scale = 1000 / font.units_per_em
    widths = []
    for code in range(32, 256):
        ch = chars[code]
        gid = font.cmap.get(ord(ch)) if ch else None
        widths.append(round(font.advance_width(gid) * scale) if gid else 0)
    subset = font.subset("".join(c for c in chars.values() if c))
    return subset, widths, font.metrics()


@dataclass(frozen=True, slots=True)
class TextItem:
    """Text whose glyph box top edge is ``top`` points below the page top."""

    x: float
    top: float
    text: str
    size: float = 9


def _encode(text: str) -> bytes:
    out = bytearray()
    for ch in text:
        if ch in _TURKISH:
            out.append(_TURKISH[ch][0])
            continue
        try:
            b = ch.encode("cp1252")
        except UnicodeEncodeError:
            raise ValueError(f"character {ch!r} cannot be written by the synthetic PDF writer") from None
        if b[0] in range(0x80, 0x86):
            raise ValueError(f"character {ch!r} collides with the Turkish code range")
        out += b
    escaped = bytearray()
    for byte in out:
        if byte in b"()\\":
            escaped += b"\\" + bytes([byte])
        elif byte < 32 or byte > 126:
            escaped += f"\\{byte:03o}".encode("ascii")
        else:
            escaped.append(byte)
    return bytes(escaped)


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _content(items: list[TextItem]) -> bytes:
    parts = []
    descent = _font()[2].descent / 1000  # type: ignore[attr-defined]
    for it in items:
        # Text extractors place the glyph box from (baseline + descent) to one
        # em above it, so this baseline puts the box top exactly at ``top``.
        baseline = PAGE_HEIGHT - it.top - (1 + descent) * it.size
        parts.append(b"BT /F1 " + _num(it.size).encode() + b" Tf 1 0 0 1 " + _num(it.x).encode()
                     + b" " + _num(baseline).encode() + b" Tm (" + _encode(it.text) + b") Tj ET")
    return b"\n".join(parts)


def build_pdf(pages: list[list[TextItem]], *, title: str = "SYNTHETIC",
              fake_encryption: bool = False) -> bytes:
    """Build a PDF. ``fake_encryption`` adds an /Encrypt entry that cannot be
    opened, to simulate an encrypted document in tests."""
    if not pages:
        raise ValueError("at least one page is required")
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")  # placeholder, filled below
    pages_id = add(b"")
    font_file, widths, metrics = _font()
    font_stream = add(b"<< /Length " + str(len(font_file)).encode() + b" /Length1 "
                      + str(len(font_file)).encode() + b" >>\nstream\n" + font_file + b"\nendstream")
    m = metrics
    descriptor = add((f"<< /Type /FontDescriptor /FontName /{FONT_NAME} /Flags 32"
                      f" /FontBBox [{' '.join(map(str, m.bbox))}] /ItalicAngle 0"  # type: ignore[attr-defined]
                      f" /Ascent {m.ascent} /Descent {m.descent} /CapHeight {m.cap_height}"  # type: ignore[attr-defined]
                      f" /StemV 80 /FontFile2 {font_stream} 0 R >>").encode())
    font = add((f"<< /Type /Font /Subtype /TrueType /BaseFont /{FONT_NAME} /FirstChar 32 /LastChar 255"
                f" /Widths [{' '.join(map(str, widths))}] /FontDescriptor {descriptor} 0 R"
                f" /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences {_DIFFERENCES} >> >>"
                ).encode())
    kids = []
    for items in pages:
        stream = _content(items)
        content = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent " + f"{pages_id} 0 R".encode()
                        + f" /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}]".encode()
                        + f" /Resources << /Font << /F1 {font} 0 R >> >> /Contents {content} 0 R >>".encode()))
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    objects[pages_id - 1] = ("<< /Type /Pages /Kids [" + " ".join(f"{k} 0 R" for k in kids)
                             + f"] /Count {len(kids)} >>").encode()
    info = add(b"<< /Title (" + _encode(title) + b") /Producer (GearInspect AI synthetic fixture writer) >>")
    encrypt = None
    if fake_encryption:
        encrypt = add(b"<< /Filter /Standard /V 1 /R 2 /Length 40 /P -4 /O <" + b"00" * 32
                      + b"> /U <" + b"11" * 32 + b"> >>")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    trailer = f"<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R"
    if encrypt:
        trailer += f" /Encrypt {encrypt} 0 R /ID [<{'ab' * 16}> <{'ab' * 16}>]"
    out += f"trailer\n{trailer} >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def build_image_pdf(images: list[tuple[int, int, bytes]], *, title: str = "SYNTHETIC SCANNED") -> bytes:
    """PDF whose pages are only 8-bit grayscale images (no text layer), to
    simulate scanned reports. ``images`` holds (width_px, height_px, pixels)."""
    if not images:
        raise ValueError("at least one page is required")
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")
    pages_id = add(b"")
    kids = []
    for width, height, pixels in images:
        if len(pixels) != width * height:
            raise ValueError("pixel data does not match the image size")
        data = zlib.compress(pixels, 9)
        image = add((f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height}"
                     f" /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode"
                     f" /Length {len(data)} >>\nstream\n").encode() + data + b"\nendstream")
        stream = f"q {PAGE_WIDTH} 0 0 {PAGE_HEIGHT} 0 0 cm /Im1 Do Q".encode()
        content = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        kids.append(add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}]"
                        f" /Resources << /XObject << /Im1 {image} 0 R >> >> /Contents {content} 0 R >>".encode()))
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    objects[pages_id - 1] = ("<< /Type /Pages /Kids [" + " ".join(f"{k} 0 R" for k in kids)
                             + f"] /Count {len(kids)} >>").encode()
    info = add(b"<< /Title (" + _encode(title) + b") /Producer (GearInspect AI synthetic fixture writer) >>")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)
