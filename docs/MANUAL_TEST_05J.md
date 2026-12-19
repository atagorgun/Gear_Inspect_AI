# 05J manuel Windows kontrolü — İstatistikler

Yalnızca sentetik raporlarla yapın (`python -m gearinspect.synthetic.generator` veya `examples` klasörü).

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Parça kütüphanesi → SYN-0001 (revizyon B) oluşturun; kartta "İstatistikler" sekmesini açın. | Sekme "Karşılaştırma"dan sonra. Rapor yokken uyarı: "Bu kapsamda bağlı rapor yok"; tablo ve grafik boş. |
| 2 | Birkaç sentetik raporu (NOK ve OK) analiz edip SYN-0001'e bağlayın: bir kısmını revizyon B ile, birini revizyonsuz. | Veri seçimi kendiliğinden "SENTETİK" olur. "Kapsam: n rapor (… paydası)" satırı bağlı rapor sayısıyla aynı. Uyarılarda "Birden fazla revizyon…" veya "revizyonsuz bağlanmış" görünür. |
| 3 | Kimlik satırına bakın. | Sentetik raporlarda seri numarası olmadığı için "0 farklı parça" ve "parça kimliği bilinmeyen n rapor (parça olarak sayılmaz)". Rapor sayısı parça adedi gibi gösterilmez. |
| 4 | Revizyon = B seçin. | Kapsam küçülür, "bağlı k rapor bu kapsamın dışında" yazar; revizyon uyarısı kalkar. |
| 5 | Veri = GERÇEK seçin. | Sentetik raporlar sayılmaz (0 rapor); iki veri türü hiçbir seçimde birlikte sayılmaz. |
| 6 | Parametre tablosunda bir satır seçin (ör. FH_ALPHA). | Sağdaki grafikte her rapor ve yanak için bir nokta; Sol ve Sağ farklı renk ve şekil; NOK satırları kırmızı halkalı; kısa çizgiler rapor limitleri. Alt yazı: "analiz tarihine göre sıralı raporlar (üretim tarihi değil)". |
| 7 | Aynı PDF'i ikinci kez analiz edip yine parçaya bağlayın. | "Aynı belge birden fazla analiz zinciriyle bağlı; birden fazla sayılıyor" uyarısı. |
| 8 | Analizler sayfasında kararlara bakın, sonra istatistiğe dönün. | Sayımlar kayıtlı kararlarla aynı; istatistik ekranı hiçbir kararı değiştirmez. |
| 9 | Dili EN/TR değiştirin; pencereyi 1366×768'e küçültün. | Metinler çevrilir, seçimler korunur; sekme ve grafik ekrana sığar (sekme çubuğunda kaydırma okları çıkabilir). |
