"""05K: stored AI commentary of analyses (append-only; table ``ai_commentaries``, migration 0009).

Nothing here updates or deletes a row: a new comment is a new row, and every earlier comment of a
run stays readable. A comment belongs to one analysis version (run id); comments are never copied
to a corrected run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import Engine, literal_column, select

from .schema import ai_commentaries

TRIGGERS = ("AUTO", "MANUAL")
STATUSES = ("DONE", "SKIPPED", "FAILED")


@dataclass(frozen=True, slots=True)
class Commentary:
    id: str
    created_at: str
    run_id: str
    language: str
    trigger: str
    status: str
    reason: str | None
    origin: str
    model: str | None
    model_digest: str | None
    prompt_version: str
    program_version: str
    question: str
    text: str
    sections: tuple[tuple[str, tuple[str, ...]], ...]
    sources: tuple[dict[str, Any], ...]
    settings: dict[str, Any]
    author: str

    @property
    def from_model(self) -> bool:
        return self.status == "DONE" and self.origin.startswith("AI:")


class CommentaryRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, *, run_id: str, language: str, trigger: str, status: str, reason: str | None, origin: str,
            model: str | None, model_digest: str | None, prompt_version: str, program_version: str, question: str,
            text: str, sections: Any, sources: list[dict[str, Any]], settings: dict[str, Any],
            author: str) -> Commentary:
        if trigger not in TRIGGERS or status not in STATUSES:
            raise ValueError("COMMENTARY_INVALID")
        row = {"id": str(uuid4()), "created_at": datetime.now(timezone.utc).isoformat(), "run_id": run_id,
               "language": language, "trigger": trigger, "status": status, "reason": reason, "origin": origin,
               "model": model, "model_digest": model_digest, "prompt_version": prompt_version,
               "program_version": program_version, "question": question, "text": text,
               "sections_json": json.dumps([[k, list(v)] for k, v in sections], ensure_ascii=False),
               "sources_json": json.dumps(sources, ensure_ascii=False),
               "settings_json": json.dumps(settings, ensure_ascii=False, sort_keys=True), "author": author}
        with self._engine.begin() as conn:
            conn.execute(ai_commentaries.insert().values(**row))
        return _from_row(row)

    def for_run(self, run_id: str) -> list[Commentary]:
        """Every comment of the run, oldest first."""
        with self._engine.connect() as conn:
            rows = conn.execute(select(ai_commentaries).where(ai_commentaries.c.run_id == run_id)
                                .order_by(ai_commentaries.c.created_at,
                                          literal_column("ai_commentaries.rowid"))).mappings().all()
        return [_from_row(dict(r)) for r in rows]


def _from_row(r: dict[str, Any]) -> Commentary:
    return Commentary(
        id=r["id"], created_at=r["created_at"], run_id=r["run_id"], language=r["language"], trigger=r["trigger"],
        status=r["status"], reason=r["reason"], origin=r["origin"], model=r["model"],
        model_digest=r["model_digest"], prompt_version=r["prompt_version"], program_version=r["program_version"],
        question=r["question"], text=r["text"],
        sections=tuple((k, tuple(v)) for k, v in json.loads(r["sections_json"])),
        sources=tuple(json.loads(r["sources_json"])), settings=json.loads(r["settings_json"]), author=r["author"])
