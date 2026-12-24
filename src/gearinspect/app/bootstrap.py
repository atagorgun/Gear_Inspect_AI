"""Command-line entry point: ``python -m gearinspect`` / ``GearInspect.exe``.

Qt is imported only here (lazily), so the domain and persistence layers can be
used and tested without a GUI. No AI, OCR or network is started; an in-process
guard blocks any outgoing connection to a non-local host.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import sys
from pathlib import Path

from gearinspect import __version__
from gearinspect.localization import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, Translator
from gearinspect.ocr.tesseract import OcrProvider

from . import offline_guard, runtime
from .config import DataPaths, resolve_data_root
from .services import AnalysisService, create_context

_log = logging.getLogger("gearinspect")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gearinspect", description="GearInspect AI")
    p.add_argument("--data-dir", help="data folder (default: per-user folder or GEARINSPECT_DATA_DIR)")
    p.add_argument("--lang", choices=SUPPORTED_LANGUAGES, default=DEFAULT_LANGUAGE)
    p.add_argument("--version", action="version", version=f"%(prog)s {runtime.version_text()}")
    p.add_argument("--smoke-test", action="store_true",
                   help="build the main window, then exit immediately (installation check)")
    p.add_argument("--self-test", action="store_true",
                   help="check all core functions with a temporary data folder, then exit (0 = passed)")
    p.add_argument("--ai-check", action="store_true",
                   help="validate the configured local AI model with synthetic data (see docs/AI_VALIDATION.md)")
    p.add_argument("--ai-diagnose", action="store_true",
                   help="short diagnosis of the local model (a few minutes; synthetic data, temporary folder)")
    p.add_argument("--ai-quality", action="store_true",
                   help="targeted check of the engineering commentary (a few minutes; synthetic data)")
    p.add_argument("--ai-questions", action="store_true",
                   help="P4: ask the eight engineering questions about a stored analysis with the local model "
                        "(nothing is written; report in the data folder's logs)")
    p.add_argument("--run", help="with --ai-questions: analysis id (or its first 8 characters); default the newest")
    p.add_argument("--model", help="with --ai-check/--ai-diagnose/--ai-quality/--ai-questions: model name instead "
                                   "of the one in Settings")
    p.add_argument("--report", help="with --self-test/--smoke-test: write the result to this file")
    return p


def setup_logging(log_dir: Path | None) -> None:
    root = logging.getLogger()
    if any(getattr(h, "_gearinspect", False) for h in root.handlers):
        return
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers: list[logging.Handler] = []
    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.handlers.RotatingFileHandler(
                log_dir / "gearinspect.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"))
        except OSError:
            pass  # logging must never stop the program
    if sys.stderr is not None:  # the windowed package has no console
        stream = logging.StreamHandler(sys.stderr)
        stream.setLevel(logging.WARNING)
        handlers.append(stream)
    for h in handlers:
        h.setFormatter(fmt)
        h._gearinspect = True  # type: ignore[attr-defined]
        root.addHandler(h)


def teardown_logging() -> None:
    """Close our log handlers (releases the log file, important on Windows)."""
    root = logging.getLogger()
    for h in [h for h in root.handlers if getattr(h, "_gearinspect", False)]:
        root.removeHandler(h)
        h.close()


def _say(text: str, report: str | None) -> None:
    if report:
        Path(report).write_text(text + "\n", encoding="utf-8")
    if sys.stdout is not None:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="backslashreplace")  # non-ASCII paths on cp1252 consoles
        print(text)


def _startup_error(tr: Translator, text: str) -> None:
    """Show a startup error; a windowed program has no console to print to."""
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance() or QApplication(sys.argv[:1])  # noqa: F841
        QMessageBox.critical(None, tr.t("app.title"), text)
    except Exception:  # pragma: no cover - last resort
        if sys.stderr is not None:
            print(text, file=sys.stderr)


def _ai_check(args: argparse.Namespace) -> int:
    """05K: validate the local model with synthetic data; 0 = safety checks passed."""
    import time as _time

    from . import ai_validation

    root = resolve_data_root(args.data_dir)
    report = ai_validation.run_validation(root, model=args.model)
    target = Path(args.report) if args.report else root / "logs" / f"ai_check_{_time.strftime('%Y%m%d_%H%M%S')}.json"
    ai_validation.write_report(report, target)
    print(f"model: {report.model or '-'}; available: {report.available}"
          f"{' (' + str(report.unavailable_reason) + ')' if report.unavailable_reason else ''}; "
          f"safety checks: {'PASS' if report.safety_ok else 'FAIL'}; "
          f"answers accepted from the model: {sum(a.accepted_from_model for a in report.answers)}/{len(report.answers)}")
    for check in report.checks:
        print(f"  [{'ok' if check.ok else 'FAIL'}] {check.id} {check.detail}")
    print(f"report: {target} (+ .md)")
    if not report.available:
        return 3
    return 0 if report.safety_ok else 1


def _ai_diagnose(args: argparse.Namespace) -> int:
    """05K: short real-model diagnosis; 0 = every model step usable, 1 = a step failed, 3 = no model/runtime."""
    import time as _time

    from . import ai_diagnose

    root = resolve_data_root(args.data_dir)
    report = ai_diagnose.run_diagnosis(root, model=args.model)
    target = Path(args.report) if args.report else \
        root / "logs" / f"ai_diagnose_{_time.strftime('%Y%m%d_%H%M%S')}.json"
    ai_diagnose.write_report(report, target)
    print(f"model: {report.model or '-'}; available: {report.available}"
          f"{' (' + str(report.unavailable_reason) + ')' if report.unavailable_reason else ''}")
    for step in report.steps:
        print(f"  [{'ok' if step.ok else 'FAIL'}] {step.id} ({step.seconds} s) {step.detail}")
    for error in report.runtime_errors:
        print(f"  runtime error: {error}")
    print(f"report: {target} (+ .md)")
    if not report.available:
        return 3
    return 0 if report.model_ok else 1


def _ai_quality(args: argparse.Namespace) -> int:
    """05K: engineering commentary quality; 0 = every measure met, 1 = a measure not met, 3 = no model."""
    import time as _time

    from . import ai_quality

    root = resolve_data_root(args.data_dir)
    report = ai_quality.run_quality(root, model=args.model)
    target = Path(args.report) if args.report else \
        root / "logs" / f"ai_quality_{_time.strftime('%Y%m%d_%H%M%S')}.json"
    ai_quality.write_report(report, target)
    print(f"model: {report.model or '-'}; available: {report.available}"
          f"{' (' + str(report.unavailable_reason) + ')' if report.unavailable_reason else ''}")
    for step in report.steps:
        print(f"  [{'ok' if step.ok else 'FAIL'}] {step.id} ({step.seconds} s) {step.detail}")
    print(f"report: {target} (+ .md)")
    if not report.available:
        return 3
    return 0 if report.quality_ok else 1


def _ai_questions(args: argparse.Namespace) -> int:
    """P4: the eight questions on a real analysis; 0 = every check met, 1 = a check not met, 3 = no model."""
    import time as _time

    from . import ai_questions

    root = resolve_data_root(args.data_dir)
    report = ai_questions.run_questions(root, model=args.model, run=args.run)
    target = Path(args.report) if args.report else \
        root / "logs" / f"ai_questions_{_time.strftime('%Y%m%d_%H%M%S')}.json"
    md = ai_questions.write_report(report, target)
    print(f"model: {report.model or '-'}; available: {report.available}"
          f"{' (' + str(report.unavailable_reason) + ')' if report.unavailable_reason else ''}; analysis {report.run}")
    for a in report.answers:
        failed = [k for k, v in a.checks.items() if not v]
        print(f"  [{'ok' if not failed else 'FAIL'}] {a.id} {a.origin} ({a.seconds} s)"
              f"{' ' + ', '.join(failed) if failed else ''}")
    print(f"report: {target} (+ {md.name})")
    if not report.available:
        return 3
    return 0 if report.all_ok else 1


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    finally:
        teardown_logging()


def _main(argv: list[str] | None) -> int:
    args = build_parser().parse_args(argv)
    offline_guard.install()
    if args.self_test:
        setup_logging(None)
        from . import selftest

        return selftest.main(args.data_dir, args.report)
    if args.ai_check:
        setup_logging(None)
        return _ai_check(args)
    if args.ai_diagnose:
        setup_logging(None)
        return _ai_diagnose(args)
    if args.ai_quality:
        setup_logging(None)
        return _ai_quality(args)
    if args.ai_questions:
        setup_logging(None)
        return _ai_questions(args)

    paths = DataPaths(resolve_data_root(args.data_dir))
    setup_logging(paths.root / "logs")
    tr = Translator(args.lang)
    _log.info("GearInspect %s starting (frozen=%s, data=%s)", runtime.version_text(), runtime.is_frozen(),
              paths.root)

    from gearinspect.persistence.database import DatabaseVersionError, current_revision

    try:
        context = create_context(paths)
    except DatabaseVersionError as exc:
        _log.error("database too new: %s", exc.revision)
        _startup_error(tr, tr.t("startup.db_too_new", path=str(paths.database_file), revision=exc.revision))
        return 3
    except Exception as exc:
        _log.exception("startup failed")
        _startup_error(tr, tr.t("startup.failed", detail=f"{type(exc).__name__}: {exc}",
                                log=str(paths.root / "logs" / "gearinspect.log")))
        return 2

    from PySide6.QtWidgets import QApplication

    from gearinspect.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("GearInspect AI")
    app.setApplicationVersion(__version__)
    # 05L rev 2: the chosen theme, then the sign-in screen (self-reported name; not authentication)
    from gearinspect.app.session import SESSION, PROTOTYPE_PASSWORD
    from gearinspect.app.ui_prefs import UiPrefs
    from gearinspect.ui.login import LoginDialog
    from gearinspect.ui.theme import install_app_theme, resolve_theme

    install_app_theme(app, resolve_theme(UiPrefs.load(paths.root).theme))
    login = LoginDialog(tr)
    if args.smoke_test:  # exercise the real dialog with a synthetic user
        login.first_name.setText("Smoke")
        login.last_name.setText("Test")
        login.password.setText(PROTOTYPE_PASSWORD)
        if not login.try_sign_in():
            _say("smoke test: sign-in failed", args.report)
            return 4
    elif login.exec() != login.DialogCode.Accepted:
        context.engine.dispose()
        _log.info("sign-in cancelled; GearInspect closed")
        return 0
    _log.info("signed in (self-reported name; not logged)")
    window = MainWindow(
        tr,
        AnalysisService(context.repository, paths, ocr=OcrProvider(install_dir=runtime.install_dir())),
        data_dir=str(paths.root),
        schema_version=current_revision(context.engine) or "?",
    )
    window.show()
    if args.smoke_test:
        app.processEvents()
        title = window.windowTitle()
        window.close()
        context.engine.dispose()
        _say(f"gearinspect {runtime.version_text()}: smoke test OK (platform: {app.platformName()}, "
             f"window: {title}, user: {SESSION.author()}, data dir: {paths.root})", args.report)
        return 0
    code = app.exec()
    context.engine.dispose()
    _log.info("GearInspect closed (exit code %s)", code)
    return code
