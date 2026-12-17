"""Packaging files: spec inputs exist, outputs are never committed, licenses collectable."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"


def test_spec_inputs_exist():
    spec = (PACKAGING / "gearinspect.spec").read_text(encoding="utf-8")
    assert "console=False" in spec and 'name="GearInspect"' in spec and "COLLECT(" in spec  # windowed, onedir
    for name in ("launcher.py", "README.txt", "BENIOKU.txt", "collect_licenses.py", "build.py",
                 "license_texts/LGPL-3.0.txt", "license_texts/GPL-3.0.txt"):
        assert (PACKAGING / name).is_file(), name
    assert "migrations/versions/*.py" in spec and "include_py_files=True" in spec


def test_package_readmes_explain_data_location_and_synthetic_examples():
    tr = (PACKAGING / "BENIOKU.txt").read_text(encoding="utf-8")
    en = (PACKAGING / "README.txt").read_text(encoding="utf-8")
    for text in (tr, en):
        assert r"%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data" in text
        assert "--self-test" in text and "THIRD_PARTY_NOTICES.txt" in text
    assert "SENTETİK" in tr and "SYNTHETIC" in en


@pytest.mark.parametrize("path", ["build/x", "dist/GearInspect/GearInspect.exe", "dist/a.zip", ".venv313/x",
                                  "src/gearinspect/_build_info.json"])
def test_build_outputs_are_ignored(path):
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    assert result.returncode == 0, f"{path} is not git-ignored"


def test_examples_are_not_ignored():
    result = subprocess.run(["git", "check-ignore", "-q", "examples/SYNTHETIC_OK_TR.pdf"], cwd=ROOT)
    assert result.returncode == 1


def test_workflow_builds_tests_and_uploads():
    wf = (ROOT / ".github" / "workflows" / "windows.yml").read_text(encoding="utf-8")
    assert "windows-latest" in wf and '"3.12", "3.13"' in wf and "python -m pytest" in wf
    assert "packaging/build.py" in wf and "upload-artifact" in wf
    assert "branches: [main]" in wf and "pull_request" in wf


def test_license_collection(tmp_path):
    pytest.importorskip("PyInstaller")
    import sys

    sys.path.insert(0, str(PACKAGING))
    try:
        import collect_licenses
    finally:
        sys.path.remove(str(PACKAGING))
    assert collect_licenses.collect(tmp_path / "licenses") == []
    notice = (tmp_path / "licenses" / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    for component in ("PySide6_Essentials", "pdfplumber", "pypdfium2", "openpyxl", "SQLAlchemy", "Python",
                      "PyInstaller bootloader", "Liberation Sans"):
        assert component in notice, component
    for qt in ("pyside6-essentials", "shiboken6"):  # shipped whether or not the wheel has license files
        for text in ("LGPL-3.0.txt", "GPL-3.0.txt", "QT_LGPL_NOTICE.txt"):
            assert (tmp_path / "licenses" / qt / text).is_file(), (qt, text)
    assert list((tmp_path / "licenses" / "pypdfium2").rglob("*.txt"))


def test_source_launcher_uses_venv_without_console():
    launcher = ROOT / "GearInspect.vbs"
    text = launcher.read_text(encoding="ascii")  # plain ASCII: VBScript reads ANSI files
    assert r".venv\Scripts\pythonw.exe" in text  # pythonw: no console window
    assert "python.exe -m gearinspect" not in text.replace("pythonw.exe", "")
    assert '-m gearinspect" & args, 0, False' in text  # window style 0 = hidden, no wait
    assert "FileExists(pythonw)" in text  # explains a missing .venv instead of failing silently
    for module in ("gearinspect", "PySide6", "sqlalchemy", "alembic", "pdfplumber", "pypdfium2", "openpyxl"):
        assert f"'{module}'" in text
    assert "pip install" not in text.split("Option Explicit", 1)[1].replace('pip install -e "".[dev]""', "")
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.vbs text eol=crlf" in attributes


def test_bundle_tesseract_copies_complete_folder_and_fails_closed(tmp_path):
    """Optional OCR bundling: discovered at <install>/ocr/tesseract; incomplete folders are refused."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("gi_build", ROOT / "packaging" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    src = tmp_path / "Tesseract-OCR"
    (src / "tessdata").mkdir(parents=True)
    exe = src / ("tesseract.exe" if sys.platform == "win32" else "tesseract")
    exe.write_bytes(b"x")
    for lang in ("eng", "deu"):
        (src / "tessdata" / f"{lang}.traineddata").write_bytes(b"x")
    app = tmp_path / "GearInspect"
    with pytest.raises(build.BuildError, match="tur.traineddata.*LICENSE"):
        build.bundle_tesseract(src, app)
    (src / "tessdata" / "tur.traineddata").write_bytes(b"x")
    (src / "LICENSE").write_text("Apache License 2.0")
    target = build.bundle_tesseract(src, app)
    assert target == app / "ocr" / "tesseract" and (target / exe.name).is_file()

    from gearinspect.ocr.tesseract import _candidates

    bundled = next(c for c in _candidates(app) if c.source == "bundled")
    assert bundled.program.parent == target and bundled.tessdata == target / "tessdata"
