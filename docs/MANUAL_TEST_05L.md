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

## İkinci revizyon (giriş ekranı, koyu tema, sadeleştirme)

Giriş şifresi şimdilik herkes için ortaktır: `admin`. Bu bir prototiptir; kimlik doğrulama veya yetkilendirme değildir.

| # | Adım | Beklenen |
|---|------|----------|
| R1 | Programı açın. | Önce Baykar temalı giriş ekranı gelir: solda Akıncı fotoğrafı ve künyesi, sağda Ad, Soyad, Şifre. Sağ üstte TR/EN seçimi vardır. |
| R2 | Ad'ı boş bırakıp Giriş'e basın; sonra Soyad'ı boş bırakın; sonra yanlış şifre girin. | Sırasıyla "Adınızı girin.", "Soyadınızı girin." ve "Şifre yanlış. Tekrar deneyin." kırmızı kutuda görünür. Program açılmaz. |
| R3 | Şifre alanındaki göz düğmesine basın; tekrar basın. | Şifre görünür, sonra yeniden gizlenir (nokta). |
| R4 | Doğru bilgileri girip Enter'a basın. | Program açılır. Sağ üstte adınız soyadınız görünür. Ana sayfada "Hoş geldiniz, Ad Soyad" yazar. |
| R5 | "Çıkış" ile giriş ekranını kapatın (programı yeniden açarak). | Program hiçbir şey kaydetmeden kapanır. |
| R6 | Parça kütüphanesi → "Yeni parça" → kod girin → Tamam. | Parça oluşur ve kartı açılır. Ad sorulmaz. Kartta "Oluşturan: Ad Soyad" yazar. (Windows'ta bulunan hata: önceden düğme çalışmıyordu.) |
| R7 | Ad gerektiren diğer işlemleri deneyin: teknik resim yükleme ve parçaya bağlama, ölçüm değeri onay/düzeltme, insan kararı, etiket, arşivleme, not, referans arşivine yükleme ve değer girişi, Standartlar'a belge ekleme. | Hiçbir formda ad alanı yoktur. Pencerelerde "Kaydeden: Ad Soyad" salt okunur görünür. Her işlem çalışır ve Geçmiş/Kayıt sekmelerinde adınız görünür. |
| R8 | Sağ üstteki adınıza tıklayın → "Kullanıcı değiştir" → Evet → giriş ekranında "Vazgeç". | Kullanıcı değişmez; program açık kalır. |
| R9 | Yine "Kullanıcı değiştir" ile başka bir adla giriş yapın; R6'daki parçaya not ekleyin. | Üstte yeni ad görünür. Parçanın "Oluşturan" bilgisi eski adla kalır; yeni not yeni adla kaydedilir. Asistan sohbeti temizlenmiştir. |
| R10 | Bir analiz veya toplu içe aktarma sürerken "Oturumu kapat"ı deneyin. | "Süren işlem var" uyarısı çıkar; oturum kapanmaz. İş bitince tekrar deneyin: onaydan sonra giriş ekranı açılır. Burada "Çıkış" programı kapatır. |
| R11 | Ayarlar → Görünüm ve dil → Tema: "Koyu". | Program yeniden başlatılmadan koyu temaya geçer. Bütün sayfalar, tablolar, sekmeler, açılır listeler, onay kutuları, açılır pencereler (ör. Arşivle…, Yeni parça), grafikler (parça kartı → İstatistikler) ve giriş ekranı okunaklıdır. Siyah üzerine siyah veya beyaz üzerine beyaz yazı yoktur. |
| R12 | Koyu temada bir analiz açın, bir satır seçin. | PDF sayfası beyaz ve orijinal renklerindedir; işaretli bölge kırmızı çerçevelidir. OK (yeşil), İNCELEME (turuncu), NOK (kırmızı) kolayca ayırt edilir. |
| R13 | Programı kapatıp açın. | Seçilen tema korunur (giriş ekranı dahil). |
| R14 | Tema: "Sistem temasını kullan"; Windows'u açık/koyu moda alıp programı yeniden açın. | Program Windows'un temasını izler. (Program açıkken Windows teması değişirse, seçenek yeniden seçildiğinde veya program yeniden açıldığında uygulanır.) |
| R15 | Ana sayfadaki üst görsele bakın; Ayarlar'da "Arka plan animasyonları ve sayfa geçişleri" kutusunu kapatın. | Açıkken arka plandaki teknik çizim dişlisi yavaşça döner, sayfa geçişleri hafifçe belirir; rahatsız edici değildir. Kapatınca ikisi de durur. Ayar yeniden açılışta korunur. |
| R16 | Bütün sayfalara bakın. | "Resmî olarak onaylanmış bir Baykar ürünü değildir" notu yalnızca Ayarlar → Hakkında'dadır. Okuyucuların ADAY olduğu uyarısı, karar kapsamları, eksik veri ve insan kararı uyarıları görünür kalır. Kısalan açıklamaların ayrıntısı ipucunda (fareyle üzerine gelince) görünür. |
| R17 | Asistan'ı açık ve koyu temada açın (model kurulu değil). | "Yerel yapay zekâ hazır değil" ekranı ve iki düğme her iki temada da okunaklıdır. Hiçbir istek yapılmaz. |
| R18 | R11–R16'yı %100, %125 ve %150 ölçekte ve 1366×768'de tekrarlayın. | Kesilen veya ekran dışında kalan kritik öğe yoktur; giriş ekranı ekrana sığar. |
