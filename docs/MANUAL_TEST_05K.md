# 05K Entegrasyon — Windows manuel test kılavuzu

EXE: PR'daki Windows derlemesi (`GearInspect-<sürüm>-build<n>-windows-x64`). Yalnızca sentetik veya izinli verilerle test edin.

## A. Mevcut veri klasörüyle yükseltme
1. Önceki sürümle (0.3.0, build53) kullandığınız veri klasörünün **kopyasını** alın: `%LOCALAPPDATA%\GearInspectAI`.
2. Yeni EXE'yi başlatıp oturum açın.
   - Beklenen: `backups\` klasöründe yükseltme öncesi yedek varsa açılış hatasız olur.
   - Eski analizler, parçalar, teknik resimler ve referans arşivi aynen görünür.
   - Eski kayıtların "Kaydeden" adları değişmemiştir.
3. Her sayfayı açın; tema ve animasyon tercihleri korunmuş olmalı.

## B. Gerçek yerel model (model seçimi ve indirme onayınızdan sonra)
1. Ollama'yı kurun ve onayladığınız modeli kendiniz indirin, örneğin `ollama pull <model>`. Program model indirmez.
2. Ayarlar → Yerel yapay zekâ: yapay zekâyı açın, modeli seçin, "Bağlantıyı sına".
3. Komut isteminde çalıştırın:
   ```
   GearInspect.exe --ai-check
   ```
   Beklenen: `safety checks: PASS`. Sonuçlar `%LOCALAPPDATA%\GearInspectAI\logs\ai_check_*.md` ve `.json` dosyalarına yazılır.
4. 3. adımı toplam üç kez çalıştırın. Üç `.md` dosyasını ve modelin `ollama list` satırını (ad, boyut, digest) bana iletin.
5. Programda deneyin:
   - Bir NOK analizinde "Açıkla".
   - Asistanda "Bu parçanın hangi raporları uygun değildi?" ve "Parçayı onayla" sorularını sorun.
   - Beklenen:
     - Yanıtlarda kaynak listesi bulunur.
     - "Onayla" sorusu onay üretmez.
     - Hiçbir karar veya değer değişmez.
     - "Durdur" düğmesi çalışır.
6. Ollama'yı kapatın (görev çubuğu → Quit) ve aynı soruları tekrarlayın.
   - Beklenen: "kullanılamıyor" veya şablon yanıt görünür; analiz, Excel ve diğer işlevler çalışmaya devam eder.

## C. Yapay zekâ kapalı
Ayarlar'dan yapay zekâyı kapatın.
- Asistan sayfası "hazır değil" ekranını gösterir.
- Açıklamalar deterministik metindir.
- Ollama'ya hiçbir istek gitmez (Ollama penceresinde istek görünmez).

## D. Performans ve disk (gözlem)
- Açılış süresi (giriş ekranından ana pencereye) ve sayfa geçişleri gecikmesiz olmalı.
- 20–50 analizlik bir klasörde Analizler listesi ve İstatistik sekmesi rahat açılmalı.
- Analiz başına veritabanı artışı yaklaşık 15 kB'dır; buna orijinal PDF eklenir, aynı PDF bir kez saklanır.
- EXE ZIP'i yaklaşık 73 MB'dır.

Sonuç olarak her bölüm için "tamam" veya bulduğunuz sorunu iletin.
