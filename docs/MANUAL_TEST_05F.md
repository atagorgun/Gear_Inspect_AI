# 05F manuel Windows kontrolü — Toplu içe aktarma kuyruğu

Yalnızca sentetik örneklerle (EXE klasöründe `examples`, `examples\drawings`, `examples\scanned`) veya kendi
yerel dosyalarınızla yapın. Başlamadan önce Ayarlar → Yedek al önerilir.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Yeni EXE'yi mevcut veri klasörüyle açın → Yeni analiz (Ctrl+2). | Sayfanın altında "Toplu içe aktarma" bölümü görünür. Tek dosyalı analiz eskisi gibi çalışır. |
| 2 | Tek bir PDF'i sürükleyip bırakın. | Dosya tek analiz için seçilir; kuyruğa eklenmez; hiçbir şey başlamaz. |
| 3 | `examples` klasörünü (veya birkaç PDF'i) sayfaya sürükleyin. | Dosyalar kuyruğa eklenir ("… eklendi"); hiçbir işlem başlamaz. Alt klasörler de taranır; PDF olmayanlar atlanır. |
| 4 | Mod: "Sakla ve sınıflandır (okuma yok)" → "Kuyruğu başlat". | Dosyalar sırayla "saklandı" olur. Tür sütununda "Ölçüm raporu (GI-SYNTH-1)", "Teknik resim", "Yalnız görüntü (OCR gerekir)" görünür. Analizler sayfasında yeni analiz **oluşmaz**. |
| 5 | Aynı klasörü tekrar ekleyip aynı modda başlatın. | Her satırda "Daha önce alınmış; saklı orijinal yeniden kullanıldı" yazar; disk kullanımı artmaz. |
| 6 | "Bitenleri listeden kaldır" → klasörü tekrar ekleyin → Mod: "Sakla ve oku" → "Kuyruğu başlat". | Üst çubukta "Toplu n/N: aşama" görünür; arayüz donmaz. Raporlar "Analiz kaydedildi. Program kararı: …", teknik resimler "Teknik resim okundu" olur. OCR yoksa taranmış dosyalar anlaşılır bir nedenle "başarısız" olur ve kuyruk devam eder. |
| 7 | Kuyruk çalışırken "Analizi başlat" ve "Dosya ekle…" düğmelerine bakın. | Devre dışıdır (işler sırayla çalışır). |
| 8 | Biten bir rapor satırına çift tıklayın. | Analizler sayfası o analiz seçili açılır. |
| 9 | Birkaç dosya ekleyip başlatın ve hemen "Kuyruğu iptal et". | Çalışan dosya "iptal edildi; sonuç kaydedilmedi", başlamamış dosyalar "Başlamadı (kuyruk iptal edildi)" olur. Analizler sayfasında yarım bir analiz yoktur. |
| 10 | "Başarısızları yeniden dene" → "Kuyruğu başlat". | İptal edilen ve başarısız dosyalar yeniden işlenir; bitmiş dosyaların sonuçları değişmez. |
| 11 | Ana sayfaya iki PDF bırakın. | Yeni analiz açılır; dosyalar kuyruğa eklenir, başlamaz. |
| 12 | Dili EN/TR arasında değiştirin. | Kuyruk tablosu ve düğmeler anında çevrilir; durumlar korunur. |
