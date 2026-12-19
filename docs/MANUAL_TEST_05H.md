# 05H manuel Windows kontrolü — Teknik resim ↔ rapor karşılaştırması

Yalnızca `examples\drawings` içindeki sentetik çiftlerle yapın.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Parça kütüphanesi → "Yeni parça": SYN-0001, revizyon B. | Parça kartında "Karşılaştırma" sekmesi var. Açınca "en az bir okunmuş teknik resim ve bir rapor bağlayın" yazar. |
| 2 | Teknik resimler sayfasında `SYNTHETIC_STRICTER_EN_DRAWING.pdf` dosyasını yükleyip SYN-0001 / B'ye bağlayın. Yeni analizde `SYNTHETIC_STRICTER_EN_REPORT.pdf` dosyasını analiz edip parçaya bağlayın. | Karşılaştırma sekmesinde resim ve rapor seçilebilir. |
| 3 | Karşılaştırma tablosuna bakın. | Parça numarası ve revizyon "aynı"; F_ALPHA, F_BETA, FH_ALPHA satırları "farklı — çakışma" ve "sınırlar farklı". Hiçbir yerde OK/NOK kararı yok. Analizin kararları değişmez. |
| 4 | Aynı adımları `SYNTHETIC_REV_UNKNOWN_DE_…` çiftiyle yapın. | "Resim revizyonu" satırı "karşılaştırılamaz — revizyon iki belgede de yazılı değil; en son revizyon varsayılmaz". |
| 5 | Raporu parçadan ayırın (Ölçüm raporları → bağlantıyı kaldır) ve Karşılaştırma'ya dönün. | Rapor listeden çıkar; ayrılan raporla karşılaştırma yapılmaz. |
| 6 | Dili EN/TR değiştirin; pencereyi 1366×768'e küçültün. | Metinler çevrilir; tablo yatay kaydırılabilir, sayfa ekrana sığar. |
