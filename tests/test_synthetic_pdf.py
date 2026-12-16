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
