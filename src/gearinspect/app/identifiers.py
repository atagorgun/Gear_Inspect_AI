"""Names in the records that identify a part, a customer or a person (for ``ai.outgoing.Anonymizer``).

Read-only. Also reads the part and serial numbers printed in the reports from the stored snapshots.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Engine, select

from gearinspect.persistence import schema as s

_SNAPSHOT_KEYS = {"part_number_raw": "PARCA", "serial_raw": "SERI", "customer_raw": "MUSTERI",
                  "operator_raw": "KISI", "project_raw": "PROJE", "order_raw": "SIPARIS"}
_VALUE_FIELDS = {"customer": "MUSTERI", "name": "PARCA", "project": "PROJE", "program": "PROJE"}
MAX_RUNS = 500  # the newest analyses; older part codes are normally also in the parts library


def _walk(value: Any, out: list[tuple[str, str]]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _SNAPSHOT_KEYS and isinstance(item, str):
                out.append((_SNAPSHOT_KEYS[key], item))
            elif isinstance(item, dict | list):
                _walk(item, out)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, dict | list):
                _walk(item, out)


def identifying_terms(engine: Engine, user: str = "") -> list[tuple[str, str]]:
    """(label, text) of every known name; the longest is replaced first."""
    out: list[tuple[str, str]] = [("KISI", user)] if user else []
    with engine.connect() as conn:
        out += [("PARCA", r[0]) for r in conn.execute(select(s.parts.c.raw_code))]
        out += [("PARCA", r[0]) for r in conn.execute(select(s.parts.c.normalized_code))]
        for key, text in conn.execute(select(s.part_values.c.field_key, s.part_values.c.value_text)):
            if text and key in _VALUE_FIELDS:
                out.append((_VALUE_FIELDS[key], text))
        for table, column in ((s.parts, "created_by"), (s.corrections, "author"), (s.part_notes, "author"),
                              (s.part_links, "author"), (s.drawing_reviews, "author")):
            out += [("KISI", r[0]) for r in conn.execute(select(table.c[column]).distinct())]
        # the names of report and drawing files; library documents keep their titles (they are the sources)
        library = select(s.library_documents.c.document_id)
        for (name,) in conn.execute(select(s.documents.c.original_name).where(s.documents.c.id.not_in(library))):
            out.append(("DOSYA", name))
            stem = name.rsplit(".", 1)[0]
            if any(c.isdigit() for c in stem) and len(stem) >= 6:
                out.append(("DOSYA", stem))
        rows = conn.execute(select(s.analysis_runs.c.snapshot_json).order_by(
            s.analysis_runs.c.created_at.desc()).limit(MAX_RUNS))
        for (text,) in rows:
            try:
                _walk(json.loads(text), out)
            except ValueError:
                continue
    return [(label, text) for label, text in dict.fromkeys(out) if text and text.strip() not in ("-", "—", "program")]
