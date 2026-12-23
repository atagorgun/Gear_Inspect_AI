# 05K — Integration (started 2026-12-22, user decision)

Scope (`tasks/05_ui_and_data_management.md`, `tasks/06_local_ai.md`):
- performance and disk checks;
- CI, build, smoke test and self-test;
- Turkish manual test guide and EXE;
- upgrade test with an existing data folder;
- AI off / unavailable / on.

Added by the user on 2026-12-22: the validations that need a real local model. The user is contacted
for the choice, download and installation of the model; no large download without approval.

## Delivered
- `--ai-check` (`app/ai_validation.py`, `docs/AI_VALIDATION.md`): validates a real local model with
  synthetic data. The packaged program is tested with it at build time (no model, exit 3).
- `tests/test_05k_ai_validation.py`: the harness detects an approving model, handles an unreachable
  runtime and refuses a remote endpoint; CLI exit codes.
- `tests/test_05k_integration.py`:
  - a 0.2-era data folder (schema 0004, stored analyses) upgrades with a backup, and every analysis
    is byte-identical;
  - the whole program (every page, part creation with the session author, assistant state,
    explanation, unchanged verdicts) with AI off, unavailable and on;
  - a coarse start and page-switch time guard with 40 analyses.
- Disk and performance figures in `docs/PROGRESS.md`.
- `docs/MANUAL_TEST_05K.md` (Turkish).

## Waiting for the user
- Model choice, licence review and download approval.
- Then `--ai-check` on the Windows test PC (`docs/MANUAL_TEST_05K.md`, section B).

05K is not complete until that run has been reported.

## Closed (2026-12-23, user decision)
- 05K integration is **closed**. Build62 and build63 short diagnoses passed: two consecutive questions
  and the commentary were answered by the model, and the memory guard works.
- The engineering commentary quality is **not complete** and stays open in 06D (AI-Q1, AI-Q2).
- Build63 `--ai-quality`: 1 of 6 scenarios met every measure (`docs/AI_VALIDATION.md`).
