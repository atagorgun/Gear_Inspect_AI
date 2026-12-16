"""Ready-made SYNTHETIC example PDFs (examples/): in sync with the generator and
giving the documented verdicts in every language."""

from __future__ import annotations

from pathlib import Path

import pytest

from gearinspect.app.pipeline import JobStatus
from gearinspect.domain.enums import SourceKind
from gearinspect.synthetic import report_format as fmt
from gearinspect.synthetic.generator import EXAMPLE_LANGUAGES, EXAMPLES, example_files, example_name

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def test_examples_folder_matches_generator_byte_for_byte():
    expected = example_files()
    present = sorted(p.name for p in EXAMPLES_DIR.glob("*.pdf"))
    assert present == sorted(expected), "regenerate: python -m gearinspect.synthetic --examples examples --overwrite"
    for name, data in expected.items():
        assert (EXAMPLES_DIR / name).read_bytes() == data, (
            f"{name} differs; regenerate: python -m gearinspect.synthetic --examples examples --overwrite")


def test_examples_are_clearly_synthetic():
    assert len(example_files()) == len(EXAMPLES) * len(EXAMPLE_LANGUAGES) == 12
    readme = (EXAMPLES_DIR / "README.md").read_text(encoding="utf-8")
    assert "gerçek ölçüm raporu DEĞİLDİR" in readme and "NOT real measurement reports" in readme
    for name in example_files():
        assert name.startswith("SYNTHETIC_")


@pytest.mark.parametrize("expected,language", [(e, lang) for e, _ in EXAMPLES for lang in EXAMPLE_LANGUAGES])
def test_example_gives_expected_verdict(s2_context, expected, language):
    ctx, service = s2_context
    out = service.analyze_pdf(EXAMPLES_DIR / example_name(expected, language))
    assert out.status is JobStatus.DONE
    run = out.run
    assert run.is_synthetic and run.scoped_verdict.verdict.value == expected
    assert run.report_info.language == language and run.report_info.layout == fmt.FORMAT_ID
    assert ctx.repository.get_document(out.document_id)["source_kind"] == SourceKind.SYNTHETIC.value


def test_examples_cli_refuses_to_overwrite(tmp_path):
    from gearinspect.synthetic.generator import main

    assert main(["--examples", str(tmp_path)]) == 0
    assert len(list(tmp_path.glob("*.pdf"))) == 12
    with pytest.raises(FileExistsError):
        main(["--examples", str(tmp_path)])
    assert main(["--examples", str(tmp_path), "--overwrite"]) == 0
