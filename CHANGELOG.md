# Changelog

Dates are the development dates. Full development record: `docs/PROGRESS.md`.

## 0.4.0 — 2026-12-26 (test version, not released)
### New
- **AI providers:** besides Ollama also LM Studio, llama.cpp server, Claude API, OpenAI API, servers with an
  OpenAI- or Anthropic-compatible API and company gateways. Set up in the program; keys in the Windows
  Credential Manager. Working modes: local, company server, external service.
- **Data protection for servers:** content levels, names replaced, text shown before sending, company policy
  file, no fallback to another provider, no redirects, company proxy and certificate.
- **Standard evaluation:** a company can enter a rule from a standard it is licensed to use, check it with worked
  examples and approve it. The result is separate from every other verdict. No real rule is included.
- **Assistant:** the answer has the shape of the question (definition, comparison, top list, teeth, detailed
  comment), compares with the previous measurement, asks which analysis is meant instead of guessing.
- **Library:** two-column pages, page heads removed, clauses split, duplicates shown, failed pages can be read
  again, documents are read again in the background without a new upload.
- User guide, IT checklist and administrator documents.

### Better
- Excel: colours per result, drawing gear data, analysis version and model of the AI comment, standard sheet,
  about three times faster for large reports.
- Units, percentages and decimal comma follow the language on screens and in Excel.
- No technical codes in the evidence line and in the OCR settings.
- Self-test also checks the rule engine, server types and key store. Windows CI also runs OCR tests.

### Fixed
- The assistant showed the reason for a missing AI answer twice.
- Missing arrows of list and number fields, cut names in tables and in the menu.

### Data
- Schema 0011 (additive). A data folder of build 88 opens unchanged after an automatic backup.

## 0.3.0 — 2026-12-17 to 2026-12-25 (builds up to 88)
Drawing evaluation, readers for Klingelnberg and Gleason GAMA, report templates, parts library, reference
archive, batch import, statistics, Excel report, local AI commentary and assistant, document library with
search, new design. See `docs/PROGRESS.md`.

## 0.2.0 / 0.1.0
OCR, offline guard, Windows package; first evaluation, database and Excel export.
