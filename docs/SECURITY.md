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
