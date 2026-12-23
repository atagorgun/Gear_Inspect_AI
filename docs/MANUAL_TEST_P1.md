# Paket P1 manuel Windows kontrolü — 05K kapanışı ve 04D-1 cihaz markası seçimi

Yalnızca sentetik örneklerle veya kendi yerel dosyalarınızla yapın; gerçek raporlar repoya veya buluta
gönderilmez. Veritabanı şeması değişmedi (0009). Yine de başlamadan önce Ayarlar → Yedek al önerilir.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Yeni EXE'yi mevcut veri klasörüyle açın. | Açılış sorunsuz; eski analizler, parçalar, arşiv ve AI yorumları yerinde. |
| 2 | Yeni analiz → Tekli analiz. Bir PDF seçin, marka seçmeyin. | Birinci kartta "Ölçüm cihazı markası: Marka seçin…" görünür; "Analizi başlat" pasif kalır. Altta markayı seçmenizi isteyen açıklama yazar. |
| 3 | Marka listesini açın. | Klingelnberg, Gleason, "Höfler (henüz okuyucu yok)", "Wenzel (henüz okuyucu yok)". |
| 4 | Höfler'i seçin; ardından Wenzel'i seçin. | Başlat pasif kalır. Açıklamada bu marka için okuyucu olmadığı, biçimin desteklenmediği ve raporların Referans Veri Arşivi'ne eklenebileceği yazar. |
| 5 | Klingelnberg'i seçip sentetik bir örnekle analizi başlatın. | Analiz tamamlanır. Açıklamada "aday sürüm, bağımsız gerçek raporlarla henüz doğrulanmadı" yazar. |
| 6 | Analizler sayfasında bu analizin özetine bakın. | "Cihaz markası (kullanıcı seçimi): Klingelnberg" satırı görünür; karar kartları değişmez. |
| 7 | Bu analizi Excel'e aktarın; 01 Özet sayfasına bakın. | "Cihaz markası (kullanıcı seçimi)" satırı görünür. Marka seçilmeden yapılmış eski bir analizin Excel'inde bu satır yoktur. |
| 8 | (Varsa yerel bir gerçek Klingelnberg raporuyla) Gleason seçip analizi başlatın. | Analiz durur: "Rapor, seçilen markadan farklı bir cihaz markasının düzenine uyuyor…". Hiçbir değer okunmaz, analiz kaydedilmez. Klingelnberg seçince rapor okunur. |
| 9 | Toplu içe aktarma sekmesine geçin. | Tekli sekmede seçilen marka burada da seçili. Mod "Sakla ve oku" iken marka seçilmezse veya Höfler/Wenzel seçilirse "Kuyruğu başlat" pasiftir. |
| 10 | Modu "Yalnızca sakla" yapın. | Marka alanı "Cihaz markası (arşiv bilgisi): Belirtilmedi" olur; marka seçmeden de kuyruk başlatılabilir. |
| 11 | Referans veri arşivi → Yükle. Marka olarak Höfler seçip 1–2 PDF ekleyin ve başlatın. | Dosyalar saklanır ve arşive eklenir. Hiçbir değer okunmaz, analiz oluşmaz. |
| 12 | Arşiv listesine bakın. | Yeni "Marka" sütununda "Höfler" görünür. Marka filtresi ("Tüm markalar", Belirtilmedi, dört marka) listeyi daraltır. |
| 13 | Bir kaydı açın → Belge sekmesi → "Cihaz markası". | Açılır liste dört markayı içerir. Daha önce serbest metinle girilmiş bir üretici varsa "Önceki kayıt: …" olarak seçili gelir; başka bir alanı kaydetmek onu silmez. |
| 14 | Aynı dosyayı başka bir marka seçerek tekrar yükleyin. | "Zaten referans arşivinde"; mevcut kaydın markası değişmez. |
| 15 | Dili EN/TR arasında değiştirin; pencereyi 1366×768'e küçültün. | Marka metinleri çevrilir; Yeni analiz ve arşiv sayfaları ekrana sığar. |
| 16 | (İsteğe bağlı) Ayarlar → Yapay zekâ açıkken bir analizin yorumunu üretin. | 05K davranışı değişmedi. Mühendislik yorum kalitesi 06D'de açık. |
