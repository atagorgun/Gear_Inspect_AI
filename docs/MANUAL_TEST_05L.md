# 05L manuel Windows kontrolü — Arayüz ve görsel tasarım yenilemesi

Yalnızca sentetik veya test verisi kullanın. Hazırlık: Ayarlar → Veri depolama → "Sentetik demo analizini çalıştır"; ayrıca `examples` klasöründen `SYNTHETIC_NOK_TR.pdf` ve teknik resimli çift (`examples/drawings/SYNTHETIC_GRADE_TR_REPORT.pdf` + `SYNTHETIC_GRADE_TR_DRAWING.pdf`) ile birer analiz yapın.

Ekran ölçeklerini Windows Ayarlar → Sistem → Ekran → Ölçek bölümünden değiştirin. Kontrolleri en az şu durumlarda yapın:
- 1920×1080 %100, %125 ve %150;
- 1366×768 %100;
- mümkünse 1280×720 %100.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Windows'u koyu temaya alın ve programı açın. | Arka planlar açık renklidir; siyah zemin veya okunmayan yazı yoktur. Sekmeler, tablolar, açılır listeler ve onay kutuları (kutu ve işaret) görünür. |
| 2 | Ana sayfaya bakın. | Solda lacivert menü, üstünde Baykar logosu ve ince kırmızı çizgi bulunur. Üstteki görselde TB3 fotoğrafı, "Bayraktar TB3 · Ata Barış · CC BY-SA 4.0" künyesi, kırmızı "Yeni analiz" düğmesi ve "Baykar tarafından resmî olarak onaylanmış bir ürün değildir" notu yer alır. Okuyucu durumu uyarısı ve dört gösterge (analiz, inceleme bekleyen, veri eksik, sentetik) görünür. Son analizler tablosunda cihaz, program, resim ve insan kararları ayrı sütunlardadır. |
| 3 | Ana sayfadaki görsele bir PDF sürükleyip bırakın. | Yeni analiz sayfası açılır, dosya seçilir. Analiz kendiliğinden başlamaz. |
| 4 | Yeni analiz: "Tek analiz" ve "Toplu içe aktarma" sekmeleri arasında geçin; tek sekmeye klasör bırakın. | Tek analiz üç adımdan oluşur: rapor, isteğe bağlı teknik resim, başlat. Birden fazla dosya veya klasör toplu sekmeye gider ve sekme adında sayı görünür. |
| 5 | Analizler: listeyi arayın, filtreleri açın, bir sütuna göre sıralayın, listeyi aşağı kaydırın. Bir analize çift tıklayın, sonra "← Analizler" ile dönün. | Liste tam genişliktedir. Detay ayrı ekranda açılır. Geri dönünce arama metni, filtreler, sıralama, seçim ve kaydırma konumu aynen korunur. |
| 6 | Detay ekranında üç karar kartına bakın. | Cihaz, program ve insan kararları ayrı kartlardadır. Her kartın kapsam açıklaması (örneğin "Rapor limitleri (teknik resim uygunluğu değil)") kesilmeden ekranda okunur; yalnızca ipucunda gizlenmez. |
| 7 | "Rapor limitleri" sekmesinde bir satır seçin. | Sağdaki görüntüleyicide ilgili sayfa açılır; değerin bölgesi kırmızı çerçeveyle işaretlenir ve ortalanır. |
| 8 | Görüntüleyicide fare tekerleğiyle yakınlaştırın, sürükleyerek gezinin; "genişliğe sığdır", "sayfaya sığdır", önceki/sonraki sayfa düğmelerini deneyin. | Yakınlaştırma fare imlecinin çevresinde olur. Yakınlaştırdıkça görüntü kısa süre sonra keskinleşir. Arayüz donmaz. |
| 9 | Görüntüleyici panelini gizle/göster düğmesini kullanın; paneli kenarından sürükleyerek büyütün. Sonra "Ayrı pencerede aç" düğmesine basın ve pencereyi büyütün. Ana penceredeki başka bir satırı seçin. | Panel gizlenir ve geri gelir; genişliği ayarlanabilir. Ayrı pencere ekranı kaplayacak şekilde büyütülebilir ve seçilen satırı izler. |
| 10 | "Teknik resim gereksinimleri" ve "Dişli verileri" sekmelerinde satır seçin. | Teknik resim sayfası görüntüleyicide açılır. Yalnızca açık sekmenin işlem düğmeleri (onayla, düzelt) görünür. |
| 11 | Türkçe arayüzde değerlere bakın; Excel'e aktarın. | Ekranda ondalık ayırıcı virgüldür (7,5 µm). Excel dosyasındaki sayısal değerler değişmemiştir. |
| 12 | Parça kütüphanesi: yeni parça oluşturun, listeden çift tıklayarak açın; Karşılaştırma ve İstatistikler sekmelerine bakın; geri dönün. | Liste ve parça detayı ayrı ekranlardır. Bütün sekmeler çalışır. Geri dönünce arama metni korunur. |
| 13 | Teknik resimler: listeden bir resmi açın; "Parça bağlantısı…" düğmesine basın. | Detayda resim görüntüleyicide açılır. Bağlantı ve revizyon formu yalnızca düğmeye basınca ayrı pencerede açılır. Bağlama, kaldırma ve uyuşmazlık onayı eskisi gibi çalışır. |
| 14 | Standartlar ve Dokümanlar: arama yapın; "Belge ekle…" ile bir belgeyi yetki onayı olmadan, sonra onaylayarak eklemeyi deneyin. | "Belgeler kural değildir" uyarısı sayfada görünür. Form yalnızca düğmeye basınca açılır. Yetki onayı yoksa hata form içinde görünür ve belge eklenmez. |
| 15 | Referans veri arşivi: "Arşive belge ekle" sekmesinden iki rapor ekleyin (adınızı yazarak). "Arşiv" sekmesinde bir belgeyi açın. | Yükleme ve arşiv listesi ayrı sekmelerdedir. Belge detayında Belge, Grup ve küme, Değerler ve Mühürler sekmeleri vardır. Belge sekmesindeki alanların adları görünür. |
| 16 | Yapay zekâ kapalıyken Asistan'ı açın; "Ayarlara git" ve "Bağlantıyı test et" düğmelerini deneyin. | Sayfa açılınca hiçbir istek yapılmaz. Durum ekranında iki düğme vardır. "Ayarlara git" Ayarlar'ı açar. "Bağlantıyı test et" Ayarlar → Yerel yapay zekâ bölümünü açar ve testi başlatır. |
| 17 | (Model kuruluysa) Asistan'da arka arkaya iki soru sorun; bir yanıtın altındaki "Kaynaklar ve denetimler" bağlantısına basın; "Yeni sohbet"e basın; programı kapatıp açın. | Sorular sağda, yanıtlar solda baloncuk olarak görünür. Model metni biçimlendirme olarak yorumlanmaz. Sağ panelde seçili yanıtın kökeni, kaynakları ve sorguları listelenir. "Yeni sohbet" konuşmayı temizler. Program yeniden açılınca konuşma yoktur (hiçbir şey kaydedilmez). |
| 18 | Ayarlar'ın altı bölümünü (Genel, Görünüm ve dil, OCR, Yerel yapay zekâ, Veri depolama, Sistem ve tanılama) gezin. | Yazılar okunur, sağa taşan veya kesilen alan yoktur. Demo ve veri klasörü "Veri depolama"dadır. Sürümler, lisanslar, bağımsızlık notu ve görsel künyeleri "Sistem ve tanılama"dadır. |
| 19 | Dili TR/EN değiştirin; menüyü daraltıp genişletin (Ctrl+B). | Bütün metinler çevrilir. Liste ve detay durumu korunur. |
| 20 | Her ölçek ve çözünürlükte bütün sayfaları açın; Analizler ve Parça detayında uzun dosya adlı bir kayıt açın. | Hiçbir kritik düğme veya uyarı ekran dışında kalmaz. Detay başlığındaki düğmeler gerekirse başlığın altına geçer. Uzun başlık "…" ile kısalır; tamamı ipucunda görünür. |
| 21 | Programın açılış süresine ve sayfa geçişlerine dikkat edin. | Açılış ve sayfa geçişleri belirgin bir gecikme olmadan gerçekleşir. |

Not: Görüntüleyici, projede zaten bulunan pypdfium2 ile çalışır (PyMuPDF eklenmedi; yeni bağımlılık yoktur).
