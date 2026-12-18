# 05B manuel Windows kontrolü

Yalnızca sentetik örnekler veya kendi yerel verilerinizle yapın. Kontrollere başlamadan önce mevcut
veri klasörünüzün (`%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data`) elle bir kopyasını almanız önerilir.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Önceki sürümle (0.3.0, 05A) kullanılmış veri klasörüyle yeni EXE'yi açın. | Program açılır; `backups` içinde `inspection_…_before_upgrade_from_0004_drawings_library.db` oluşur. Analizler sayfasındaki tüm eski analizler, sonuçları ve kararları aynen görünür. |
| 2 | Analizler sayfasında en sağdaki "Parça" sütununa bakın. | Tüm eski analizlerde "parçaya bağlanmamış" yazar. |
| 3 | Ayarlar → Yedekleme ve geri yükleme → "Yedek al". | İşlem sırasında düğmeler pasif olur, arayüz donmaz. Sonunda "Yedek alındı ve doğrulandı: …\backups\full_… (N dosya, boyut; şema 0005_parts_foundation)" yazar. |
| 4 | "Yedeği doğrula…" ile az önce oluşan `full_…` klasörünü seçin. | "Yedek doğrulandı: … analiz, … belge" — sayılar Analizler sayfasıyla uyumlu. |
| 5 | Yedek klasörünü Gezgin'de başka bir yere kopyalayın, kopyadaki `documents` altındaki bir PDF'i silin (veya bir baytını değiştirin), sonra bu kopyayı "Yedeği doğrula…" ile seçin. | "Yedek doğrulanamadı (… sorun): FILE_MISSING / HASH_MISMATCH …". |
| 6 | Aynı bozuk kopyayı "Yedekten geri yükle…" ile seçin. | "İşlem yapılamadı: Yedek doğrulanamadı; hiçbir şey kopyalanmadı". Veri klasörünün yanında yeni klasör oluşmaz. |
| 7 | Sağlam `full_…` yedeğini "Yedekten geri yükle…" ile seçin. | "Geri yükleme tamamlandı ve kopya doğrulandı: …GearInspectAI_Data_restored_… Etkin veri klasörü değiştirilmedi." "Geri yüklenen klasörü etkin yap" düğmesi görünür. Program hâlâ eski klasörü kullanır. |
| 8 | "Geri yüklenen klasörü etkin yap" → onay penceresinde Evet. Programı kapatıp açın. | Ayarlar'daki veri klasörü yolu `…_restored_…` olur; tüm analizler aynen görünür. Eski klasör yerinde durur. |
| 9 | Ayarlar → "Varsayılan veri klasörüne dön", programı yeniden başlatın. | Veri klasörü yeniden varsayılan klasördür; içerik 1. adımdaki gibidir. |
| 10 | Dili EN/TR arasında değiştirin. | Yedekleme bölümü ve "Parça" sütunu anında çevrilir. |
| 11 | 1366×768 ekranda Ayarlar sayfasını kaydırarak inceleyin. | Düğmeler ve uzun yollar kesilmeden okunur (uzun yollar araç ipucunda tam görünür). |

Not: Program `--data-dir` veya `GEARINSPECT_DATA_DIR` ile başlatılıyorsa 8. adımdaki seçim kullanılmaz
(açık seçim önceliklidir). Eski yedek ve geri yüklenen klasörler otomatik silinmez; gerekirse elle silinir.
