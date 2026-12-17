"""Offline OCR with the Tesseract command-line program (Apache-2.0).

Tesseract is an external program, not a Python dependency. It is looked up in
this order (first hit wins), so a later Windows package can ship it next to
GearInspect.exe without any user installation:

1. ``GEARINSPECT_TESSERACT`` environment variable (full path to the program);
2. bundled copy ``<install folder>/ocr/tesseract/tesseract(.exe)`` with its
   language data in ``<...>/tessdata``;
3. Windows default install folder ``%ProgramFiles%\\Tesseract-OCR``;
4. ``tesseract`` on PATH.

Safety: fixed argument list (no shell, nothing taken from document text),
image passed through a private temporary folder, bounded run time, the
process is killed on cancel/timeout, no console window on Windows. Tesseract
makes no network connections; model files are never downloaded.

OCR output is *candidate* data only. Confidence never verifies a value
(docs/DOCUMENT_PARSING.md, fallback 2).
"""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path

ENV_VAR = "GEARINSPECT_TESSERACT"
REQUIRED_LANGUAGES = ("eng", "deu", "tur")
DEFAULT_DPI = 300  # measured best for 200-300 dpi scans (docs/PROGRESS.md S3)
DEFAULT_PSM = 6  # one uniform block of text: table rows come out as lines
PAGE_TIMEOUT_S = 180.0
_PROGRAM = "tesseract.exe" if sys.platform == "win32" else "tesseract"


class OcrError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


class OcrCancelled(Exception):
    pass


@dataclass(frozen=True, slots=True)
class OcrWord:
    text: str
    left: int  # pixels in the rendered image
    top: int
    width: int
    height: int
    confidence: Decimal  # 0..1 (Tesseract reports 0..100)
    line_key: tuple[int, int, int]  # (block, paragraph, line) from Tesseract


@dataclass(frozen=True, slots=True)
class OcrPage:
    words: tuple[OcrWord, ...]
    tsv: str  # Tesseract's original output, stored unchanged
    dpi: int

    @property
    def mean_confidence(self) -> Decimal | None:
        if not self.words:
            return None
        total = sum((w.confidence for w in self.words), Decimal(0))
        return (total / len(self.words)).quantize(Decimal("0.001"))


@dataclass(frozen=True, slots=True)
class OcrSettings:
    languages: tuple[str, ...] = REQUIRED_LANGUAGES
    dpi: int = DEFAULT_DPI
    psm: int = DEFAULT_PSM

    @property
    def language_arg(self) -> str:
        return "+".join(self.languages)


@dataclass(frozen=True, slots=True)
class OcrStatus:
    """Whether OCR can run; ``reason`` is a stable code when it cannot."""

    available: bool
    program: Path | None = None
    version: str | None = None
    languages: tuple[str, ...] = ()
    missing_languages: tuple[str, ...] = ()
    source: str | None = None  # user, env, bundled, program_files, path
    reason: str | None = None
    tessdata: Path | None = None
    configured_unusable: str | None = None  # the user-selected program could not be used (reason code)


@dataclass(frozen=True, slots=True)
class _Candidate:
    program: Path
    source: str
    tessdata: Path | None = None


def _candidates(install_dir: Path | None, configured: Path | None = None) -> list[_Candidate]:
    found: list[_Candidate] = []
    if configured is not None:
        # Chosen in Settings: tried first; automatic discovery stays as the fallback.
        tessdata = configured.parent / "tessdata"
        found.append(_Candidate(configured, "user", tessdata if tessdata.is_dir() else None))
    env = os.environ.get(ENV_VAR)
    if env:
        found.append(_Candidate(Path(env), "env"))
    if install_dir is not None:
        bundled = install_dir / "ocr" / "tesseract"
        found.append(_Candidate(bundled / _PROGRAM, "bundled", bundled / "tessdata"))
    if sys.platform == "win32":
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                sub = Path(base) / ("Programs" if var == "LOCALAPPDATA" else "") / "Tesseract-OCR"
                found.append(_Candidate(sub / _PROGRAM, "program_files"))
    which = shutil.which("tesseract")
    if which:
        found.append(_Candidate(Path(which), "path"))
    return found


def _kill(proc: subprocess.Popen[bytes]) -> None:
    """Stop the program (and on POSIX its process group, e.g. a wrapper script's children)."""
    if sys.platform != "win32":
        import signal

        try:
            os.killpg(proc.pid, signal.SIGKILL)
            return
        except OSError:
            pass
    proc.kill()


def _creationflags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


class TesseractEngine:
    name = "tesseract"

    def __init__(self, program: Path, *, tessdata: Path | None = None, source: str = "path") -> None:
        self.program = Path(program)
        self.tessdata = tessdata if tessdata is not None and tessdata.is_dir() else None
        self.source = source

    # -- process helpers --------------------------------------------------------
    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["OMP_THREAD_LIMIT"] = env.get("OMP_THREAD_LIMIT", "2")  # keep the PC responsive
        if self.tessdata is not None:
            env["TESSDATA_PREFIX"] = str(self.tessdata)
        return env

    def _run(self, args: list[str], *, timeout: float, cancel: Callable[[], bool] | None = None) -> str:
        cancel = cancel or (lambda: False)
        try:
            proc = subprocess.Popen(  # noqa: S603 - fixed program and arguments, no shell
                [str(self.program), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL, env=self._env(), creationflags=_creationflags(),
                start_new_session=sys.platform != "win32")
        except OSError as exc:
            raise OcrError("OCR_ENGINE_NOT_STARTED", type(exc).__name__) from exc
        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    out, err = proc.communicate(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    if cancel():
                        raise OcrCancelled from None
                    if time.monotonic() > deadline:
                        raise OcrError("OCR_TIMEOUT", f"{timeout:.0f} s") from None
        finally:
            if proc.poll() is None:
                _kill(proc)
                try:  # bounded: a stray child process must not hang the job
                    proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        if proc.returncode != 0:
            message = err.decode("utf-8", "replace").strip().splitlines()
            raise OcrError("OCR_ENGINE_FAILED", message[-1] if message else f"exit {proc.returncode}")
        return out.decode("utf-8", "replace")

    # -- information ---------------------------------------------------------------
    def version(self) -> str:
        text = self._run(["--version"], timeout=30)
        first = text.strip().splitlines()[0] if text.strip() else ""
        return first.removeprefix("tesseract ").strip() or "unknown"

    def languages(self) -> tuple[str, ...]:
        text = self._run(["--list-langs"], timeout=30)
        return tuple(sorted(line.strip() for line in text.splitlines()[1:] if line.strip()))

    # -- recognition ---------------------------------------------------------------
    def recognize(self, png: bytes, settings: OcrSettings, *, cancel: Callable[[], bool] | None = None,
                  timeout: float = PAGE_TIMEOUT_S) -> OcrPage:
        with tempfile.TemporaryDirectory(prefix="gearinspect-ocr-") as tmp:
            image = Path(tmp) / "page.png"
            image.write_bytes(png)
            tsv = self._run([str(image), "stdout", "-l", settings.language_arg, "--psm", str(settings.psm),
                             "--dpi", str(settings.dpi), "tsv"], timeout=timeout, cancel=cancel)
        return OcrPage(parse_tsv(tsv), tsv, settings.dpi)


BATCH_TIMEOUT_S = 300.0
_WHITELIST_SAFE = frozenset("0123456789.,+-/±LRlr ")


def _batch_args(listfile: Path, languages: str, psm: int, dpi: int, whitelist: str | None) -> list[str]:
    args = [str(listfile), "stdout", "-l", languages, "--psm", str(psm), "--dpi", str(dpi)]
    if whitelist is not None:
        if not set(whitelist) <= _WHITELIST_SAFE:  # fixed character sets only, never document text
            raise ValueError("unsupported whitelist characters")
        args += ["-c", f"tessedit_char_whitelist={whitelist.replace(' ', '')}"]
    return args + ["tsv"]


def recognize_batch(engine: TesseractEngine, pngs: list[bytes], *, languages: str, psm: int, dpi: int,
                    whitelist: str | None = None, cancel: Callable[[], bool] | None = None,
                    timeout: float = BATCH_TIMEOUT_S) -> list[OcrPage]:
    """OCR many small images (table cells) in ONE Tesseract process; one OcrPage per image, in order."""
    if not pngs:
        return []
    with tempfile.TemporaryDirectory(prefix="gearinspect-cells-") as tmp:
        names = []
        for i, png in enumerate(pngs):
            path = Path(tmp) / f"c{i:05d}.png"
            path.write_bytes(png)
            names.append(str(path))
        listfile = Path(tmp) / "cells.txt"
        listfile.write_text("\n".join(names) + "\n", encoding="utf-8")
        tsv = engine._run(_batch_args(listfile, languages, psm, dpi, whitelist), timeout=timeout,
                          cancel=cancel)
    return split_batch_tsv(tsv, len(pngs), dpi)


def split_batch_tsv(tsv: str, count: int, dpi: int) -> list[OcrPage]:
    """Split multi-image TSV output by its page_num column (1-based, one page per image)."""
    lines = tsv.splitlines()
    header, rows = (lines[0], lines[1:]) if lines else ("", [])
    per_page: dict[int, list[str]] = {}
    for row in rows:
        parts = row.split("\t")
        try:
            page = int(parts[1])
        except (IndexError, ValueError):
            continue
        per_page.setdefault(page, []).append(row)
    out = []
    for n in range(1, count + 1):
        text = "\n".join([header, *per_page.get(n, [])]) + "\n"
        out.append(OcrPage(parse_tsv(text), text, dpi))
    return out


def parse_tsv(tsv: str) -> tuple[OcrWord, ...]:
    """Words (level 5) from Tesseract TSV output; empty and negative-confidence rows skipped."""
    words: list[OcrWord] = []
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        try:
            if row.get("level") != "5":
                continue
            text = (row.get("text") or "").strip()
            conf = Decimal(row["conf"])
            if not text or conf < 0:
                continue
            words.append(OcrWord(
                text=text, left=int(row["left"]), top=int(row["top"]), width=int(row["width"]),
                height=int(row["height"]),
                confidence=min(max(conf / 100, Decimal(0)), Decimal(1)).quantize(Decimal("0.0001")),
                line_key=(int(row["block_num"]), int(row["par_num"]), int(row["line_num"])),
            ))
        except (KeyError, ValueError, ArithmeticError, TypeError):
            continue  # malformed row: never guessed
    return tuple(words)


@dataclass
class OcrProvider:
    """Lazy discovery and a cached status; the engine is only started on demand."""

    install_dir: Path | None = None
    settings: OcrSettings = field(default_factory=OcrSettings)
    configured_program: Path | None = None  # user-selected tesseract(.exe); None = automatic
    _status: OcrStatus | None = None
    _engine: TesseractEngine | None = None

    def status(self, refresh: bool = False) -> OcrStatus:
        if self._status is None or refresh:
            self._status, self._engine = self._discover()
        return self._status

    def engine(self) -> TesseractEngine | None:
        return self._engine if self.status().available else None

    def set_configured_program(self, program: Path | None) -> None:
        """Try ``program`` first from now on (None: automatic discovery only)."""
        self.configured_program = Path(program) if program is not None else None
        self._status, self._engine = None, None

    def _discover(self) -> tuple[OcrStatus, TesseractEngine | None]:
        problem: list[str] = []
        status, engine = self._discover_candidates(problem)
        if self.configured_program is not None and status.source != "user":
            status = replace(status, configured_unusable=problem[0] if problem else "OCR_ENGINE_NOT_FOUND")
        return status, engine

    def _discover_candidates(self, problem: list[str]) -> tuple[OcrStatus, TesseractEngine | None]:
        last: OcrStatus = OcrStatus(False, reason="OCR_ENGINE_NOT_FOUND")
        for cand in _candidates(self.install_dir, self.configured_program):
            if not cand.program.is_file():
                if cand.source == "user":
                    problem.append("OCR_CONFIGURED_PROGRAM_NOT_FOUND")
                continue
            engine = TesseractEngine(cand.program, tessdata=cand.tessdata, source=cand.source)
            try:
                version, langs = engine.version(), engine.languages()
            except OcrError as exc:
                last = OcrStatus(False, program=cand.program, source=cand.source, reason=exc.code)
                if cand.source == "user":
                    problem.append(exc.code)
                continue
            missing = tuple(lang for lang in self.settings.languages if lang not in langs)
            if missing and cand.source == "user":
                problem.append("OCR_LANGUAGE_MISSING")
            status = OcrStatus(not missing, cand.program, version, langs, missing, cand.source,
                               None if not missing else "OCR_LANGUAGE_MISSING", engine.tessdata)
            if not missing:
                return status, engine
            last = status
        return last, None
