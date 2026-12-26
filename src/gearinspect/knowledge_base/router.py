"""What each question of a message asks for. Program rules, no model call: a chosen analysis does not
make every question a question about it, and a named source limits where the answer may come from."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import standards, terms

KNOWLEDGE, COMPARE = "KNOWLEDGE", "COMPARE"  # from documents only
RECORDS = "RECORDS"  # measurements, ranking, verdicts: from the records only
INTERPRET = "INTERPRET"  # an assessment of the report, with sources
MIXED = "MIXED"  # the report and a source named or a cause asked for it
PAST = "PAST"
PREVIOUS = "PREVIOUS"  # the analysis in view against the previous one of the same part
GENERAL = "GENERAL"

MAX_MESSAGE = 1500
MAX_QUESTIONS = 5
_BODIES = ("AGMA", "DIN", "ISO", "VDI", "JIS")

_MARKER = re.compile(r"^\s*(?:[-•*]|\d{1,2}[.)])\s+")
_SENTENCE_END = re.compile(r"(?<=\?)\s+(?=\S)")
_ASKS = re.compile(r"\?\s*$|\b(?:yorumla|açıkla|listele|karşılaştır|göster|özetle|değerlendir|bul|anlat|explain|"
                   r"interpret|compare|list|show|summarise|summarize|describe)\w*\W*$", re.IGNORECASE)
# how the answer should look, not another question ("show the source and page")
_INSTRUCTION = re.compile(r"^\W*(?:(?:lütfen|ayrıca|ve)\s+)?(?:kaynak|kaynağ|sayfa|bölüm|kısa|tablo|örnek ver|"
                          r"show|cite|give (?:the )?(?:source|page)|briefly)", re.IGNORECASE)
_ABOUT_REPORT = re.compile(
    r"\bbu (?:ölçüm |analiz |dişli |parça )?(?:rapor|ölçüm|parça|analiz|dişli|sonuç)\w*|\brapor(?:u|un|unu|da|daki|uma)\b|"
    r"\bölçümler\w*|\bdeğerlerim\w*|\bthis (?:report|analysis|part|measurement|gear)\w*|\bthe report\b|"
    r"\bthese (?:results|values|measurements)\b", re.IGNORECASE)
_RECORD_ASK = re.compile(
    r"tolerans(?:ın)? dışı|\bdışında\b|sınır\w* (?:\ben )?yakın|\ben yakın|sırala|doğrula|inceleme gerek|"
    r"\b(?:cihaz|program|insan|bu) karar\w*|\bsol\b.{0,30}\bsağ\b|\b(?:en|daha) kritik|"
    r"\bhangi (?:ölçüm|parametre|değer|diş)\w*|\bkaç\b|listele|\ben (?:yüksek|düşük|büyük)\b|\bortalama\b|baskın|"
    r"out of tolerance|\boutside\b|\bclosest\b|\bverify\b|which (?:measurement|parameter|value)|how many|\blist\b|"
    r"review required|hangi kontrol|kontrol\w* öner|ne yapmal|which checks|next step|yetersiz|insufficient|\bkritik\b|"
    r"\bleft\b.{0,30}\bright\b|son analiz|analizler|analyses|geçen|\brejected\b|reddedil",
    re.IGNORECASE)
_INTERPRET = re.compile(r"yorumla|yorumu|değerlendir|özetle|interpret|assess|evaluate|summari[sz]e", re.IGNORECASE)
_KNOWLEDGE_CUE = re.compile(
    r"nedir|neler\w*|ne demek|ne anlama|\bfark\w*|neden|nasıl|açıkla|tanım\w*|hesaplan|ölçülür|etkiler|karşılaştır|"
    r"göre|\bwhat\b|\bwhy\b|\bhow\b|defin\w*|difference|explain|meaning|cause|versus|\bvs\b|according",
    re.IGNORECASE)
_DIFFERENCE = re.compile(r"\bfark\w*|karşılaştır|difference|compare|versus|\bvs\b|arasında", re.IGNORECASE)
_SOURCES_ASK = re.compile(r"kaynak\w*|literatür|standart\w*|\bsources?\b|reference|literature|standards?\b",
                          re.IGNORECASE)
_DEFINITION = re.compile(r"\bnedir\b|ne demek|ne anlama|\bwhat (?:is|are|does)\b|defin", re.IGNORECASE)
_THIS_FINDING = re.compile(r"\bbu (?:sapma|hata|değer|sonuç)\w*|\bthis (?:deviation|error|value|result)\b", re.IGNORECASE)
_PAST = re.compile(r"benzer|geçmiş|daha önce|previous|similar|earlier|history", re.IGNORECASE)
# the measurement before this one, never "the previous question"
_PREVIOUS = re.compile(
    r"\b(?:bir\s+)?önceki\w*\s+(?:\w+\s+)?(?:ölçüm|rapor|analiz|parça|sonuç|değer)|\böncekiyle\b|\beski (?:ölçüm|rapor)|"
    r"\bgeçen(?:ki| sefer\w*)? (?:ölçüm|rapor|analiz)|\b(?:previous|last|earlier) (?:measurement|report|analysis|result)",
    re.IGNORECASE)
_COMPARES = re.compile(r"karşılaştır|fark\w*|değiş\w*|göre|compare|differ|change|versus|\bvs\b", re.IGNORECASE)
_PROCESS = re.compile(r"(?:üretim|imalat|tezg[aâ]h|taşlama|takım|process|production|manufacturing|machine)\w*\W+"
                      r"(?:\w+\W+){0,3}(?:parametre|ayar|kontrol|param|setting|check)", re.IGNORECASE)
_FOLLOW_UP = re.compile(r"^\W*(?:peki|ya|and|what about|how about)\b", re.IGNORECASE)
_CAUSE = re.compile(r"neden|sebep|kaynaklan|cause|why", re.IGNORECASE)
_THIS_PARAMETER = re.compile(r"\b(?:bu|o) (?:parametre|sapma|hata)\w*|\bbunu\b|this parameter|\bit\b", re.IGNORECASE)

_NAME = r"([A-ZÇĞİÖŞÜ][\w\-]{2,})"
_NAMED = (
    re.compile(_NAME + r"['’](?:n?[ea]|y[ea])\s+göre"),
    re.compile(_NAME + r"(?:['’]?[sn]?[ıiuü]n)?\s+(?:kullanım |el )?(?i:kitab|kılavuz|dokümanı|handbook|manual|book)"),
    re.compile(r"(?i:according to|based on)\s+(?i:the\s+)?" + _NAME),
    re.compile(_NAME + r"['’](?:t[ea]|d[ea])(?:ki)?\b"),
)
_NOT_A_NAME = frozenset(("bu", "şu", "bunun", "hangi", "the", "this", "that", "iso/tr", "iso/ts", "tolerans", "rapor",
                         "standart", "standard", "report", "analiz", "parça", "ölçüm", "kitap", "kaynak", "doküman"))


@dataclass(frozen=True, slots=True)
class Request:
    """The sources the user asked for by number or name; empty = any source."""

    standards: tuple[standards.StandardRef, ...] = ()
    names: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.standards or self.names)

    @property
    def label(self) -> str:
        return ", ".join([*(s.text for s in self.standards), *self.names])


@dataclass(frozen=True, slots=True)
class Route:
    intent: str
    request: Request
    concepts: tuple[terms.Concept, ...]  # what to look up (source names removed)


def split(message: str) -> list[str]:
    """The separate questions of one message; text that asks nothing belongs to the next question."""
    pieces: list[tuple[str, bool]] = []
    for line in (message or "").splitlines():
        marked = bool(_MARKER.match(line))
        line = _MARKER.sub("", line).strip()
        if line:
            parts = _SENTENCE_END.split(line)
            pieces += [(p, marked and len(parts) == 1) for p in parts]
    out: list[str] = []
    waiting: list[str] = []
    for text, marked in pieces:
        if out and not waiting and not marked and _INSTRUCTION.match(text) \
                and not any(c.specific and c.id not in terms.GENERIC for c in terms.concepts(text)):
            out[-1] += " " + text
            continue
        waiting.append(text)
        if marked or _ASKS.search(text):
            out.append(" ".join(waiting))
            waiting = []
    if waiting:
        if out:
            out[-1] = out[-1] + " " + " ".join(waiting)
        else:
            out = [" ".join(waiting)]
    return out[:MAX_QUESTIONS] if len(out) <= MAX_QUESTIONS else [*out[:MAX_QUESTIONS - 1],
                                                                  " ".join(out[MAX_QUESTIONS - 1:])]


def asks_definition(question: str) -> bool:
    return bool(_DEFINITION.search(question))


def requested(question: str) -> Request:
    refs = tuple(standards.find(question) or standards.find_bare(question))
    names: dict[str, None] = {}
    for pattern in _NAMED:
        for m in pattern.finditer(question):
            name = m.group(1)
            if name.casefold() in _NOT_A_NAME or (name.upper() in _BODIES and refs):
                continue
            names.setdefault(name, None)
    return Request(refs, tuple(names))


_ONE_ANALYSIS = re.compile(  # asks about one report without saying which
    r"kritik\s+(?:\d+\s+)?(?:ölçüm|değer|sonuç)|critical\s+(?:\d+\s+)?(?:measurement|value|result)|hangi diş\w*|"
    r"which (?:tooth|teeth)|\bbu (?:rapor|parça|ölçüm|analiz)\w*\W+(?:\w+\W+){0,3}(?:neden|niye|niçin)|"
    r"why (?:is|was) this (?:part|report|gear)", re.IGNORECASE)
_SEVERAL = re.compile(r"hangi (?:parça|rapor|analiz)|analizler|raporlar\b|raporları|parçalar|\bkaç\b|bütün|tüm|"
                      r"which (?:part|report|analys)|analyses|reports|parts|how many|\ball\b", re.IGNORECASE)
_NAMES_ONE = re.compile(r"\.pdf\b|\b(?=[\w\-./]*\d)(?=[\w\-./]*[A-Za-zÇĞİÖŞÜçğıöşü\-])[\w\-./]{4,}", re.IGNORECASE)


def names_one(question: str) -> bool:
    return bool(_NAMES_ONE.search(question))


def needs_one_analysis(question: str) -> bool:
    """The question is about "the report" but neither names one nor asks about several: the user has to say
    which one is meant; the program never picks it."""
    if _SEVERAL.search(question) or _NAMES_ONE.search(question):
        return False
    return bool(_ONE_ANALYSIS.search(question) or _PROCESS.search(question)
                or route(question, has_run=True).intent in (INTERPRET, PREVIOUS))


def _lookup(question: str, request: Request) -> tuple[terms.Concept, ...]:
    text = question
    for name in request.names:
        text = re.sub(re.escape(name) + r"\w*(?:['’]\w+)?", " ", text)
    for ref in standards._STANDARD.finditer(question):  # noqa: SLF001 - the number is a filter, not a word
        text = text.replace(ref.group(0), " ")
    for bare in request.standards:
        if not bare.body:
            text = text.replace(bare.number, " ")
    return tuple(c for c in terms.concepts(text) if c.id not in ("göre", "according", "kitabina", "kitabinda"))


def route(question: str, *, has_run: bool = False, previous: str = "") -> Route:
    request = requested(question)
    concepts = _lookup(question, request)
    if previous and _THIS_PARAMETER.search(question) and not any(
            c.specific and c.id not in terms.GENERIC for c in concepts):
        concepts = (*concepts, *(c for c in _lookup(previous, requested(previous))
                                 if c.specific and c.id not in terms.GENERIC))
    if previous and _FOLLOW_UP.match(question) and len(question.split()) <= 6 and not request:
        before = route(previous, has_run=has_run)  # "And the helix?" asks the same thing about something else
        if before.intent in (KNOWLEDGE, COMPARE):
            kept = [c for c in before.concepts if not c.specific or c.id in terms.GENERIC]
            return Route(KNOWLEDGE, before.request, (*concepts, *(c for c in kept if c not in concepts)))
    specific = [c for c in concepts if c.specific and c.id not in terms.GENERIC]
    about = bool(_ABOUT_REPORT.search(question)) or (has_run and not specific and bool(_THIS_FINDING.search(question)))
    cue = bool(_KNOWLEDGE_CUE.search(question))

    def done(intent: str) -> Route:
        return Route(intent, request, concepts)

    if request:
        return done(MIXED if about and has_run else KNOWLEDGE)
    if has_run and _PREVIOUS.search(question) and _COMPARES.search(question):
        return done(PREVIOUS)
    if _PAST.search(question):
        return done(PAST)
    if has_run and _PROCESS.search(question):
        return done(MIXED)
    if about and (_SOURCES_ASK.search(question) or _INTERPRET.search(question)):
        return done(INTERPRET)
    if about and specific and _CAUSE.search(question) and not _RECORD_ASK.search(question):
        return done(MIXED)
    if about or _RECORD_ASK.search(question):
        return done(RECORDS)
    if _INTERPRET.search(question) and has_run and not specific:
        return done(INTERPRET)
    if has_run and not specific and not _DEFINITION.search(question) and _CAUSE.search(question):
        return done(RECORDS)  # "why / which causes" without a subject means the analysis in view
    if cue and (specific or len([c for c in concepts if not c.specific or c.id != "CAUSE"]) >= 1):
        params = [c for c in specific if c.id.startswith(("F", "C", "R"))]
        return done(COMPARE if len(params) >= 2 and _DIFFERENCE.search(question) else KNOWLEDGE)
    return done(GENERAL)
