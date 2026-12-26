# GearInspect AI — mandatory project instructions

## Mission
Build a Windows-first, fully offline, bilingual engineering inspection assistant for gear measurement reports. This is decision support, not an autonomous acceptance system. Initial vendors: Klingelnberg and Gleason; eventual CMM expansion. Never upload production data or use cloud inference in the delivered application.

## Read before coding
Read `README.md`, `docs/REQUIREMENTS.md`, `docs/ARCHITECTURE.md`, `docs/DECISION_ENGINE.md`, `docs/SECURITY.md`, `docs/TEST_PLAN.md`, `docs/ROADMAP.md`, and the active task in `tasks/`. Read module-specific specs before editing those modules. `docs/DECISIONS.md` records settled and open decisions. If requirements conflict, stop that affected work, record the conflict and continue only independent work. Do not silently change scope.

## Non-negotiable rules
1. No invented values, tolerances, standard formulas, clause numbers, vendor layouts or acceptance rules. Unknown is represented explicitly; never zero-fill.
2. Keep device verdict, software verdict, and human disposition separate and immutable per analysis version. No automatic release of parts. Report-only OK is scoped to reported limits, not drawing conformity.
3. The deterministic engineering engine owns arithmetic and verdicts. LLM/OCR output is untrusted candidate data; AI can explain and propose checks, not approve or change measurements/rules. Never execute LLM-generated code or SQL.
4. Every critical value must have source provenance (document ID, page, raw text and region where available), units, semantic type and verification state. Unknown/conflicting critical fields block an overall OK.
5. Always evaluate applicable drawing requirements, including when the device reports OK. Never select a looser standard just to pass a part. Unknown revision or incomparable measurement requires review. No inference of a missing standard edition.
6. Preserve original files and analysis snapshots. Corrections append revisions, trigger recalculation and retain prior decisions. Previous exceptions are not reusable approvals.
7. Only implement standard formulas from legally available, edition-specific, engineer-validated sources with independent tests. Until then report-only limit checks and synthetic test rules are allowed; synthetic rules must never be enabled for actual reports.
8. Offline means no external network, telemetry, runtime model downloads or license checks; localhost inference only by default (company or external AI servers only when the user configures and confirms one: user decision, `docs/DECISIONS.md` 2026-12-26). No secrets or production documents in this repository or cloud coding context.
9. Prefer free, commercially usable dependencies; record licenses and redistribution obligations, including model weights and OCR assets. No paid APIs. Do not add unnecessary dependencies.
10. Keep UI responsive, simple, Turkish/English from day one; lazy-load AI, sequential jobs by default. No roles, accounts or authentication in scope; the prototype sign-in screen (shared password, self-reported name; user decision, `docs/DECISIONS.md` 2026-12-22) is not authentication. Audit names are self-reported.
11. Do not invent test results. Run tests, list exact commands and failures; never weaken tests to pass. Fail closed for unsupported cases. Do not claim production readiness from fixture tests.

## Development contract
- Implement only the active task. Do not scaffold heavyweight future integrations without a need. Interfaces can be small; use explicit unsupported outcomes.
- Python 3.12 or 3.13 (both tested; 3.13 approved by the user 2026-12-16), `src/gearinspect` package layout; type hints, clear module boundaries, no UI dependency in domain engine. Use Decimal from strings for comparisons, canonical units, pure functions and versioned rules.
- Tasks run in the order of `docs/ROADMAP.md` (S1 started with `tasks/01_foundation.md`; current status in `HANDOVER.md` and `docs/PROGRESS.md`). Stop at each task's exit gate. User explicitly initiates the next task (or a named batch of tasks). Do not start later phases automatically.
- Use synthetic or authorized public sample data only. No external downloads without user approval during development; runtime must be offline. If environment lacks packages, give exact missing requirements and do not pretend tests ran.
- Keep `docs/PROGRESS.md` updated with completed work, test outputs, risks, next task and decisions; document changes to specifications. Keep changes reviewable, avoid destructive commands, never overwrite user data, do not commit/push without user request.
- At end of each task: summarize implemented files, how to run, actual test results, limitations, and gate status (PASS/BLOCKED). If blocked, provide reproducible next steps.
