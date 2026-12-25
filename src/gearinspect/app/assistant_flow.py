"""06C.1: one message, one answer per question in it. The route decides what a question may use: the
records, the documents (the named one only) or both; a chosen analysis does not turn every question
into a question about it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from gearinspect.ai import assistant
from gearinspect.ai.provider import AICancelled
from gearinspect.knowledge_base import answer as knowledge_answer
from gearinspect.knowledge_base import router
from gearinspect.localization import Translator

_DOCUMENT = (router.KNOWLEDGE, router.COMPARE)


def reply(message: str, *, context_of: Callable[..., Any], run_tool: Any, provider: Any, tr: Translator,
          run: Any = None, scope_part: str | None = None, scope_run: str | None = None,
          history: tuple[tuple[str, str], ...] = (),
          cancel: Callable[[], bool] | None = None) -> assistant.AssistantAnswer:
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
        route = router.route(question, has_run=run is not None, previous=previous)
        answer = _one(question, route, context_of=context_of, run_tool=run_tool, provider=provider, tr=tr, run=run,
                      scope_part=scope_part, scope_run=scope_run, history=history, cancel=cancel)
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
         history: tuple[tuple[str, str], ...], cancel: Callable[[], bool] | None) -> assistant.AssistantAnswer:
    def records(*, scoped: bool, earlier: tuple[tuple[str, str], ...] = history) -> assistant.AssistantAnswer:
        return assistant.ask(question, scope_part=scope_part if scoped else None, run_tool=run_tool,
                             provider=provider, tr=tr, cancel=cancel, history=earlier,
                             scope_run=scope_run if scoped else None)

    if route.intent in _DOCUMENT:
        context = context_of(question, part_code=scope_part, route=route, cancel=cancel)
        if context.passages or context.named:
            return knowledge_answer.answer_from_documents(question, context, provider=provider, tr=tr,
                                                          cancel=cancel, route=route)
        # nothing in the documents: a general answer, without the analysis, and said to be unverified
        answer = records(scoped=False, earlier=())
        if context.library_empty or not answer.origin.startswith("AI:"):
            return answer
        note = tr.t("kb.general_answer")
        main = answer.shown_text + "\n\n" + note
        return replace(answer, text=answer.text + "\n\n" + note, main_text=main,
                       sections=(*answer.sections, ("kb_note", (note,))))
    answer = records(scoped=True)
    context = context_of(question, run=run, part_code=scope_part, route=route, cancel=cancel)
    return knowledge_answer.extend(answer, context, question, provider=provider, tr=tr, cancel=cancel, route=route)
