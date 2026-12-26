# Offline, safety and deployment

Default runtime strictly offline. Local AI service bound to loopback; disable Ollama cloud features/telemetry, OCR/model auto-download, update checks, remote fonts/assets; verify selected versions' actual configuration. No cloud fallback. Test with network disabled and monitor attempted outbound traffic. Localhost allowlist only; future authorized intranet host is separate configuration and threat model, not initial deployment. No external commands based on document content. No API keys required for delivered software.

Development distinction: Claude Code may transmit context to its provider. Only public/synthetic or explicitly authorized non-sensitive samples in development repo; never real confidential reports/standards or credentials. Use separate data directory, .gitignore for runtime data, PDFs, DB, logs, weights, exports and secrets. User confirms external downloads. Never ship unlicensed documents. Corporate IT approves install and transfer.

Imports: verify file type, size/page/decompression limits, sanitize paths, reject malformed/encrypted unsupported inputs safely, sandbox/isolated worker as practical, no PDF scripts or external links, no executing DWG content, dependency vulnerability review. LLM input documents treated as untrusted data; typed outputs and tools, no arbitrary SQL/code. Parameterized DB queries. Excel injection prevention. Data access via OS folder permissions; no login/role system, no claim of authenticated reviewer or tamper-proof audit. Keep append-only decision history at application level; backup and integrity checks. Logs avoid document text and sensitive filenames where possible. Explicit user-controlled retention and export.

Distribution: Windows x64 PyInstaller + Inno Setup candidates, separate app package, local model/OCR pack, optional authorized knowledge/rule pack. Test clean offline install with no Python preinstalled, no admin required unless explicitly documented, runtime paths writable, uninstall preserves user data unless explicit consent. Pin dependencies/weights by hash, manifest versions, licenses and notices; verify update package integrity through approved transfer. Review Qt LGPL obligations, chosen OCR/runtime/model licenses, DWG reader licensing and redistribution, standards copyright. Free runtime target does not mean Claude Code or standards are free. No paid mandatory runtime components. Never claim compliance without review.

## Library documents and the model (06C)
Document text is untrusted data. It is sent only to the local model, delimited as quotations with an
instruction to ignore instructions inside it, and the reply is constrained to short statements that cite
a program-numbered passage. Numbers, standard references and approval words that the passage does not
contain are rejected. The model has no tool that writes. Indexing reads stored originals only.

## Configured AI servers (0.4.0, 2026-12-26)
Decision: `docs/DECISIONS.md`, "Final round: configured AI servers". Setup: `AI_PROVIDER_CONFIGURATION.md`,
`ENTERPRISE_AI_SETUP.md`. The first paragraph of this file describes the default, which is unchanged: no network.

| Mode | Hosts that can be reached |
|---|---|
| Local (default) | loopback only |
| Company server | loopback and the host of the chosen company profile (or its proxy) |
| External service | also the host of the chosen external profile |

- **Enforcement:** `offline_guard` blocks every socket and gives one permit per host and port, only while a request
  to a checked profile runs. Library code cannot connect elsewhere.
- **Trust boundary:** the computer. Anything sent to a server has left it. An internal address does not prove that
  data stays in the company, and the program says so at the setting and before sending.
- **Minimum content:** levels summary < values < passages < records; external profiles start at summary. Whole
  files and page pictures are never sent; image reading and the search index never use an external service.
- **Names:** known part, customer, serial, person and file names, e-mail addresses, paths and ids are replaced by
  labels and turned back in the answer. This lowers risk and is not complete; hence the preview with approval.
  Automatic comments are not sent to a profile that asks for approval.
- **No fallback** to another provider in any direction.
- **Transport:** certificates and host names always checked, company CA can be added, redirects refused, plain
  HTTP only for a company server after explicit permission, proxy settings of the system ignored.
- **Keys:** Windows Credential Manager, bound to one host; not in settings, database, logs, errors, exports or
  backups. Where no key store exists the key lives in memory until the program closes.
- **Company policy:** `ai_policy.json` in ProgramData or next to the EXE; the strictest wins, an unreadable or
  unknown one closes every server.
- **Replies** are untrusted: size-limited, JSON-checked, compared with the records; they reach no tool that writes.

## Standard rule files (0.4.0)
A rule file is data. Formulas are parsed into numbers, inputs, `+ - * / **` and four functions; nothing is
executed, and length, node count and exponents are limited. Files are licensed company content: they stay in the
data folder and in its backups and must not be put into this repository.
