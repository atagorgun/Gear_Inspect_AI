"""Command-line entry point: ``python -m gearinspect``.

Qt is imported only here (lazily), so the domain and persistence layers can be
used and tested without a GUI. No AI, OCR or network is started.
"""

from __future__ import annotations

import argparse
import logging
import sys

from gearinspect import __version__
from gearinspect.localization import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, Translator

from .config import DataPaths, resolve_data_root
from .services import AnalysisService, create_context


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gearinspect", description="GearInspect AI (S1 foundation)")
    p.add_argument("--data-dir", help="data folder (default: per-user folder or GEARINSPECT_DATA_DIR)")
    p.add_argument("--lang", choices=SUPPORTED_LANGUAGES, default=DEFAULT_LANGUAGE)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--smoke-test", action="store_true",
                   help="build the main window, then exit immediately (installation check)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    paths = DataPaths(resolve_data_root(args.data_dir))
    context = create_context(paths)

    from PySide6.QtWidgets import QApplication

    from gearinspect.persistence.database import current_revision
    from gearinspect.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = MainWindow(
        Translator(args.lang),
        AnalysisService(context.repository, paths),
        data_dir=str(paths.root),
        schema_version=current_revision(context.engine) or "?",
    )
    window.show()
    if args.smoke_test:
        app.processEvents()
        window.close()
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="backslashreplace")  # non-ASCII paths on cp1252 consoles
        print(f"gearinspect {__version__}: smoke test OK (data dir: {paths.root})")
        context.engine.dispose()
        return 0
    code = app.exec()
    context.engine.dispose()
    return code
