"""Strict comparison of a FROZEN blind reader output with a reference CSV (Task 04D prep).

Developer tool, not part of the application. Written and committed BEFORE the
reference values were seen; the reader output it reads was recorded before as well
(``pair11_blind_results.json`` with its SHA-256). No OCR or reader code runs here.

    python tools/blind_compare.py --results <frozen json> --expected <reference csv> --out <dir outside repo>

Matching key, all of it required: parameter (per layout), source page, flank and
tooth number (rows without a tooth: flank / whole-gear values, never a per-tooth or
mean value). A value found in any other cell is never a match.

Row outcomes:
  MATCHED            the one observation of the key has the reference value
  VALUE_MISMATCH / SIGN_MISMATCH / UNIT_MISMATCH   it has another value (critical)
  FALSE_OK           value matches but the software verdict is OK where the reference
                     is NOK or has no limit (critical)
  FLANK_MISMATCH     PROVEN wrong flank (critical): no observation for this flank, THIS row's
                     value is on the other flank of the same parameter / page / tooth, and
                     that differs from the other flank's own reference value
  POSSIBLE_FLANK_MISMATCH  as above, but the other flank's own reference has the same value
                     (or none exists): a coincidence cannot be excluded (not critical, reported)
  MISSING_TOOTH_ID   this flank has a value of that parameter / page without a tooth number
                     (label not verified): nothing to attribute, not critical
  AMBIGUOUS_DUPLICATE  several observations share the key (e.g. tooth number not
                     verified on two columns): not attributable, not a success
  VALUE_WITHHELD     the observation exists but holds no value (CONFLICT / UNREADABLE ...)
  NOT_EXTRACTED      no observation for the key (incl. a tooth value without a verified
                     tooth number)
  UNMAPPED_PARAMETER no software parameter for the reference name
(The three flank categories replace the single flank rule of the pair-11 blind run,
whose pre-registered result is kept unchanged in docs/KLN_BLIND_RUN_PAIR11.md.)
Reference parameter names without a mapping are listed before the comparison
(``--fail-on-unsupported`` stops the run instead).
Repeated reference rows of one key (MdK "Ist" measurements) are paired with the
observations IN ORDER of their characteristic id (#1, #2, ...), never by value.

Observations are also classified after matching: USED, EXTRA_ON_REFERENCED_KEY (more
observations than reference rows for a key the reference covers), DUPLICATE_KEY (same
key as another observation) and UNREFERENCED (key not in the reference: not judged).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT / "src"))

import real_data_validation as rdv  # noqa: E402

CRITICAL = frozenset({"VALUE_MISMATCH", "SIGN_MISMATCH", "UNIT_MISMATCH", "FLANK_MISMATCH", "FALSE_OK"})
FLANK = {"L": "LEFT", "R": "RIGHT"}


def _key_of(obs: dict[str, Any]) -> tuple[Any, ...]:
    ev = obs["evidence"][0] if obs["evidence"] else {"page_index": None}
    return (obs["parameter_id"], ev["page_index"], obs["flank"], obs["tooth"],
            obs["scope"] if obs["tooth"] is None else "TOOTH")


def _value(obs: dict[str, Any]) -> Decimal | None:
    return Decimal(obs["value"]["value"]) if obs.get("value") else None


def _bound_match(row: rdv.ExpectedRow, bound: dict[str, Any] | None) -> bool | None:
    lo, hi = row.canonical(row.lower), row.canonical(row.upper)
    if lo is None and hi is None:
        return bound is None
    if bound is None:
        return False
    got_lo = Decimal(bound["lower"]["value"]) if bound.get("lower") else None
    got_hi = Decimal(bound["upper"]["value"]) if bound.get("upper") else None
    lo_ok = got_lo == lo or (got_lo is None and lo == 0 and bound["limit_type"] == "UPPER_ONLY")
    return lo_ok and got_hi == hi


def _candidates(row: rdv.ExpectedRow, observations: list[dict[str, Any]], param: str) -> list[dict[str, Any]]:
    tooth = int(row.tooth) if row.tooth else None
    out = []
    for o in observations:
        ev = o["evidence"][0] if o["evidence"] else None
        if o["parameter_id"] != param or ev is None or ev["page_index"] != row.page - 1:
            continue
        if tooth is not None and o["tooth"] != tooth:
            continue
        if tooth is None and o["scope"] in ("TOOTH", "MEAN"):
            continue
        out.append(o)
    return out


def _missing_or_flank(row: rdv.ExpectedRow, rows: list[rdv.ExpectedRow], observations: list[dict[str, Any]],
                      param: str, want_flank: str | None, want: Decimal | None,
                      cands: list[dict[str, Any]]) -> str:
    """Why there is no observation for this row's key (see the module docstring)."""
    if row.tooth and any(o["parameter_id"] == param and o["flank"] == want_flank and o["scope"] == "TOOTH"
                         and o["tooth"] is None and o["evidence"] and o["evidence"][0]["page_index"] == row.page - 1
                         for o in observations):
        return "MISSING_TOOTH_ID"
    holders = [o for o in cands if _value(o) == want]
    if not holders:
        return "NOT_EXTRACTED"
    for o in holders:
        own = [r for r in rows if r.parameter == row.parameter and r.page == row.page and r.tooth == row.tooth
               and FLANK.get(r.flank) == o["flank"]]
        if own and all(r.canonical(r.value) != want for r in own):
            return "FLANK_MISMATCH"
    return "POSSIBLE_FLANK_MISMATCH"


def compare_fixture(rows: list[rdv.ExpectedRow], fixture: dict[str, Any], layout: str | None) -> tuple[list[dict[str, Any]], Counter]:
    records = fixture["observations"]
    observations = [r["observation"] for r in records]
    evaluation = {r["observation"]["id"]: r["evaluation"] for r in records}
    pmap = rdv.PARAMETER_MAPS.get(layout, rdv.PARAMETER_MAP)
    used: set[str] = set()
    occurrence: Counter = Counter()
    ref_keys: set[tuple[Any, ...]] = set()
    out = []
    for row in rows:
        rec: dict[str, Any] = {"file": row.file, "page": row.page, "parameter": row.parameter, "flank": row.flank,
                               "tooth": row.tooth, "expected_status": row.status}
        param = pmap.get(row.parameter)
        if param is None:
            out.append({**rec, "outcome": "UNMAPPED_PARAMETER"})
            continue
        want_flank = FLANK.get(row.flank)
        cands = _candidates(row, observations, param)
        same = [o for o in cands if want_flank is None or o["flank"] == want_flank]
        tooth = int(row.tooth) if row.tooth else None
        ref_keys.add((param, row.page - 1, want_flank, tooth))
        key = (param, row.page, row.flank, row.tooth)
        index = occurrence[key]
        occurrence[key] += 1
        want = row.canonical(row.value)
        if not same:
            out.append({**rec, "outcome": _missing_or_flank(row, rows, observations, param, want_flank, want, cands)})
            continue
        if len(same) > 1:
            ids = [o.get("characteristic_id") for o in same]
            if all(ids) and len(set(ids)) == len(ids):  # declared repeated measurement: pair in order
                ordered = sorted(same, key=lambda o: o["characteristic_id"])
                if index >= len(ordered):
                    out.append({**rec, "outcome": "NOT_EXTRACTED"})
                    continue
                obs = ordered[index]
            else:
                out.append({**rec, "outcome": "AMBIGUOUS_DUPLICATE", "candidates": len(same)})
                continue
        else:
            obs = same[0]
        used.add(obs["id"])
        ev = evaluation.get(obs["id"]) or {}
        got = _value(obs)
        rec.update({"observation_seq": next(i for i, r in enumerate(records) if r["observation"]["id"] == obs["id"]),
                    "read_state": obs.get("read_state"), "software_value_mm": str(got) if got is not None else None,
                    "final_verdict": ev.get("verdict"), "nominal_verdict": ev.get("nominal_verdict"),
                    "limits_match": _bound_match(row, obs.get("report_bound"))})
        if got is None:
            outcome = "VALUE_WITHHELD"
        elif want is not None and got != want:
            outcome = ("SIGN_MISMATCH" if got == -want else
                       "UNIT_MISMATCH" if got in (want * 1000, want / 1000) else "VALUE_MISMATCH")
        elif ev.get("verdict") == "OK" and row.status in ("NOK", "NO_LIMIT"):
            outcome = "FALSE_OK"
        else:
            outcome = "MATCHED"
        out.append({**rec, "outcome": outcome})
    keys = Counter(_key_of(o) for o in observations)
    extra: Counter = Counter()
    for o in observations:
        if o["id"] in used:
            extra["USED"] += 1
            continue
        k = _key_of(o)
        if (k[0], k[1], k[2], k[3]) in ref_keys or (k[0], k[1], None, k[3]) in ref_keys:
            extra["EXTRA_ON_REFERENCED_KEY"] += 1
        elif keys[k] > 1:
            extra["DUPLICATE_KEY"] += 1
        else:
            extra["UNREFERENCED"] += 1
    return out, extra


def metrics(rows: list[dict[str, Any]]) -> dict[str, int]:
    c = Counter(r["outcome"] for r in rows)
    matched = [r for r in rows if r["outcome"] == "MATCHED"]
    nok = [r for r in rows if r["expected_status"] == "NOK"]
    return {
        "expected": len(rows), **{k: c[k] for k in ("MATCHED", "VALUE_MISMATCH", "SIGN_MISMATCH", "UNIT_MISMATCH",
                                                     "FLANK_MISMATCH", "POSSIBLE_FLANK_MISMATCH", "FALSE_OK",
                                                     "AMBIGUOUS_DUPLICATE", "VALUE_WITHHELD", "MISSING_TOOTH_ID",
                                                     "NOT_EXTRACTED", "UNMAPPED_PARAMETER")},
        "critical": sum(c[k] for k in CRITICAL),
        "limits_correct_of_matched": sum(1 for r in matched if r.get("limits_match")),
        "nominal_correct_of_matched": sum(1 for r in matched if (r.get("nominal_verdict") or "NO_LIMIT") ==
                                          (r["expected_status"] if r["expected_status"] != "NO_LIMIT" else "NO_LIMIT")),
        "ref_nok": len(nok),
        "nok_caught_nominal": sum(1 for r in nok if r.get("nominal_verdict") == "NOK" and r["outcome"] == "MATCHED"),
        "false_ok_final": sum(1 for r in rows if r.get("final_verdict") == "OK" and r["expected_status"] in ("NOK", "NO_LIMIT")),
        "false_ok_nominal": sum(1 for r in rows if r.get("nominal_verdict") == "OK" and r["expected_status"] in ("NOK", "NO_LIMIT")),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--expected", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fail-on-unsupported", action="store_true",
                    help="stop when the reference names a parameter that no mapping knows")
    args = ap.parse_args(argv)
    if REPO_ROOT in args.out.resolve().parents or args.out.resolve() == REPO_ROOT:
        ap.error("--out must be outside the repository (results hold real values)")
    frozen = json.loads(args.results.read_text(encoding="utf-8"))
    expected = rdv.load_expected(args.expected)
    unsupported = rdv.unsupported_names({r.parameter for r in expected})
    if unsupported:
        print(f"WARNING: reference parameter names without a mapping: {', '.join(unsupported)}", file=sys.stderr)
        if args.fail_on_unsupported:
            return 2
    report: dict[str, Any] = {"frozen_results": str(args.results), "parser_version": frozen.get("parser_version"),
                              "git_head": frozen.get("git_head"), "unsupported_reference_names": unsupported,
                              "fixtures": {}}
    all_rows: list[dict[str, Any]] = []
    for fx in frozen["fixtures"]:
        rows = [r for r in expected if Path(r.file).name == fx["file"]]
        params = {r["observation"]["parameter_id"] for r in fx["observations"]}
        layout = None if not params else "KLN-DIN3965-BEVEL-T2T" if any(p.startswith("B_") for p in params) \
            else "KLN-DIN3962-CYL"
        result, extra = compare_fixture(rows, fx, layout)
        all_rows += result
        report["fixtures"][fx["file"]] = {"metrics": metrics(result), "observations": dict(extra)}
    unknown = sorted({Path(r.file).name for r in expected} - {fx["file"] for fx in frozen["fixtures"]})
    report["reference_files_without_output"] = unknown
    report["total"] = metrics(all_rows)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "blind_comparison.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    with open(args.out / "blind_rows.csv", "w", newline="", encoding="utf-8") as fh:
        cols = ["file", "page", "parameter", "flank", "tooth", "expected_status", "outcome", "observation_seq",
                "read_state", "software_value_mm", "final_verdict", "nominal_verdict", "limits_match", "candidates"]
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_rows)
    print(json.dumps(report["total"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
