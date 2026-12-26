"""Build and verify the GearInspect package (Windows: dist/GearInspect/GearInspect.exe).

    python packaging/build.py            build + verify + self-test of the built program
    python packaging/build.py --zip      also write dist/GearInspect-<version>-<platform>.zip
    python packaging/build.py --tesseract-dir C:\\path\\Tesseract-OCR
                                         also bundle a local Tesseract (OCR) folder

Bundling Tesseract is optional and never downloads anything: the folder must
already hold tesseract(.exe), tessdata/eng|deu|tur.traineddata and a license
file (LICENSE*/COPYING*). It is copied to dist/GearInspect/ocr/tesseract/,
where the program finds it without a separate OCR installation.

Requires the build extra: pip install -e ".[build]". Outputs go to build/ and
dist/ (git-ignored). Exit code is non-zero, with a clear message, if any step
fails, so CI marks the build as failed.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
APP_DIR = DIST / "GearInspect"
WORK = ROOT / "build" / "pyinstaller"
EXE_NAME = "GearInspect.exe" if sys.platform == "win32" else "GearInspect"


class BuildError(RuntimeError):
    pass


def step(title: str) -> None:
    print(f"\n=== {title} ===", flush=True)


def version() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from gearinspect import __version__

    return __version__


def run_pyinstaller() -> None:
    step("PyInstaller")
    for path in (APP_DIR, WORK):
        if path.exists():
            shutil.rmtree(path)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
           "--distpath", str(DIST), "--workpath", str(WORK), str(ROOT / "packaging" / "gearinspect.spec")]
    print(" ".join(cmd), flush=True)
    if subprocess.run(cmd, cwd=ROOT).returncode != 0:
        raise BuildError("PyInstaller failed (see output above)")


def verify_layout() -> None:
    step("Package layout")
    internal = APP_DIR / "_internal"
    required = {
        "program": APP_DIR / EXE_NAME,
        "examples (12 SYNTHETIC PDFs)": APP_DIR / "examples" / "README.md",
        "third-party notices": APP_DIR / "licenses" / "THIRD_PARTY_NOTICES.txt",
        "Qt license notice": APP_DIR / "licenses" / "pyside6-essentials" / "QT_LGPL_NOTICE.txt",
        "README": APP_DIR / "BENIOKU.txt",
        "user guide": APP_DIR / "docs" / "GearInspect_Kullanim_Kilavuzu.pdf",
        "standard rules guide": APP_DIR / "docs" / "STANDARD_RULES.md",
        "translations": internal / "gearinspect" / "localization" / "tr.json",
        "migration env": internal / "gearinspect" / "persistence" / "migrations" / "env.py",
        "migration 0002": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0002_corrections.py",
        "migration 0003": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0003_ocr_pages.py",
        "migration 0004": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0004_drawings_library.py",
        "migration 0005": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0005_parts_foundation.py",
        "migration 0006": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0006_drawing_reviews.py",
        "migration 0007": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0007_part_card.py",
        "migration 0008": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0008_reference_archive.py",
        "migration 0009": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0009_ai_commentary.py",
        "migration 0010": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0010_knowledge_base.py",
        "migration 0011": internal / "gearinspect" / "persistence" / "migrations" / "versions" / "0011_standard_rules.py",
        "knowledge glossary": internal / "gearinspect" / "knowledge_base" / "glossary.json",
        "font": internal / "gearinspect" / "synthetic" / "fonts" / "LiberationSans-Regular.ttf",
        "build info": internal / "gearinspect" / "_build_info.json",
        "icons (Lucide)": internal / "gearinspect" / "ui" / "icons" / "house.svg",
        "icon license": internal / "gearinspect" / "ui" / "icons" / "LICENSE-lucide.txt",
        "brand logo": internal / "gearinspect" / "ui" / "brand_assets" / "baykar_logo.svg",
        "brand photo": internal / "gearinspect" / "ui" / "brand_assets" / "kizilelma_hero.jpg",
        "brand attribution": internal / "gearinspect" / "ui" / "brand_assets" / "ATTRIBUTION.txt",
        "page illustrations": internal / "gearinspect" / "ui" / "art" / "gears.svg",
    }
    missing = [f"{label}: {path.relative_to(ROOT)}" for label, path in required.items() if not path.is_file()]
    pdfs = list((APP_DIR / "examples").glob("SYNTHETIC_*.pdf"))
    if len(pdfs) != 12:
        missing.append(f"examples: expected 12 PDFs, found {len(pdfs)}")
    from gearinspect.synthetic.drawing_generator import drawing_example_files

    drawing_pdfs = list((APP_DIR / "examples" / "drawings").glob("SYNTHETIC_*.pdf"))
    if len(drawing_pdfs) != len(drawing_example_files()):
        missing.append(f"examples/drawings: expected {len(drawing_example_files())} PDFs, found {len(drawing_pdfs)}")
    pdfium = [p for p in internal.rglob("*pdfium*") if p.suffix.lower() in (".dll", ".so", ".dylib")]
    if not pdfium:
        missing.append("PDFium library (pypdfium2_raw)")
    qt_platforms = [p.name for p in internal.rglob("platforms/*") if p.is_file()]
    if not [p for p in internal.rglob("imageformats/*svg*") if p.is_file()] and \
            not [p for p in internal.rglob("*Qt6Svg*") if p.is_file()]:
        missing.append("Qt SVG support (icons)")
    if not qt_platforms:
        missing.append("Qt platform plugins")
    if missing:
        raise BuildError("package incomplete:\n  " + "\n  ".join(missing))
    size = sum(p.stat().st_size for p in APP_DIR.rglob("*") if p.is_file())
    print(f"OK: {EXE_NAME}, {len(pdfs)} examples, PDFium {pdfium[0].name}, Qt platforms {sorted(qt_platforms)}")
    print(f"package size: {size / 1e6:.1f} MB")


def _run_program(args: list[str], env: dict[str, str], timeout: int) -> int:
    print(" ".join([EXE_NAME, *args]), flush=True)
    start = time.perf_counter()
    proc = subprocess.run([str(APP_DIR / EXE_NAME), *args], env=env, timeout=timeout)
    print(f"exit code {proc.returncode} after {time.perf_counter() - start:.1f} s")
    return proc.returncode


def test_built_program(report_dir: Path) -> None:
    """Run the BUILT program (not the sources): self-test and a normal window start."""
    report_dir.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "GEARINSPECT_DATA_DIR")}

    step("Self-test of the built program")
    report_file = report_dir / "selftest-report.json"
    code = _run_program(["--self-test", "--report", str(report_file)], {**env, "QT_QPA_PLATFORM": "offscreen"}, 600)
    if not report_file.is_file():
        raise BuildError(f"self-test wrote no report (exit code {code})")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    for check in report["checks"]:
        print(f"  [{'OK ' if check['ok'] else 'FAIL'}] {check['name']}: {check['detail'].splitlines()[0][:150]}")
    if code != 0 or not report.get("ok"):
        failed = [c for c in report["checks"] if not c["ok"]]
        details = "\n".join(f"--- {c['name']}\n{c['detail']}" for c in failed)
        raise BuildError(f"self-test failed (exit {code}); blocked network: {report['blocked_network_attempts']}"
                         f"\n{details}")
    print(f"self-test passed: {report['version_text']}, frozen={report['frozen']}, python {report['python']}")

    step("Start test of the built program (real window, then close)")
    smoke_env = dict(env)
    if sys.platform != "win32" and not os.environ.get("DISPLAY"):
        smoke_env["QT_QPA_PLATFORM"] = "offscreen"  # headless Linux build machine
    with tempfile.TemporaryDirectory(prefix="gearinspect-smoke-") as tmp:
        smoke_file = report_dir / "smoke-report.txt"
        code = _run_program(["--smoke-test", "--data-dir", str(Path(tmp) / "data"), "--report", str(smoke_file)],
                            smoke_env, 300)
        text = smoke_file.read_text(encoding="utf-8").strip() if smoke_file.is_file() else ""
        print(text)
        if code != 0 or "smoke test OK" not in text:
            raise BuildError(f"start test failed (exit {code})")

    step("AI check of the built program (no model configured: must report it, exit 3, no network)")
    with tempfile.TemporaryDirectory(prefix="gearinspect-aicheck-") as tmp:
        ai_file = report_dir / "ai-check-no-model.json"
        code = _run_program(["--ai-check", "--data-dir", str(Path(tmp) / "data"), "--report", str(ai_file)],
                            {**env, "QT_QPA_PLATFORM": "offscreen"}, 300)
        result = json.loads(ai_file.read_text(encoding="utf-8")) if ai_file.is_file() else {}
        if code != 3 or result.get("unavailable_reason") != "NO_MODEL_CONFIGURED":
            raise BuildError(f"AI check of the built program failed (exit {code})")
        print("AI check: no model configured, reported correctly")
        diag_file = report_dir / "ai-diagnose-no-model.json"
        code = _run_program(["--ai-diagnose", "--data-dir", str(Path(tmp) / "data2"), "--report", str(diag_file)],
                            {**env, "QT_QPA_PLATFORM": "offscreen"}, 300)
        result = json.loads(diag_file.read_text(encoding="utf-8")) if diag_file.is_file() else {}
        if code != 3 or result.get("unavailable_reason") != "NO_MODEL_CONFIGURED":
            raise BuildError(f"AI diagnosis of the built program failed (exit {code})")
        print("AI diagnosis: no model configured, reported correctly")
        quality_file = report_dir / "ai-quality-no-model.json"
        code = _run_program(["--ai-quality", "--data-dir", str(Path(tmp) / "data3"), "--report", str(quality_file)],
                            {**env, "QT_QPA_PLATFORM": "offscreen"}, 300)
        result = json.loads(quality_file.read_text(encoding="utf-8")) if quality_file.is_file() else {}
        if code != 3 or result.get("unavailable_reason") != "NO_MODEL_CONFIGURED":
            raise BuildError(f"AI quality check of the built program failed (exit {code})")
        print("AI quality check: no model configured, reported correctly")
        questions_file = report_dir / "ai-questions-no-model.json"
        code = _run_program(["--ai-questions", "--data-dir", str(Path(tmp) / "data4"), "--report",
                             str(questions_file)], {**env, "QT_QPA_PLATFORM": "offscreen"}, 300)
        result = json.loads(questions_file.read_text(encoding="utf-8")) if questions_file.is_file() else {}
        if code != 3 or result.get("unavailable_reason") != "NO_MODEL_CONFIGURED":
            raise BuildError(f"AI questions check of the built program failed (exit {code})")
        print("AI questions (P4): no model configured, reported correctly")


def make_zip() -> Path:
    step("ZIP")
    arch = "x64" if platform.machine().lower() in ("amd64", "x86_64") else platform.machine().lower()
    system = "windows" if sys.platform == "win32" else sys.platform
    target = DIST / f"GearInspect-{version()}-{system}-{arch}.zip"
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(APP_DIR.rglob("*")):
            zf.write(path, Path("GearInspect") / path.relative_to(APP_DIR))
    print(f"{target.relative_to(ROOT)} ({target.stat().st_size / 1e6:.1f} MB)")
    return target


OCR_LANGUAGES = ("eng", "deu", "tur")


def bundle_tesseract(source: Path, app_dir: Path = APP_DIR) -> Path:
    """Copy a local Tesseract folder into the package (fails closed if parts are missing)."""
    source = Path(source)
    exe = source / ("tesseract.exe" if sys.platform == "win32" else "tesseract")
    missing = [str(exe)] if not exe.is_file() else []
    missing += [f"tessdata/{lang}.traineddata" for lang in OCR_LANGUAGES
                if not (source / "tessdata" / f"{lang}.traineddata").is_file()]
    if not any(source.glob("LICENSE*")) and not any(source.glob("COPYING*")):
        missing.append("LICENSE* or COPYING* (Tesseract license text; redistribution obligation)")
    if missing:
        raise BuildError("Tesseract folder incomplete: " + ", ".join(missing))
    target = app_dir / "ocr" / "tesseract"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    print(f"bundled Tesseract from {source} -> {target}", flush=True)
    return target


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--zip", action="store_true", help="also create a ZIP of the package")
    p.add_argument("--skip-build", action="store_true", help="only verify/test an existing dist/GearInspect")
    p.add_argument("--report-dir", default=str(DIST / "reports"), help="where test reports are written")
    p.add_argument("--tesseract-dir", help="local Tesseract folder to bundle (optional; nothing is downloaded)")
    args = p.parse_args(argv)
    try:
        print(f"GearInspect {version()} - Python {sys.version.split()[0]} ({platform.platform()})")
        if not args.skip_build:
            run_pyinstaller()
        verify_layout()
        if args.tesseract_dir:
            bundle_tesseract(Path(args.tesseract_dir))
        test_built_program(Path(args.report_dir))
        if args.zip:
            make_zip()
    except (BuildError, subprocess.TimeoutExpired) as exc:
        print(f"\nBUILD FAILED: {exc}", file=sys.stderr, flush=True)
        return 1
    print("\nBUILD OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
