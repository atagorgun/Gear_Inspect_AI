GearInspect AI - Windows package (English)
==========================================

Run
- Double-click GearInspect.exe in this folder. No Python or other tool is
  needed. No network connection is used unless you set up an AI server in
  Settings.
- The folder can be moved anywhere after unzipping; keep the _internal folder
  next to GearInspect.exe.

User guide (Turkish) and setup documents
- docs\GearInspect_Kullanim_Kilavuzu.pdf, docs\ENTERPRISE_AI_SETUP.md,
  docs\STANDARD_RULES.md, docs\KNOWN_LIMITATIONS.md

Your data
- Database, imported documents, analysis history, Excel exports and logs are
  NOT stored in the program folder but in:
      %LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data
- To update, delete the old program folder and unzip the new one; your records
  are kept. A backup is made automatically before a schema upgrade (backups).

Examples
- The PDFs in the examples folder are SYNTHETIC (not real measurement reports).
  See examples\README.md.

Installation check (optional)
- In PowerShell in this folder:
      .\GearInspect.exe --self-test --report selftest.json
      Get-Content selftest.json
  It must show "ok": true. The test uses a temporary folder, not your data.

Licenses
- Third-party licenses: licenses\THIRD_PARTY_NOTICES.txt

This is a decision-support tool; it never approves parts automatically.
