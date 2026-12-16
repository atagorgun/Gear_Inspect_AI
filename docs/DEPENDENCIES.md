# Dependency and license inventory

Recorded from the actual S1 test environments (Linux container, Python 3.12.3 and 3.13.18, 2026-12-16) using installed package metadata. Supported Python: **3.12 and 3.13** (`requires-python = ">=3.12,<3.14"`). Versions are **tested**, not yet pinned for deployment: pinning with hashes happens in S7 after Windows compatibility tests (docs/ARCHITECTURE.md). No model weights, OCR assets, fonts or standards are used in S1.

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

## Development only (`.[dev]`)
| Package | Tested version | License |
|---|---|---|
| pytest | 9.2.0 | MIT |
| pluggy | 1.7.0 | MIT |
| iniconfig | 2.3.1 | MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| Pygments | 2.21.0 | BSD-2-Clause |

## Not used (deliberately deferred)
Pydantic (frozen dataclasses suffice for S1), pdfplumber, pypdfium2, openpyxl, OCR, NumPy/SciPy/pandas, PyQtGraph, any AI runtime: each is added only by the task that needs it, with license review.

## Project license
Not decided. No license file has been added for GearInspect AI itself; this is a user decision (see docs/DECISIONS.md).
