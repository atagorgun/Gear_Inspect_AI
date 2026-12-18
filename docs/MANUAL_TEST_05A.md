# 05A — Yeni arayüz kabuğu: elle test rehberi (Windows)

Bu rehber yalnızca 05A'da değişen arayüzü kontrol eder. Okuyucular, OCR ve karar kuralları değişmedi.
Gerçek test PDF'leri EXE paketinde yoktur; `examples` klasöründeki dosyaların hepsi SENTETİK'tir.

## Hazırlık
1. Mevcut veri klasörünüzü yedekleyin: `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data` klasörünü
   başka bir yere kopyalayın (05A veritabanını değiştirmez, ama yedek her zaman güvenlidir).
2. GitHub Actions'tan indirdiğiniz ZIP'i yeni bir klasöre açın ve `GearInspect.exe`'yi çalıştırın.

## Kontroller

| # | Adım | Beklenen |
|---|---|---|
| 1 | Programı açın | Solda koyu menü: Ana sayfa; ANALİZ (Yeni analiz, Analizler); VERİ (Standartlar ve Dokümanlar); en altta Ayarlar. Başka (henüz yapılmamış) menü yok. |
| 2 | Eski veri klasörüyle açtıysanız Analizler'e gidin | Önceki tüm analizler, düzeltmeler ve onaylar görünür. |
| 3 | Ana sayfa | Turuncu "Okuyucular ADAY" uyarısı; Hızlı işlemler; Son analizler; Bekleyen işler; Veri klasörü boyutu (birkaç saniye içinde dolar). |
| 4 | Alt durum çubuğu | "Çevrimdışı · OCR: … · Okuyucular: ADAY · Sürüm …". "Okuyucular: ADAY" üzerine gelince üç okuyucunun sürümü (hepsi `candidate`) görünür. Tesseract kuruluysa OCR "hazır", değilse "kullanılamıyor". |
| 5 | Menünün sağ üstündeki simgeye tıklayın, sonra Ctrl+B | Menü yalnızca simgelere daralır, tekrar genişler. Daralmışken simgenin üzerine gelince sayfa adı görünür. |
| 6 | Ctrl+1 … Ctrl+5, Ctrl+N | İlgili sayfalar açılır; Ctrl+N Yeni analiz'i açar. Menüde Tab ile bir düğmeye gelip ↑/↓ okları da sayfa değiştirir. |
| 7 | Ayarlar → Dil: English | Menü, başlık, ana sayfa ve durum çubuğu anında İngilizce olur; açık sayfa değişmez. Türkçe'ye geri alın. |
| 8 | Ana sayfa → "Sentetik demo analizini çalıştır" | Son analizlerde `[SENTETİK]` satırı çıkar. |
| 9 | Son analizlerde satıra çift tıklayın (veya seçip Enter) | Analizler sayfası açılır ve o analiz seçilidir. |
| 10 | `examples\SYNTHETIC_REVIEW_REQUIRED_TR.pdf`'i analiz edin, Ana sayfaya dönün | Bekleyen işler: "İnceleme bekleyen: 1"; satıra çift tıklayınca analiz açılır. |
| 11 | Bir PDF'i Ana sayfadaki kesikli alana sürükleyip bırakın | Yeni analiz sayfası açılır, dosya seçilidir; analiz kendiliğinden başlamaz. İki PDF bırakılırsa yalnızca ilki seçilir ve not gösterilir. |
| 12 | Yeni analizde "Analizi başlat" | Sağ üstteki iş göstergesi "Analiz: …" olur, bitince "Çalışan iş yok". Göstergeye tıklamak Yeni analiz sayfasını açar. |
| 13 | Analizler sayfasında alttaki tablo ile kanıt alanı arasındaki çizgiyi sürükleyin | Paneller yeniden boyutlanır. Kanıt düğmeleri iki satırdadır. |
| 14 | Pencereyi 1366×768 ekranda tam ekran yapın (veya küçültün) | Tüm sayfalarda düğmeler kesilmeden görünür. |
| 15 | Standartlar ve Dokümanlar sayfası | Eski Kütüphane sayfasıyla aynı: belge içe aktarma ve arama çalışır. |
| 16 | Programı kapatıp yeniden açın | Tüm analizler durur; açılış hızı önceki sürümle aynı hissedilir. |

## Bilinen sınırlar (05A)
- Bekleyen işler listesi en son 10 analizi gösterir; çok eski bir analiz Analizler listesinin ilk 50
  satırında değilse çift tıklama sayfayı açar ama satırı seçemez (sayfalama 05E'de gelir).
- Veri klasörü bölümünde klasör adları diskteki adlarıyla (documents, database …) gösterilir.
- Koyu tema yok (altyapı hazır). Parçalar, teknik resimler, referans arşivi ve istatistik menüleri
  ilgili alt görevlerde eklenecek.

Sorun görürseniz: adım numarası, ekran görüntüsü ve `GearInspectAI_Data\logs\gearinspect.log` dosyasının
son satırlarını iletin (log dosyasında ölçüm değeri yoktur, yine de paylaşmadan önce bakın).
