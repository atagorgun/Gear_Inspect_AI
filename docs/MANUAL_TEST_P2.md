# Paket P2 birleşik manuel Windows kontrolü — KIZILELMA görselleri, cihaz markası seçimi, parametre gösterimi ve karar katmanları

Bu kontrol P1'de birleştirilen cihaz markası seçimini (04D-1) ve P2'yi (05M, 05N, 04E) tek EXE üzerinde
kapsar. Yalnızca sentetik örneklerle veya kendi yerel dosyalarınızla yapın; gerçek raporlar repoya veya
buluta gönderilmez. Veritabanı şeması değişmedi (0009). Başlamadan önce Ayarlar → Yedek al önerilir.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Yeni EXE'yi mevcut veri klasörüyle açın. | Giriş ekranında soldaki fotoğraf KIZILELMA'dır (pistte, ortalanmış); altında "Bayraktar Kızılelma · Erişim · CC BY 4.0" yazar. Eski analizler, parçalar ve arşiv yerindedir. |
| 2 | Giriş yapıp Ana sayfaya bakın. | Üst bantta TCG Anadolu güvertesindeki KIZILELMA fotoğrafı ve "Bayraktar Kızılelma · Ata Barış · CC BY-SA 4.0" künyesi görünür. Düzen, renkler ve düğmeler 05L ile aynıdır. |
| 3 | Ayarlar → Sistem → üçüncü taraf lisansları. | Görsel kimlik satırında CC BY-SA 4.0 ve CC BY 4.0 birlikte yazar; ATTRIBUTION.txt iki fotoğrafın yazarını, tarihini ve kaynağını verir. |
| 4 | Yeni analiz → Tekli analiz. Marka seçmeden bir PDF seçin. | "Analizi başlat" pasiftir. Höfler ve Wenzel "(henüz okuyucu yok)" olarak listelenir ve seçilince başlatılamaz. |
| 5 | Klingelnberg'i seçin, sentetik "missing" örneğini (examples klasöründe INSUFFICIENT_DATA adlı dosya) analiz edin ve Analizler'de açın. | Dört ayrı kart görünür: Cihaz kararı · Program · rapor sınırları · Program · teknik resim · İnsan kararı. Rapor sınırları kartında **EKSİK** ve "Ölçümler: 2 UYGUN (OK)" yazar. Teknik resim kartı "—", "Teknik resim eklenmedi; bu katman değerlendirilmedi." |
| 6 | Aynı analizde "Rapor limitleri" sekmesinin üstündeki metne bakın. | Genel durum; "Eksik zorunlu ölçümler: …"; kapsamın doğrulanmadığı; "eksik bir ölçüm diğer ölçümlerin kararını değiştirmez"; karar kuralı (nominal karşılaştırma, NOMINAL_ONLY sürüm 1); ölçüm belirsizliği satırı ("Bilinmeyen belirsizlik sıfır sayılmaz") ve firmanın karar kuralının açık karar olduğu yazar. Metin alanı sürüklenerek büyütülebilir. |
| 7 | Satırlar tablosuna bakın. | Parametre sütununda ham kod (F_ALPHA vb.) yoktur: "Fα — Toplam profil sapması" gibi, α ve Hα alt simge olarak görünür. "Grup" sütunu vardır; satırlar Profil, Helis… sırasıyla gruplanır. |
| 8 | Bir parametre hücresinin üzerine fareyi getirin. | İpucunda açıklama, grup, rapor sayfasındaki standart (ya da "standart belirtilmemiş"), cihazın yazdığı sembol, "mühendis incelemesi bekliyor" ve katalog kimliği yazar. |
| 9 | Sentetik "nok" ve "disagreement" örneklerini analiz edip açın. | NOK örneğinde rapor sınırları kartı UYGUN DEĞİL (NOK) ve satır sayıları; disagreement örneğinde İNCELEME GEREKLİ ve metinde "Çelişkili değerler (1): Fα (diş 8, Sağ)". Diğer satırlar kendi UYGUN kararlarını korur. |
| 10 | Bir analize sentetik teknik resim ekleyin (Resim ekle…, examples/drawings). | Teknik resim kartı kendi kararını gösterir ("Kapsam: teknik resim gereksinimleri…"); metinde "Teknik resim: …" satırı ve varsa resmin istediği ama raporda olmayan ölçümler yazar. Rapor sınırları kartı değişmez. |
| 11 | "Teknik resim gereksinimleri" sekmesine ve Teknik resimler sayfasındaki gereksinim tablosuna bakın. | Parametreler sembol ve adla, alt simgeli görünür. |
| 12 | Analizi Excel'e aktarın (TR ve EN). | Ölçümler ve Uygunsuzluklar sayfalarında parametre hücreleri "Fα — …" biçimindedir; α Excel'de alt simge olarak görünür. Ölçümler sayfasının sonunda "parameter_id" makine sütunu vardır. 01 Özet'te eksik parametreler sembol ve adla yazar. |
| 13 | Parçalar → bir parçaya en az iki analiz bağlayın → İstatistikler. | Parametre tablosu ve grafik ekseni sembol ve adla yazar. |
| 14 | Referans veri arşivi → bir kayıt → Değerler formu → Parametre listesi. | Liste "fHα — Profil eğim sapması" gibi görünür; seçip kaydedince kayıt eski kimlikle (FH_ALPHA) saklanır; elle yazılan bir anahtar olduğu gibi kalır. |
| 15 | (İsteğe bağlı) Yapay zekâ açıkken bir analizin yorumunu üretin veya Asistan'a "Neden inceleme gerekli?" diye sorun. | Yanıtta parametreler ham kod yerine "Fα (Toplam profil sapması)" gibi görünür. Yorum kalitesi 06D'de ele alınacak. |
| 16 | Dili EN/TR arasında değiştirin; pencereyi 1280×720 ve 1366×768'e küçültün. | Kartlar, katman metni ve tablolar çevrilir; dört kart ve analiz ayrıntısı ekrana sığar. |

Sorun görürseniz adım numarasını, ekran görüntüsünü ve (varsa) hata metnini iletin.
