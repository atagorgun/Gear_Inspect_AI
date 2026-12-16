"""Minimal deterministic PDF writer for SYNTHETIC test fixtures (no dependencies).

Writes text only, in the standard Helvetica font (not embedded). Characters are
encoded with WinAnsi plus a /Differences table for the Turkish letters that
WinAnsi lacks (ğ Ğ ş Ş ı İ), so text extraction yields correct Unicode.
Output bytes depend only on the input (no timestamps), so hashes are stable.
"""

from __future__ import annotations

from dataclasses import dataclass

PAGE_WIDTH = 595  # A4 portrait in points
PAGE_HEIGHT = 842

# Codes 0x80-0x85 are reassigned (their WinAnsi glyphs are not needed).
_TURKISH = {"ğ": (0x80, "gbreve"), "Ğ": (0x81, "Gbreve"), "ş": (0x82, "scedilla"),
            "Ş": (0x83, "Scedilla"), "ı": (0x84, "dotlessi"), "İ": (0x85, "Idotaccent")}
_DIFFERENCES = "[128 " + " ".join("/" + name for _, name in _TURKISH.values()) + "]"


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
    for it in items:
        # Helvetica ascent is ~0.718 em: baseline = top of glyph box + ascent.
        baseline = PAGE_HEIGHT - it.top - 0.718 * it.size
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
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding << /Type /Encoding "
               b"/BaseEncoding /WinAnsiEncoding /Differences " + _DIFFERENCES.encode() + b" >> >>")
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
