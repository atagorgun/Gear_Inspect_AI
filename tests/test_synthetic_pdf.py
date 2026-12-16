"""S2: zero-dependency SYNTHETIC PDF writer + text extraction safety (T24)."""

from __future__ import annotations

import pytest

from gearinspect.parsers.pdf_text import PdfError, PdfErrorCode, extract_text, render_page_png
from gearinspect.synthetic import report_format as fmt
from gearinspect.synthetic.generator import SCENARIOS, main, render, scenario
from gearinspect.synthetic.pdf_writer import TextItem, build_pdf


def test_writer_is_deterministic():
    a = render(scenario("nok", "tr"))
    b = render(scenario("nok", "tr"))
    assert a == b
    assert a.startswith(b"%PDF-1.4")


@pytest.mark.parametrize("language", sorted(fmt.LANGUAGES))
def test_every_scenario_is_marked_synthetic(language):
    for name in SCENARIOS:
        pdf = extract_text(render(scenario(name, language)))
        first = [line.text for line in pdf.pages[0].lines()][:2]
        assert first == [fmt.MARKER, fmt.FORMAT_LINE]


def test_turkish_characters_roundtrip_through_text_layer():
    text = "Parça Ölçülen Üst Sonuç ğĞşŞıİ"
    pdf = extract_text(build_pdf([[TextItem(40, 40, text)]]))
    assert pdf.pages[0].lines()[0].text == text


def test_word_positions_are_decimal_points_from_top_left():
    pdf = extract_text(build_pdf([[TextItem(100, 200, "X1", size=10)]]))
    w = pdf.pages[0].words[0]
    assert w.text == "X1"
    assert abs(float(w.x0) - 100) < 0.01
    assert 199 < float(w.top) < 202  # glyph box top is just below the requested top
    assert pdf.pages[0].width == 595 and pdf.pages[0].height == 842


def test_page_render_is_png():
    png = render_page_png(build_pdf([[TextItem(40, 40, "SYNTHETIC")]]), 0, scale=1.0)
    assert png.startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"hello, not a pdf", PdfErrorCode.NOT_A_PDF),
        (b"", PdfErrorCode.NOT_A_PDF),
        (b"%PDF-1.4\n garbage without objects", PdfErrorCode.CORRUPT_PDF),
    ],
)
def test_invalid_inputs_fail_closed(data, code):
    with pytest.raises(PdfError) as err:
        extract_text(data)
    assert err.value.code is code


def test_truncated_pdf_is_corrupt():
    data = render(scenario("nok"))
    with pytest.raises(PdfError) as err:
        extract_text(data[: len(data) // 3])
    assert err.value.code is PdfErrorCode.CORRUPT_PDF


def test_encrypted_pdf_is_rejected():
    with pytest.raises(PdfError) as err:
        extract_text(render(scenario("nok"), fake_encryption=True))
    assert err.value.code is PdfErrorCode.ENCRYPTED_PDF


def test_page_limit():
    data = build_pdf([[TextItem(40, 40, "p")] for _ in range(3)])
    assert extract_text(data, max_pages=3).page_count == 3
    with pytest.raises(PdfError) as err:
        extract_text(data, max_pages=2)
    assert err.value.code is PdfErrorCode.TOO_MANY_PAGES


def test_cli_writes_and_never_overwrites(tmp_path, capsys):
    out = tmp_path / "synthetic.pdf"
    assert main([str(out), "--scenario", "ok", "--language", "de"]) == 0
    assert out.read_bytes() == render(scenario("ok", "de"))
    assert "SYNTHETIC" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        main([str(out)])


# -- embedded font (Turkish glyphs in page images) --------------------------------

FONT_SHA256 = "4659bc0c58c5028dd488ec928d41d9265db43d9b669fc14ca8b0832daca7b144"  # Liberation Sans 2.1.5


def _font_bytes():
    from importlib.resources import files

    return files("gearinspect.synthetic").joinpath("fonts", "LiberationSans-Regular.ttf").read_bytes()


def test_shipped_font_is_unmodified_and_licensed():
    import hashlib
    from importlib.resources import files

    assert hashlib.sha256(_font_bytes()).hexdigest() == FONT_SHA256
    license_text = files("gearinspect.synthetic").joinpath("fonts", "OFL-LiberationSans.txt").read_text("utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in license_text and "unmodified" in license_text


def test_subset_keeps_needed_glyphs_and_valid_checksum():
    import struct

    from gearinspect.synthetic.ttf_subset import TrueTypeFont, _checksum

    full = TrueTypeFont(_font_bytes())
    sub_bytes = full.subset("Ağşı")
    sub = TrueTypeFont(sub_bytes)
    assert len(sub_bytes) < len(_font_bytes()) // 4
    for ch in "Ağşı":
        gid = full.cmap[ord(ch)]
        assert sub.glyph_data(gid) == full.glyph_data(gid) and sub.glyph_data(gid)
        for component in full.components(gid):
            assert sub.glyph_data(component)
    assert sub.glyph_data(full.cmap[ord("Z")]) == b""  # unused outline removed
    assert sub.cmap == full.cmap and sub.num_glyphs == full.num_glyphs
    assert _checksum(sub_bytes) == 0xB1B0AFBA  # head.checkSumAdjustment is correct
    assert struct.unpack(">h", sub.tables[b"head"][50:52])[0] == 1


@pytest.mark.parametrize("letter", list("ğĞşŞıİçÇöÖüÜ"))
def test_turkish_letters_are_drawn_in_page_images(letter):
    from io import BytesIO

    from PIL import Image

    png = render_page_png(build_pdf([[TextItem(40, 40, letter, size=40)]]), 0, scale=1.0)
    img = Image.open(BytesIO(png)).convert("L").crop((30, 30, 90, 100))
    dark = sum(1 for p in img.tobytes() if p < 128)
    assert dark > 40, f"{letter!r} not drawn"


def test_accented_letters_differ_from_base_letters():
    from io import BytesIO

    from PIL import Image

    def ink(text):
        png = render_page_png(build_pdf([[TextItem(40, 40, text, size=40)]]), 0, scale=1.0)
        return Image.open(BytesIO(png)).convert("L").crop((30, 20, 90, 100)).tobytes()

    for accented, base in (("ğ", "g"), ("Ğ", "G"), ("ş", "s"), ("Ş", "S"), ("ı", "i"), ("İ", "I")):
        assert ink(accented) != ink(base), accented


def test_text_box_top_matches_requested_position():
    pdf = extract_text(build_pdf([[TextItem(100, 200, "Ölçülen", size=9)]]))
    w = pdf.pages[0].words[0]
    assert w.text == "Ölçülen" and abs(float(w.top) - 200) < 0.05
