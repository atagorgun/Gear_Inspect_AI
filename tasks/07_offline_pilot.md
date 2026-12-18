# S7 — Offline deployment and pilot verification

> **Adjusted (2026-12-18).** Independent validation uses the Reference Data Archive splits from 05G (group-level, sealed); backup/restore and upgrade tests from 05B/05K are reused. 04D (reader production validation) must be resumed and passed before any supported-scope claim.

Read SECURITY and TEST_PLAN. Pin actual dependencies and model/OCR artifacts with licenses, manifests and hashes. Package app, separate AI/OCR pack and optional authorized knowledge pack; test Windows clean offline install, no network attempts, no Python installed, uninstall preserves data, verified update/backup restore. Benchmark target workstation with CAD activity, measure latency/memory/VRAM, select appropriate model/profile. Engineer review held-out real reports/drawings and rule references, count false OK/NOK, unsupported, abstentions and evidence errors. Check bilingual UI and Excel, cancellation, crash recovery, all applicable tests. Record supported vendor versions, gear types, standards editions and limitations.

Gate: no unsupported production claims; engineer-approved scope and decision policy, all relevant tests and no false OK in validation corpus, offline verification and operational acceptance by user/IT. If missing real data, label research prototype only. Update PROGRESS and stop. Future features need separate task approval.
