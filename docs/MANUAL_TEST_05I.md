# 05I manuel Windows kontrolü — Excel genişletmeleri

Yalnızca sentetik dosyalarla yapın (`examples\drawings`, Ana sayfa → sentetik demo). Dosyaları Excel ile açın.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Analizler → bir analiz seçin → "Excel'e aktar…". | Sayfa adları 01–08 öncekiyle aynı. Başlık satırları kalın ve gri; 01 Özet'te karar hücreleri açık renkli zeminli, metin ve kod (ör. "Uygun Değil [NOK]") her zaman yazılı. Baskı önizlemesinde tablolar yatay ve başlık her sayfada tekrar ediyor. |
| 2 | Filtreler → "Her düzeltme zincirinin yalnız en yenisi" → "Listeyi aktar…". | L01 Analizler sayfasındaki satır sayısı ekrandaki "x analizden y tanesi" ile aynı (tüm sayfalar dahil). L02 Filtre sayfasında seçilen filtreler ve "satırlar parça değil analizdir" notu var. Dil, "Excel'e aktar…" yanındaki rapor dili seçimine göre. |
| 3 | Hiçbir analizle eşleşmeyen bir arama yazın. | "Listeyi aktar…" pasif. |
| 4 | 05H adımlarıyla SYN-0001 parçasına `SYNTHETIC_STRICTER_EN` resmi ve raporunu bağlayın; parça kartında "Parça çalışma kitabı…". | P01–P07 sayfaları. P01'de "karar vermez" notu; P02'de girilmemiş değerler "bilinmiyor" (0 değil); P04'te analiz kararları analiz ekranıyla aynı (metin + kod); P06'da 05H karşılaştırma tablosuyla aynı satırlar. |
| 5 | Gear verisi olan bir teknik resmi de bağlayıp tekrar çalışma kitabı alın. | P05 Dişli verileri sayfası resimdeki değerleri birim dönüştürmeden listeler. |
| 6 | Parça kodu `=TEST` olan bir parça oluşturun, çalışma kitabını alın. | Hücrede `=TEST` metin olarak görünür; formül çalışmaz. |
| 7 | Arayüz dilini EN yapıp tekrar parça çalışma kitabı alın. | Sayfa adları ve başlıklar İngilizce; değerler ve kodlar aynı. |
| 8 | Aynı dosya adını seçip kaydedin. | Windows "değiştirilsin mi?" diye sorar; iptal edilirse dosya değişmez. Klasörde `.tmp.xlsx` kalmaz. |
