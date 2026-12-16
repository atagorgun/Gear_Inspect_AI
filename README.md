# GearInspect AI | Dişli ölçüm asistanı

This repository contains the design specifications, implementation tasks and the **S1 foundation code** (`src/gearinspect`: minimal TR/EN desktop shell, deterministic report-limit engine, SQLite persistence, tests). It does not yet read PDFs or produce Excel files (task S2). Version: design baseline 0.1, code 0.1.0a1. Working name is provisional. Documentation is in English for the coding agent; the application is Turkish/English. No actual measurement reports, model weights, standards or executable are bundled.

## Start here (Türkçe)
1. ZIP dosyasını boş bir klasöre çıkar. `GearInspectAI` klasörünü aç.
2. Claude Code'un kurulu ve yetkili olduğu geliştirme bilgisayarında bu klasörde terminal aç. `claude` komutuyla oturumu başlat (kurulum ve erişim henüz yoksa önce kendi ortamında kur).
3. `START_PROMPT_TR.md` içindeki metni Claude Code'a gönder. İlk görev yalnızca temel altyapıdır.
4. Claude Code'un rapor ettiği testleri ve çalıştırma talimatını kontrol et. Ardından `tasks/02_pdf_and_verdict.md` görevini açıkça başlat. Gerçek örnek PDF elde edilince okuyucu doğrulama kapısı tamamlanır.
5. Her görev sonunda `docs/PROGRESS.md` güncellensin. Sorun yaşarsan çıktı ve hata mesajlarıyla dön; şirket belgelerini harici AI sistemlerine yükleme.

## Running the S1 foundation on Windows (Türkçe)
Gereken: Windows 10/11 x64 ve **Python 3.12 veya 3.13 (x64)** (python.org; kurulumda "py launcher" seçili kalsın). Python 3.14 henüz test edilmedi ve kabul edilmez. Proje klasöründe PowerShell açın (aşağıda 3.13 örneği; 3.12 için `py -3.12` yazın):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m gearinspect
```
- Daha önce farklı sürümle oluşturulmuş bir `.venv` klasörü varsa önce silin (`Remove-Item -Recurse -Force .venv`), sonra yeniden oluşturun.
- `pip install` adımı yalnızca geliştirme kurulumunda internetten paket indirir (PySide6-Essentials, SQLAlchemy, Alembic, pytest). Uygulamanın kendisi çalışırken ağ kullanmaz.
- Seçenekler: `--lang en` (İngilizce açılış), `--data-dir D:\GearData` (veri klasörü), `--smoke-test` (pencereyi oluşturup hemen kapanır), `--version`.
- Varsayılan veri klasörü: `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data` (veya `GEARINSPECT_DATA_DIR` ortam değişkeni).
- "Sentetik demo analizini çalıştır" düğmesi yalnızca belgelerdeki örnek test değerlerini kullanır; sonuçlar SENTETİK olarak işaretlenir. Gerçek PDF içe aktarma S2'de gelecek.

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
| docs/DEPENDENCIES.md | Dependency versions, licenses and redistribution notes |
| docs/PROGRESS.md | Agent-maintained status |
| tasks/ | One implementation task at a time |

No claims of real-world validated accuracy are made. See `docs/DECISIONS.md` for unresolved items.
