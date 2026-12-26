# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for GearInspect AI (one-folder, windowed).
#
# Build:   python packaging/build.py          (recommended: also licenses, examples, self-test, ZIP)
# or:      pyinstaller --noconfirm --clean packaging/gearinspect.spec
#
# Result:  dist/GearInspect/GearInspect.exe   plus _internal/ (Python, Qt, libraries),
#          examples/ (SYNTHETIC PDFs), licenses/ (third-party notices), docs/ (user guide, setup), BENIOKU.txt / README.txt.
# No network access is needed or used by the packaged program.

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

SPEC_DIR = Path(SPECPATH).resolve()  # noqa: F821 (PyInstaller global)
ROOT = SPEC_DIR.parent
sys.path.insert(0, str(ROOT / "src"))
from gearinspect import __version__  # noqa: E402

WORK = Path(workpath)  # noqa: F821 (PyInstaller global)
WORK.mkdir(parents=True, exist_ok=True)

# -- build information shown in the application (version, CI build number, commit) --
build_info = {
    "version": __version__,
    "build_number": os.environ.get("GITHUB_RUN_NUMBER", ""),
    "commit": os.environ.get("GITHUB_SHA", ""),
    "ref": os.environ.get("GITHUB_REF_NAME", ""),
    "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "python": sys.version.split()[0],
}
if not build_info["commit"]:
    try:
        build_info["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        pass
build_info_file = WORK / "_build_info.json"
build_info_file.write_text(json.dumps(build_info, indent=2), encoding="utf-8")

datas = [
    (str(build_info_file), "gearinspect"),
    # translations, bundled font + its license
    *collect_data_files("gearinspect", includes=["localization/*.json", "ai/knowledge/*.json", "knowledge_base/*.json", "synthetic/fonts/*",
                                                  "parsers/data/*.json", "parsers/data/templates/*.json",
                                                  "ui/icons/*.svg", "ui/icons/LICENSE-lucide.txt",
                                                  "ui/brand_assets/*.svg", "ui/brand_assets/*.jpg", "ui/art/*.svg", "ui/art/ART.txt",
                                                  "ui/brand_assets/ATTRIBUTION.txt"]),
    # Alembic loads env.py and the revision files from disk: ship them as source files
    *collect_data_files("gearinspect.persistence", include_py_files=True,
                        includes=["migrations/*.py", "migrations/versions/*.py"]),
    # pdfminer CMaps / font metrics (the contrib hook does this too; kept explicit)
    *collect_data_files("pdfminer"),
]

hiddenimports = [
    # imported only by the migration scripts (data files, invisible to analysis)
    "alembic.op",
    "alembic.context",
    "alembic.runtime.migration",
    "alembic.ddl.sqlite",
    "sqlalchemy.dialects.sqlite",
    "gearinspect.persistence.schema",
    # lazily imported on first use
    "gearinspect.reporting.excel",
    "gearinspect.reporting.workbooks",
    "gearinspect.ai.assistant",
    "gearinspect.app.assistant_data",
    "gearinspect.app.selftest",
    "gearinspect.app.assistant_flow",
    "gearinspect.app.run_comparison",
    "gearinspect.app.secret_store",
    "gearinspect.app.standard_rules",
    "gearinspect.ai.http_client",
    "gearinspect.ai.remote",
    "gearinspect.reporting.report_sheets",
    # SVG icons (Lucide) are rendered with QtSvg
    "PySide6.QtSvg",
]

excludes = ["tkinter", "pytest", "_pytest", "PyInstaller", "IPython", "numpy", "matplotlib",
            "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
            "PySide6.QtSql", "PySide6.QtTest"]

a = Analysis(  # noqa: F821
    [str(SPEC_DIR / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

version_file = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

    numbers = tuple(int(p) for p in __version__.split(".")[:3] if p.isdigit()) + (0,)
    numbers = (numbers + (0, 0, 0, 0))[:4]
    if build_info["build_number"].isdigit():
        numbers = numbers[:3] + (int(build_info["build_number"]) % 65536,)
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "GearInspect AI (development build)"),
                StringStruct("FileDescription", "GearInspect AI - offline gear measurement report assistant"),
                StringStruct("FileVersion", __version__),
                StringStruct("InternalName", "GearInspect"),
                StringStruct("OriginalFilename", "GearInspect.exe"),
                StringStruct("ProductName", "GearInspect AI"),
                StringStruct("ProductVersion", f"{__version__} build {build_info['build_number'] or 'local'}"),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )
    version_file = WORK / "version_info.txt"
    version_file.write_text(str(info), encoding="utf-8")

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GearInspect",
    debug=False,
    strip=False,
    upx=False,  # no UPX: fewer antivirus false positives, faster start
    console=False,  # windowed: no command prompt window
    version=str(version_file) if version_file else None,
)
coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="GearInspect",
)

# -- files next to GearInspect.exe (user-visible, read-only) --------------------------
dist = Path(DISTPATH) / "GearInspect"  # noqa: F821
shutil.copytree(ROOT / "examples", dist / "examples", dirs_exist_ok=True)
for name in ("README.txt", "BENIOKU.txt"):
    shutil.copyfile(SPEC_DIR / name, dist / name)
(dist / "docs").mkdir(exist_ok=True)
for name in ("kilavuz/GearInspect_Kullanim_Kilavuzu.pdf", "IT_BILGI_LISTESI.md", "ENTERPRISE_AI_SETUP.md",
             "AI_PROVIDER_CONFIGURATION.md", "STANDARD_RULES.md", "KNOWN_LIMITATIONS.md"):
    shutil.copyfile(ROOT / "docs" / name, dist / "docs" / Path(name).name)
sys.path.insert(0, str(SPEC_DIR))
import collect_licenses  # noqa: E402

problems = collect_licenses.collect(dist / "licenses")
if problems:
    raise SystemExit("license collection failed: " + "; ".join(problems))
