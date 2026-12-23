# GearInspect AI | Dişli ölçüm asistanı

This repository contains the design specifications, implementation tasks and the code of **S1 (foundation), S2 (PDF import, evidence, report-limit verdict, Excel export), S3 (offline OCR fallback, scoped TR/EN/DE vocabulary, optional local AI on localhost) and S4 (drawing requirements as a separate scope, rule registry with an isolated synthetic rule set, achieved grade, local reference library with full-text search)** in `src/gearinspect`. Only the invented SYNTHETIC test format GI-SYNTH-1 can be read; real Klingelnberg/Gleason PDFs are detected and rejected as unsupported (`VENDOR_TEMPLATE_NOT_VALIDATED`) until authorized samples validate a reader. No real standard rule is implemented (the validated rule registry is empty until licensed, edition-specific, engineer-validated sources exist); only the invented SYNTHETIC drawing format GI-SYNTH-DRW-1 can be read. Version: design baseline 0.1, code 0.3.0 (`gearinspect.__version__`). Working name is provisional. Documentation is in English for the coding agent; the application is Turkish/English. No actual measurement reports, model weights or standards are bundled; `examples/` holds only SYNTHETIC PDFs (reports, scanned reports, drawings). The Windows program (`GearInspect.exe`) is built by GitHub Actions and is never committed.

## Start here (Türkçe)
1. ZIP dosyasını boş bir klasöre çıkar. `GearInspectAI` klasörünü aç.
2. Claude Code'un kurulu ve yetkili olduğu geliştirme bilgisayarında bu klasörde terminal aç. `claude` komutuyla oturumu başlat (kurulum ve erişim henüz yoksa önce kendi ortamında kur).
3. `START_PROMPT_TR.md` içindeki metni Claude Code'a gönder. İlk görev yalnızca temel altyapıdır.
4. Claude Code'un rapor ettiği testleri ve çalıştırma talimatını kontrol et. Ardından `tasks/02_pdf_and_verdict.md` görevini açıkça başlat. Gerçek örnek PDF elde edilince okuyucu doğrulama kapısı tamamlanır.
5. Her görev sonunda `docs/PROGRESS.md` güncellensin. Sorun yaşarsan çıktı ve hata mesajlarıyla dön; şirket belgelerini harici AI sistemlerine yükleme.

## Windows programı (EXE) — Python gerekmez (Türkçe)
Her `main` güncellemesinde ve her pull request'te GitHub Actions Windows paketini otomatik oluşturur, test eder ve indirilebilir ZIP olarak saklar (90 gün).

**İndirme**
1. GitHub'da depoya girin (oturum açık olmalı): **Actions** sekmesi → solda **Windows build**.
2. Listeden en üstteki yeşil (✓) çalıştırmayı açın. `main` için olanı seçin; PR denemesi için PR'ın çalıştırmasını seçin.
3. Sayfanın altındaki **Artifacts** bölümünden `GearInspect-<sürüm>-build<N>-windows-x64` öğesine tıklayın. ZIP olarak iner.
4. ZIP'i örneğin `C:\Programlar\GearInspect` gibi bir klasöre **tamamen çıkarın** (ZIP içinden çalıştırmayın).

**Çalıştırma**
- `GearInspect.exe` dosyasına çift tıklayın. Konsol penceresi açılmaz, Python kurulu olması gerekmez, internet kullanılmaz.
- İmzasız program olduğu için Windows SmartScreen "Windows bilgisayarınızı korudu" diyebilir: **Ek bilgi → Yine de çalıştır**.
- Sürüm; pencere başlığında, alt durum çubuğunda ve **Ayarlar** sayfasında görünür (ör. `0.3.0 (build 12, 4fda762, 2026-12-17)`).
- Örnek PDF'ler `examples\` klasöründedir: OK, NOK, INSUFFICIENT_DATA, REVIEW_REQUIRED × TR/EN/DE; `examples\scanned\` taranmış örnekler; `examples\drawings\` teknik resim + rapor çiftleri. Hepsi SENTETİKTİR, gerçek veri değildir. "Ölçüm PDF'i seç" penceresi ilk açılışta bu klasörü gösterir. Beklenen sonuçlar `examples\README.md` dosyasındadır.
- İsteğe bağlı otomatik kontrol (PowerShell, program klasöründe): `.\GearInspect.exe --self-test --report selftest.json`. 11 denetim yapılır (Tesseract yoksa OCR denetimi bunu not eder, hata saymaz) ve sonuç `selftest.json` dosyasına yazılır. Bu denetim kayıtlı verilerinize dokunmaz.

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
- `pip install` adımı yalnızca geliştirme kurulumunda internetten paket indirir (PySide6-Essentials, SQLAlchemy, Alembic, pdfplumber, pypdfium2, openpyxl, pytest). Uygulamanın kendisi çalışırken ağ kullanmaz. Her sürüm güncellemesinden sonra (ör. 0.2.0 → 0.3.0) `pip install -e ".[dev]"` komutunu yeniden çalıştırın; böylece sürüm bilgisi ve paketler güncellenir. S4 yeni paket eklemez.
- Seçenekler: `--lang en` (İngilizce açılış), `--data-dir D:\GearData` (veri klasörü), `--smoke-test` (pencereyi oluşturup hemen kapanır), `--self-test --report dosya.json`, `--version`.
- Varsayılan veri klasörü: `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data` (veya `GEARINSPECT_DATA_DIR` ortam değişkeni).
- "Sentetik demo analizini çalıştır" düğmesi yalnızca belgelerdeki örnek test değerlerini kullanır; sonuçlar SENTETİK olarak işaretlenir.

### S2: PDF analizi (yalnızca SENTETİK test biçimi)
Hazır örnekler `examples/` klasöründedir. Ayrıca kendiniz sentetik test PDF'i üretebilirsiniz (gerçek veri değildir; var olan dosyanın üzerine yazmaz):
```powershell
.\.venv\Scripts\python.exe -m gearinspect.synthetic sentetik_nok_tr.pdf --scenario nok --language tr
```
Senaryolar: `ok`, `nok`, `disagreement` (cihaz ile program farklı), `missing` (zorunlu parametre eksik); diller: `tr`, `de`, `en`.
- **Yeni analiz**: Önce ölçüm cihazı markasını seçin (Klingelnberg, Gleason, Höfler, Wenzel; varsayılan yok). Rapor yalnızca seçilen markanın okuyucusuyla okunur; başka bir markanın düzenindeki rapor `BRAND_MISMATCH` ile durur. Höfler ve Wenzel için henüz okuyucu yoktur (gerçek örnek görülmedi): analiz başlatılamaz, raporlar Referans Veri Arşivi'ne eklenebilir. Sonra "Ölçüm PDF'i seç" veya PDF'i sürükleyip bırakın, "Analizi başlat". İşlem arka planda çalışır; aşama gösterilir, "İptal" ile durdurulabilir (iptalde analiz kaydedilmez).
- **Analizler**: Bir analiz ve satır seçin. Sağda kaynak kanıtı (sayfa, bölge, ham metin) ve PDF sayfasında kırmızı çerçeveli bölge görünür. "Değeri onayla…" / "Değeri düzelt…" yeni bir analiz sürümü oluşturur; önceki analiz değişmez. Ad beyana dayalıdır.
- **Excel'e aktar…**: Rapor dilini (TR/EN) seçip XLSX kaydedin. Dosya kaydedildikten sonra karar kodları analizle karşılaştırılarak doğrulanır.
- Desteklenmeyen dosyalar açık bir neden ile reddedilir: bilinmeyen biçim, yalnızca üretici adının geçtiği belgeler (makale, katalog), OCR ile de okunamayan veya OCR kurulu değilken taranmış PDF (`OCR kullanılamıyor`), şifreli/bozuk PDF.
- Gerçek Klingelnberg sayfaları (04A) ve Gleason GAMA raporları (04B) düzenlerinden tanınır; bu okuyucular **aday** durumdadır (üretimde doğrulanmadı), sonuçlar her zaman incelemeye kalır. Aynı sayfadaki birden fazla GAMA raporu ayrı tutulur.
- Sentetik PDF'ler Türkçe harfleri (ğ, ş, ı, İ) doğru çizen gömülü bir yazı tipi (Liberation Sans, SIL OFL 1.1) kullanır.

### S3: Taranmış PDF (OCR) ve isteğe bağlı yerel yapay zekâ
**OCR (Tesseract 5, çevrimdışı)**
- Metin katmanı olan sayfalar her zaman doğrudan okunur; OCR yalnızca **metni olmayan sayfalarda** çalışır.
- Tesseract kurulu değilse program normal çalışır; taranmış PDF "OCR kullanılamıyor" nedeniyle reddedilir. Durum **Ayarlar → Taranmış PDF okuma** bölümünde görünür.
- Windows kurulumu (geliştirme bilgisayarı): UB Mannheim Tesseract 5 yükleyicisi ile kurun ve kurulumda **Turkish, German** dil verilerini seçin (English varsayılan). Program `C:\Program Files\Tesseract-OCR` klasörünü, `PATH`'i veya `GEARINSPECT_TESSERACT` ortam değişkeninde verilen `tesseract.exe` yolunu kendisi bulur.
- **Yönetici yetkisi veya PATH değişikliği gerekmez:** Tesseract başka bir klasördeyse (ör. kullanıcı klasörüne kurulduysa) **Ayarlar → Taranmış PDF okuma → "tesseract.exe konumunu seç…"** ile dosyayı seçin. Seçim veri klasöründeki `settings\ocr.json` dosyasında kalıcı olarak saklanır ve her açılışta önce bu konum denenir. Seçilen dosya kullanılamazsa (silinmiş, dil verisi eksik vb.) neden gösterilir ve otomatik tespit devam eder. **"Otomatik tespite dön"** seçimi kaldırır. Dil verisi (`tessdata`) seçilen programın yanındaki `tessdata` klasöründen alınır.
- Paketlenmiş programda kullanıcının ayrıca kurulum yapması gerekmez: `packaging\build.py --tesseract-dir "C:\Program Files\Tesseract-OCR"` klasörü `GearInspect\ocr\tesseract\` içine kopyalar (eng/deu/tur dil dosyaları ve lisans dosyası yoksa paketleme durur).
- OCR ile okunan **her değer aday (CANDIDATE)** kabul edilir; insan onayı olmadan hiçbir zaman OK kararına temel olmaz. Rapor kapsamı da doğrulanmamış sayılır. Orijinal OCR çıktısı (TSV), güven skoru ve PDF üzerindeki konum saklanır; aynı belge yeniden analiz edildiğinde OCR tekrar çalışmaz.
- Örnek taranmış PDF'ler: `examples/scanned/` (SENTETİK; beklenen sonuç REVIEW_REQUIRED).

**Yerel yapay zekâ (varsayılan KAPALI)**
- Yalnızca bu bilgisayardaki Ollama (`http://127.0.0.1:11434`) kullanılabilir; uzak adresler ve bulut modelleri reddedilir. Program hiçbir model indirmez.
- Kurulum (isteğe bağlı): Ollama'yı kurun, modeli kendiniz indirin (ör. `ollama pull <model>`), sonra **Ayarlar → Yerel yapay zekâ**: kutuyu işaretleyin, model adını yazın, **Kaydet**, **Bağlantıyı test et**.
- **Analizler → Açıklama**: seçili analiz için açıklama. Yapay zekâ kapalıysa veya cevabı denetimi geçemezse sabit şablonlu açıklama gösterilir. Açıklama kaydedilmez; değer, limit veya karar değiştirmez.
- **Yerel modelle kontrol et** (görüntü modeli ayarlıysa): seçili değerin bölgesini yeniden okur ve AYNI/FARKLI sonucunu yalnızca bilgi olarak gösterir; hiçbir şey kaydetmez.
- Model karşılaştırması (kendi bilgisayarınızda, sentetik örneklerle): `python -m gearinspect.ai.evaluate --model <model> [--vision-model <model>] --report sonuc.json`.

### S4: Teknik resim gereksinimleri, sınıf ve referans kütüphanesi (yalnızca SENTETİK test biçimi)
**Teknik resim**
- **Yeni analiz → "Teknik resim PDF'i ekle (isteğe bağlı)"**: ölçüm raporuyla birlikte bir teknik resim PDF'i seçin. Bu sürümde yalnızca uydurulmuş SENTETİK test resmi biçimi `GI-SYNTH-DRW-1` okunur; gerçek teknik resim şablonu yoktur. Tanınmayan resim analizi durdurur ve **hiçbir sonuç kaydedilmez** (sessizce yalnızca rapor değerlendirmesine düşmez).
- Rapor limitleri ile resim gereksinimleri **ayrı kapsamlar** olarak saklanır ve gösterilir: "Rapor limitleri kararı", "Teknik resim kararı" ve ikisinin en ağırı olan "Genel karar". Resim, raporun NOK sonucunu asla kurtarmaz; cihaz/rapor OK dese de resim her zaman ayrıca değerlendirilir.
- **Analizler → "Teknik resim gereksinimleri" sekmesi**: her satırda resimde okunan gereksinim (ham metin), resim limiti, gereksinimin doğrulama durumu, ölçülen değer, rapor limiti, karar ve nedenler. Bir satır seçildiğinde resmin ilgili sayfası ve bölgesi kırmızı çerçeveyle gösterilir (kaynak kanıtı: belge, sayfa, bölge, ham metin).
- Uyuşmazlıklar açıkça listelenir: parça no ve revizyon (resim / rapor), rapor ile resim limitinin farklı olduğu satırlar, resimde istenip raporda ölçümü olmayan karakteristikler, yöntem farkı, aynı karakteristik için çelişen iki gereksinim (daha gevşek olan **seçilmez**, inceleme gerekir). Revizyon bilinmiyorsa "en son revizyon" varsayılmaz.
- Doğrulanmamış (ADAY) gereksinim OK kararına temel olmaz. **"Gereksinimi onayla"** yalnızca ADAY gereksinimler için açılır; yeni bir analiz sürümü oluşturur, önceki analiz değişmez. Onay yalnızca aynı resim dosyası ve aynı gereksinim satırı için geçerlidir; parça kabulü veya serbest bırakma değildir.
- **"Resim ekle…"** (Analizler): seçili analize sonradan resim ekler; yeni analiz sürümü oluşturur.
- **Sınıf (kalite sınıfı)**: Resimde tolerans esası (standart | baskı | sınıf) yazıyorsa, yalnızca kayıtlı ve doğrulanmış bir kural varsa hesaplanır. Doğrulanmış gerçek kural **yoktur**; ör. `ISO 1328-1 | 2013 | 6` "DESTEKLENMİYOR" olarak gösterilir ve hiçbir limit hesaplanmaz. Geliştirme/test için uydurulmuş `GI-SYNTH-RULES-1` kuralı yalnızca hem rapor hem resim SENTETİK ise kullanılır; sonuçta "[SENTETİK TEST KURALI – gerçek standart değil]" yazar. Ulaşılan sınıf ile resimdeki hedef sınıf ayrı gösterilir.
- Excel: resimli analizlerde Özet (resim/genel karar, parça/revizyon eşleşmesi, sınıf), Ölçümler (resim satırları kendi kimlik ve karar koduyla, gereksinim kaynağı sütunlarıyla), Uygunsuzluklar, Referanslar ve İnsan İncelemesi sayfaları doldurulur. Resimsiz analizlerin Excel çıktısı önceki sürümle aynıdır.
- Örnekler: `examples/drawings/` (her senaryo için `_DRAWING.pdf` + `_REPORT.pdf`; beklenen sonuçlar `examples/README.md` dosyasında). Kendi sentetik resminizi üretmek için: `python -m gearinspect.synthetic.drawing_generator resim.pdf --scenario stricter --language tr`.

**Standartlar ve Dokümanlar (eski adı: Kütüphane)**
- Yalnızca bu bilgisayarda saklama yetkiniz olan belgeleri (lisanslı standart kopyanız, şirket/müşteri şartnamesi, kamuya açık belge) içe aktarın; yetki onay kutusu işaretlenmeden hiçbir şey kaydedilmez. Başlık, baskı (belgede yazdığı gibi), tür, bağlayıcılık ve erişim durumu beyana dayalı olarak saklanır.
- Arama SQLite FTS5 tam metin dizini ile yapılır (yoksa basit metin eşleştirme); sonuçlar belge, sayfa ve alıntı olarak gösterilir. Taranmış sayfalar OCR ile okunur ve "OCR" olarak işaretlenir.
- **İçe aktarılan belge kural değildir**: hiçbir limit veya formül buradan otomatik alınmaz. Gömülü vektör arama (embedding) bu sürümde yoktur (onaylanmış yerel model yok).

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
