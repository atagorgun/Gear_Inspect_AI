# GearInspect AI | Dişli ölçüm asistanı

This archive contains **design specifications and implementation tasks only**, not a working program. Version: design baseline 0.1. Working name is provisional. Documentation is in English for the coding agent; the application is Turkish/English. No actual measurement reports, model weights, standards or executable are bundled.

## Start here (Türkçe)
1. ZIP dosyasını boş bir klasöre çıkar. `GearInspectAI` klasörünü aç.
2. Claude Code'un kurulu ve yetkili olduğu geliştirme bilgisayarında bu klasörde terminal aç. `claude` komutuyla oturumu başlat (kurulum ve erişim henüz yoksa önce kendi ortamında kur).
3. `START_PROMPT_TR.md` içindeki metni Claude Code'a gönder. İlk görev yalnızca temel altyapıdır.
4. Claude Code'un rapor ettiği testleri ve çalıştırma talimatını kontrol et. Ardından `tasks/02_pdf_and_verdict.md` görevini açıkça başlat. Gerçek örnek PDF elde edilince okuyucu doğrulama kapısı tamamlanır.
5. Her görev sonunda `docs/PROGRESS.md` güncellensin. Sorun yaşarsan çıktı ve hata mesajlarıyla dön; şirket belgelerini harici AI sistemlerine yükleme.

Development may use Claude Code with public/synthetic data; deployed GearInspect AI must run without internet. Claude Code is NOT the inference provider of the delivered software. No assumption that the coding service is free. Runtime components should be free of mandatory fees; standards may require licenses.

## Architecture in one paragraph
Vendor-specific readers -> provenance-aware normalized observations -> deterministic engineering rules -> scoped verdicts -> optional local AI explanations -> SQLite archive and Excel. Drawing requirements and standards are evaluated independently; all original verdicts retained. Later CMM uses the same common observations/requirements architecture.

## Scope
First runnable slice: desktop shell, one PDF flow, deterministic limits, source evidence, Excel. Full gear pilot: two vendors, straight/helical external/internal and involute splines, TR/EN UI and TR/EN/DE documents, offline AI, drawing PDF, quality grade, archive, batch, chat and corrections. DWG, CMM and intranet server later. See roadmap for explicit gates.

## Specification index
| File | Purpose |
|---|---|
| docs/REQUIREMENTS.md | Scope and acceptance |
| docs/ARCHITECTURE.md | Components and technology |
| docs/DATA_MODEL.md | Typed domain contracts |
| docs/DATABASE.md | Persistence and revision history |
| docs/DOCUMENT_PARSING.md | Vendor readers, OCR, evidence |
| docs/GEAR_RULES.md | Gear/spline evaluation and grade |
| docs/DECISION_ENGINE.md | Deterministic decision logic |
| docs/CMM_RULES.md | Future extension, not implementation |
| docs/AI_DESIGN.md | Local AI, RAG, chat, learning |
| docs/UI_DESIGN.md | Screen behavior and localization |
| docs/EXCEL_EXPORT.md | Workbook specification |
| docs/SECURITY.md | Offline and distribution requirements |
| docs/TEST_PLAN.md | Test fixtures and acceptance gates |
| docs/ROADMAP.md | Development sequence |
| docs/DECISIONS.md | Decisions, assumptions and blockers |
| docs/PROGRESS.md | Agent-maintained status |
| tasks/ | One implementation task at a time |

No claims of real-world validated accuracy are made. See `docs/DECISIONS.md` for unresolved items.
