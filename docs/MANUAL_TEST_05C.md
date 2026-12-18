# 05C manuel Windows kontrolü — Teknik resimler sayfası

Yalnızca sentetik örneklerle veya kendi yerel teknik resimlerinizle yapın. Sentetik örnekler EXE klasöründe
`examples\drawings` altında bulunur. Kontrollere başlamadan önce mevcut veri klasörünüzün elle bir kopyasını
almanız (veya Ayarlar → Yedek al) önerilir.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Önceki sürümle (05B) kullanılmış veri klasörüyle yeni EXE'yi açın. | Program açılır; `backups` içinde `…_before_upgrade_from_0005_parts_foundation.db` oluşur. Analizler aynen görünür. |
| 2 | Sol menüde PARÇALAR → "Teknik resimler"i açın (veya Ctrl+4). | Daha önce analizlerde kullanılmış teknik resimler listede "Ayrı okunmadı (analizle eklendi)" olarak görünür. |
| 3 | "Teknik resim yükle…" ile `SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf` ve `SYNTHETIC_GRADE_TR_DRAWING.pdf` dosyalarını birlikte seçin. | Arayüz donmaz; ikisi sırayla okunur; "Okundu: …" mesajları görünür. Listede okunan parça no. SYN-0001, revizyon B görünür. Hiçbir yerde OK/NOK kararı yoktur. |
| 4 | Aynı dosyayı yeniden yükleyin. | "daha önce okunmuştu; o okuma gösteriliyor" mesajı. Okuma sayısı artmaz. |
| 5 | UNVERIFIED teknik resmini seçin → "Gereksinimler" sekmesi → ADAY durumundaki satırı seçin. | Alt bölümde kaynak metin ve sayfa görüntüsü kırmızı çerçeveyle görünür. "Gereksinimi onayla" etkin. |
| 6 | Onaylayın (gerekçe + ad). | "Onay kaydedildi (… analiz oluşturulmadı)". Satır İNSAN DOĞRULADI olur. "Geçmiş" sekmesinde karar "teknik resim sayfası" olarak görünür. Analizler sayfasında yeni analiz oluşmamıştır. |
| 7 | Yeni analiz: `SYNTHETIC_UNVERIFIED_EN_REPORT.pdf` + teknik resim `SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf`. | Analizdeki teknik resim gereksinimi önceden onaylandığı için İNSAN DOĞRULADI görünür. |
| 8 | Kendi dişli tablolu teknik resminizi yükleyin (OCR gerekiyorsa Tesseract kurulu olmalı). "Dişli verileri" sekmesinde bir değeri seçip "Dişli değerini düzelt…" ile değer girin. | Değer "Kişi tarafından girildi" olarak görünür; "Orijinal okuma" sütununda okunan değer kalır. Analiz oluşmaz. |
| 9 | Aynı teknik resmi bir raporla analiz edin. | Analizdeki dişli verilerinde 8. adımda girilen değer görünür. |
| 10 | "Özet ve parça" sekmesi → Adınızı yazın → "Yeni parça…" (okunan parça no. önerilir) → Tamam. | Parça oluşturulur ve seçilir. Benzer bir numara girerseniz önce onay sorulur; otomatik birleştirme yoktur. |
| 11 | "Yeni revizyon…" (okunan revizyon önerilir) → Tamam → "Bağla". | Revizyon "teknik resimden okundu" olarak eklenir; listede "Bağlı parça" sütunu "SYN-0001 · Rev. B" olur. |
| 12 | Okunandan farklı bir parça seçip "Bağla". | Uyuşmazlık sorusu çıkar; Evet derseniz gerekçe istenir; gerekçeyle bağlanır. |
| 13 | "Bağlantıyı kaldır" (gerekçesiz, sonra gerekçeli). | Gerekçesiz reddedilir; gerekçeyle kaldırılır; "Geçmiş" sekmesinde tüm bağlantı kayıtları durur. |
| 14 | Bir teknik resmi seçip "Yeniden oku". | Yeni okuma eklenir ("toplam 2 okuma"); önceki kararlar korunur. |
| 15 | Dili EN/TR arasında değiştirin; 1366×768 ekranda sayfayı inceleyin. | Tüm metinler anında çevrilir; düğmeler kesilmez; liste/sekme/kanıt bölmeleri sürüklenerek boyutlandırılabilir. |
