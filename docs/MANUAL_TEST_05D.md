# 05D manuel Windows kontrolü — Parça kütüphanesi ve parça kartı

Yalnızca sentetik örneklerle veya kendi yerel dosyalarınızla yapın. Sentetik örnekler EXE klasöründe
`examples` ve `examples\drawings` altında bulunur. Başlamadan önce veri klasörünüzün bir kopyasını almanız
(veya Ayarlar → Yedek al) önerilir. Sayfadaki her işlem için üstteki "Adınız" alanı doldurulmalıdır
(beyana dayalıdır, kimlik doğrulama değildir).

| # | Adım | Beklenen |
|---|------|----------|
| 1 | 05C ile kullanılmış veri klasörüyle yeni EXE'yi açın. | Program açılır; `backups` içinde `…_before_upgrade_from_0006_drawing_reviews.db` oluşur. Analizler ve teknik resimler aynen görünür. |
| 2 | Sol menüde PARÇALAR → "Parça kütüphanesi"ni açın (Ctrl+4). Teknik resimler artık Ctrl+5. | 05C'de oluşturduğunuz parçalar listede görünür. Hiç parça yoksa "Yeni parça ile oluşturabilirsiniz; teknik resim veya rapor gerekmez" yazar. |
| 3 | Adınızı yazmadan "Yeni parça"ya basın. | "Önce adınızı girin." mesajı; hiçbir şey kaydedilmez. |
| 4 | Adınızı yazın → "Yeni parça" → yalnızca parça kodu girin (ör. `TEST-PARCA-1`) → Tamam. | Parça oluşturulur ve kartı açılır. Ad, müşteri ve tüm teknik alanlar "bilinmiyor" görünür; hiçbir alana sıfır veya tahmini değer yazılmaz. |
| 5 | Mevcut bir kodun bir karakter farklısıyla yeni parça oluşturmayı deneyin. | Önce "benzer parça kodu var" sorusu çıkar; Hayır derseniz parça oluşmaz, otomatik birleştirme yoktur. |
| 6 | "Özet" sekmesinde "Parça adı" satırını seçin → "Değer gir / değiştir…" → bir ad girin. | Değer görünür; Kaynak "elle girildi", Doğrulama "doğrulanmadı". |
| 7 | "Revizyonlar ve teknik bilgiler" → "Yeni revizyon…" → `A` → Tamam. Ardından modül (ör. `1,75`), diş sayısı, düz/helisel diş seçin. | Değerler yalnızca A revizyonunda görünür. Modül "1.75 mm" olarak, virgülle girilen sayı noktalı saklanır. |
| 8 | Modüle `abc`, diş sayısına `17,5`, basınç açısına `95` girmeyi deneyin. | Her biri anlaşılır bir mesajla reddedilir; eski değer değişmez. |
| 9 | İkinci bir revizyon `B` ekleyin ve revizyon listesinden B'yi seçin. Sonra "(revizyonu bilinmeyen değerler)"i seçin. | B'de A'nın değerleri görünmez (hepsi "bilinmiyor"). Revizyonu bilinmeyen grup da ayrıdır. |
| 10 | A'daki modülü seçin → "Doğrula" → Evet. | Doğrulama sütunu "doğrulandı: Adınız, tarih" olur; Kaynak "elle girildi" olarak kalır. |
| 11 | Aynı modülü gerekçe yazmadan değiştirmeyi deneyin; sonra gerekçeyle değiştirin. | Gerekçesiz reddedilir. Gerekçeyle değişir ve yeniden "doğrulanmadı" olur. "Geçmiş" sekmesinde eski değer, doğrulama ve yeni değer görünür. |
| 12 | Bir alanı seçip "Bilinmiyor yap…" (gerekçeyle). | Değer "bilinmiyor" olur; önceki değer geçmişte kalır. |
| 13 | Parça kartında revizyon `B` seçiliyken "Teknik resim yükle" → `SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf`. Parçanın kodu SYN-0001 değilse uyuşmazlık sorusu çıkar. | Arayüz donmaz. Kod ve revizyon uyuyorsa "okundu ve bağlandı"; uymuyorsa önce onay, sonra gerekçe istenir; reddederseniz teknik resim bağlanmaz ama Teknik resimler sayfasında durur. |
| 14 | "Teknik resimler" sekmesinde teknik resmi seçin → "Değerleri revizyona aktar…". | Önce bir önizleme açılır: eklenecek, zaten kayıtlı, farklı (değiştirilmeyecek) ve aktarılmayan (gerekçesiyle) değerler listelenir. Evet derseniz yalnızca boş alanlar dolar; Kaynak "belgeden okundu: dosya adı" olur. Mevcut farklı değerler değişmez. |
| 15 | "Teknik resmi aç". | Teknik resimler sayfası o teknik resim seçili olarak açılır. |
| 16 | Parça kartında "Yeni analiz başlat". | Yeni analiz sayfası açılır; üstte "Bu analiz kaydedildikten sonra … parçasına bağlanacak" yazar. "Parçaya bağlama" ile kaldırılabilir. |
| 17 | `SYNTHETIC_UNVERIFIED_EN_REPORT.pdf` ile analizi başlatın (parça kodu SYN-0001, revizyon B olan karttan). | Analiz biter; sonuçta "… parçasına bağlandı" yazar. Parça kartının "Ölçüm raporları" sekmesinde rapor görünür; cihaz, program, kişi ve teknik resim kararları ayrı sütunlardadır. |
| 18 | Farklı kodlu bir parça kartından aynı raporla yeni analiz başlatın. | Analiz kaydedilir ama parçaya bağlanmaz; "bağlanmadı: rapordaki parça numarası farklı…" mesajı çıkar. |
| 19 | "Ölçüm raporları" → "Rapor bağla…" → listeden bir rapor seçin → Tamam. Rapordaki parça no. farklıysa onay ve gerekçe istenir. "Bağlantıyı kaldır…" gerekçesiz ve gerekçeyle deneyin. | Bağlantı kurulur; kaldırma gerekçesiz reddedilir, gerekçeyle yapılır; "Geçmiş" sekmesinde kayıtlar durur. "Analizi aç" Analizler sayfasında o analizi seçer. |
| 20 | "Notlar" sekmesinde genel bir not ve bir revizyon notu ekleyin. | Notlar tarih, ad ve kapsamla (genel / revizyon) listelenir; boş not reddedilir. |
| 21 | Arama kutusuna parça kodunun bir kısmını, adını veya müşteriyi yazın. | Liste anında süzülür. |
| 22 | Kartta karşılaştırma veya istatistik sekmesi arayın. | Böyle bir sekme yoktur; Özet'te "Teknik resim–rapor karşılaştırması ve istatistikler bu sürümde henüz yok" yazar. |
| 23 | Dili EN/TR arasında değiştirin; 1366×768 ekranda sayfayı inceleyin. | Tüm metinler anında çevrilir; düğmeler kesilmez; liste ve kart bölmesi sürüklenerek boyutlandırılabilir. |
