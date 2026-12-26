# 06C — Local engineering knowledge base and sourced AI (design and plan)

Offline retrieval over the documents on the "Standards and documents" page. No cloud, no training, no
new Python dependency. Branch `claude/gallant-maxwell-v0pkar`, stacked on PR #25.

## What exists and is reused
- `library_documents` / `library_pages` (append-only) with FTS5 page search: stays. Documents already
  imported are indexed from their stored originals; nothing has to be uploaded again.
- `DocumentStore`, the offline Tesseract OCR (optional), the PDF viewer (page and region), the Ollama
  provider, context budgets, the findings-only commentary (04G), the Reference Data Archive and part records.

## Layers
1. **Ingestion** (`knowledge_base/indexer.py`): background, page by page, progress, cancel, resume from
   the next page. Page text is appended to `library_pages` once; chunks go to rebuildable index tables.
2. **Chunking** (`knowledge_base/chunker.py`): by headings, clause numbers, paragraphs and tables; never a
   fixed cut through a table. Table chunks keep caption, header row and footnotes. Tables and formulas that
   cannot be read reliably are flagged. No numeric rule is ever derived from a chunk.
3. **Search** (`knowledge_base/search.py`): FTS5 (BM25) with TR/EN/DE engineering term expansion, plus
   optional embeddings from a local Ollama embedding model chosen by the user (reciprocal rank fusion).
   Without an embedding model, or without FTS5, search still works. Vectors are keyed by model and digest;
   changing the model needs only new vectors, not a new text index. A different chat model changes nothing.
4. **Retrieval for an analysis** (`knowledge_base/retrieval.py`): the program builds the query from the
   stored run (brand, parameters outside or near the limit, standard and edition printed on the report or
   drawing). A year that is not printed is never assumed. Few passages, within the token budget.
5. **Sources and claims**: the program numbers sources (K1, K2 …) and takes title, edition, page and clause
   from the index. Quoted passages are verbatim. The model's own text is shown separately as interpretation
   and is rejected if it states numbers or references that the passages do not contain. No result, limit or
   verdict can change. Document text is data, never an instruction.
6. **Past cases** (`knowledge_base/cases.py`): recorded analyses, human dispositions and engineer part notes
   only; one entry per part (repeat measurements are not independent examples); stored AI commentaries are
   never fed back.

## Storage (migration 0010, additive)
- `library_settings` (append-only): the latest row per document holds edited metadata, AI use, archived.
- `kb_state`, `kb_chunks`, `kb_fts`, `kb_vectors`: derived and rebuildable; archiving removes a
  document from them. Originals are kept (nothing the user added is destroyed).

## Models, dependencies, size
- Embedding model: optional, installed by the user in Ollama (the program downloads nothing). Cosine
  similarity uses the standard library. No new package; the EXE grows only by program code.
- Licences of any embedding model are the user's to check, as for chat models.

## Context budget (chat model)
The source call is separate from the findings-selection call. Passages (at most 4, each at most 900
characters) may take at most 40 % of the configured window (`SOURCE_SHARE`); the rest is instructions
and the reply. The estimate is the one of `ai/context_budget.py`; a passage that does not fit is left
out or shortened.

## What is not done (2026-12-25)
- Formulas and complex tables are not reconstructed from PDF; they are flagged. Heading and table
  detection was tried on synthetic documents only.
- Retrieval does not use the report template or the gear type. Past cases do not use gear type,
  geometry, manufacturing method, corrective action or a before/after link: the last three are not
  recorded anywhere yet.
- Contradictions between sources are not detected. Several sources are listed side by side, each with
  its own title and edition, and the reader compares them.
- Reliability is the category and the authority level the user gives a document. There is no separate
  "source verified by an engineer" state, and ranking does not weigh authority.
- The check on the model's sentences rejects numbers, standard references and approval words that the
  cited passage does not contain. It cannot tell whether a sentence without them really follows from the
  passage; the verbatim quote is shown for that.
- No model (chat or embedding) was run in development. `SEMANTIC_FLOOR` (0.45) is untuned. Models that
  need query/passage prefixes get none.
- The glossary is a draft until an engineer reviews it.
- The ROADMAP 06C row also names AI-assisted document reading (with 04D) and separate knowledge/case
  stores with split by part; this package does not include AI reading.

## Order of work
1 schema, chunking, indexing → 2 search and embeddings → 3 analysis, assistant, cases, citations, Excel →
4 page and settings → 5 tests, RAG test group, documents, CI, EXE, pull request.

## 06C.1 — routing, named sources, support (2026-12-25)
- `router.split` / `router.route`: questions of one message and, for each, KNOWLEDGE, COMPARE (documents
  only), RECORDS (records only), INTERPRET, MIXED (both), PAST, GENERAL. A named standard, edition or
  book makes it a document question (MIXED when it is about the report).
- `scope.resolve`: the documents of the named source, or a note that it is missing.
- `quality.problem`: contents, licence text, bare numbers or table rules, garble and header-less tables are
  no evidence. Applied at search time, so existing indexes need no rebuild.
- `answer.check_support`: quote in passage, no other source named, no absence claim, parameters in passage.
- `app/rag_check.py`: eleven measures (synthetic) and the library mode; reports in `logs/`, never uploaded.

## 06C.2 — reading and quotes (2026-12-26)
- Index version 2, built again from the stored files in the background; no new upload.
- Two-column pages are read column by column; repeated heads and page numbers are removed; clauses are split at
  their numbers and keep their parent; formula and table passages are kept whole and flagged.
- The program numbers the sentences of a passage. The model cites a number and the program fetches the quote, so a
  quote cannot be invented. One retry, then the source text itself is shown.
- A national adoption (for example a DIN EN ISO number) is a candidate for the named standard and is called so.
- Pages without text can be read again. Possible duplicates are shown, never deleted.
- The source check counts an empty result as a failure.

## Answer shapes (2026-12-26)
Definition, comparison of two parameters, reasons of a verdict, top measurements, flanks, teeth, production
checks, comparison with the previous analysis of the part, detailed comment. The program writes numbers and
tables from the records; the model selects findings or, if allowed, adds a checked assessment of its own.
A question about "the report" without a chosen analysis is answered with a question.
