# Dependency and license inventory

Recorded from the actual S1 test environments (Linux container, Python 3.12.3 and 3.13.18, 2026-12-16) using installed package metadata. Supported Python: **3.12 and 3.13** (`requires-python = ">=3.12,<3.14"`). Versions are **tested**, not yet pinned for deployment: pinning with hashes happens in S7 after Windows compatibility tests (docs/ARCHITECTURE.md). No model weights, OCR assets or standards are used. One font file is shipped for the synthetic PDF writer (Liberation Sans, see below).

## Runtime (declared in `pyproject.toml`)
| Package | Tested version | License (metadata) | Purpose | Redistribution notes |
|---|---|---|---|---|
| PySide6-Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0/3.0 | Qt Widgets UI | Use under LGPLv3: keep Qt/PySide6 as separately replaceable shared libraries, ship license texts and notice, allow relinking/replacement; do not statically link. Review before S7 packaging (docs/SECURITY.md). Only Essentials is used; the full `PySide6` bundle (WebEngine, Addons, Pdf) is intentionally not installed. |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0/3.0 | PySide6 binding runtime (transitive) | Same obligations as PySide6. |
| SQLAlchemy | 2.0.59 | MIT | SQLite access (Core) | Include license notice. |
| alembic | 1.20.1 | MIT | Schema migrations | Include license notice. |
| Mako | 1.4.3 | MIT | Alembic dependency (transitive) | Include license notice. |
| MarkupSafe | 3.0.4 | BSD-3-Clause | Mako dependency (transitive) | Include license notice. |
| greenlet | 3.5.6 | MIT AND PSF-2.0 | SQLAlchemy dependency on x86-64 (transitive; not used directly) | Include license notices. |
| typing_extensions | 4.16.0 | PSF-2.0 | SQLAlchemy/Alembic dependency (transitive) | Include license notice. |
| pdfplumber | 0.11.11 (min 0.11.4) | MIT | S2: PDF text layer with word positions | Include license notice. |
| pdfminer.six | 20260107 | MIT | pdfplumber dependency (PDF parsing) | Include license notice. |
| pypdfium2 | 5.15.2 (min 4.30) | BSD-3-Clause, Apache-2.0 + bundled PDFium (BSD-3-Clause/Apache-2.0 and third-party licenses listed in the wheel's `LICENSES`/`BUILD_LICENSES`) | S2: page images for the evidence view | Ship all license files from the wheel, including PDFium third-party notices (PDFium build 159.0.8149.0 in the test env). Review before S7 packaging. |
| openpyxl | 3.1.5 (min 3.1.5) | MIT | S2: XLSX export | Include license notice. |
| et_xmlfile | 2.0.0 | MIT | openpyxl dependency | Include license notice. |
| pillow | 13.0.0 | MIT-CMU | pdfplumber/pypdfium2 image dependency | Include license notice; bundles third-party image libraries (license list in the wheel). |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | pdfminer.six dependency (encrypted-PDF support; GearInspect rejects encrypted PDFs) | Include license notice; bundles OpenSSL (Apache-2.0). |
| cffi | 2.1.1 | MIT-0 | cryptography dependency | Include license notice. |
| pycparser | 3.12 | BSD-3-Clause | cffi dependency | Include license notice. |
| charset-normalizer | 3.5.3 | MIT | pdfminer.six dependency | Include license notice. |

Standard library only: `decimal`, `sqlite3` (bundled SQLite 3.45.1 in the test environment; Windows version depends on the Python build), `json`, `importlib.resources`.

## Python 3.13 compatibility check (2026-12-16)
Declared lower bounds are the first releases whose PyPI classifiers list Python 3.13; all tested versions publish Windows x64 wheels usable by CPython 3.13 (checked via the PyPI JSON API).

| Package | Declared range | First release declaring 3.13 | Windows wheel for tested version |
|---|---|---|---|
| PySide6-Essentials / shiboken6 | `>=6.8.1,<7` | 6.8.1 | `cp310-abi3-win_amd64` (stable ABI, covers 3.13) |
| SQLAlchemy | `>=2.0.36,<2.1` | 2.0.36 | `cp313-cp313-win_amd64` |
| alembic | `>=1.15,<2` | 1.15.0 | pure Python (`py3-none-any`) |
| greenlet (transitive) | via SQLAlchemy | 3.1.0 | `cp313-cp313-win_amd64` |
| Mako, typing_extensions, pytest | transitive / dev | — | pure Python |
| MarkupSafe (transitive) | via Mako | — | `cp313-cp313-win_amd64` |

Test matrix (Linux container, `pytest`, 109 tests each):
| Python | PySide6-Essentials | SQLAlchemy | alembic | Result |
|---|---|---|---|---|
| 3.12.3 | 6.12.1 | 2.0.59 | 1.20.1 | 109 passed |
| 3.13.18 | 6.12.1 | 2.0.59 | 1.20.1 | 109 passed (also with DeprecationWarning as error) |
| 3.13.18 | 6.8.1 (minimum) | 2.0.36 (minimum) | 1.15.0 (minimum) | 109 passed |

Windows itself was not available in this environment; the user's Windows run is the remaining check. SQLAlchemy 2.1 exists but is excluded (`<2.1`) until tested.

## S2 dependency check (2026-12-16)
Added with user approval for task S2 (pdfplumber, pypdfium2, openpyxl and their transitive packages). Licenses above are taken from installed package metadata (Python 3.12.3 and 3.13.18). PyPI shows Windows x64 wheels usable by CPython 3.13 for every binary package (pypdfium2 `py3-none-win_amd64`, pillow/cffi/charset-normalizer `cp313-win_amd64`, cryptography `abi3-win_amd64`); pdfplumber, pdfminer.six, openpyxl, et_xmlfile, pycparser are pure Python. The minimum versions were tested: 218 tests passed; openpyxl 3.1.2 emitted `datetime.utcnow()` deprecation warnings on 3.13, so the declared minimum is 3.1.5. All three libraries are imported lazily (not at application start; a test checks this). They make no network calls (socket-guard test).

## S3 external programs (not Python dependencies) (2026-12-17)
No new Python package was added in S3 (OCR via subprocess, AI via stdlib `http.client`).
| Component | Tested version | License | Use | Redistribution notes |
|---|---|---|---|---|
| Tesseract OCR | 5.3.4 (Ubuntu `tesseract-ocr 5.3.4-1build5`, installed with user approval) | Apache-2.0 | Optional external OCR program, started per page | Not bundled by default. When bundled with `build.py --tesseract-dir`, its license text must be in the folder (the build checks). The Windows (UB Mannheim) build ships extra DLLs (Leptonica BSD-2-Clause, libpng, libtiff, libjpeg, libwebp, openjpeg, zlib, possibly libarchive/libcurl …): their notices must be collected before distribution — open item for S7. |
| tessdata_fast `eng`, `deu`, `tur` | Ubuntu `tesseract-ocr-{eng,deu,tur} 1:4.1.0-2` | Apache-2.0 | OCR language data | Same as above. |
| Ollama + models | not installed, not tested with a real runtime | Ollama MIT; each model has its own license | Optional local runtime chosen by the user | Never bundled or downloaded by GearInspect. Model licenses (e.g. Qwen) must be reviewed by the user before use. |
| `qwen3.5:4b-q4_K_M` (Qwen/Qwen3.5-4B, GGUF Q4_K_M), user decision 2026-12-22 | manifest `sha256:d8b0f5e9760c…`, about 3.3 GB; needs Ollama ≥ 0.30.0 | Apache License 2.0 (licence blob digest verified) | Optional local text model on the user's PC; installed by the user | Not bundled or redistributed by GearInspect. Details and digests in `docs/AI_VALIDATION.md`. Not yet run in a test. |

## Bundled assets
| Asset | Version | License | Purpose | Redistribution notes |
|---|---|---|---|---|
| Liberation Sans Regular (`src/gearinspect/synthetic/fonts/LiberationSans-Regular.ttf`) | 2.1.5 (copied from the local Debian package `fonts-liberation 1:2.1.5-3`; no download), sha256 `4659bc0c…7b144` | SIL Open Font License 1.1 | Embedded (as a glyph subset) in SYNTHETIC PDFs so page images draw Turkish letters (ğ Ğ ş Ş İ ı) | The font file is shipped unmodified with the OFL text (`OFL-LiberationSans.txt`); "Liberation" is a Reserved Font Name, so no modified font file is distributed. Subsets exist only inside generated PDFs (allowed by OFL as embedding in a document). |
| Lucide icons, 48 SVG files (`src/gearinspect/ui/icons/`) | lucide-static 1.94.0 (npm registry tarball, downloaded once at development time with user approval 2026-12-18; `drafting-compass` (05C) and `package` (05D) added from the same local copy, no new download; 05L (2026-12-22, icons approved by the user) added 25 more from lucide-static 1.94.0 (tarball fetched again from the npm registry, byte-identical to the files already shipped); the 05L revision 2 added `circle-user`, `eye`, `eye-off`, `log-out`, `users` from the same local copy; nothing is downloaded at runtime) | ISC; icons derived from Feather are MIT (both texts in `LICENSE-lucide.txt`) | Sidebar, header and status icons (05A) | Files shipped unmodified (colour is set when rendering); license text shipped in the package and in `licenses/lucide/`. Rendered with QtSvg, which is part of PySide6-Essentials (no new Python dependency). |
| Baykar logo `baykar_logo.svg` (`src/gearinspect/ui/brand_assets/`) | Official Baykar website (site logo file), fetched once at development time on 2026-12-22 at the user's request | Trademark of Baykar; no licence text published. The user (repository private) asked for the corporate identity to be used; the app states it is an independent tool, not an official Baykar product (`brand.disclaimer`) | Sidebar wordmark (05L) | Shipped unmodified; rendered with QtSvg. Do not redistribute outside the intended internal use. |
| Photographs `kizilelma_hero.jpg` (Bayraktar Kızılelma on TCG Anadolu, author Ata Barış) and `kizilelma_login.jpg` (Bayraktar Kızılelma at Teknofest 2023, author Erişim) | Wikimedia Commons, chosen and fetched once on 2026-12-23 (05M; replaces the 05L TB3/Akıncı photographs) | CC BY-SA 4.0 (hero), CC BY 4.0 (sign-in) | Home hero image, sign-in screen | Resized to 1600 px and re-encoded (the CC BY-SA adaptation stays CC BY-SA 4.0); author, licence and source in `brand_assets/ATTRIBUTION.txt`, `licenses/brand_assets/` and in Settings > System; short credit under the photo. |
| GPL-3.0 / LGPL-3.0 texts (`packaging/license_texts/`) | — | (license texts) | Shipped with the Windows package for PySide6/shiboken6 | Copied from the local `/usr/share/common-licenses`. `QT_LGPL_NOTICE.txt` explains how to replace the Qt/PySide6 libraries. |

## Packaging only (`.[build]`, not shipped as a library)
| Package | Tested version | License | Notes |
|---|---|---|---|
| pyinstaller | 6.22.3 (range `>=6.11,<7`) | GPL-2.0-or-later with bootloader exception | The exception allows distributing the built program under any terms. The bootloader is part of `GearInspect.exe`; its license (`COPYING.txt`) is shipped in `licenses/pyinstaller/`. |
| pyinstaller-hooks-contrib | 2026.11 | GPL-2.0-or-later / Apache-2.0 (dual) | Build-time hooks only. |
| altgraph | 0.17.5 | MIT | PyInstaller dependency, build time only. |

Windows package layout (one-folder): PySide6/shiboken6 and Qt stay as separate, replaceable DLLs in `_internal\` (LGPL relinking requirement); UPX is not used. `packaging/collect_licenses.py` copies the license files of every runtime package (plus the Python runtime, PyInstaller bootloader and Liberation Sans) into `licenses\` and writes `THIRD_PARTY_NOTICES.txt`; the build fails if any component has no license file. Linux trial build: 21 components, 68 files. Still open for S7: the full list of Qt's own third-party notices for the shipped Qt modules, and code signing.

## Development only (`.[dev]`)
| Package | Tested version | License |
|---|---|---|
| pytest | 9.2.0 | MIT |
| pluggy | 1.7.0 | MIT |
| iniconfig | 2.3.1 | MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| Pygments | 2.21.0 | BSD-2-Clause |

## Not used (deliberately deferred)
Pydantic (frozen dataclasses suffice), OCR Python bindings (pytesseract etc.), PyMuPDF (AGPL, not acceptable), NumPy/SciPy/pandas, PyQtGraph, any AI runtime/SDK (no Ollama Python client): each is added only by the task that needs it, with license review.

## S4 (2026-12-17)
No new dependency. Full-text search uses the FTS5 module of the SQLite library that ships with Python's `sqlite3` (tested: SQLite 3.53.1 on Python 3.12.3 and 3.13.18); when a build lacks FTS5 the library search falls back to a substring match. Embeddings/vector search are not implemented (would need an approved local model).

## Project license
Not decided. No license file has been added for GearInspect AI itself; this is a user decision (see docs/DECISIONS.md).

## 06A (2026-12-19)
No new dependency. Ollama is still optional, installed by the user; GearInspect lists only the models it
reports as installed and never pulls one. The user records the licence of each model they install (name,
digest, licence, source) before using it with production data.

## 05K revision 2 (2026-12-22)
No new dependency. New data file `src/gearinspect/ai/knowledge/gear_measurement.json`: a qualitative
engineering knowledge base written for this project. It contains no values, tolerances, formulas or
clause numbers, and is not taken from a standard or publication. It is packaged with the program
(`pyproject.toml` package data, PyInstaller `collect_data_files`). Every entry is DRAFT_UNREVIEWED
until an engineer reviews it.

## 06B (2026-12-19)
No new dependency. The read-only connection uses the standard `sqlite3` URI mode (`mode=ro`) through
SQLAlchemy's `creator` hook. The sidebar entry reuses the bundled `scan-text` Lucide icon (no new file).

## 06C (2026-12-25)
No new Python package and no bundled model or data except `knowledge_base/glossary.json` (own draft
terminology). SQLite FTS5 (already used) is optional at run time. An embedding model is optional and is
installed by the user in Ollama; its licence and memory need are to be checked by the user.
