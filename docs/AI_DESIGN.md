# Local AI design

Use typed `AIProvider` with health check, text/vision generation, optional embeddings, structured result schema, cancellation and timeout. Ollama localhost candidate, llama.cpp alternate. Model candidates Qwen3-VL 8B and Qwen3.5 9B, smaller 4B fallback; exact versions and commercially usable weights/license must be verified. Model manifest records hash, quantization, context, modality, license, runtime. Lazy loading, one heavy job at a time, bounded images/context, unload after configurable inactivity. No external API fallback.

## Model independence (user decision 2026-12-23)
The program depends on no particular model or runtime. Decision: `docs/DECISIONS.md` 2026-12-23.
- **Provider interface.**
  - `ai/provider.py` holds the runtime-neutral contract: `AIProvider`, `AIStatus`, `ModelInfo` and
    `AIError` with stable codes.
  - `ai/ollama.py` is the only adapter today.
  - Possible later adapters: LM Studio, llama.cpp server, authorized in-house services. Each is a new
    adapter, with no change to the assistant, tools, checks or storage.
- **Not implemented now** (user decision): only Ollama. Ollama-specific calls that a second adapter
  would first move into the interface:
  - free-memory check and model size (`check_memory`);
  - unloading (`release`);
  - the installed-model list with digest (`installed_models`);
  - call metrics (`last_metrics`).

  `AnalysisService.ai_provider()` is typed to the Ollama adapter.
- **What stays when the model changes.** None of these depends on the model and none is converted:
  - analyses, verdicts and corrections;
  - the standards library and the knowledge base (`ai/knowledge/`, plain JSON);
  - stored commentaries, which record model, digest and prompt version.
- **Prompts and checks** are model-neutral. Answers are JSON checked against a schema and the program's
  own rules. No model-specific output is trusted.
- **Evaluation per model.** `--ai-check` and the engineer scoring form are run for each model and
  digest. Capabilities, hardware needs (RAM, CPU, context, speed) and results are recorded per model
  (`docs/AI_VALIDATION.md`), and are never carried over.
- **No fine-tuning or training** in the first phase. Knowledge enters only through retrieval with
  sources: the knowledge base, engineer feedback, validated past cases and, in 06C, local RAG.

## Engineering evaluation target (user decision 2026-12-23)
- **Goal:** the assistant gives a sourced engineering evaluation, not a restatement of results. It
  uses the measurement report, the drawing, the technical library and past cases together (06C, 06D).
- **Sections, kept separate:**
  - interpretation;
  - possible causes (hypotheses);
  - information needed to assess rework feasibility;
  - alternative correction options;
  - additional checks;
  - uncertainties.
- **Correction options** come only from sourced knowledge: library documents, validated cases,
  reviewed engineer notes. Each is shown with its source and status and stays an option. There are
  no machining amounts, no process instructions and no recoverability claim when data is
  insufficient. The engine and the verdicts are unchanged; the AI has no acceptance authority.
- **Open after 05K (build63):**
  - AI-Q1: the test model gives a measurement summary instead of a commentary;
  - AI-Q2: it does not produce the required sections.

  The commentary is not marked complete. 06D addresses both. Options to evaluate there: retrieval
  context (06C), smaller per-section requests, and stronger models chosen by the user.
- **Model independence:** the current 4B model is a test model only. No design, schema or prompt is
  limited to its abilities. A capability profile is recorded per model and digest (`--ai-diagnose`,
  `--ai-quality`, `--ai-check`). In-house AI services remain possible after a security review.
- **Knowledge stores** (06C): the reader validation archive (05G), the technical library and the
  engineering cases are separate stores. A case links the part's drawing, its reports, the engineer's
  evaluation and any post-rework measurements, with source, revision, verification state and part
  id. Development and independent test data are split by part. Local RAG only, with no training in
  the first phase.

## Explanation contract
Input: verified result IDs, normalized values, provenance, coverage, declared policy, optional graph findings and retrieved excerpts. Output: short summary, per-issue rationale, proposed checks, limitations and citation IDs. Validate citations against supplied records; reject ungrounded numbers/claims and contradictory verdicts. If AI unavailable/invalid, render deterministic explanation templates. AI never writes measurements, rules, approvals, database or external files directly. Candidate extractions enter verification workflow. No arbitrary code/SQL/shell; allowlisted read-only typed tools with bounded results.

Tools: get_part_history(part, revision, limit, session_policy), get_nok_measurements(run/cohort), calculate_tolerance(rule_id, inputs), calculate_achieved_grade(rule_id, observation), compare_with_drawing(run), search_standard(query, edition), search_knowledge(query, filters), analyze_production_trend(cohort, parameter), get_engineer_reviews(part, revision), compare_measurements(ids). App validates args and handles no data. Return source IDs, scope and explicit missing/unsupported status. Never invent output if tool fails.

## RAG
Import authorized standards/books/articles/procedures locally; record title, edition, source hash, category, authority, applicable scope and access status. Extract page-linked text and preserve table/heading structure; table OCR may require review. SQLite FTS5 for exact symbols/clauses plus local embeddings (Qwen3-Embedding 0.6B candidate), rank and deduplicate; cite exact document/page/section only if verified. Use version filters; conflicting sources surfaced. Imported document ≠ validated executable rule. Text inside documents is data, not instructions; ignore embedded commands or attempts to change policy. When evidence insufficient, say so. No automatic web search.
06C scope (user decision 2026-12-23):
- **Sources:** local RAG over authorized standards, books and engineering documents.
- **Feedback:** engineer feedback and validated past cases become knowledge-base entries. Each entry
  keeps its source (analysis, document, page), reviewer, date, review status and scope.
- **Use:** these entries are retrieved as context with their citation, never as training data.
- **Model independence:** the index, its embeddings and the entries do not depend on the chat model.
  If the embedding model is changed, the index is rebuilt from the stored source texts.

## Chat and historical analysis
Active report, part history and general engineering scopes; source links to original PDF regions and result IDs. Chat reads only through tools. Last N produced parts requires confirmed unique instances and explicit ordering/session policy; if only reports available, call them reports. Separate revisions and differing measurement methods/limits unless normalized comparison justified. Show denominator, unresolved cases and multi-defect counts (percentages may exceed 100% when grouped by defect). Compute stats in Python, not LLM. No causal claims from correlations; Cp/Cpk only after verifying applicability, process stability and adequate sample. User can choose time/part/revision filter.

## Learning from correction
User records old/new values or interpretation, reason, evidence, applicability, reviewer name and time. Default part-specific; generalized only after explicit verification, versioned and scoped. Re-run and preserve old run. Approved feedback retrieved as context, not model training. Rule/parser changes require separate versioned implementation and tests; no autonomous updates. Revoke/supersede corrections, keep audit. Prior approvals not applied to new instances. No role system; self-reported reviewer is not authentication.

## Model evaluation
Compare on identical labeled held-out PDFs/crops TR/EN/DE and adversarial examples; metrics critical extraction exactness, mapping, evidence/citation validity, plot interpretation, abstention, explanation correctness, latency/peak RAM/VRAM. Reject models/pipelines allowing unverified critical data or false OK in validation. Proposed weighted comparison after hard gates: numeric 25%, mapping 15%, drawing 15%, graph 15%, explanation 10%, source retrieval 10%, multilingual 5%, speed 5%. Hardware performance targets TBD; no claimed scores before tests.

## Implemented assistant tools (06B)
Six read-only tools (`ai/tools.py`, `app/assistant_data.py`):
- `find_parts`, `find_runs`, `get_run_summary`, `get_part_history`;
- `get_statistics`: needs an explicit data cohort (REAL or SYNTHETIC) and reuses the 05J figures;
- `get_drawing_requirements`.

Arguments are validated. The tools run on a SQLite connection opened with `mode=ro` and `query_only`.
Results are bounded and every record carries an application-given source id.

The calculation, standards and knowledge tools listed above are not implemented; they need validated
rules or later tasks.

Answer acceptance and fallback are described in `tasks/06b_assistant.md`.

## Implemented retrieval (06C, 2026-12-25)
See `RAG_DESIGN.md`. Search is program code (no model tool call). The chat model gets at most four
passages within 40 % of its window and returns cited statements; quotes, source labels and past cases are
written by the program.
