# Known limitations (version 0.4.0, 2026-12-26)

GearInspect AI is decision support. It releases no part, and it is **not validated for production use**.

## Report and drawing reading
- All readers are **candidates**. References come from few sample files; independent validation is open.
- Results on the authorised public samples (re-run 2026-12-26): Klingelnberg 36 of 44 reference values read
  correctly, Gleason GAMA 48 of 48, drawings 34 of 37. No wrong value and no false OK; the rest is left empty.
- Klingelnberg: DIN 3962 cylindrical, DIN 3965 bevel and one P65 layout. Gleason: GAMA only. Another layout of
  the same brand is refused, not guessed. Scanned Gleason sheets: assessment only.
- **Höfler and Wenzel have no reader.** Real sample reports are needed.
- Missing tooth numbers stay missing until a person enters them.
- With Tesseract 5.5.3 on Windows, a digit printed in colour in the P65 test sheet was not read. The cell is
  flagged and stays empty (seen in CI; Tesseract 5.3.4 on Linux reads it). OCR results differ by version.
- "OK" by report limits says nothing about the drawing or a standard.

## Standard evaluation
- No rule of a real standard is included (ISO 1328, DIN 3962, AGMA). The company enters and approves rules
  itself: `STANDARD_RULES.md`.
- No measurement uncertainty or ISO 14253-1 decision rule, no overall gear grade, no splines, bevel or worm
  gears.

## AI
- No connection to the real Claude API, OpenAI API or a company server was possible during development; these
  adapters were tested with **mock servers** only.
- This round was developed without a real model. Quality of answers has to be tested with the model in use
  (Settings → AI → Test the AI, source-use test).
- Not supported: NTLM/Kerberos proxies, client certificates, Amazon Bedrock signing, Microsoft Entra ID,
  streaming answers.
- Replacing names before sending works for names the program knows and for common patterns. It cannot find
  every identifying detail in free text.
- An internal server address does not prove that data stays in the company.
- Statements of the model are checked for numbers, teeth, flanks, tolerances, verdicts and sources. A wrong
  reasoning without any of these can still pass. "Possible causes" are never confirmed facts.

## Library and search
- Reading order, clauses and tables are recognised by rules that were tried on synthetic documents. Formulas
  and complex tables are flagged and must be checked in the document.
- The quote shown with an answer stands word for word in the source; that the answer follows from it is not
  proven.
- Contradictions between two sources are not detected. The technical glossary awaits an engineer's review.
- Without a search model the search uses words and the TR/EN/DE glossary only. The similarity threshold for
  search models has not been tuned with a real one.

## Program
- The sign-in is not a security control: one shared password, self-reported names. Data is protected by
  Windows folder permissions only and is not encrypted. The audit trail is not tamper-proof.
- One user and one computer; no shared database.
- The EXE is not digitally signed; Windows may warn.
- Tesseract, Ollama and models are not included. API keys are not part of a backup and are entered again on a
  new computer.
- A data folder opened by a newer version cannot be opened by an older one. The backup made before the upgrade
  can.
- Speed was measured on Linux only: a report with 2400 rows is analysed in about 4 s, shown in 2 s and exported
  in about 5 s (11 s if none of the rows could be read). Times on a company computer will differ.
