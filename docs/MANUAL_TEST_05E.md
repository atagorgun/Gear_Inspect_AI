# 05E manuel Windows kontrolü — Analiz listesi, filtreler, karar kartları, arşiv

Yalnızca sentetik örneklerle veya kendi yerel dosyalarınızla yapın. Başlamadan önce veri klasörünüzün bir
kopyasını almanız (veya Ayarlar → Yedek al) önerilir. Ad alanları beyana dayalıdır, kimlik doğrulama değildir.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | 05D ile kullanılmış veri klasörüyle yeni EXE'yi açın. | Program açılır; yeni migration yoktur. Analizler, parçalar ve teknik resimler aynen görünür. |
| 2 | Analizler sayfasını açın (Ctrl+3). | Artık **tüm** analizler listelenir (önceden en yeni 50). Üstte "N analizden N tanesi" ve "Sayfa 1/…" yazar; liste 200'erli sayfalanır. |
| 3 | Arama kutusuna bir dosya adının veya parça kodunun bir kısmını yazın. | Liste anında süzülür; birden çok kelime yazarsanız hepsi eşleşmelidir. |
| 4 | "Filtreler"e basın. Tarih, Parça (ve "Parçaya bağlanmamış"), Üretici, Program/Cihaz/İnsan kararı, Teknik resim, Veri (gerçek/sentetik), Etiket filtrelerini tek tek deneyin; sonra "Filtreleri temizle". | Her filtre listeyi beklenen şekilde daraltır; temizleyince tüm liste döner. Filtre paneli tekrar "Filtreler" ile gizlenir. |
| 5 | "Her düzeltme zincirinin yalnız son analizi"ni işaretleyin (düzeltme yapılmış bir analiz varken). | Düzeltmeden önceki analiz listeden çıkar, yalnızca en yenisi kalır; kapatınca ikisi de görünür. |
| 6 | Sütun başlıklarına tıklayın (Tarih, Program kararı, Dosya…). İkinci tıklamada sıra tersine döner. | Liste o sütuna göre sıralanır; başlıkta sıralama oku görünür. |
| 7 | Bir analiz seçin. | Altta üç ayrı kart: **Cihaz kararı / Program kararı / İnsan kararı**. Kararlar renkle birlikte yazıyla da gösterilir. Teknik resimli analizde resim kararı program kartında ayrı satırdadır. İnsan kartında "Kayıtlı bir insan kararı yok…" yazar. |
| 8 | "Kayıt geçmişi" sekmesini açın. | Zincirdeki analizler, düzeltmeler, parça bağlantıları, etiket ve arşiv kayıtları zaman sırasıyla görünür. |
| 9 | "Etiketler…" → yeni etiket yazın (ör. `Hat 2, kontrol`) ve adınızı girin → Tamam. Sonra bir etiketin işaretini kaldırın. | Etiketler eklenir/kaldırılır; "Etiket" filtresinde seçilebilir; Kayıt geçmişinde EKLENDİ/KALDIRILDI satırları görünür. Kararlar değişmez. |
| 10 | "Arşivle…" → gerekçe boş bırakıp Tamam; sonra gerekçe yazarak Tamam. | Gerekçesiz reddedilir. Gerekçeyle analiz (ve düzeltme zinciri) listeden gizlenir; hiçbir şey silinmez. |
| 11 | Filtrelerde "Arşiv: Yalnız arşivdekiler" seçin → analizi seçin → "Arşivden çıkar…" (gerekçeyle). | Arşivlenen analiz "arşivde" etiketiyle görünür; geri alınınca normal listeye döner; Kayıt geçmişinde iki arşiv kaydı vardır. |
| 12 | Ana sayfadaki "son analizler"den veya parça kartından bir analizi açın, o sırada bu analizi dışlayan bir filtre etkin olsun. | Filtre temizlenir ve analiz seçili olarak görünür. |
| 13 | Parça kütüphanesinde bir parça seçin → "Arşivle…" (gerekçeyle). "Arşivdekileri de göster"i kapatıp açın. Sonra "Arşivden çıkar…". | Parça gizlenir/gösterilir; revizyonları, değerleri ve bağlantıları değişmez. |
| 14 | Teknik resimler sayfasında bir teknik resim seçin → "Arşivle…" (gerekçeyle) → geri alın. | Teknik resim gizlenir/gösterilir; okumaları, kararları ve onu kullanan analizler değişmez. |
| 15 | Dili EN/TR arasında değiştirin; 1366×768 ekranda filtre paneli açıkken sayfayı inceleyin. | Tüm metinler anında çevrilir; liste en az birkaç satır görünür kalır; üst/alt bölme sürüklenerek boyutlandırılabilir. |
