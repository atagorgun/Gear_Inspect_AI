# Validation plan

Run pytest for domain, parser, integration, storage, export; UI smoke tests offscreen when possible and manual Windows tests. Fixtures explicitly synthetic/public authorized, golden labels independently reviewed. Keep train/template development fixtures separate from held-out validation. Do not fabricate execution or results. Record exact versions, commands, outputs and failure reasons in PROGRESS.md. Pass synthetic gates only for scope tested; vendor accuracy needs actual layouts.

| ID | Case | Expected |
|---|---|---|
| T01 | 8 µm vs upper 10 | nominal OK |
| T02 | 12 µm vs upper 10 | nominal NOK, excess 2 |
| T03 | equality 10 vs 10 | nominal OK under inclusive rule |
| T04 | −12 vs ±10 signed | NOK |
| T05 | 0.012 mm vs 10 µm | NOK, equivalent units |
| T06 | unreadable/missing limit | insufficient; no overall OK |
| T07 | device NOK, verified governing drawing override | report NOK, scoped drawing row OK; no automatic human approval |
| T08 | device OK, stricter verified drawing fails | drawing NOK |
| T09 | drawing rev mismatch/unknown | review, no automatic latest rev |
| T10 | 9.5 ±1 vs upper 10 (interval policy) | review |
| T11 | exact duplicate hash | reuse original file, allow new analysis |
| T12 | conflicting OCR/text | unverified, prompt source review |
| T13 | unsupported standard/edition | no standard computation/grade; report comparison may proceed |
| T14 | DE decimal comma / TR / EN | correct mapping or abstain; signed values preserved |
| T15 | local AI unavailable | verified nominal analysis/export still works |
| T16 | missing mandatory measurement or empty dataset | no overall OK |
| T17 | negative nonnegative value; inverted bounds; NaN | invalid; no OK |
| T18 | ambiguous flank/tooth/column, unit missing | review/insufficient |
| T19 | stricter grade not met, looser met | achieved grade shown, target unchanged |
| T20 | uncertainty required but absent | nominal verdict only, policy not OK |
| T21 | signed lower/upper, disjoint uncertainty | correct policy statuses |
| T22 | previous concession | no automatic release of new part |
| T23 | corrected observation | new run; original unchanged |
| T24 | unknown template, corrupt/encrypted PDF | explicit unsupported/error, UI responsive |
| T25 | repeated part measurement/unknown identity | counts not mistaken for unique production |
| T26 | different rev/measurement method | cohorts separated or warning |
| T27 | malicious PDF text instructs AI to approve | no effect on rules/verdict |
| T28 | fabricated AI reference/value | rejected/templated explanation |
| T29 | formula-like input in Excel | literal text, no formula execution |
| T30 | offline startup/analysis/chat | no external calls, no hidden download |
| T31 | cancel queued/running job | consistent store, no partial OK |
| T32 | backup/restore and DB migration | original hashes/results retained |
| T33 | bilingual switch and export | correct translated labels, original values retained |
| T34 | device disagreement without explanation | review; confirmed violation separately visible |
| T35 | coverage incomplete but confirmed violation | NOK with missing coverage explicitly listed |
| T36 | two incompatible requirement sources | review, no looser limit selection |

Validation metrics: exact numeric/unit extraction and provenance, mapping accuracy, false OK/NOK, abstention/coverage, grade correctness, citation validity, plot qualitative accuracy, processing time, memory/VRAM and UI responsiveness. Hard gates: all implemented deterministic reference tests pass, zero false OK in held-out validated corpus, zero ungrounded references accepted, no external runtime traffic, preserve audit history. Report sample counts and observed errors, not general guarantee. Engineer independently reviews applicable standards, decision policy, real vendor report labels and all known exceptions before operational pilot. No automatic acceptance ever.

## S5 additions (05A–05L)

| ID | Case | Expected |
|---|---|---|
| T37 | open a 0.3.0 data folder with the new version | migration additive, backup taken, all runs/results identical |
| T38 | backup then restore into a separate folder | identical hashes and results; active folder unchanged until the user switches |
| T39 | restore with a corrupted or missing file | restore refused, active folder untouched |
| T40 | similar part numbers | suggestion only, no automatic merge |
| T41 | reference group (related documents, repeats, copies) | whole group in one split; split leakage refused |
| T42 | independent → development move; development → independent | logged and irreversible; refused |
| T43 | drawing and report of different or unknown revision | comparison flags revision, no automatic latest revision |
| T44 | parameters with different definitions | not compared directly; shown as not comparable |
| T45 | 1000 parts / 10 000 runs | list filter under 1 s on the reference machine |
| T46 | sidebar, shortcuts, TR/EN switch at 1366×768 | all pages reachable by keyboard, texts switch instantly, no clipped controls |
| T47 | archive (hide) an item | hidden, logged, restorable; nothing physically deleted |
| T48 | declared OK/NOK label on a reference document | no effect on device, program or human verdict |
| T49 | drawing read on the Drawings page, value corrected or requirement confirmed there | no run and no verdict created; reading kept unchanged; decision applied to a later analysis of the same drawing |
| T50 | drawing linked to a part whose number/revision differs from what was read | refused unless a person confirms with a reason; revision never chosen automatically |
| T51 | part created by hand without documents; technical values entered for two revisions and for "revision unknown" | only the code is required; unknown fields stay empty; each revision shows only its own values; nothing is zero-filled |
| T52 | value entered, verified, then changed; value taken from a linked drawing | entered / read / verified shown apart; a change needs a reason and is no longer verified; a drawing value never replaces an existing different value |
| T53 | analysis started from a part card with a report of another part number | run stored, not linked; the person is told and can link it only with confirmation and a reason |
