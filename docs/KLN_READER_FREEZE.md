# Klingelnberg reader — frozen version for independent validation

Frozen at the end of Task 04A.1 (2026-12-17). **Status: CANDIDATE, not
production-validated.** The reader may only be marked validated after the
independent validation (KTH pair 11 with the user's new references, Task 04D)
passes under rules agreed with the user.

| Item | Value |
|---|---|
| `PARSER_VERSION` (stored in every observation's evidence) | `04a1.0-candidate` |
| Branch / commit | `claude/task-04a1-klingelnberg-1797517715`, the commit that adds this file (see `git log -- docs/KLN_READER_FREEZE.md`) |
| Templates | `KLN-DIN3962-CYL` (with the `Cα` row variant), `KLN-DIN3965-BEVEL-T2T` |
| Consensus rule | strict: ≥3 structure-conforming readings (2 for grades), ALL conforming readings agree |
| OCR engine used for the development measurements | Tesseract 5.3.4, `eng` + `deu` |

SHA-256 of the reader modules (LF line endings, as in the repository):

```
e8bdfbd0b7fdaf9761f68f6060e5acf350fd2f039339ceca8c7d0e37a37ce80d  src/gearinspect/parsers/klingelnberg.py
06c2bca267e4c31d81f71c9c1d4c13bf8e4a41257f3ecce63d2a08f6aee9607c  src/gearinspect/ocr/cells.py
91f68475feb727a6157bd554bc0c3e0f23e1eb9ad9e8b41f1b86730b3ac6e363  src/gearinspect/ocr/tesseract.py
421ab81e543b41fcc7fd57c94c7e70496ead6c7ffe8184a9be6bb1836c59258b  src/gearinspect/parsers/base.py
2310bc144e5c69eafe7291586a2b3869dd54b617080edefb432f81e3429a67fd  src/gearinspect/parsers/registry.py
```

Rules for the independent run:

1. Run exactly this version (check the hashes; a different Tesseract version or
   language data must be recorded with the result).
2. Do not change the reader, thresholds or rules between seeing pair-11 output and
   reporting it. Any fix found there makes a new version and needs new independent data.
3. Report with the harness (`tools/real_data_validation.py`, outputs outside the
   repository): recognition, correct / wrong / withheld / not extracted, limits, NOK caught,
   false OK, per row outcome.
4. Development results of 04A.1 (pair 8, pair 9, bevel) are not independent evidence.
