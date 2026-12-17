"""Measure local models on labelled SYNTHETIC examples (docs/AI_DESIGN.md "Model evaluation").

Usage (on the computer that runs Ollama; nothing is downloaded):

    python -m gearinspect.ai.evaluate --model qwen3:4b --vision-model qwen3-vl:8b --report eval.json

For each of the 12 synthetic example reports it records
* explanation: accepted / rejected by the validator (with the problems found)
  and latency;
* vision (optional): every value cell is cropped from the page image and read
  by the vision model; exact match, abstention and WRONG readings (the
  critical metric: a wrong reading must be caught as CONFLICT, never accepted)
  and latency.

The labels are the values the generator printed (ground truth known). This
is NOT a held-out test on real vendor reports - that needs authorized samples
and stays BLOCKED. Results are measurements on this machine only.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from gearinspect.localization import Translator

from . import explanation, vision
from .ollama import OllamaProvider
from .provider import AIError


def _analyze_examples(workdir: Path) -> list[tuple[str, Any, bytes]]:
    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import AnalysisService, create_context
    from gearinspect.synthetic.generator import example_files

    ctx = create_context(DataPaths(workdir / "data"))
    service = AnalysisService(ctx.repository, ctx.paths)
    runs = []
    for name, data in example_files().items():
        path = workdir / name
        path.write_bytes(data)
        out = service.analyze_pdf(path)
        if out.run is not None:
            runs.append((name, out.run, data))
    ctx.engine.dispose()
    return runs


def _stats(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"median_s": None, "max_s": None}
    return {"median_s": round(statistics.median(values), 3), "max_s": round(max(values), 3)}


def evaluate(endpoint: str, model: str, vision_model: str | None, language: str = "tr") -> dict[str, Any]:
    from gearinspect.parsers.pdf_text import render_page_png

    text_provider = OllamaProvider(endpoint, model)
    status = text_provider.health()
    report: dict[str, Any] = {
        "note": "SYNTHETIC labelled examples only; not a validation on real vendor reports.",
        "machine": {"platform": platform.platform(), "python": sys.version.split()[0],
                    "processor": platform.processor() or None},
        "runtime": {"provider": status.provider, "version": status.version, "endpoint": endpoint},
        "models": [asdict(m) for m in status.models if m.name in (model, vision_model)],
        "text_model": model, "vision_model": vision_model, "status": status.reason or "OK",
    }
    if not status.available:
        return report
    tr = Translator(language)
    with tempfile.TemporaryDirectory(prefix="gearinspect-eval-") as tmp:
        runs = _analyze_examples(Path(tmp))
    expl_rows, expl_times = [], []
    for name, run, _data in runs:
        started = time.monotonic()
        result = explanation.explain(run, tr, text_provider)
        expl_times.append(time.monotonic() - started)
        expl_rows.append({"example": name, "accepted": result.source != explanation.SOURCE_DETERMINISTIC,
                          "fallback_reason": result.fallback_reason})
    report["explanation"] = {
        "examples": len(expl_rows), "accepted": sum(r["accepted"] for r in expl_rows),
        "rejected": [r for r in expl_rows if not r["accepted"]], "latency": _stats(expl_times)}

    if vision_model:
        provider = OllamaProvider(endpoint, vision_model)
        counts = {"cells": 0, "exact": 0, "abstained": 0, "wrong": 0}
        wrong, times = [], []
        for name, run, data in runs:
            pages: dict[int, bytes] = {}
            for obs in run.observations:
                ev = next((e for e in obs.evidence if e.bbox is not None and e.original_text == obs.raw_value), None)
                if ev is None or not obs.raw_value:
                    continue
                if ev.page_index not in pages:
                    pages[ev.page_index] = render_page_png(data, ev.page_index, scale=4.0)
                crop = vision.crop_png(pages[ev.page_index], ev.bbox, scale=4.0)
                counts["cells"] += 1
                started = time.monotonic()
                try:
                    reading = vision.read_region(provider, crop, decimal_separator="." if "." in obs.raw_value
                                                 else ",", unit_hint=obs.raw_unit)
                except AIError as exc:
                    reading = None
                    wrong.append({"example": name, "cell": obs.raw_value, "error": exc.code})
                times.append(time.monotonic() - started)
                if reading is None:
                    counts["abstained"] += 1
                elif reading.raw_value == obs.raw_value:
                    counts["exact"] += 1
                else:
                    counts["wrong"] += 1
                    wrong.append({"example": name, "expected": obs.raw_value, "read": reading.raw_value})
        report["vision"] = {**counts, "wrong_readings": wrong[:50], "latency": _stats(times)}
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m gearinspect.ai.evaluate", description=__doc__.split("\n\n")[0])
    p.add_argument("--endpoint", default="http://127.0.0.1:11434")
    p.add_argument("--model", required=True, help="installed text model, e.g. qwen3:4b")
    p.add_argument("--vision-model", help="installed vision model (optional)")
    p.add_argument("--language", choices=("tr", "en"), default="tr")
    p.add_argument("--report", type=Path, help="write the JSON report to this file (never overwritten)")
    args = p.parse_args(argv)
    from gearinspect.app import offline_guard

    offline_guard.install()  # only localhost may be reached
    report = evaluate(args.endpoint, args.model, args.vision_model, args.language)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        with open(args.report, "x", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    return 0 if report["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
