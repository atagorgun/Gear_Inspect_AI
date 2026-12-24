"""Checks a text about one or more analyses against the stored records it talks about.

It is not enough that a number occurs somewhere in the data: a value, tolerance usage, remaining
tolerance, tooth number or flank has to belong to the same measurement as the parameter written next
to it. The checks are used on a model's free text (rejected if it fails) and by ``--ai-questions``
on everything an answer shows. A text is judged sentence by sentence; in doubt it fails, which costs
a fallback to the program's own answer, never a wrong statement.

Problems (stable codes): RAW_TOKEN, INVENTED_TOOTH, WRONG_VALUE, WRONG_USAGE, WRONG_COUNT,
WRONG_FLANK, WRONG_DEVICE_VERDICT, WRONG_PROGRAM_VERDICT, OVERGENERALIZATION, FALSE_LIMITATION.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from gearinspect.domain import notation
from gearinspect.localization import Translator

RAW_TOKEN, INVENTED_TOOTH, WRONG_VALUE, WRONG_USAGE, WRONG_COUNT = (
    "RAW_TOKEN", "INVENTED_TOOTH", "WRONG_VALUE", "WRONG_USAGE", "WRONG_COUNT")
WRONG_DEVICE_VERDICT, WRONG_PROGRAM_VERDICT = "WRONG_DEVICE_VERDICT", "WRONG_PROGRAM_VERDICT"
OVERGENERALIZATION, FALSE_LIMITATION = "OVERGENERALIZATION", "FALSE_LIMITATION"
WRONG_FLANK = "WRONG_FLANK"  # right for the other flank of the named parameter

# field names, identifiers and state codes a person never reads
_RAW = re.compile(
    r"\b[a-z]+(?:_[a-z]+)+\b"  # limit_used_percent, tooth_number_missing
    r"|\b[A-Z]+(?:_[A-Z0-9]+)+\b"  # FH_ALPHA_LEFT, OCR_PENDING
    r"|\b(?:CANDIDATE|UNKNOWN|UNREADABLE|UNVERIFIED|VERIFIED|CONFLICT)\b"
    r"|\b(?:verified|tooth|flank|outside|within|parameter|verdict|value|usage|rank)\s*[=:]\s*(?:true|false|null|\d)"
    r"|\b\w+=\w+")
_ENGLISH_IN_TURKISH = re.compile(r"\b(?:left|right) flank\b|\btooth\b|\bverified\b", re.IGNORECASE)

_NUM = r"-?\d+(?:[.,]\d+)?"
_VALUE = re.compile(rf"({_NUM})\s*(µm|μm|um\b|mm)")
_PERCENT = re.compile(rf"%\s?({_NUM})|({_NUM})\s?%")
_TEETH = re.compile(
    r"(?:\bdiş(?:ler\w*)?(?:\s+(?:no|numarası|numaraları)(?:\s*[:=])?)?|\bteeth|\btooth)\s*[=#:]?\s*"
    r"(\d+(?:(?:\s*[-–,/]\s*|\s+(?:ve|and)\s+)\d+)*)(?!\s*(?:µm|%|ölçüm))"
    r"|(\d+)(?:\s+numaralı|['’]?\s*(?:nolu|no'lu))\s+diş", re.IGNORECASE)
_FLANK = re.compile(r"\b(sol(?:a|da|daki|un)?|sağ(?:a|da|daki|ın)?|left|right)\b", re.IGNORECASE)
_COUNT = re.compile(r"(?<![\d%.,])(\d+)\s+(?:adet\s+|tane(?:si)?\s+)?((?:karşılaştırılabil\w+\s+)?"
                    r"(?:ölçüm\w*|değer\w*|okuma\w*|measurements?|values?))", re.IGNORECASE)
_HEAD = re.compile(r"yakın|\bilk\b|closest|nearest|\btop\b", re.IGNORECASE)  # "the N closest measurements"
_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")

_DEVICE = re.compile(r"\bcihaz\w*|\bdevice\b|\bmachine\b|\bklingelnberg\b|\bgleason\b", re.IGNORECASE)
_VERDICT_WORD = re.compile(r"\b(?:uygun(?: değil)?|inceleme gerekli|yetersiz veri|nok|ok|onay\w*|kabul|ret|redd\w*|"
                           r"işaretle\w*|karar\w*|review required|suitable|rejected|passed|failed|flagged|marked)\b",
                           re.IGNORECASE)
_UNKNOWN_SAID = re.compile(r"belirlenemedi|bilinmiyor|belirtilme|yazmıyor|yok\b|okunamadı|not (?:stated|printed|"
                           r"determined|known|given)|unknown", re.IGNORECASE)
_PROGRAM_VERDICT = {
    "OK": r"uygun(?!\s+değil)|\bok\b|suitable", "NOK": r"uygun değil|\bnok\b|not suitable",
    "REVIEW_REQUIRED": r"inceleme gerekli|review required", "INSUFFICIENT_DATA": r"yetersiz veri|insufficient data"}
_UNIVERSAL = re.compile(
    r"hiçbir\s+(?:ölçüm|değer)\w*[^.]{0,80}?(?:dışında|dışına|aşm|aşan|aşıl)"
    r"|(?:tüm|bütün)\s+(?:ölçüm|değer)\w*[^.]{0,80}?(?:içinde|uygun|limitte)"
    r"|no (?:measurement|value)s?\b[^.]{0,80}?(?:outside|exceed)"
    r"|all (?:measurement|value)s?\b[^.]{0,80}?within", re.IGNORECASE)
_ALL_EVALUATED = re.compile(r"(?:tüm|bütün)\s+(?:ölçüm|değer)\w*(?:\s+için)?[^.]{0,60}?(?:hesaplan(?:mış|dı)|"
                            r"değerlendiril(?:miş|di)|karşılaştırıl(?:mış|dı))|(?:tüm|bütün)\s+(?:ölçüm|değer)\w*\s+%"
                            r"|all (?:measurement|value)s?\b[^.]{0,40}?(?:evaluated|compared|calculated)", re.IGNORECASE)
# "most values ...": a share the program never states
_MOST = re.compile(r"(?:ölçüm|değer)\w*\s+(?:büyük\s+)?(?:çoğu|çoğunluğu)|most (?:of the )?(?:measurement|value)s",
                   re.IGNORECASE)
_SCOPED_TO_COMPARABLE = re.compile(r"karşılaştırılabil|comparable", re.IGNORECASE)
_ALL_UNVERIFIED = re.compile(r"(?:tüm|bütün)\s+(?:ölçüm|değer)\w*[^.]{0,60}?doğrulanma"
                             r"|all (?:measurement|value)s?\b[^.]{0,60}?unverified", re.IGNORECASE)
# a value without a tooth number is still compared with its limit
_TOOTH_LIMITATION = re.compile(
    r"(?:sadece|yalnızca|yalnız)\s+diş numarası[^.]{0,120}?karşılaştır"
    r"|diş numarası\s+(?:olmayan|bilinmeyen|eksik|belirsiz)[^.]{0,80}?(?:karşılaştırılamaz|karşılaştırılamıyor|"
    r"değerlendirilemez|değerlendirilemiyor)"
    r"|only[^.]{0,60}?tooth number[^.]{0,80}?can be compared", re.IGNORECASE)


def _decimal(text: str) -> Decimal | None:
    try:
        return abs(Decimal(text.replace(",", ".")))
    except InvalidOperation:
        return None


@dataclass(frozen=True, slots=True)
class Record:
    parameter: str
    flank: str
    tooth: int | None
    lengths: frozenset[Decimal]  # µm: value, limits, remaining, excess (absolute)
    usage: int | None
    verified: bool


@dataclass
class Facts:
    """What the stored data says, as far as a sentence can be held against it."""

    records: list[Record] = field(default_factory=list)
    usage: dict[tuple[str, str], set[int]] = field(default_factory=dict)  # (parameter, flank or "") -> shares
    all_usage: set[int] = field(default_factory=set)
    counts: set[int] = field(default_factory=set)
    teeth: set[int] = field(default_factory=set)
    device_verdict: str | None = None
    program_verdict: str | None = None
    not_comparable: int = 0
    unverified_all: bool = False
    files: tuple[str, ...] = ()
    ranked: int = 0  # measurements in the ranking ("the 5 closest ...")

    def add_usage(self, parameter: str, flank: str, percent: Any) -> None:
        if percent is None:
            return
        self.usage.setdefault((parameter, ""), set()).add(percent)
        self.usage.setdefault((parameter, flank), set()).add(percent)
        self.all_usage.add(percent)


def _lengths(*texts: Any) -> frozenset[Decimal]:
    out = set()
    for text in texts:
        for part in re.findall(_NUM, str(text or "")):
            n = _decimal(part)
            if n is not None:
                out.add(n)
    return frozenset(out)


def facts(summary: dict[str, Any]) -> Facts:
    """The facts of one analysis' tool data (``get_run_summary`` with the tolerance analysis)."""
    run = summary.get("run") or {}
    tol = summary.get("tolerance") or {}
    out = Facts(device_verdict=run.get("device_verdict"), program_verdict=run.get("program_verdict"),
                files=tuple(x for x in (run.get("file"),) if x))
    seen = set()
    for key in ("ranking", "to_verify", "not_comparable"):
        for r in tol.get(key, []):
            rec = Record(r["parameter"], r.get("flank") or "UNKNOWN", r.get("tooth"),
                         _lengths(r.get("value"), r.get("limits"), r.get("remaining"), r.get("excess")),
                         r.get("limit_used_percent"), bool(r.get("verified")))
            if rec not in seen:
                seen.add(rec)
                out.records.append(rec)
            if rec.tooth is not None:
                out.teeth.add(rec.tooth)
            out.add_usage(rec.parameter, rec.flank, rec.usage)
    for s in tol.get("by_parameter", []):
        out.add_usage(s["parameter"], "", s.get("max_limit_used_percent"))
        out.add_usage(s["parameter"], "", s.get("mean_limit_used_percent"))
    for f in tol.get("flanks", []):
        out.add_usage(f["parameter"], "LEFT", f.get("left_max_limit_used_percent"))
        out.add_usage(f["parameter"], "RIGHT", f.get("right_max_limit_used_percent"))
    for g in (*tol.get("by_group", []), *tol.get("by_tooth", [])):
        out.all_usage |= {x for x in (g.get("max_limit_used_percent"), g.get("mean_limit_used_percent"))
                          if x is not None}
    c = tol.get("counts") or {}
    out.ranked = len(tol.get("ranking", []))
    out.not_comparable = c.get("not_comparable", 0)
    out.unverified_all = bool(c) and c.get("awaiting_verification") == c.get("measurements")
    out.counts = {v for v in c.values() if isinstance(v, int)}
    for s in (*tol.get("by_parameter", []), *tol.get("by_group", []), *tol.get("by_tooth", [])):
        out.counts |= {s.get("measurements", 0), s.get("outside", 0)}
    for f in tol.get("flanks", []):
        out.counts |= {f.get("left_measurements", 0), f.get("right_measurements", 0)}
    out.counts |= {len(tol.get("to_verify", [])), max(0, len(tol.get("to_verify", [])) - 10),
                   summary.get("not_ok_total") or 0, summary.get("device_disagreements") or 0}
    out.counts |= {v for v in (summary.get("verification_counts") or {}).values() if isinstance(v, int)}
    out.counts.add(sum(v for k, v in (summary.get("verification_counts") or {}).items()
                       if k not in ("VERIFIED", "HUMAN_VERIFIED")))
    return out


def _symbols(parameters: set[str]) -> list[tuple[str, re.Pattern[str]]]:
    by_symbol: dict[str, str] = {}
    for p in parameters:
        by_symbol[p] = p
        by_symbol.setdefault(notation.view(p).symbol, p)
    return [(p, re.compile(r"(?<![A-Za-zα-ω_])" + re.escape(s) + r"(?![A-Za-zα-ω_])"))
            for s, p in sorted(by_symbol.items(), key=lambda x: -len(x[0]))]


def _nearest(marks: list[tuple[int, Any]], position: int) -> Any:
    """The mark written before ``position``, else the first one after it."""
    before = [m for m in marks if m[0] <= position]
    return (before[-1] if before else marks[0])[1] if marks else None


def _side(word: str) -> str:
    return "LEFT" if word.lower().startswith(("sol", "left")) else "RIGHT"


def problems(text: str, f: Facts, tr: Translator) -> list[str]:
    """What is wrong in ``text`` (empty = nothing found)."""
    found: list[str] = []
    plain = text or ""
    for name in f.files:
        plain = plain.replace(name, " ")
    if _RAW.search(plain) or (tr.language == "tr" and _ENGLISH_IN_TURKISH.search(plain)):
        found.append(RAW_TOKEN)
    symbols = _symbols({r.parameter for r in f.records} | {p for p, _fl in f.usage})
    for sentence in _SENTENCE.split(plain):
        if not sentence.strip():
            continue
        found += _sentence_problems(sentence, f, symbols)
    return sorted(set(found))


def _sentence_problems(s: str, f: Facts, symbols: list[tuple[str, re.Pattern[str]]]) -> list[str]:
    out: list[str] = []
    params: list[tuple[int, str]] = []
    taken: list[tuple[int, int]] = []
    for pid, pattern in symbols:
        for m in pattern.finditer(s):
            if not any(a < m.end() and m.start() < b for a, b in taken):
                params.append((m.start(), pid))
                taken.append(m.span())
    params.sort()
    flanks = [(m.start(), _side(m.group(1))) for m in _FLANK.finditer(s)]
    teeth: list[tuple[int, int]] = []
    for m in _TEETH.finditer(s):
        numbers = [int(x) for x in re.findall(r"\d+", m.group(1) or m.group(2))]
        if any(n not in f.teeth for n in numbers):
            out.append(INVENTED_TOOTH)
        if len(numbers) == 1:
            teeth.append((m.start(), numbers[0]))
    one_flank = flanks[0][1] if len({x for _p, x in flanks}) == 1 else None
    for m in _VALUE.finditer(s):
        n = _decimal(m.group(1))
        if m.group(2) == "mm" and n is not None:
            n *= 1000
        rows = f.records
        pid = _nearest(params, m.start())
        flank = None
        if pid is not None:
            rows = [r for r in rows if r.parameter == pid]
            if len(teeth) == 1:
                rows = [r for r in rows if r.tooth == teeth[0][1]]
            flank = one_flank
        if not any(n == x for r in rows if flank is None or r.flank == flank for x in r.lengths):
            out.append(WRONG_FLANK if flank and any(n in r.lengths for r in rows) else WRONG_VALUE)
    for m in _PERCENT.finditer(s):
        n = _decimal(m.group(1) or m.group(2))
        pid = _nearest(params, m.start())
        flank = _nearest(flanks, m.start()) if pid is not None else None
        if pid is None:
            allowed = f.all_usage
        elif len(teeth) == 1:
            allowed = {r.usage for r in f.records if r.parameter == pid and r.tooth == teeth[0][1]
                       and r.flank == (flank or r.flank) and r.usage is not None}
        else:
            allowed = f.usage.get((pid, flank or ""), set())
        if n is None or n not in {Decimal(abs(x)) for x in allowed}:
            other = flank and n in {Decimal(abs(x)) for x in f.usage.get((pid, ""), set())}
            out.append(WRONG_FLANK if other else WRONG_USAGE)
    for m in _COUNT.finditer(s):
        n = int(m.group(1))
        if n not in f.counts and not (n <= f.ranked and _HEAD.search(s)):
            out.append(WRONG_COUNT)
    if _DEVICE.search(s) and _VERDICT_WORD.search(s) and not _UNKNOWN_SAID.search(s) \
            and f.device_verdict not in ("OK", "NOK") and not re.search(r"\bprogram", s, re.IGNORECASE):
        out.append(WRONG_DEVICE_VERDICT)
    if f.program_verdict in _PROGRAM_VERDICT:
        for m in re.finditer(r"program\w*(?:\s+\w+)?\s+(?:kararı|verdict)\s*[:=]?\s*['\"]?([^.,;'\"]{2,30})", s,
                             re.IGNORECASE):
            said = [k for k, p in _PROGRAM_VERDICT.items() if re.search(p, m.group(1), re.IGNORECASE)]
            if said and f.program_verdict not in said:
                out.append(WRONG_PROGRAM_VERDICT)
    universal = _UNIVERSAL.search(s) or _ALL_EVALUATED.search(s)
    if (f.not_comparable and universal and not _SCOPED_TO_COMPARABLE.search(s)) \
            or (_ALL_UNVERIFIED.search(s) and not f.unverified_all) or _MOST.search(s):
        out.append(OVERGENERALIZATION)
    if _TOOTH_LIMITATION.search(s):
        out.append(FALSE_LIMITATION)
    return out
