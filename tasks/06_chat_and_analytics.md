# S6 — Chat, history analytics, approved learning

> **Superseded (2026-12-18, later the same day).** Replaced by `tasks/06_local_ai.md` (06A, 06B, 06C). Kept for history.

> **Adjusted (2026-12-18).** Deterministic history statistics (cohort, denominator, repeats, NOK breakdown, trends) are delivered by 05J and reused here; chat tools read them, never recompute verdicts. Approved feedback retrieval must not read the Reference Data Archive's independent-validation or hold-out sets. Starts only after 05K and user approval.

Read AI_DESIGN, DATABASE, SECURITY. Build allowlisted read-only tools and typed validation; active report, part history and general engineering chat scopes. FTS + local embedding if validated; grounded citations and fallback. Implement history analytics with explicit cohort and repeated measurement/identity/revision rules, NOK breakdown, parameter trends and data gaps. Compute with Python, not LLM. Add approved feedback retrieval scoped by applicability, version and revocation; no fine-tuning or autonomous rule change. No causal diagnosis from measurement history alone.

Tests: T15, T22–T23, T25–T28, T30; mocked malicious tool args, invented sources, repeated part reports, multi-defect counts, unsupported calculations. Gate: grounded offline chat and correct reproducible statistics, correction audit preserved. Update PROGRESS and stop.
