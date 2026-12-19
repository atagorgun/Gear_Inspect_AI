# 05G manuel Windows kontrolü — Referans veri arşivi

Yalnızca sentetik örneklerle veya kendi yerel dosyalarınızla yapın; gerçek dosyalar repoya veya buluta
gönderilmez. Başlamadan önce Ayarlar → Yedek al önerilir (veritabanı 0008'e yükseltilir).

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Yeni EXE'yi mevcut veri klasörüyle açın. | Açılış sorunsuz; eski analizler, parçalar ve resimler yerinde. Kenar çubuğunda VERİ altında "Referans veri arşivi" görünür. |
| 2 | Sayfayı açın, adınızı girmeden "Dosya ekle…" ile 2–3 PDF ekleyip "Kuyruğu başlat". | Kuyruk başlamaz; "Önce adınızı girin" benzeri uyarı. |
| 3 | Adınızı yazıp tekrar başlatın. | Dosyalar sırayla saklanır; Sonuç sütununda "Referans arşivine eklendi". Analizler sayfasında yeni analiz oluşmaz. |
| 4 | Aynı dosyaları tekrar ekleyip başlatın. | "Zaten referans arşivinde (aynı dosya)"; liste çoğalmaz. |
| 5 | Bir dosyanın adını değiştirip ("… (2).pdf") içeriği farklı başka bir PDF olarak ekleyin. | Listede "muhtemelen aynı belge" notu; otomatik birleşme yok. |
| 6 | Bir satırı seçin → Belge sekmesi. | İlk sayfa önizlemesi, SHA-256, boyut, ekleyen ve algılanan üretici görünür. Tür, parça, revizyon, kaynak, lisans ve "Beyan edilen OK/NOK" isteğe bağlı doldurulup kaydedilir. |
| 7 | Beyanı OK yapın; Analizler sayfasında aynı belgenin analizine bakın. | Cihaz, program ve insan kararları değişmez (beyan yalnızca bilgi). |
| 8 | Analizi olan bir rapor seçin → Değerler → "Okuyucu çıktısını al". | Okuyucu değerleri sürüm bilgisiyle listelenir. Analizi olmayan belgede anlaşılır "henüz okunmadı" mesajı. |
| 9 | Grup ve küme → "Bağımsız doğrulama" → "Grubun kümesini ata"; Değerler sekmesine dönün. | Okuyucu değerleri gizlenir ("Kör giriş" notu ve gizli değer sayısı). |
| 10 | Değerler: "Doğrulanmış referans", parametre F_ALPHA, sayfa 1, değer `0,0124` → kaydet; sonra `0.0124`, gerekçe boş → kaydet; sonra gerekçeyle kaydet. | Virgül reddedilir; gerekçesiz doğrulanmış değer reddedilir; gerekçeli değer listelenir. |
| 11 | Kümeyi "Geliştirme"ye gerekçesiz, sonra gerekçeyle taşıyın; ardından tekrar "Bağımsız"a almayı deneyin. | Gerekçesiz reddedilir; gerekçeyle "geri alınamaz" mesajı; geri dönüş reddedilir. |
| 12 | Başka bir belgeyi "Geliştirme"ye, ilkini "Bağımsız"a atayıp ikisini "Aynı gruba al" ile bağlamayı deneyin. | "Farklı kümelerde" diye reddedilir. Aynı kümedeki veya atanmamış belgeler birleşir ve grup bilgisi güncellenir. |
| 13 | Mühürler → bir küme seçip "Kümeyi mühürle"; sonra "Seçili mührü denetle". Bir doğrulanmış değeri değiştirip yeniden denetleyin. | İlk denetim "değişmedi"; değişiklikten sonra "1 belge … değişti". |
| 14 | Filtrelerle listeyi daraltıp "ZIP olarak dışa aktar …" → yerel bir klasör seçin. | Klasörde `reference_export_….zip`; içinde `files\`, `manifest.csv`, `expected_measurements.csv`, `expected_drawings.csv`, `values.json`, `export_info.json`. Yalnızca listelenen belgeler vardır. |
| 15 | (İsteğe bağlı, geliştirici) ZIP'i açıp `python tools\real_data_validation.py --data <klasör> --out <repo dışı klasör>` çalıştırın. | Araç paketi okur; doğrulanmış satırlar karşılaştırılır. |
| 16 | Dili EN/TR arasında değiştirin; pencereyi 1366×768'e küçültün. | Tüm metinler çevrilir; sayfa ekrana sığar. |
