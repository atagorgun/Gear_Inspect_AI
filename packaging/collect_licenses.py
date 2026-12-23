"""Collect third-party license files for the Windows package.

Writes ``<target>/THIRD_PARTY_NOTICES.txt`` (one entry per bundled component)
and copies every license file shipped by those components into
``<target>/<component>/``. The component list is the runtime dependency tree
of ``gearinspect`` as installed in the build environment, plus the parts that
are not Python distributions: the Python runtime, the PyInstaller bootloader,
Qt (LGPLv3 texts), PDFium (inside pypdfium2) and the Liberation Sans font.

Usage: python packaging/collect_licenses.py <target-folder>
Fails (exit 1) if a bundled distribution has no license file and no known
fallback, so a new dependency cannot slip into the package unrecorded.
"""

from __future__ import annotations

import re
import shutil
import sys
from importlib import metadata
from importlib.resources import files
from pathlib import Path

from packaging.requirements import Requirement

HERE = Path(__file__).resolve().parent
LICENSE_NAME = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$", re.IGNORECASE)

# Qt for Python: the LGPL/GPL texts and the relinking notice are always shipped,
# whether or not the platform's wheel carries its own license files (the Linux
# wheels carry none, the Windows wheels do).
QT_TEXTS = {
    "pyside6-essentials": ["LGPL-3.0.txt", "GPL-3.0.txt"],
    "shiboken6": ["LGPL-3.0.txt", "GPL-3.0.txt"],
}

QT_NOTE = """Qt for Python (PySide6-Essentials, shiboken6) and the Qt libraries it contains
are used under the GNU Lesser General Public License v3 (LGPL-3.0; texts in this
folder). The Qt and PySide6 libraries are shipped as separate, unmodified shared
libraries in the _internal/PySide6 folder of this package and may be replaced by the
user with compatible versions. Source code: https://download.qt.io/official_releases/
(Qt) and https://code.qt.io/cgit/pyside/pyside-setup.git/ (Qt for Python). Qt itself
contains third-party components with their own permissive licenses; their notices are
listed at https://doc.qt.io/qt-6/licenses-used-in-qt.html (to be bundled in full in
the S7 release review)."""


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def runtime_distributions(root: str = "gearinspect") -> list[metadata.Distribution]:
    seen: dict[str, metadata.Distribution] = {}

    def walk(name: str) -> None:
        key = _key(name)
        if key in seen:
            return
        dist = metadata.distribution(name)
        seen[key] = dist
        for raw in dist.requires or []:
            req = Requirement(raw)
            if req.marker is not None and not req.marker.evaluate({"extra": ""}):
                continue
            walk(req.name)

    walk(root)
    seen.pop(_key(root))
    return sorted(seen.values(), key=lambda d: _key(d.metadata["Name"]))


def _license_expression(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License")]
    if classifiers:
        return ", ".join(classifiers)
    text = (md.get("License") or "").strip().splitlines()
    return text[0][:120] if text else "see license files"


def _homepage(dist: metadata.Distribution) -> str:
    if dist.metadata.get("Home-page"):
        return str(dist.metadata["Home-page"])
    urls = [u.split(",", 1) for u in dist.metadata.get_all("Project-URL") or [] if "," in u]
    for wanted in ("homepage", "home", "source", "repository", "documentation"):
        for label, url in urls:
            if label.strip().lower().replace(" ", "").startswith(wanted):
                return url.strip()
    return urls[0][1].strip() if urls else ""


def _copy_dist_licenses(dist: metadata.Distribution, folder: Path) -> list[str]:
    copied = []
    for f in dist.files or []:
        rel = str(f).replace("\\", "/")
        if ".dist-info/" not in rel:
            continue
        if "/licenses/" not in rel and not LICENSE_NAME.search(rel):  # PEP 639 folder: take everything
            continue
        inner = rel.split(".dist-info/", 1)[1]
        inner = inner.removeprefix("licenses/")
        target = folder / inner
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(f.locate()), target)
        copied.append(inner)
    return copied


def collect(target: Path) -> list[str]:
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    entries, problems = [], []

    for dist in runtime_distributions():
        name, version = dist.metadata["Name"], dist.version
        folder = target / _key(name)
        copied = _copy_dist_licenses(dist, folder)
        if _key(name) in QT_TEXTS:
            folder.mkdir(parents=True, exist_ok=True)
            for text in QT_TEXTS[_key(name)]:
                if text not in copied:
                    shutil.copyfile(HERE / "license_texts" / text, folder / text)
                    copied.append(text)
            (folder / "QT_LGPL_NOTICE.txt").write_text(QT_NOTE + "\n", encoding="utf-8")
            copied.append("QT_LGPL_NOTICE.txt")
        if not copied:
            problems.append(f"{name} {version}: no license file found")
        homepage = _homepage(dist)
        entries.append((name, version, _license_expression(dist), homepage, folder.name, copied))

    # Python runtime (bundled by PyInstaller)
    py_license = next((p for p in (Path(sys.base_prefix) / "LICENSE.txt",
                                   Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}."
                                   f"{sys.version_info.minor}" / "LICENSE.txt") if p.is_file()), None)
    if py_license is None:
        problems.append("Python runtime: LICENSE.txt not found")
    else:
        (target / "python").mkdir()
        shutil.copyfile(py_license, target / "python" / "LICENSE.txt")
    entries.append(("Python", sys.version.split()[0], "PSF-2.0 (and licenses of bundled components)",
                    "https://www.python.org", "python", ["LICENSE.txt"] if py_license else []))

    # PyInstaller bootloader (linked into GearInspect.exe)
    pyi = metadata.distribution("pyinstaller")
    copied = _copy_dist_licenses(pyi, target / "pyinstaller")
    entries.append(("PyInstaller bootloader", pyi.version,
                    "GPL-2.0-or-later WITH Bootloader-exception (distribution of built programs is unrestricted)",
                    "https://pyinstaller.org", "pyinstaller", copied))

    # Liberation Sans font (embedded subsets in the SYNTHETIC example PDFs; file shipped unmodified)
    (target / "liberation-sans").mkdir()
    font_license = files("gearinspect.synthetic").joinpath("fonts", "OFL-LiberationSans.txt")
    (target / "liberation-sans" / "OFL-LiberationSans.txt").write_text(font_license.read_text("utf-8"),
                                                                        encoding="utf-8")
    entries.append(("Liberation Sans font", "2.1.5", "OFL-1.1", "https://github.com/liberationfonts",
                    "liberation-sans", ["OFL-LiberationSans.txt"]))

    # Lucide icons (SVG subset shipped unmodified as files; ISC, some icons MIT from Feather)
    (target / "lucide").mkdir()
    lucide_license = files("gearinspect.ui.icons").joinpath("LICENSE-lucide.txt")
    (target / "lucide" / "LICENSE-lucide.txt").write_text(lucide_license.read_text("utf-8"), encoding="utf-8")
    entries.append(("Lucide icons (lucide-static)", "1.94.0", "ISC (icons derived from Feather: MIT)",
                    "https://lucide.dev", "lucide", ["LICENSE-lucide.txt"]))

    # 05L/05M visual identity: Baykar wordmark (trademark) and two KIZILELMA photographs (CC BY-SA 4.0, CC BY 4.0)
    (target / "brand_assets").mkdir()
    attribution = files("gearinspect.ui.brand_assets").joinpath("ATTRIBUTION.txt")
    (target / "brand_assets" / "ATTRIBUTION.txt").write_text(attribution.read_text("utf-8"), encoding="utf-8")
    entries.append(("Visual identity assets (logo, photographs)", "-",
                    "Logo: Baykar trademark; photographs: CC BY-SA 4.0 and CC BY 4.0 (authors in ATTRIBUTION.txt)",
                    "https://creativecommons.org/licenses/by-sa/4.0/ ; https://creativecommons.org/licenses/by/4.0/", "brand_assets", ["ATTRIBUTION.txt"]))

    lines = [
        "GearInspect AI - third-party components and licenses",
        "=" * 52,
        "",
        "This package contains the components below. Each folder next to this file",
        "holds the license and notice files shipped by that component. PDFium (used",
        "through pypdfium2) and its own third-party libraries are covered by the",
        "files in the 'pypdfium2' folder (LICENSES and BUILD_LICENSES).",
        "GearInspect AI's own license has not been decided yet (see docs/DECISIONS.md).",
        "",
    ]
    for name, version, license_expr, homepage, folder_name, copied in entries:
        lines += [f"{name} {version}", f"  License: {license_expr}"]
        if homepage:
            lines.append(f"  Home:    {homepage}")
        lines.append(f"  Files:   {folder_name}/ ({len(copied)} file{'s' if len(copied) != 1 else ''})")
        lines.append("")
    lines += ["", QT_NOTE, ""]
    (target / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print(__doc__)
        return 2
    problems = collect(Path(args[0]))
    for p in problems:
        print(f"ERROR: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
