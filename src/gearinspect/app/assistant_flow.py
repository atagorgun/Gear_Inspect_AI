"""06C.1: one message, one answer per question in it. The route decides what a question may use: the
records, the documents (the named one only) or both; a chosen analysis does not turn every question
into a question about it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from gearinspect.ai import assistant
from gearinspect.ai.tools import RUN, SourceBook
from gearinspect.ai.provider import AICancelled
from gearinspect.domain import notation
from gearinspect.knowledge_base import answer as knowledge_answer
from gearinspect.knowledge_base import router
from gearinspect.localization import Translator

_DOCUMENT = (router.KNOWLEDGE, router.COMPARE)


def reply(message: str, *, context_of: Callable[..., Any], run_tool: Any, provider: Any, tr: Translator,
          run: Any = None, scope_part: str | None = None, scope_run: str | None = None,
          history: tuple[tuple[str, str], ...] = (), cancel: Callable[[], bool] | None = None,
          previous_of: Callable[[str], Any] | None = None,
          recent: Callable[[], list[tuple[str, str, str]]] | None = None) -> assistant.AssistantAnswer:
    """``recent``: (date, name, verdict code) of the newest analyses, offered when a question is about one
    analysis and none was chosen."""
    message = (message or "").strip()
    if not message:
        raise assistant.QuestionError("QUESTION_EMPTY")
    if len(message) > router.MAX_MESSAGE:
        raise assistant.QuestionError("QUESTION_TOO_LONG")
    questions = router.split(message) or [message]
    if any(len(q) > assistant.MAX_QUESTION for q in questions):
        raise assistant.QuestionError("QUESTION_TOO_LONG")
    previous = history[-1][0] if history else ""
    answers = []
    for question in questions:
        if cancel is not None and cancel():
            raise AICancelled()
        if (recent is not None and not scope_run and not scope_part and router.needs_one_analysis(question)
                and not any(router.names_one(q) for q, _a in history)):
            answers.append(replace(which_analysis(recent(), tr), question=question))
            previous = question
            continue
        route = router.route(question, has_run=run is not None, previous=previous)
        answer = _one(question, route, context_of=context_of, run_tool=run_tool, provider=provider, tr=tr, run=run,
                      scope_part=scope_part, scope_run=scope_run, history=history, cancel=cancel, previous_of=previous_of)
        answers.append(replace(answer, question=question))
        previous = question
    if len(answers) == 1:
        return answers[0]
    text = "\n\n".join(f"{n}. {a.question}\n{a.text}" for n, a in enumerate(answers, 1))
    first = next((a for a in answers if a.origin.startswith("AI:")), answers[0])
    return assistant.AssistantAnswer(
        text, tuple(s for a in answers for s in a.sources), first.origin, tuple(c for a in answers for c in a.calls),
        None, first.kind, None, sum(a.attempts for a in answers), parts=tuple(answers))


def _one(question: str, route: router.Route, *, context_of: Callable[..., Any], run_tool: Any, provider: Any,
         tr: Translator, run: Any, scope_part: str | None, scope_run: str | None,
         history: tuple[tuple[str, str], ...], cancel: Callable[[], bool] | None,
         previous_of: Callable[[str], Any] | None = None) -> assistant.AssistantAnswer:
    def records(*, scoped: bool, earlier: tuple[tuple[str, str], ...] = history) -> assistant.AssistantAnswer:
        return assistant.ask(question, scope_part=scope_part if scoped else None, run_tool=run_tool,
                             provider=provider, tr=tr, cancel=cancel, history=earlier,
                             scope_run=scope_run if scoped else None)

    if route.intent == router.PREVIOUS and scope_run and previous_of is not None:
        return previous_answer(previous_of(scope_run), tr)
    if route.intent in _DOCUMENT:
        context = context_of(question, part_code=scope_part, route=route, cancel=cancel)
        own = None if context.named else definition(question, route, tr)
        if context.passages or context.named:
            answer = knowledge_answer.answer_from_documents(question, context, provider=provider, tr=tr,
                                                            cancel=cancel, route=route)
            return answer if own is None or answer.origin.startswith("AI:") else _with_definition(answer, own, tr)
        if own is not None and (context.library_empty or provider is None):
            return own
        # nothing in the documents: a general answer, without the analysis, and said to be unverified
        answer = records(scoped=False, earlier=())
        if not answer.origin.startswith("AI:"):
            return own or answer
        if context.library_empty:
            return answer
        note = tr.t("kb.general_answer")
        main = answer.shown_text + "\n\n" + note
        return replace(answer, text=answer.text + "\n\n" + note, main_text=main,
                       sections=(*answer.sections, ("kb_note", (note,))))
    answer = records(scoped=True)
    context = context_of(question, run=run, part_code=scope_part, route=route, cancel=cancel)
    return knowledge_answer.extend(answer, context, question, provider=provider, tr=tr, cancel=cancel, route=route)


# -- answers the program gives itself ---------------------------------------------------------------
def which_analysis(rows: list[tuple[str, str, str]], tr: Translator) -> assistant.AssistantAnswer:
    """The question is about one analysis and none was chosen: ask, and name the newest ones."""
    lead = tr.t("assistant.which.lead" if rows else "assistant.which.none")
    names = tuple(f"{date} · {name} · " + (tr.t(f"verdict.{code}") if tr.has(f"verdict.{code}") else code)
                  for date, name, code in rows)
    sections = (("answer", (lead,)), *((("recent_runs", names),) if names else ()))
    text = assistant.compose([(k, list(v)) for k, v in sections], tr)
    return assistant.AssistantAnswer(text, (), assistant.SOURCE_DETERMINISTIC, (), None, assistant.KIND_WHICH,
                                     sections=sections, main_text=text)


def definition(question: str, route: router.Route, tr: Translator) -> assistant.AssistantAnswer | None:
    """"What is Fα?" / "What is the difference between Fα and ffα?" from the program's own parameter table."""
    ids = [c.id for c in route.concepts if c.id in notation.BY_NOTATION_ID]
    if not ids or not (route.intent == router.COMPARE or router.asks_definition(question)):
        return None
    views = [notation.view(i) for i in dict.fromkeys(ids)]
    note = tr.t("assistant.definition.note")
    tables: tuple = ()
    if len(views) == 1:
        v = views[0]
        lines = (f"{v.symbol} — {v.description(tr.language)}",)
        sections: tuple = (("answer", lines), ("kb_note", (note,)))
    else:
        rows = tuple((v.symbol, v.name(tr.language) or "", (v.description(tr.language) or "").partition(": ")[2]
                      or v.description(tr.language) or "") for v in views)
        header = tuple(tr.t(f"assistant.col.{k}") for k in ("parameter", "name", "meaning"))
        sections = (("definitions", tuple(f"{a} ({b}): {c}" for a, b, c in rows)), ("kb_note", (note,)))
        tables = (("definitions", header, rows),)
    text = assistant.compose([(k, list(v)) for k, v in sections], tr)
    return assistant.AssistantAnswer(text, (), assistant.SOURCE_DETERMINISTIC, (), None, assistant.KIND_DEFINITION,
                                     sections=sections, main_text=text, tables=tables)


def _with_definition(answer: assistant.AssistantAnswer, own: assistant.AssistantAnswer,
                     tr: Translator) -> assistant.AssistantAnswer:
    """The passages of the library without a usable explanation of the model: the program's description first."""
    if any(k == "kb_compare" for k, _v in answer.sections):
        return answer
    mine = dict(own.sections)
    first = [*mine.get("answer", ()), *(f"{x}" for x in mine.get("definitions", ())), *mine["kb_note"]]
    by_key = dict(answer.sections)
    lines = (*first, "", *by_key.get("answer", ()))
    sections = (("answer", lines), *((k, v) for k, v in answer.sections if k != "answer"))
    main, details = assistant.layout(sections, tr, answer.main_also, answer.folded)
    return replace(answer, sections=sections, main_text=main, details_text=details,
                   text=assistant.compose([(k, list(v)) for k, v in sections], tr))


MAX_CHANGES = 3


def previous_answer(found: Any, tr: Translator) -> assistant.AssistantAnswer:
    """The analysis in view against the previous one of its part. ``found``: a RunComparison, or a reason."""
    t = tr.t
    if isinstance(found, str) or found is None:
        text = t("assistant.previous.no_part" if found == "NO_PART" else "assistant.previous.none")
        return assistant.AssistantAnswer(text, (), assistant.SOURCE_DETERMINISTIC, (), None, assistant.KIND_PREVIOUS,
                                         sections=(("answer", (text,)),), main_text=text)
    book = SourceBook()
    for row in (found.now, found.before):
        book.add(RUN, row.id, row.file_name or row.id[:8], date=row.created_at)

    def verdict(code: str) -> str:
        return t(f"verdict.{code}") if tr.has(f"verdict.{code}") else "—"

    def used(value: int | None) -> str:
        return "—" if value is None else f"%{value}" if tr.language == "tr" else f"{value} %"

    def points(value: int | None) -> str:
        return "" if value is None else t("assistant.previous.points", points=f"{value:+d}" if value else "0")

    lead = t("assistant.previous.lead", date=str(found.before.created_at)[:10], before_out=found.before_outside,
             now_out=found.now_outside, before_n=found.before_comparable, now_n=found.now_comparable,
             before=verdict(found.before.program_verdict), now=verdict(found.now.program_verdict))
    rows = tuple((f"{notation.view(p.parameter_id).symbol}", used(p.before_pct), used(p.now_pct), points(p.points))
                 for p in found.parameters)
    lines = tuple(t("assistant.previous.row", symbol=a, before=b, now=c, change=f" ({d})" if d else "")
                  for a, b, c, d in rows)
    changed = [m for m in found.measurements if m.before_um != m.now_um][:MAX_CHANGES]
    assessment = [t("assistant.previous.largest", items="; ".join(
        t("assistant.previous.item", symbol=notation.view(m.parameter_id).symbol, tooth=m.tooth,
          flank=t(f"finding.flank.{m.flank}") if tr.has(f"finding.flank.{m.flank}") else "", before=f"{m.before_um:f}",
          now=f"{m.now_um:f}") for m in changed))] if changed else []
    missing = [t("assistant.previous.piece")]
    if found.limits_differ:
        missing.insert(0, t("assistant.previous.limits"))
    sections = tuple((k, tuple(v)) for k, v in (("answer", (lead,)), ("compare_rows", lines),
                                                ("assessment", assessment), ("uncertainties", missing)) if v)
    header = tuple(t(f"assistant.col.{k}") for k in ("parameter", "before", "now", "change"))
    text = assistant.compose([(k, list(v)) for k, v in sections], tr)
    return assistant.AssistantAnswer(text, book.all(), assistant.SOURCE_DETERMINISTIC, (), None,
                                     assistant.KIND_PREVIOUS, sections=sections, main_text=text,
                                     tables=(("compare_rows", header, rows),) if rows else ())
