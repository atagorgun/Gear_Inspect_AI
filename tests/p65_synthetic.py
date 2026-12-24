"""SYNTHETIC image-only report sheets in the layout of the Klingelnberg P65 "Gear profile/lead"
sample (Task 04F test fixtures).

Every value here is INVENTED for testing; nothing is copied from a real report. The page is
rendered as a picture and wrapped in a PDF without a text layer, like the scanned sample.
Draws with Pillow and a monospaced TrueType font already on the machine (none is shipped):
``mono_font()`` returns None when none is found and the tests that need one are skipped.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
    "C:/Windows/Fonts/cour.ttf",
    "C:/Windows/Fonts/consola.ttf",
    "/System/Library/Fonts/Supplemental/Courier New.ttf",
)

# Column rulings of the template's ten columns (LABEL, L_EXTRA, 3 x L_TOOTH, LIMITS, 3 x R_TOOTH, R_EXTRA)
XS = (60, 190, 300, 410, 520, 630, 860, 970, 1080, 1190, 1300)
ROW_H = 34
RED = (220, 30, 30)


def mono_font() -> str | None:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            return path
    return None


@dataclass
class Table:
    """One table: four rows (mean, slope, total, form); invented values, column order as printed."""

    labels: tuple[str, str, str, str]
    left_mean: str
    left_aux: str
    right_mean: str
    right_aux: str
    rows: tuple[tuple[tuple[str, str, str], str, tuple[str, str, str]], ...]  # (left teeth, limit text, right teeth)
    header_row: bool


@dataclass
class Sheet:
    teeth_left: tuple[str, str, str] = ("26", "14", "1")
    teeth_right: tuple[str, str, str] = ("1", "14", "26")
    profile: Table = field(default_factory=lambda: Table(
        ("fHam", "fHa", "Fa", "ffa"), "-11.0", "V 2.6", "6.4", "V 1.9",
        ((("-10.2", "-12.5", "-11.3"), "±30", ("5.1", "6.8", "7.4")),
         (("25.4", "27.1", "24.8"), "40", ("15.6", "18.2", "16.9")),
         (("22.7", "23.9", "21.6"), "40", ("13.3", "14.8", "12.5"))), True))
    lead: Table = field(default_factory=lambda: Table(
        ("fHbm", "fHb", "Fb", "ffb"), "2.5", "V 30.2", "3.5", "V 26.8",
        ((("4.6", "-13.8", "16.4"), "±40", ("18.7", "-4.9", "-6.3")),
         (("5.9", "12.6", "14.1"), "60", ("15.2", "4.7", "5.8")),
         (("3.2", "4.1", "3.8"), "40", ("1.6", "2.3", "1.7"))), False))
    text_px: int = 18
    red_frame_over_profile: bool = False  # red annotation frame crossing the rulings (not the device's)
    red_value: tuple[str, int, int] | None = None  # ("PROFILE"/"LEAD", row 1..3, column 2..9): printed in red
    smudge: tuple[str, int, int] | None = None  # cell blotted out (unreadable)


def _cell_text(draw: ImageDraw.ImageDraw, font: ImageFont.FreeTypeFont, x0: int, x1: int, y: int, text: str,
               fill: tuple[int, int, int] = (0, 0, 0), align: str = "right") -> None:
    w = draw.textlength(text, font=font)
    x = x1 - 10 - w if align == "right" else x0 + 8
    draw.text((x, y + (ROW_H - font.size) // 2 - 2), text, font=font, fill=fill)


def _table(draw: ImageDraw.ImageDraw, font: ImageFont.FreeTypeFont, small: ImageFont.FreeTypeFont, top: int,
           sheet: Sheet, table: Table, section: str) -> int:
    """Draw one table from ``top``; returns its bottom."""
    y = top
    # tooth labels above the table
    centres = [(XS[i] + XS[i + 1]) // 2 for i in range(10)]
    for i, t in zip((2, 3, 4), sheet.teeth_left, strict=True):
        draw.text((centres[i] - draw.textlength(t, font=font) / 2, y - ROW_H + 8), t, font=font, fill=0)
    draw.text((centres[5] - draw.textlength("Tooth", font=font) / 2, y - ROW_H + 8), "Tooth", font=font, fill=0)
    for i, t in zip((6, 7, 8), sheet.teeth_right, strict=True):
        draw.text((centres[i] - draw.textlength(t, font=font) / 2, y - ROW_H + 8), t, font=font, fill=0)
    rows_y = []
    if table.header_row:
        draw.rectangle((XS[0], y, XS[-1], y + ROW_H), outline=0, width=2)
        for x in (XS[5], XS[6]):
            draw.line((x, y, x, y + ROW_H), fill=0, width=2)
        _cell_text(draw, small, XS[0], XS[5], y, "Act.value[um] Quality", align="left")
        _cell_text(draw, small, XS[5], XS[6], y, "Lim.value Qual", align="left")
        _cell_text(draw, small, XS[6], XS[-1], y, "Act.value[um] Quality", align="left")
        y += ROW_H
    # mean row: merged auxiliary cells (cols 2-4 and 7-9)
    rows_y.append(y)
    draw.rectangle((XS[0], y, XS[-1], y + ROW_H), outline=0, width=2)
    for x in (XS[1], XS[2], XS[5], XS[6], XS[7]):
        draw.line((x, y, x, y + ROW_H), fill=0, width=2)
    _cell_text(draw, font, XS[0], XS[1], y, table.labels[0], align="left")
    _cell_text(draw, font, XS[1], XS[2], y, table.left_mean)
    _cell_text(draw, font, XS[2], XS[5], y, table.left_aux, align="left")
    _cell_text(draw, font, XS[6], XS[7], y, table.right_mean)
    _cell_text(draw, font, XS[7], XS[-1], y, table.right_aux, align="left")
    y += ROW_H
    for r, (left, limit, right) in enumerate(table.rows, start=1):
        rows_y.append(y)
        draw.rectangle((XS[0], y, XS[-1], y + ROW_H), outline=0, width=2)
        for x in XS[1:-1]:
            draw.line((x, y, x, y + ROW_H), fill=0, width=2)
        _cell_text(draw, font, XS[0], XS[1], y, table.labels[r], align="left")
        for col, value in zip((2, 3, 4, 6, 7, 8), (*left, *right), strict=True):
            red = sheet.red_value == (section, r, col)
            _cell_text(draw, font, XS[col], XS[col + 1], y, value, fill=RED if red else (0, 0, 0))
            if sheet.smudge == (section, r, col):
                draw.rectangle((XS[col] + 12, y + 7, XS[col + 1] - 8, y + ROW_H - 7), fill=(90, 90, 90))
        # the limit is printed for both flanks in the one middle cell
        _cell_text(draw, font, XS[5], XS[6], y, f"{limit}      {limit}", align="left")
        y += ROW_H
    return y


def render_sheet(sheet: Sheet, font_path: str) -> Image.Image:
    font = ImageFont.truetype(font_path, sheet.text_px)
    small = ImageFont.truetype(font_path, max(10, sheet.text_px - 4))
    img = Image.new("RGB", (1360, 1000), "white")
    draw = ImageDraw.Draw(img)
    draw.text((60, 20), "SYNTHETIC TEST SHEET - INVENTED VALUES - NOT A REAL REPORT", font=small, fill=0)
    draw.text((60, 60), "Gear profile/lead", font=font, fill=0)
    draw.text((60, 120), "Profile", font=font, fill=0)
    draw.text((300, 120), "Left flank", font=font, fill=0)
    draw.text((970, 120), "Right flank", font=font, fill=0)
    bottom = _table(draw, font, small, 200, sheet, sheet.profile, "PROFILE")
    draw.text((60, bottom + 60), "Lead", font=font, fill=0)
    lead_top = bottom + 150
    _table(draw, font, small, lead_top, sheet, sheet.lead, "LEAD")
    if sheet.red_frame_over_profile:
        # an annotation drawn over the sheet afterwards: crosses rulings, never a cell's text
        draw.rectangle((XS[1] - 6, 200 + ROW_H - 4, XS[5] + 4, 200 + 2 * ROW_H + 4), outline=RED, width=4)
        draw.line((XS[-1] - 40, 150, XS[-1] + 30, 120), fill=RED, width=4)
    return img


def sheet_pdf(sheet: Sheet, font_path: str) -> bytes:
    """An image-only PDF (no text layer) holding the rendered sheet."""
    out = io.BytesIO()
    render_sheet(sheet, font_path).save(out, format="PDF", resolution=150)
    return out.getvalue()


def expected_values(sheet: Sheet) -> dict[tuple[str, str], list[str]]:
    """(parameter id, flank) -> printed values, column order, as the reader should return them."""
    out: dict[tuple[str, str], list[str]] = {}
    for table, ids in ((sheet.profile, ("FH_ALPHA_M", "FH_ALPHA", "F_ALPHA", "FF_ALPHA")),
                       (sheet.lead, ("FH_BETA_M", "FH_BETA", "F_BETA", "FF_BETA"))):
        out[(ids[0], "LEFT")] = [table.left_mean]
        out[(ids[0], "RIGHT")] = [table.right_mean]
        for pid, (left, _limit, right) in zip(ids[1:], table.rows, strict=True):
            out[(pid, "LEFT")] = list(left)
            out[(pid, "RIGHT")] = list(right)
    return out
