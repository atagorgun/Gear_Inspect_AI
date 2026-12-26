"""What a question about one analysis asks for, the data the model gets for it, and the program's own
table and warnings for the answer (P4).

The program computes and ranks (:mod:`gearinspect.app.tolerance_analysis`); the model only gets the
part of that analysis the question needs (no unrelated measurements, no engineering notes for a
ranking question) and writes the interpretation. The short measurement table of an answer is always
printed by the program from the stored data, never from the model's words.
"""

from __future__ import annotations

import re
from typing import Any

from gearinspect.domain import notation
from gearinspect.localization import Translator

NEAR, OUTSIDE, FLANK, PARAM, GROUP, VERIFY, WHY, INTERPRET, CAUSES, CHECKS, TOOTH, PRODUCTION = (
    "near", "outside", "flank", "param", "group", "verify", "why", "interpret", "causes", "checks", "tooth",
    "production")

_FOCUS = {
    NEAR: r"sınır\w* (?:en )?yakın|en yakın|yakın|near|close to|closest|marj|margin|kullanım|usage|sırala|rank",
    OUTSIDE: r"tolerans dışı|dışında|out of tolerance|outside|aşan|aşıyor|exceed|uygun değil|\bnok\b|ret\b|reject",
    FLANK: r"\bsol\b|\bsağ\b|yanak|\bleft\b|\bright\b|flank",
    PARAM: r"parametre|parameter|kritik|critical|en kötü|worst|baskın|dominant",
    GROUP: r"profil|helis|helix|\blead\b|profile|hatve|\bpitch\b|salgı|runout|grup|group|ayrı ayrı|separately",
    VERIFY: r"doğrula|verify|confirm|manuel|manual|onayla|kontrol etmem|check myself",
    WHY: r"\bneden\b|\bniçin\b|\bwhy\b|gerekçe|\breason|inceleme gerek|review required|yetersiz|insufficient",
    INTERPRET: r"yorumla|yorum|interpret|değerlendir|assess|evaluate|mühendislik|engineering|özetle|summar",
    CAUSES: r"olası neden|nedenler|sebep|kaynakl|cause|origin|üretim|manufactur|hata kayna",
    CHECKS: r"kontrol|\bchecks?\b|ne yapmal|next step|sonraki|öneri|suggest|recommend",
}
# "which teeth", never "dişli" (gear), "diş kalınlığı" or a question that only names one tooth
_WHICH_TEETH = re.compile(r"hangi diş(?:ler\w*|te|in|e)?\b|dişler\w*|\bwhich (?:tooth|teeth)\b|\bteeth\b|diş diş|"
                          r"diş bazında", re.IGNORECASE)
_PRODUCTION = re.compile(r"üretim|imalat|tezg[aâ]h|taşlama|takım|process|production|manufactur|machine|grinding|tool\b",
                         re.IGNORECASE)
_WHAT_TO_CHECK = re.compile(r"kontrol|bak(?:ma|ay)|incele|ayar|parametre|check|look|adjust|setting|parameter", re.IGNORECASE)
# "the 5 most critical measurements" asks for measurements, not for parameters
_CRITICAL_ROWS = re.compile(r"kritik\s+(?:\d+\s+)?(?:ölçüm|değer|sonuç)|critical\s+(?:\d+\s+)?(?:measurement|value|result)|"
                            r"en kritik \d+(?!\s*parametre)|\d+ most critical(?! param)", re.IGNORECASE)
_COUNT = re.compile(r"\b(\d{1,2})\b")
DEFAULT_COUNT = 5
MAX_COUNT = 20
MAX_VERIFY_LINES = 10
# a question only about a ranking or a list of measurements gets no production-error explanations or
# draft notes; comparisons (flanks, parameters, groups) and "why" questions may use them
LIST_ONLY = {NEAR, OUTSIDE, VERIFY}


def focus(question: str) -> set[str]:
    q = (question or "").lower()
    found = {k for k, pattern in _FOCUS.items() if re.search(pattern, q)}
    if WHY in found and "neden" in q and re.search(r"olası neden|nedenler", q):
        found.add(CAUSES)
    if _CRITICAL_ROWS.search(q):
        found = (found - {PARAM}) | {NEAR}
    if _PRODUCTION.search(q) and _WHAT_TO_CHECK.search(q):
        return {PRODUCTION}
    if _WHICH_TEETH.search(q) and not found & {INTERPRET, VERIFY}:
        return {TOOTH}
    return found


def wanted_count(question: str) -> int:
    m = _COUNT.search(question or "")
    return min(MAX_COUNT, int(m.group(1))) if m and int(m.group(1)) > 0 else DEFAULT_COUNT


def notes_wanted(f: set[str]) -> bool:
    """Engineering notes (draft possible causes and checks): never for a question that only asks for a
    ranking or a list of measurements."""
    return not list_only(f)


def list_only(f: set[str]) -> bool:
    return bool(f) and f <= LIST_ONLY


def model_package(summary: dict[str, Any], f: set[str], count: int) -> dict[str, Any]:
    """The part of one analysis' tool data the model gets for this question (before the token fit)."""
    tol = summary.get("tolerance") or {}
    run = summary.get("run") or {}
    head = {k: run.get(k) for k in ("source", "file", "program_verdict", "device_verdict", "human_disposition",
                                    "overall_reasons", "missing_parameters", "nominal_only") if run.get(k)}
    out: dict[str, Any] = {"analysis": head, "not_ok_total": summary.get("not_ok_total")}
    if tol:
        out["counts"] = tol.get("counts")
        out["note"] = tol.get("note")
        if tol.get("warnings"):
            out["warnings"] = tol["warnings"]
    everything = not f or INTERPRET in f
    if tol and (NEAR in f or everything):
        out["ranking_top"] = tol.get("ranking", [])[:count if NEAR in f else DEFAULT_COUNT]
        out["ranking_total"] = len(tol.get("ranking", []))
    if tol and (OUTSIDE in f or everything):
        out["outside_tolerance"] = tol.get("outside_tolerance", [])
    if tol and (PARAM in f or everything):
        out["by_parameter"] = sorted(tol.get("by_parameter", []),
                                     key=lambda s: -(s.get("max_limit_used_percent") or -1))
    if tol and (GROUP in f or everything):
        out["by_group"] = tol.get("by_group", [])
        if GROUP in f:
            per: dict[str, list[dict[str, Any]]] = {}
            for r in tol.get("ranking", []):
                g = notation.view(r["parameter"]).group.value
                if len(per.setdefault(g, [])) < 3:
                    per[g].append(r)
            out["top_per_group"] = per
    if tol and (FLANK in f or everything):
        out["flanks"] = tol.get("flanks", [])
    if tol and TOOTH in f:
        out["by_tooth"] = tol.get("by_tooth", [])
    if tol and PRODUCTION in f:
        out["by_parameter"] = tol.get("by_parameter", [])
        out["flanks"] = tol.get("flanks", [])
        out["ranking_top"] = tol.get("ranking", [])[:DEFAULT_COUNT]
    if tol and VERIFY in f:
        out["to_verify"] = tol.get("to_verify", [])
    if f & {WHY, PARAM, OUTSIDE, CAUSES, CHECKS} or everything:
        out["not_ok_results"] = summary.get("not_ok_results", [])[:6]
    if WHY in f or everything:
        out["verification_counts"] = summary.get("verification_counts")
        if summary.get("device_disagreements"):
            out["device_disagreements"] = summary["device_disagreements"]
        if run.get("drawing"):
            out["drawing"] = run["drawing"]
    return {k: v for k, v in out.items() if v not in (None, [], {})}


# -- the program's own text ------------------------------------------------------------------------
def _sym(pid: str, tr: Translator | None = None) -> str:
    """"Fα (Toplam profil sapması)": the symbol and its name (05N), never the catalogue id."""
    v = notation.view(pid)
    name = v.name(tr.language) if tr is not None else None
    return f"{v.symbol} ({name})" if name else v.symbol


def _flank(tr: Translator, flank: str | None) -> str:
    return tr.t(f"flank.{flank}") if flank and tr.has(f"flank.{flank}") else "—"


def row_line(r: dict[str, Any], tr: Translator) -> str:
    t = tr.t
    where = t("assistant.row.where", symbol=_sym(r["parameter"], tr), flank=_flank(tr, r["flank"]).lower(),
              tooth=r["tooth"] if r.get("tooth") is not None else "—")
    parts = [f"{r['rank']}. {where}: {r['value'] or '—'} ({t('assistant.row.limit', limits=r['limits'])})"]
    if r.get("limit_used_percent") is not None:
        parts.append(t("assistant.row.usage", percent=r["limit_used_percent"]))
    if r.get("excess"):
        parts.append(t("assistant.row.excess", value=r["excess"]))
    elif r.get("remaining"):
        parts.append(t("assistant.row.remaining", value=r["remaining"]))
    if not r.get("verified"):
        parts.append(t("assistant.row.unverified"))
    return " · ".join(parts)


def _stat_line(s: dict[str, Any], label: str, tr: Translator) -> str:
    t = tr.t
    if s.get("max_limit_used_percent") is None:
        return t("assistant.stat.no_usage", label=label, count=s["measurements"])
    return t("assistant.stat.line", label=label, max=s["max_limit_used_percent"], mean=s["mean_limit_used_percent"],
             count=s["measurements"], outside=s["outside"])


def _flank_line(f: dict[str, Any], tr: Translator) -> str:
    def side(key: str) -> str:
        if not f[f"{key}_measurements"]:
            return tr.t("assistant.flank.none")
        return tr.t("assistant.flank.side", max=f[f"{key}_max_limit_used_percent"], count=f[f"{key}_measurements"])
    return tr.t("assistant.flank.line", symbol=_sym(f["parameter"], tr), left=side("left"), right=side("right"))


def _verify_line(v: dict[str, Any], tr: Translator) -> str:
    t = tr.t
    where = t("assistant.row.where", symbol=_sym(v["parameter"], tr), flank=_flank(tr, v["flank"]).lower(),
              tooth=v["tooth"] if v.get("tooth") is not None else "—")
    states = ", ".join(t(f"data.{s}") for s in v.get("state") or [] if tr.has(f"data.{s}"))
    return f"{where}: {v.get('value') or '—'} — {states or '—'}"


def tooth_rows(tol: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    """(tooth statistics, its measurement with the highest usage), most measurements out of tolerance first."""
    ranking = {r["rank"]: r for r in tol.get("ranking", [])}
    rows = [(s, ranking.get(s.get("rank_of_max"))) for s in tol.get("by_tooth", [])]
    return sorted(rows, key=lambda x: (-x[0]["outside"], -(x[0].get("max_limit_used_percent") or -1), int(x[0]["tooth"])))


def _tooth_lead(tol: dict[str, Any], tr: Translator) -> str:
    rows = tooth_rows(tol)
    missing = (tol.get("counts") or {}).get("tooth_number_missing", 0)
    note = " " + tr.t("assistant.lead.tooth_missing", count=missing) if missing else ""
    if not rows:
        return tr.t("assistant.lead.tooth_none_known")
    bad = [s for s, _r in rows if s["outside"]]
    if bad:
        named = ", ".join(tr.t("assistant.tooth.item", tooth=s["tooth"], count=s["outside"]) for s in bad)
        return tr.t("assistant.lead.tooth_outside", teeth=named) + note
    top = max((s for s, _r in rows), key=lambda s: s.get("max_limit_used_percent") or -1)
    if top.get("max_limit_used_percent") is None:
        return tr.t("assistant.lead.tooth_within", count=len(rows)) + note
    return (tr.t("assistant.lead.tooth_within", count=len(rows)) + " "
            + tr.t("assistant.lead.tooth_closest", tooth=top["tooth"], percent=top["max_limit_used_percent"]) + note)


def pct(value: Any, tr: Translator) -> str:
    """"%85" in Turkish, "85%" in English."""
    return f"%{value}" if tr.language == "tr" else f"{value}%"


def _tooth_cells(s: dict[str, Any], r: dict[str, Any] | None, tr: Translator) -> tuple[str, ...]:
    flank = tr.t(f"finding.flank.{r['flank']}") if r and r.get("flank") in ("LEFT", "RIGHT") else ""
    top = ", ".join(x for x in (_sym(r["parameter"], tr), flank) if x) if r else "—"
    used = s.get("max_limit_used_percent")
    return s["tooth"], f"{s['outside']} / {s['measurements']}", pct(used, tr) if used is not None else "—", top


def lead(summary: dict[str, Any], f: set[str], count: int, tr: Translator) -> str:
    """The direct answer the program can give itself (deterministic answer; first line)."""
    t = tr.t
    tol = summary.get("tolerance") or {}
    c = tol.get("counts") or {}
    if not tol:
        return t("assistant.deterministic.lead")
    ranking = tol.get("ranking", [])
    if TOOTH in f:
        return _tooth_lead(tol, tr)
    if PRODUCTION in f:
        used = [r for r in ranking if r.get("limit_used_percent") is not None]
        symbols = list(dict.fromkeys(_sym(r["parameter"], tr) for r in used))[:3]
        return t("assistant.lead.production", items=", ".join(symbols)) if symbols else \
            t("assistant.lead.production_none")
    if NEAR in f and not (f & {OUTSIDE, VERIFY}):
        return t("assistant.lead.near", count=min(count, len(ranking)), comparable=c["comparable"])
    if OUTSIDE in f:
        # the statement covers only what could be compared; the rest is said with it
        rest = " " + t("assistant.lead.not_evaluated", count=c["not_comparable"]) if c["not_comparable"] else ""
        return (t("assistant.lead.outside", count=c["outside"], comparable=c["comparable"]) if c["outside"]
                else t("assistant.lead.none_outside", comparable=c["comparable"])) + rest
    if VERIFY in f:
        return t("assistant.lead.verify", pending=c["awaiting_verification"], total=c["measurements"],
                 unverified=c["unverified_in_ranking"])
    if FLANK in f:
        return t("assistant.lead.flank")
    if PARAM in f:
        return t("assistant.lead.param")
    if GROUP in f:
        return t("assistant.lead.group")
    run = summary.get("run") or {}
    if WHY in f and run.get("program_verdict") == "NOK" and tol.get("outside_tolerance"):
        rows = tol["outside_tolerance"]
        named = ", ".join(dict.fromkeys(_sym(r["parameter"], tr) for r in rows))
        text = t("assistant.lead.why_nok", count=len(rows), items=named)
        device = run.get("device_verdict")
        return text + " " + (t("assistant.lead.device", verdict=t(f"verdict.{device}")) if device in ("OK", "NOK")
                             else t("assistant.lead.device_unknown"))
    top = ranking[0] if ranking else None
    text = t("assistant.lead.summary", total=c["measurements"], within=c["within"], outside=c["outside"],
             not_comparable=c["not_comparable"], pending=c["awaiting_verification"],
             verdict=t(f"verdict.{run.get('program_verdict')}") if tr.has(f"verdict.{run.get('program_verdict')}")
             else "—")
    if top and top.get("limit_used_percent") is not None:
        text += " " + t("assistant.lead.top", percent=top["limit_used_percent"], symbol=_sym(top["parameter"], tr),
                        flank=_flank(tr, top["flank"]).lower())
    device = run.get("device_verdict")
    text += " " + (t("assistant.lead.device", verdict=t(f"verdict.{device}")) if device in ("OK", "NOK")
                   else t("assistant.lead.device_unknown"))
    return text


def t_line(tr: Translator, **values: str) -> str:
    return tr.t("assistant.tooth.line", **values)


def table_lines(summary: dict[str, Any], f: set[str], count: int, tr: Translator) -> list[str]:
    """A short table of the measurements the question is about (program text)."""
    tol = summary.get("tolerance") or {}
    if not tol:
        return []
    group_name = lambda g: tr.t(f"param.group.{g}") if tr.has(f"param.group.{g}") else g  # noqa: E731
    if PRODUCTION in f:
        return []
    if TOOTH in f:
        lines = []
        for s, r in tooth_rows(tol)[:MAX_COUNT]:
            tooth, outside, used, top = _tooth_cells(s, r, tr)
            lines.append(t_line(tr, tooth=tooth, outside=outside, used=used, top=top))
        return lines
    if NEAR in f and not (f & {OUTSIDE, VERIFY}):
        return [row_line(r, tr) for r in tol.get("ranking", [])[:count]]
    if OUTSIDE in f:
        return [row_line(r, tr) for r in tol.get("outside_tolerance", [])[:MAX_COUNT]]
    if VERIFY in f:
        rows = tol.get("to_verify", [])
        lines = [_verify_line(v, tr) for v in rows[:MAX_VERIFY_LINES]]
        if len(rows) > MAX_VERIFY_LINES:
            lines.append(tr.t("assistant.table.more", count=len(rows) - MAX_VERIFY_LINES))
        return lines
    if FLANK in f:
        return [_flank_line(x, tr) for x in tol.get("flanks", [])]
    if PARAM in f:
        stats = sorted(tol.get("by_parameter", []), key=lambda s: -(s.get("max_limit_used_percent") or -1))
        return [_stat_line(s, _sym(s["parameter"], tr), tr) for s in stats]
    if GROUP in f:
        return [_stat_line(s, group_name(s["group"]), tr) for s in tol.get("by_group", [])]
    return [row_line(r, tr) for r in tol.get("ranking", [])[:3]] + \
        [row_line(r, tr) for r in tol.get("outside_tolerance", [])[:MAX_COUNT] if r["rank"] > 3]


def table_data(summary: dict[str, Any], f: set[str], count: int, tr: Translator
               ) -> tuple[tuple[str, ...], list[tuple[str, ...]]] | None:
    """The same measurement rows as ``table_lines`` in columns, for the screen (None: keep the lines)."""
    tol = summary.get("tolerance") or {}
    if not tol or f & {FLANK, PARAM, GROUP} and not f & {NEAR, OUTSIDE, VERIFY}:
        return None
    if PRODUCTION in f:
        return None
    if TOOTH in f:
        return (tuple(tr.t(f"assistant.col.{k}") for k in ("tooth", "tooth_outside", "usage", "tooth_top")),
                [_tooth_cells(s, r, tr) for s, r in tooth_rows(tol)[:MAX_COUNT]])
    header = tuple(tr.t(f"assistant.col.{k}") for k in ("parameter", "flank", "tooth", "value", "limit", "usage",
                                                        "state"))
    if VERIFY in f and OUTSIDE not in f:
        rows = tol.get("to_verify", [])[:MAX_VERIFY_LINES]
        return header, [(_sym(v["parameter"], tr), _flank(tr, v["flank"]),
                         str(v["tooth"]) if v.get("tooth") is not None else "—", v.get("value") or "—", "—", "—",
                         ", ".join(tr.t(f"data.{s}") for s in v.get("state") or [] if tr.has(f"data.{s}")))
                        for v in rows]
    if OUTSIDE in f:
        rows = tol.get("outside_tolerance", [])[:MAX_COUNT]
    elif NEAR in f:
        rows = tol.get("ranking", [])[:count]
    else:
        rows = tol.get("ranking", [])[:3] + [r for r in tol.get("outside_tolerance", [])[:MAX_COUNT]
                                             if r["rank"] > 3]
    return header, [(_sym(r["parameter"], tr), _flank(tr, r["flank"]),
                     str(r["tooth"]) if r.get("tooth") is not None else "—", r.get("value") or "—",
                     r.get("limits") or "—",
                     pct(r['limit_used_percent'], tr) if r.get("limit_used_percent") is not None else "—",
                     "" if r.get("verified") else tr.t("assistant.row.unverified")) for r in rows]


def missing_lines(summary: dict[str, Any], tr: Translator) -> list[str]:
    tol = summary.get("tolerance") or {}
    c = tol.get("counts") or {}
    lines = [tr.t(f"assistant.warn.{w}", **c) for w in tol.get("warning_codes", [])
             if tr.has(f"assistant.warn.{w}")]
    return lines


def program_checks(summary: dict[str, Any], tr: Translator) -> list[str]:
    """Checks that follow from the data's state (not from engineering notes)."""
    tol = summary.get("tolerance") or {}
    c = tol.get("counts") or {}
    out = []
    if c.get("awaiting_verification"):
        out.append(tr.t("assistant.check.verify", count=c["awaiting_verification"]))
    if c.get("tooth_number_missing"):
        out.append(tr.t("assistant.check.tooth", count=c["tooth_number_missing"]))
    if c.get("not_comparable"):
        out.append(tr.t("assistant.check.not_comparable", count=c["not_comparable"]))
    return out


_RAW = re.compile(r"\b(CANDIDATE|UNKNOWN|UNREADABLE|UNVERIFIED|HUMAN_VERIFIED|OCR_PENDING|TOOTH_MISSING|FLANK_MISSING|"
                  r"REVIEW_REQUIRED|INSUFFICIENT_DATA|NOT_COMPARABLE|NO_LIMIT|NOT_READ|SOURCE_VERIFIED|"
                  r"USER_VERIFIED|MANUAL_ENTRY|CONFLICT|WITHIN|OUTSIDE)\b")


def plain_codes(text: str, tr: Translator) -> str:
    """Raw state codes in a text replaced by their words (a person never reads CANDIDATE or UNKNOWN)."""
    def word(m: re.Match[str]) -> str:
        code = m.group(1)
        for key in (f"data.{code}", f"numeric.{code}", f"verification.{code}", f"verdict.{code}",
                    f"state.{code}"):
            if tr.has(key):
                return tr.t(key).lower() if not key.startswith("verdict.") else tr.t(key)
        return tr.t("assistant.code_unknown") if code == "UNKNOWN" else code.lower().replace("_", " ")
    return _RAW.sub(word, text)
