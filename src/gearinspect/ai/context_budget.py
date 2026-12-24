"""Token budgets for one model call (P4): the system rules, earlier questions, tool data and the answer
each get their own share of the model's context window, so the input always fits.

- The window is the one the runtime will use: the configured ``num_ctx``, never more than the model's
  own maximum when the runtime reports it (``OllamaProvider.context_window``).
- Tokens are estimated from the text's structure, not from its length alone: words, digit groups,
  punctuation and non-ASCII letters (Turkish, µ, symbols) are counted separately, with a safety
  factor. After a call the runtime's real prompt token count calibrates the estimate (``calibrate``).
- Tool data is fitted by dropping whole records from the end of the longest list, with a count of
  what was left out; JSON is never cut in the middle of a value.

No tokenizer or model file is needed (offline, no new dependency).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

DEFAULT_WINDOW = 4096
SAFETY = 1.15  # estimates are kept above the real counts seen with small local models
HISTORY_SHARE = 0.10  # earlier questions get at most this share of the window
MARGIN_SHARE = 0.05  # kept free (template tokens the runtime adds around the messages)
MIN_DATA_TOKENS = 300

_PIECES = re.compile(r"[A-Za-z]+|\d+|[^\x00-\x7F]+|\S")


def estimate_tokens(text: str, ratio: float = 1.0) -> int:
    """A conservative token count for ``text`` (BPE-like vocabularies of small local models)."""
    count = 0
    for piece in _PIECES.findall(text or ""):
        ch = piece[0]
        if ch.isdigit():
            count += math.ceil(len(piece) / 2)  # numbers split into short groups
        elif ch.isascii() and ch.isalpha():
            count += math.ceil(len(piece) / 4)
        elif not ch.isascii():
            count += math.ceil(len(piece.encode("utf-8")) / 3)
        else:
            count += 1  # punctuation, quotes, brackets: one token each
    return math.ceil(count * SAFETY * max(1.0, ratio))


def dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class Plan:
    window: int
    answer: int  # reserved for the reply (num_predict)
    system: int
    question: int
    history: int  # allowed for earlier questions
    data: int  # allowed for tool data
    margin: int

    def as_dict(self) -> dict[str, int]:
        return {"window": self.window, "answer": self.answer, "system": self.system, "question": self.question,
                "history": self.history, "data": self.data, "margin": self.margin}


class Budget:
    """Shares of one model's window. ``ratio``: real/estimated tokens seen on earlier calls (>= 1)."""

    def __init__(self, window: int | None, answer_tokens: int, ratio: float = 1.0) -> None:
        self.window = int(window) if window and window > 0 else DEFAULT_WINDOW
        self.answer_tokens = int(answer_tokens)
        self.ratio = max(1.0, ratio)

    def tokens(self, text: str) -> int:
        return estimate_tokens(text, self.ratio)

    def plan(self, system: str, question: str, history: str = "", shrink: int = 0) -> Plan:
        """The shares; ``shrink`` (retries after a context error) halves the data share each time."""
        margin = math.ceil(self.window * MARGIN_SHARE)
        answer = self.answer_tokens + 32
        sys_t, q_t = self.tokens(system), self.tokens(question)
        hist = 0 if shrink else min(self.tokens(history), math.floor(self.window * HISTORY_SHARE))
        data = self.window - margin - answer - sys_t - q_t - hist
        data = math.floor(data / (2 ** shrink))
        return Plan(self.window, answer, sys_t, q_t, hist, max(0, data), margin)

    def calibrate(self, estimated: int, real: int | None) -> None:
        """Learn from the runtime's own prompt token count (never lowers the safety)."""
        if isinstance(real, int) and real > 0 and estimated > 0:
            self.ratio = max(self.ratio, real / (estimated / SAFETY / self.ratio))


def history_text(lines: list[str], allowance: int, ratio: float = 1.0) -> str:
    """The newest earlier questions that fit, whole; older ones are left out first."""
    kept: list[str] = []
    for line in reversed(lines):
        if estimate_tokens("\n".join([line, *kept]), ratio) > allowance:
            break
        kept.insert(0, line)
    return "\n".join(kept)


def fit(value: Any, allowance: int, ratio: float = 1.0) -> tuple[Any, int]:
    """``value`` made to fit ``allowance`` tokens as JSON by dropping whole list entries (the last ones of
    the longest list first, so ranked lists keep their top). Each shortened list gets an
    ``<key>_omitted`` count beside it. Returns (value, number of entries dropped). Strings are never cut."""
    value = json.loads(dump(value))  # a copy
    dropped = 0
    while estimate_tokens(dump(value), ratio) > allowance:
        target = _longest(value)
        if target is None:
            break
        parent, key = target
        lst = parent[key]
        lst.pop()
        dropped += 1
        if isinstance(parent, dict):
            parent[f"{key}_omitted"] = parent.get(f"{key}_omitted", 0) + 1
    return value, dropped


def _longest(value: Any) -> tuple[Any, Any] | None:
    best: tuple[Any, Any] | None = None
    best_len = 0

    def visit(node: Any) -> None:
        nonlocal best, best_len
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, list) and len(v) > best_len:
                    best, best_len = (node, k), len(v)
                visit(v)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if isinstance(v, list) and len(v) > best_len:
                    best, best_len = (node, i), len(v)
                visit(v)

    visit(value)
    return best
