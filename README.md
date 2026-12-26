# GearInspect AI | Dişli ölçüm denetim asistanı

Windows-first desktop program that reads gear measurement reports, compares the measured values with the printed
limits, shows the source of every value and exports the result to Excel. Turkish and English. Decision support only:
it never releases a part, and the device's, the program's and the person's verdict stay separate.

**Version 0.4.0, test version.** The report and drawing readers are candidates without independent validation; read
[`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md) before using a result.

| | State |
|---|---|
| Klingelnberg (DIN 3962 cylindrical, DIN 3965 bevel, one P65 layout), Gleason GAMA | read, candidate |
| Höfler, Wenzel | no reader; real samples needed |
| Drawings | gear data table and requirements, candidate |
| Standards | calculation with a rule the company enters and approves; **no rule of a real standard included** |
| AI (optional) | Ollama, LM Studio, llama.cpp; Claude API, OpenAI API and company servers after setup (mock-tested only) |
| Network | none by default; only an AI server the user configures and confirms |

No measurement report, standard, model weight or key is in this repository. `examples/` holds synthetic PDFs only.

## Belgeler (Türkçe)
- **Kullanım kılavuzu:** [PDF](docs/kilavuz/GearInspect_Kullanim_Kilavuzu.pdf) · [Markdown](docs/kilavuz/KULLANIM_KILAVUZU.md)
- **IT biriminden istenecek bilgiler:** [`docs/IT_BILGI_LISTESI.md`](docs/IT_BILGI_LISTESI.md)
- **Sürüm notları:** [`CHANGELOG.md`](CHANGELOG.md)
- **Projeyi devralan geliştirici veya yapay zekâ:** önce [`HANDOVER.md`](HANDOVER.md), sonra [`CLAUDE.md`](CLAUDE.md)

## Windows programı (EXE) — Python gerekmez (Türkçe)
Her `main` güncellemesinde ve her pull request'te GitHub Actions Windows paketini otomatik oluşturur, test eder ve indirilebilir ZIP olarak saklar (90 gün).

**İndirme**
1. GitHub'da depoya girin (oturum açık olmalı): **Actions** sekmesi → solda **Windows build**.
2. Listeden en üstteki yeşil (✓) çalıştırmayı açın. `main` için olanı seçin; PR denemesi için PR'ın çalıştırmasını seçin.
3. Sayfanın altındaki **Artifacts** bölümünden `GearInspect-<sürüm>-build<N>-windows-x64` öğesine tıklayın. ZIP olarak iner.
4. ZIP'i örneğin `C:\Programlar\GearInspect` gibi bir klasöre **tamamen çıkarın** (ZIP içinden çalıştırmayın).

**Çalıştırma**
- `GearInspect.exe` dosyasına çift tıklayın. Konsol penceresi açılmaz, Python kurulu olması gerekmez. Program, siz bir yapay zekâ sunucusu tanımlamadıkça internete bağlanmaz.
- İmzasız program olduğu için Windows SmartScreen "Windows bilgisayarınızı korudu" diyebilir: **Ek bilgi → Yine de çalıştır**.
- Sürüm; pencere başlığında, alt durum çubuğunda ve **Ayarlar** sayfasında görünür (ör. `0.4.0 (build 92, a2b04bc, 2026-12-26)`).
- Örnek PDF'ler `examples\` klasöründedir: OK, NOK, INSUFFICIENT_DATA, REVIEW_REQUIRED × TR/EN/DE; `examples\scanned\` taranmış örnekler; `examples\drawings\` teknik resim + rapor çiftleri. Hepsi SENTETİKTİR, gerçek veri değildir. "Ölçüm PDF'i seç" penceresi ilk açılışta bu klasörü gösterir. Beklenen sonuçlar `examples\README.md` dosyasındadır.
- İsteğe bağlı otomatik kontrol (PowerShell, program klasöründe): `.\GearInspect.exe --self-test --report selftest.json`. 13 denetim yapılır (Tesseract yoksa OCR denetimi bunu not eder, hata saymaz) ve sonuç `selftest.json` dosyasına yazılır. Bu denetim kayıtlı verilerinize dokunmaz.

**Veriler ve güncelleme**
- Kayıtlar program klasöründe değil, `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data` klasöründedir: veritabanı, saklanan PDF'ler, `logs\gearinspect.log` ve `backups\`.
- Güncellemek için eski program klasörünü silip yeni ZIP'i çıkarın. Kayıtlar korunur.
- Veritabanı yapısı değişecekse program önce `backups\` klasörüne yedek alır. Daha yeni bir sürümün veritabanını eski program açmaz ve dosyaya dokunmaz.
- Üçüncü taraf lisansları `licenses\` klasöründedir (`THIRD_PARTY_NOTICES.txt`). Kısa kullanım notları `BENIOKU.txt` dosyasındadır.

**Paketi yerelde oluşturma (geliştirici)**
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[build]"
.\.venv\Scripts\python.exe packaging\build.py --zip
```
Çıktı `dist\GearInspect\` klasörüne yazılır. `build\` ve `dist\` git'e eklenmez.

## Kaynak koddan çift tıklayarak başlatma (Türkçe)
GitHub Desktop ile güncellenen kaynak klasörde `.venv` bir kez kurulduktan sonra (aşağıdaki bölüm), proje kök dizinindeki **`GearInspect.vbs`** dosyasına çift tıklayın. Program `.venv\Scripts\pythonw.exe -m gearinspect` ile **konsol penceresi açmadan** başlar. `.venv` yoksa veya paketler eksikse kurulum komutlarını gösteren bir uyarı çıkar. Masaüstü kısayolu için: dosyaya sağ tık → Gönder → Masaüstü (kısayol oluştur). Not: Microsoft VBScript'i ileride kaldırmayı planlıyor; o durumda `.venv\Scripts\pythonw.exe -m gearinspect` komutu doğrudan kullanılabilir.

## Running on Windows (Türkçe)
Bu bölüm yalnızca kaynak koddan geliştirme içindir; normal kullanım için yukarıdaki EXE yeterlidir. Gereken: Windows 10/11 x64 ve **Python 3.12 veya 3.13 (x64)** (python.org; kurulumda "py launcher" seçili kalsın). Python 3.14 henüz test edilmedi ve kabul edilmez. Proje klasöründe PowerShell açın (aşağıda 3.13 örneği; 3.12 için `py -3.12` yazın):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m gearinspect
```
- Daha önce farklı sürümle oluşturulmuş bir `.venv` klasörü varsa önce silin (`Remove-Item -Recurse -Force .venv`), sonra yeniden oluşturun.
- `pip install` adımı yalnızca geliştirme kurulumunda internetten paket indirir (PySide6-Essentials, SQLAlchemy, Alembic, pdfplumber, pypdfium2, openpyxl, pytest). Uygulamanın kendisi çalışırken ağ kullanmaz. Her sürüm güncellemesinden sonra `pip install -e ".[dev]"` komutunu yeniden çalıştırın; böylece sürüm bilgisi ve paketler güncellenir.
- Seçenekler: `--lang en` (İngilizce açılış), `--data-dir D:\GearData` (veri klasörü), `--smoke-test` (pencereyi oluşturup hemen kapanır), `--self-test --report dosya.json`, `--version`.
- Varsayılan veri klasörü: `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data` (veya `GEARINSPECT_DATA_DIR` ortam değişkeni).
- "Sentetik demo analizini çalıştır" düğmesi yalnızca belgelerdeki örnek test değerlerini kullanır; sonuçlar SENTETİK olarak işaretlenir.

### Örnekler ve komut satırı
- `examples/`: sentetik raporlar (OK, NOK, eksik veri, inceleme × TR/EN/DE), `scanned/` taranmış raporlar, `drawings/` resim ve rapor çiftleri. Beklenen sonuçlar `examples/README.md` dosyasındadır.
- Yeni sentetik rapor: `python -m gearinspect.synthetic rapor.pdf --scenario nok --language tr`
- Yeni sentetik resim: `python -m gearinspect.synthetic.drawing_generator resim.pdf --scenario stricter --language tr`
- Yerel model karşılaştırması: `python -m gearinspect.ai.evaluate --model <model> --report sonuc.json`
- Tesseract'ı pakete katmak: `packaging\build.py --tesseract-dir "C:\Program Files\Tesseract-OCR"`. Dil veya lisans dosyası eksikse paketleme durur. DLL lisans bildirimleri dağıtımdan önce toplanmalıdır (`docs/DEPENDENCIES.md`).

Development may use Claude Code with public/synthetic data; deployed GearInspect AI must run fully without internet. An external or company AI server is used only when the user configures and confirms one. No assumption that the coding service is free. Runtime components should be free of mandatory fees; standards may require licenses.

## Architecture in one paragraph
Vendor-specific readers -> provenance-aware normalized observations -> deterministic engineering rules -> scoped verdicts -> optional AI explanations (read-only) -> SQLite archive and Excel. Drawing requirements and standards are evaluated independently; all original verdicts retained. Later CMM uses the same common observations/requirements architecture.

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
| docs/STANDARD_RULES.md | How a company enters a rule of a standard |
| docs/AI_PROVIDER_CONFIGURATION.md, docs/ENTERPRISE_AI_SETUP.md | AI servers: fields, examples, company policy |
| docs/RAG_DESIGN.md | Document library, search and sourced answers |
| docs/REPORT_TEMPLATES.md | Adding a report layout from real samples |
| docs/KNOWN_LIMITATIONS.md | What the program cannot do or was not tested |
| docs/TEST_PLAN.md | Test fixtures and acceptance gates |
| docs/ROADMAP.md | Development sequence |
| docs/DECISIONS.md | Decisions, assumptions and blockers |
| docs/DEPENDENCIES.md | Dependency versions, licenses and redistribution notes |
| docs/PROGRESS.md | Agent-maintained status |
| tasks/ | One implementation task at a time |

No claims of real-world validated accuracy are made. See `docs/DECISIONS.md` for unresolved items.
