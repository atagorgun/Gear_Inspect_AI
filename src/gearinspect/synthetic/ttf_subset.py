"""Minimal TrueType glyph subsetting for embedding in SYNTHETIC PDFs (stdlib only).

Only the glyphs needed for the characters actually written are kept (plus
composite components and .notdef); every other glyph outline is emptied.
Glyph ids are NOT renumbered, so the font's own cmap, hmtx and composite
references stay valid. Hinting tables (cvt/fpgm/prep) are kept because the
retained glyph programs may call them; layout tables (GPOS/GSUB/kern/...) and
glyph names are dropped. The output depends only on the input font and the
character set, so generated PDFs stay byte-for-byte reproducible.

The subset exists only inside generated documents; the font file shipped with
the package is the unmodified original (SIL OFL 1.1, see fonts/OFL-*.txt).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

_KEEP_TABLES = (b"OS/2", b"cmap", b"cvt ", b"fpgm", b"glyf", b"head", b"hhea", b"hmtx", b"loca",
                b"maxp", b"name", b"post", b"prep")

# Composite glyph flags (TrueType 'glyf' specification)
_ARG_1_AND_2_ARE_WORDS = 0x0001
_WE_HAVE_A_SCALE = 0x0008
_MORE_COMPONENTS = 0x0020
_WE_HAVE_AN_X_AND_Y_SCALE = 0x0040
_WE_HAVE_A_TWO_BY_TWO = 0x0080


class FontError(ValueError):
    """The font cannot be used (not a supported TrueType file)."""


@dataclass(frozen=True)
class FontMetrics:
    units_per_em: int
    bbox: tuple[int, int, int, int]  # in 1/1000 em
    ascent: int  # 1/1000 em
    descent: int  # 1/1000 em (negative)
    cap_height: int  # 1/1000 em


class TrueTypeFont:
    def __init__(self, data: bytes) -> None:
        if data[:4] not in (b"\x00\x01\x00\x00", b"true"):
            raise FontError("only TrueType outlines (glyf) are supported")
        self.data = data
        num_tables = struct.unpack(">H", data[4:6])[0]
        self.tables: dict[bytes, bytes] = {}
        for i in range(num_tables):
            tag, _checksum, offset, length = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
            self.tables[tag] = data[offset: offset + length]
        for required in (b"head", b"hhea", b"hmtx", b"loca", b"glyf", b"maxp", b"cmap"):
            if required not in self.tables:
                raise FontError(f"missing table {required.decode()}")
        head = self.tables[b"head"]
        self.units_per_em = struct.unpack(">H", head[18:20])[0]
        self.index_to_loc_format = struct.unpack(">h", head[50:52])[0]
        self.num_glyphs = struct.unpack(">H", self.tables[b"maxp"][4:6])[0]
        self.num_h_metrics = struct.unpack(">H", self.tables[b"hhea"][34:36])[0]
        self._offsets = self._read_loca()
        self.cmap = self._read_cmap()

    # -- reading -----------------------------------------------------------------
    def _read_loca(self) -> list[int]:
        loca = self.tables[b"loca"]
        n = self.num_glyphs + 1
        if self.index_to_loc_format == 0:
            return [2 * v for v in struct.unpack(f">{n}H", loca[: 2 * n])]
        return list(struct.unpack(f">{n}I", loca[: 4 * n]))

    def _read_cmap(self) -> dict[int, int]:
        cmap = self.tables[b"cmap"]
        count = struct.unpack(">H", cmap[2:4])[0]
        for i in range(count):
            platform, encoding, offset = struct.unpack(">HHI", cmap[4 + 8 * i: 12 + 8 * i])
            if (platform, encoding) == (3, 1) and struct.unpack(">H", cmap[offset: offset + 2])[0] == 4:
                return self._read_format4(cmap[offset:])
        raise FontError("no Windows Unicode BMP (format 4) cmap")

    @staticmethod
    def _read_format4(sub: bytes) -> dict[int, int]:
        seg_x2 = struct.unpack(">H", sub[6:8])[0]
        n = seg_x2 // 2
        ends = struct.unpack(f">{n}H", sub[14: 14 + seg_x2])
        starts = struct.unpack(f">{n}H", sub[16 + seg_x2: 16 + 2 * seg_x2])
        deltas = struct.unpack(f">{n}h", sub[16 + 2 * seg_x2: 16 + 3 * seg_x2])
        range_pos = 16 + 3 * seg_x2
        ranges = struct.unpack(f">{n}H", sub[range_pos: range_pos + seg_x2])
        result: dict[int, int] = {}
        for i in range(n):
            for code in range(starts[i], ends[i] + 1):
                if code == 0xFFFF:
                    continue
                if ranges[i] == 0:
                    gid = (code + deltas[i]) & 0xFFFF
                else:
                    pos = range_pos + 2 * i + ranges[i] + 2 * (code - starts[i])
                    gid = struct.unpack(">H", sub[pos: pos + 2])[0]
                    if gid:
                        gid = (gid + deltas[i]) & 0xFFFF
                if gid:
                    result[code] = gid
        return result

    def glyph_data(self, gid: int) -> bytes:
        return self.tables[b"glyf"][self._offsets[gid]: self._offsets[gid + 1]]

    def advance_width(self, gid: int) -> int:
        index = min(gid, self.num_h_metrics - 1)
        return struct.unpack(">H", self.tables[b"hmtx"][4 * index: 4 * index + 2])[0]

    def components(self, gid: int) -> list[int]:
        data = self.glyph_data(gid)
        if len(data) < 10 or struct.unpack(">h", data[:2])[0] >= 0:
            return []
        found, pos = [], 10
        while True:
            flags, component = struct.unpack(">HH", data[pos: pos + 4])
            found.append(component)
            pos += 4 + (4 if flags & _ARG_1_AND_2_ARE_WORDS else 2)
            if flags & _WE_HAVE_A_SCALE:
                pos += 2
            elif flags & _WE_HAVE_AN_X_AND_Y_SCALE:
                pos += 4
            elif flags & _WE_HAVE_A_TWO_BY_TWO:
                pos += 8
            if not flags & _MORE_COMPONENTS:
                return found

    def metrics(self) -> FontMetrics:
        head, hhea = self.tables[b"head"], self.tables[b"hhea"]
        scale = 1000 / self.units_per_em
        x_min, y_min, x_max, y_max = struct.unpack(">hhhh", head[36:44])
        ascent, descent = struct.unpack(">hh", hhea[4:8])
        cap = ascent
        os2 = self.tables.get(b"OS/2")
        if os2 is not None and len(os2) >= 90 and struct.unpack(">H", os2[:2])[0] >= 2:
            cap = struct.unpack(">h", os2[88:90])[0]
        return FontMetrics(self.units_per_em,
                           tuple(round(v * scale) for v in (x_min, y_min, x_max, y_max)),  # type: ignore[arg-type]
                           round(ascent * scale), round(descent * scale), round(cap * scale))

    # -- writing -----------------------------------------------------------------
    def subset(self, characters: str) -> bytes:
        """Font file keeping only the outlines needed for ``characters``."""
        keep = {0}
        todo = [self.cmap[ord(c)] for c in characters if ord(c) in self.cmap]
        while todo:
            gid = todo.pop()
            if gid not in keep:
                keep.add(gid)
                todo.extend(self.components(gid))
        glyf, loca = bytearray(), []
        for gid in range(self.num_glyphs):
            loca.append(len(glyf))
            if gid in keep:
                glyf += self.glyph_data(gid)
                glyf += b"\x00" * (-len(glyf) % 4)
        loca.append(len(glyf))
        tables = {tag: data for tag, data in self.tables.items() if tag in _KEEP_TABLES}
        tables[b"glyf"] = bytes(glyf)
        tables[b"loca"] = struct.pack(f">{len(loca)}I", *loca)
        head = bytearray(tables[b"head"])
        head[8:12] = b"\x00\x00\x00\x00"  # checkSumAdjustment, recomputed below
        head[50:52] = struct.pack(">h", 1)  # long loca offsets
        tables[b"head"] = bytes(head)
        if b"post" in tables:  # drop glyph names (format 3); names come from the PDF encoding
            tables[b"post"] = b"\x00\x03\x00\x00" + tables[b"post"][4:32]
        return _assemble(tables)


def _checksum(data: bytes) -> int:
    padded = data + b"\x00" * (-len(data) % 4)
    return sum(struct.unpack(f">{len(padded) // 4}I", padded)) & 0xFFFFFFFF


def _assemble(tables: dict[bytes, bytes]) -> bytes:
    tags = sorted(tables)
    n = len(tags)
    power = 1
    while power * 2 <= n:
        power *= 2
    search_range = power * 16
    header = struct.pack(">IHHHH", 0x00010000, n, search_range, power.bit_length() - 1, n * 16 - search_range)
    offset = 12 + 16 * n
    directory, body = bytearray(), bytearray()
    for tag in tags:
        data = tables[tag]
        directory += struct.pack(">4sIII", tag, _checksum(data), offset + len(body), len(data))
        body += data + b"\x00" * (-len(data) % 4)
    font = bytearray(header + directory + body)
    adjustment = (0xB1B0AFBA - _checksum(bytes(font))) & 0xFFFFFFFF
    head_offset = offset + sum(len(tables[t]) + (-len(tables[t]) % 4) for t in tags[: tags.index(b"head")])
    font[head_offset + 8: head_offset + 12] = struct.pack(">I", adjustment)
    return bytes(font)
