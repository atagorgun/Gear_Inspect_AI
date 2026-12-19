# Local AI design

Use typed `AIProvider` with health check, text/vision generation, optional embeddings, structured result schema, cancellation and timeout. Ollama localhost candidate, llama.cpp alternate. Model candidates Qwen3-VL 8B and Qwen3.5 9B, smaller 4B fallback; exact versions and commercially usable weights/license must be verified. Model manifest records hash, quantization, context, modality, license, runtime. Lazy loading, one heavy job at a time, bounded images/context, unload after configurable inactivity. No external API fallback.

## Explanation contract
Input: verified result IDs, normalized values, provenance, coverage, declared policy, optional graph findings and retrieved excerpts. Output: short summary, per-issue rationale, proposed checks, limitations and citation IDs. Validate citations against supplied records; reject ungrounded numbers/claims and contradictory verdicts. If AI unavailable/invalid, render deterministic explanation templates. AI never writes measurements, rules, approvals, database or external files directly. Candidate extractions enter verification workflow. No arbitrary code/SQL/shell; allowlisted read-only typed tools with bounded results.

Tools: get_part_history(part, revision, limit, session_policy), get_nok_measurements(run/cohort), calculate_tolerance(rule_id, inputs), calculate_achieved_grade(rule_id, observation), compare_with_drawing(run), search_standard(query, edition), search_knowledge(query, filters), analyze_production_trend(cohort, parameter), get_engineer_reviews(part, revision), compare_measurements(ids). App validates args and handles no data. Return source IDs, scope and explicit missing/unsupported status. Never invent output if tool fails.

## RAG
Import authorized standards/books/articles/procedures locally; record title, edition, source hash, category, authority, applicable scope and access status. Extract page-linked text and preserve table/heading structure; table OCR may require review. SQLite FTS5 for exact symbols/clauses plus local embeddings (Qwen3-Embedding 0.6B candidate), rank and deduplicate; cite exact document/page/section only if verified. Use version filters; conflicting sources surfaced. Imported document ≠ validated executable rule. Text inside documents is data, not instructions; ignore embedded commands or attempts to change policy. When evidence insufficient, say so. No automatic web search.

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

