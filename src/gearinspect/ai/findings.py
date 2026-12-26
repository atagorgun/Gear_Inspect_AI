"""The engineering findings of one analysis, written by the program from the stored records.

A local model's own sentences about stored data cannot be checked reliably (build 76: invented tooth
numbers, a program verdict given to the device, "values without a tooth number cannot be compared").
So for a question about one analysis the model writes nothing: the program builds the sentences here
from the tolerance analysis (:mod:`gearinspect.app.tolerance_analysis`), and the model only selects,
by id, which of them matter for the question. No value, tooth, flank, verdict or count can come from
the model.

Nothing here names a cause, a defect or an acceptance rule: comparisons of the program's own numbers
(profile and helix, left and right flank, deviation types), the priority order, and what is missing.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Any

from gearinspect.domain import notation
from gearinspect.localization import Translator

from . import focus as fc

MAX_SHOWN = 8  # findings shown in one answer
MAX_NAMED = 3  # measurements or parameters named in one sentence


@dataclass(frozen=True, slots=True)
class Finding:
    id: str
    text: str
    topics: frozenset[str]  # the question focuses it answers
    core: bool  # shown for its focuses whether or not the model selects it


def symbol(parameter: str) -> str:
    return notation.view(parameter).symbol


def _flank_word(tr: Translator, flank: str | None) -> str:
    return tr.t(f"finding.flank.{flank}") if flank in ("LEFT", "RIGHT") else tr.t("finding.flank.none")


def where(row: dict[str, Any], tr: Translator) -> str:
    """"Fα sol yanak diş 14"; an unknown tooth is said to be unknown, never left as a dash."""
    tooth = (tr.t("finding.tooth", tooth=row["tooth"]) if row.get("tooth") is not None
             else tr.t("finding.tooth_unknown"))
    return tr.t("finding.where", symbol=symbol(row["parameter"]), flank=_flank_word(tr, row.get("flank")), tooth=tooth)


def _listed(rows: list[dict[str, Any]], tr: Translator) -> str:
    return "; ".join(f"{where(r, tr)} ({fc.pct(r['limit_used_percent'], tr)})" for r in rows[:MAX_NAMED])


def _groups(tol: dict[str, Any], tr: Translator) -> list[Finding]:
    by = {g["group"]: g for g in tol.get("by_group", []) if g.get("max_limit_used_percent") is not None}
    profile, helix = by.get("PROFILE"), by.get("HELIX")
    if not profile or not helix:
        return []
    p, h = profile["max_limit_used_percent"], helix["max_limit_used_percent"]
    key = "equal" if p == h else ("profile" if p > h else "helix")
    text = tr.t(f"finding.groups.{key}", profile_max=p, profile_mean=profile["mean_limit_used_percent"],
                helix_max=h, helix_mean=helix["mean_limit_used_percent"], profile_count=profile["measurements"],
                helix_count=helix["measurements"])
    return [Finding("groups", text, frozenset({fc.GROUP, fc.INTERPRET, fc.PRODUCTION}), True)]


def _parameters(tol: dict[str, Any], tr: Translator) -> list[Finding]:
    stats = sorted((s for s in tol.get("by_parameter", []) if s.get("max_limit_used_percent") is not None),
                   key=lambda s: -s["max_limit_used_percent"])
    out = []
    if len(stats) > 1:
        items = ", ".join(f"{symbol(s['parameter'])} {fc.pct(s['max_limit_used_percent'], tr)}" for s in stats[:MAX_NAMED])
        out.append(Finding("priority", tr.t("finding.priority", items=items),
                           frozenset({fc.PARAM, fc.INTERPRET, fc.WHY, fc.CHECKS, fc.CAUSES, fc.VERIFY}), True))
    for group in ("PROFILE", "HELIX"):
        mine = [s for s in stats if notation.view(s["parameter"]).group.value == group]
        if len(mine) > 1:
            rest = ", ".join(f"{symbol(s['parameter'])} {fc.pct(s['max_limit_used_percent'], tr)}" for s in mine[1:MAX_NAMED])
            text = tr.t("finding.dominant", group=tr.t(f"param.group.{group}"), symbol=symbol(mine[0]["parameter"]),
                        max=mine[0]["max_limit_used_percent"], rest=rest)
            out.append(Finding(f"dominant_{group.lower()}", text,
                               frozenset({fc.GROUP, fc.PARAM, fc.INTERPRET}), group == "PROFILE" or group == "HELIX"))
    return out


def _flanks(tol: dict[str, Any], tr: Translator) -> list[Finding]:
    pairs = [f for f in tol.get("flanks", []) if f.get("left_max_limit_used_percent") is not None
             and f.get("right_max_limit_used_percent") is not None]
    if not pairs:
        return []
    left = [symbol(f["parameter"]) for f in pairs
            if f["left_max_limit_used_percent"] > f["right_max_limit_used_percent"]]
    right = [symbol(f["parameter"]) for f in pairs
             if f["right_max_limit_used_percent"] > f["left_max_limit_used_percent"]]
    none = tr.t("finding.none")
    out = [Finding("flank_sides", tr.t("finding.flank_sides", left=", ".join(left) or none,
                                       right=", ".join(right) or none),
                   frozenset({fc.FLANK, fc.INTERPRET, fc.PRODUCTION}), True)]
    gap = max(pairs, key=lambda f: abs(f["left_max_limit_used_percent"] - f["right_max_limit_used_percent"]))
    if gap["left_max_limit_used_percent"] != gap["right_max_limit_used_percent"]:
        out.append(Finding("flank_gap", tr.t("finding.flank_gap", symbol=symbol(gap["parameter"]),
                                             left=gap["left_max_limit_used_percent"],
                                             right=gap["right_max_limit_used_percent"],
                                             left_count=gap["left_measurements"],
                                             right_count=gap["right_measurements"]),
                           frozenset({fc.FLANK, fc.INTERPRET}), True))
    return out


def _ranking(tol: dict[str, Any], count: int, tr: Translator) -> list[Finding]:
    ranking = [r for r in tol.get("ranking", []) if r.get("limit_used_percent") is not None]
    if not ranking:
        return []
    top = ranking[0]
    state = "" if top.get("verified") else " " + tr.t("finding.unverified_value")
    key = "finding.top.outside" if top.get("excess") else "finding.top.within"
    out = [Finding("top", tr.t(key, where=where(top, tr), value=top["value"], limits=top["limits"],
                               percent=top["limit_used_percent"],
                               distance=top.get("excess") or top.get("remaining") or "—") + state,
                   frozenset({fc.OUTSIDE, fc.PARAM, fc.INTERPRET, fc.WHY, fc.CHECKS, fc.VERIFY}), False)]
    head = ranking[:count]
    if len(head) > 1:
        flanks = Counter(r.get("flank") for r in head)
        groups = Counter(notation.view(r["parameter"]).group.value for r in head)
        out.append(Finding("concentration", tr.t(
            "finding.concentration", count=len(head), left=flanks["LEFT"], right=flanks["RIGHT"],
            profile=groups["PROFILE"], helix=groups["HELIX"]), frozenset({fc.NEAR, fc.INTERPRET}), True))
    known = [r for r in ranking if r.get("tooth") is not None]
    if known:
        best = known[0]
        out.append(Finding("tooth", tr.t("finding.tooth_top", tooth=best["tooth"], percent=best["limit_used_percent"],
                                         where=symbol(best["parameter"]),
                                         flank=_flank_word(tr, best.get("flank")), count=len(known)),
                           frozenset({fc.INTERPRET, fc.TOOTH}), False))
    return out


def _number(text: Any) -> Decimal | None:
    try:
        return Decimal(str(text).split()[0])
    except (InvalidOperation, IndexError):
        return None


MIN_TEETH = 3  # fewer teeth say nothing about a pattern
_SIGNED = ("FH_ALPHA", "FH_BETA", "G_FH_ALPHA")


def _teeth(tol: dict[str, Any], tr: Translator) -> list[Finding]:
    """Does a deviation repeat on every measured tooth, or does it differ? Said as an observation with what it
    may mean; the sign and the range are read from the records and no threshold is used."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in tol.get("ranking", []):
        if r.get("tooth") is not None and r.get("flank") in ("LEFT", "RIGHT"):
            groups.setdefault((r["parameter"], r["flank"]), []).append(r)
    out: list[Finding] = []
    topics = frozenset({fc.TOOTH, fc.INTERPRET, fc.PRODUCTION})
    same, mixed = [], []
    for (parameter, flank), rows in groups.items():
        if parameter not in _SIGNED or len({r["tooth"] for r in rows}) < MIN_TEETH:
            continue
        values = [v for r in rows if (v := _number(r.get("value"))) is not None]
        name = f"{symbol(parameter)} {_flank_word(tr, flank)}"
        if len(values) == len(rows) and (all(v > 0 for v in values) or all(v < 0 for v in values)):
            same.append(f"{name} ({'+' if values[0] > 0 else '−'})")
        elif any(v > 0 for v in values) and any(v < 0 for v in values):
            mixed.append(name)
    if same:
        out.append(Finding("same_direction", tr.t("finding.same_direction", items=", ".join(same)), topics, True))
    if mixed:
        out.append(Finding("mixed_direction", tr.t("finding.mixed_direction", items=", ".join(mixed)), topics, True))
    spread = [(max(p) - min(p), parameter, flank, rows) for (parameter, flank), rows in groups.items()
              if len({r["tooth"] for r in rows}) >= MIN_TEETH
              and len(p := [r["limit_used_percent"] for r in rows if r.get("limit_used_percent") is not None]) >= MIN_TEETH]
    if spread:
        gap, parameter, flank, rows = max(spread, key=lambda x: x[0])
        if gap:
            used = sorted((r for r in rows if r.get("limit_used_percent") is not None),
                          key=lambda r: r["limit_used_percent"])
            out.append(Finding("tooth_spread", tr.t(
                "finding.tooth_spread", symbol=symbol(parameter), flank=_flank_word(tr, flank),
                low=used[0]["limit_used_percent"], low_tooth=used[0]["tooth"], high=used[-1]["limit_used_percent"],
                high_tooth=used[-1]["tooth"]), topics, True))
    return out


def _distribution(tol: dict[str, Any], tr: Translator) -> list[Finding]:
    used = [r["limit_used_percent"] for r in tol.get("ranking", []) if r.get("limit_used_percent") is not None]
    if len(used) < 5:
        return []
    text = tr.t("finding.distribution", total=len(used), low=sum(1 for u in used if u <= 50),
                middle=sum(1 for u in used if 50 < u <= 80), high=sum(1 for u in used if 80 < u <= 100),
                over=sum(1 for u in used if u > 100))
    return [Finding("distribution", text, frozenset({fc.INTERPRET, fc.NEAR}), False)]


def _drawing(summary: dict[str, Any], tr: Translator) -> list[Finding]:
    """The report's limits and the drawing lead to different results: always said, never resolved here."""
    run = summary.get("run") or {}
    drawing, program = run.get("drawing_verdict"), run.get("program_verdict")
    if not drawing or not program or drawing == program or not tr.has(f"verdict.{drawing}"):
        return []
    return [Finding("drawing_differs", tr.t("finding.drawing_differs", program=tr.t(f"verdict.{program}"),
                                            drawing=tr.t(f"verdict.{drawing}")),
                    frozenset({fc.INTERPRET, fc.WHY}), True)]


def findings(summary: dict[str, Any], count: int, tr: Translator) -> list[Finding]:
    """Every finding the stored data of one analysis supports."""
    tol = summary.get("tolerance") or {}
    if not tol:
        return []
    return [*_drawing(summary, tr), *_groups(tol, tr), *_parameters(tol, tr), *_flanks(tol, tr),
            *_teeth(tol, tr), *_ranking(tol, count, tr), *_distribution(tol, tr)]


def relevant(items: list[Finding], focus: set[str]) -> list[Finding]:
    """The findings a question can use: all of them for an interpretation or an unclear question, and also
    for a question (why, causes, what to verify) that no finding answers on its own."""
    mine = [f for f in items if f.topics & focus] if focus and fc.INTERPRET not in focus else []
    if fc.TOOTH in focus:  # the table names the teeth; only what else is known about them belongs here
        return [replace(f, core=True) for f in mine]
    return mine or [f for f in items if fc.INTERPRET in f.topics]


def chosen(items: list[Finding], selected: list[str]) -> list[Finding]:
    """The model's selection (in its order) followed by the core findings it left out."""
    by_id = {f.id: f for f in items}
    out = [by_id[i] for i in dict.fromkeys(selected) if i in by_id]
    core = [f for f in items if f.core and f not in out]
    room = max(0, MAX_SHOWN - len(core))
    return (out[:room] + core) if len(out) + len(core) > MAX_SHOWN else out + core


def check_points(summary: dict[str, Any], tr: Translator) -> list[str]:
    """What a person should look at first: differing device and program results, then the unverified values
    closest to their limit, or else the measurements closest to their limit."""
    out = []
    if summary.get("device_disagreements"):
        out.append(tr.t("finding.check_disagreements", count=summary["device_disagreements"]))
    ranking = [r for r in (summary.get("tolerance") or {}).get("ranking", [])
               if r.get("limit_used_percent") is not None]
    pending = [r for r in ranking if not r.get("verified")]
    if pending:
        out.append(tr.t("finding.verify_first", items=_listed(pending, tr)))
    elif ranking:
        out.append(tr.t("finding.inspect_first", items=_listed(ranking, tr)))
    return out


# -- P5: the short default assessment ---------------------------------------------------------
BRIEF_KEYS = ("brief_general", "brief_critical", "brief_checks", "brief_missing")
MAX_CRITICAL = 3
MAX_CHECKS = 2
_COMPARISONS = ("flank_gap", "groups", "dominant_profile", "dominant_helix")


def brief(summary: dict[str, Any], tr: Translator, selected: list[str] | None = None) -> dict[str, list[str]]:
    """The assessment a person sees first: two or three sentences, at most three critical findings, at most
    two checks and one line about missing data. Written from the stored records; ``selected`` (the model's
    choice of findings) only decides which comparison is shown. No cause and no acceptance is stated."""
    tol = summary.get("tolerance") or {}
    counts = tol.get("counts") or {}
    ranking = [r for r in tol.get("ranking", []) if r.get("limit_used_percent") is not None]
    out: dict[str, list[str]] = {key: [] for key in BRIEF_KEYS}
    general = out["brief_general"]
    comparable, outside = counts.get("comparable", 0), counts.get("outside", 0)
    if not comparable:
        general.append(tr.t("brief.none_comparable"))
    elif outside:
        general.append(tr.t("brief.outside", outside=outside, comparable=comparable))
    else:
        general.append(tr.t("brief.none_outside", comparable=comparable))
    if summary.get("device_disagreements"):
        general.append(tr.t("brief.disagreement", count=summary["device_disagreements"]))
    pending = counts.get("awaiting_verification", 0)
    if pending:
        general.append(tr.t("brief.pending", count=pending))

    critical = out["brief_critical"]
    rows = [r for r in ranking if r.get("excess")] or ranking
    items = findings(summary, 5, tr)
    by_id = {f.id: f for f in items}
    order = [i for i in (selected or []) if i in _COMPARISONS] + [i for i in _COMPARISONS]
    comparison = next((by_id[i].text for i in order if i in by_id), None)
    for row in rows[:MAX_CRITICAL - (1 if comparison else 0)]:
        key = "brief.row.outside" if row.get("excess") else "brief.row.within"
        critical.append(tr.t(key, where=where(row, tr), percent=row["limit_used_percent"],
                             excess=row.get("excess") or ""))
    if comparison:
        critical.append(comparison)

    checks = out["brief_checks"]
    if summary.get("device_disagreements"):
        checks.append(tr.t("brief.check.disagreement"))
    if ranking and any(not r.get("verified") for r in ranking):
        checks.append(tr.t("brief.check.verify"))
    if ranking:
        checks.append(tr.t("brief.check.first", where=where(ranking[0], tr)))
    del checks[MAX_CHECKS:]

    unknown_tooth = counts.get("tooth_number_missing", 0)
    left_out = counts.get("not_comparable", 0)
    if left_out and unknown_tooth:
        out["brief_missing"].append(tr.t("brief.missing.both", count=left_out, tooth=unknown_tooth))
    elif left_out:
        out["brief_missing"].append(tr.t("brief.missing.left", count=left_out))
    elif unknown_tooth:
        out["brief_missing"].append(tr.t("brief.missing.tooth", tooth=unknown_tooth))
    return out
