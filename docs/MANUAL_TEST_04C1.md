# 04C.1 — Windows'ta manuel kullanıcı testi (Türkçe)

Bu rehber, GearInspect.exe paketini kendi Windows bilgisayarınızda denemeniz içindir. Yeni
okuyucu veya özellik yoktur; mevcut sürüm test edilir. Bu belge ölçüm veya referans değeri
içermez; yalnızca beklenen program davranışını tarif eder.

## 1. Paketi indirme ve açma
1. GitHub'da Actions sekmesindeki main çalışmasını açın, sayfanın altındaki **Artifacts**
   bölümünden `GearInspect-<sürüm>-build<no>-windows-x64` dosyasını indirin (GitHub'a giriş
   yapmış olmanız gerekir). İndirilen dosya bir ZIP'tir.
2. ZIP'e sağ tıklayın → **Tümünü ayıkla** → örneğin `C:\GearInspect` klasörüne çıkarın.
   `GearInspect.exe` ile `_internal` klasörü aynı yerde kalmalıdır.
3. `GearInspect.exe`'ye çift tıklayın. Windows SmartScreen "Windows bilgisayarınızı korudu"
   derse **Ek bilgi → Yine de çalıştır** seçin (paket imzasızdır).

Python kurmanız **gerekmez**; Python ve tüm kütüphaneler pakettedir. Program internete
bağlanmaz.

## 2. Tesseract (OCR) — taranmış/görüntü sayfalar için
- Tesseract pakete **dahil değildir**. Yalnızca metin katmanı olmayan PDF'ler (taranmış
  örnekler, Klingelnberg KTH raporlarının görüntü sayfaları, Materials teknik resimleri) için
  gerekir. Gleason raporu, DamenCNC teknik resmi ve sentetik metin PDF'leri OCR'sız çalışır.
- Kurulum: Windows için Tesseract 5 kurulum programını kurun; kurulumda **German (deu)** ve
  **Turkish (tur)** dil verilerini de seçin (eng varsayılan gelir).
- Program şu yerlerde kendiliğinden aranır: `C:\Program Files\Tesseract-OCR`,
  `%LOCALAPPDATA%\Programs\Tesseract-OCR`, PATH. Başka yere kurduysanız **Ayarlar → Taranmış
  PDF okuma (OCR) → Tesseract.exe konumunu seç…** ile `tesseract.exe` dosyasını gösterin.
- Ayarlar sayfasında "Kullanılabilir: Tesseract 5… · Diller: eng, deu, tur" görünmelidir.
  Dil eksikse eksik dil adı yazılır.

## 3. Veri klasörü
`%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data` (Dosya Gezgini adres çubuğuna yazabilirsiniz).
Alt klasörler: `database` (veritabanı), `documents` (içe aktarılan orijinal PDF'ler),
`derived`, `exports` (Excel), `backups` (otomatik yedekler), `logs`, `models`.
Program klasörü silinse de bu klasör korunur. Ayarlar sayfasında klasörün yolu gösterilir.

## 4. İlk kontrol (isteğe bağlı)
Program klasöründe adres çubuğuna `powershell` yazıp Enter'a basın, sonra:
```
.\GearInspect.exe --self-test --report selftest.json
Get-Content selftest.json
```
`"ok": true` görünmelidir. Test geçici bir klasör kullanır, verilerinize dokunmaz.

## 5. Test senaryoları ve beklenen davranış
Sentetik örnekler paketteki `examples` klasöründedir. Gerçek dosyalar (sizin yerel
paketiniz) programa yalnızca sizin bilgisayarınızda verilir.

| # | Adım | Beklenen davranış |
|---|---|---|
| 1 | Programı açın; Ayarlar'da dili Türkçe/English değiştirin | Arayüz anında dil değiştirir; sürüm, veri klasörü ve OCR durumu görünür |
| 2 | Yeni analiz → `examples\SYNTHETIC_OK_TR.pdf` → Analizi başlat | Tamamlanır. Cihaz kararı OK, program kararı OK (yalnızca rapor limitleri kapsamında; teknik resim uygunluğu değildir) |
| 3 | `examples\SYNTHETIC_NOK_TR.pdf` | Program kararı UYGUN DEĞİL (NOK); limit aşan satırlar işaretlenir |
| 4 | `examples\SYNTHETIC_REVIEW_REQUIRED_TR.pdf` | Cihaz OK dese de program kararı İNCELEME GEREKLİ |
| 5 | `examples\SYNTHETIC_INSUFFICIENT_DATA_TR.pdf` | Program kararı YETERSİZ VERİ |
| 6 | `examples\scanned\SYNTHETIC_SCANNED_OK_EN.pdf` (Tesseract yokken) | "PDF'te metin katmanı yok … kullanılabilir OCR motoru bulunamadı" hatası; analiz kaydedilmez |
| 7 | Aynı dosya (Tesseract kuruluyken) | Tamamlanır; OCR ile okunan değerler aday olduğu için program kararı İNCELEME GEREKLİ |
| 8 | Rapor `examples\drawings\SYNTHETIC_STRICTER_EN_REPORT.pdf` + teknik resim `..._STRICTER_EN_DRAWING.pdf` | Rapor limitlerine göre OK; teknik resim kararı NOK (teknik resim limitleri daha dar). İki karar ayrı gösterilir |
| 9 | Geçmiş → bir analiz seç → Rapor limitleri sekmesinde bir satır seç | Sağda kaynak metin, sayfa, bölge ve PDF görüntüsünde kırmızı çerçeve |
| 10 | Bir satırda **Değeri düzelt…** (ad ve gerekçe girin) | Yeni analiz oluşur; eski analiz değişmeden kalır |
| 11 | Excel'e aktar (TR ve EN) | `.xlsx` dosyası oluşur; 8 sayfa; kararlar metin + kod olarak yazılır |
| 12 | Gerçek: Gleason GAMA raporu (OCR gerekmez) | Tamamlanır; aynı sayfadaki raporlar ayrı gösterilir; aday okuyucu olduğu için program kararı İNCELEME GEREKLİ; waviness raporları değerlendirilmez |
| 13 | Gerçek: Klingelnberg KTH raporu (Tesseract kurulu) | Tamamlanır (birkaç on saniye sürebilir); program kararı İNCELEME GEREKLİ; çelişkili/okunamayan hücreler değer almaz, diş numarası doğrulanamayan değerler diş numarasız kalır |
| 14 | Aynı KTH raporu Tesseract olmadan | "…kullanılabilir OCR motoru bulunamadı" hatası; analiz kaydedilmez |
| 15 | Gerçek: Klingelnberg konik (bevel) raporu | Tamamlanır; program kararı İNCELEME GEREKLİ |
| 16 | Gerçek: Gleason raporu + DamenCNC teknik resmi | Tamamlanır; teknik resim kararı YETERSİZ VERİ (teknik resimden gereksinim türetilmez); Geçmiş → **Dişli verileri** sekmesinde tablo değerleri, birim/sembol notları ve genel tolerans görünür |
| 17 | Dişli verileri sekmesinde bir satır seç | Sağda teknik resimdeki konum kırmızı çerçeveyle; okuma yöntemi ve doğrulama durumu (ADAY) yazılır |
| 18 | **Dişli değerini düzelt…** → anlaşılmayan bir metin (ör. `abc`) | "Düzeltme kaydedilmedi: value not understood (UNREADABLE)" uyarısı; hiçbir şey kaydedilmez |
| 19 | **Dişli değerini düzelt…** → birimli geçerli bir değer + ad + gerekçe | Yeni analiz; satırda "Kişi tarafından girildi" ve "Orijinal okuma" sütununda eski değer görünür |
| 20 | **Okunan değeri onayla** | Yeni analiz; doğrulama KULLANICI ONAYLI olur; okuma durumu aynı kalır |
| 21 | **Eksik değer ekle…** (teknik resim, parametre, değer) | Yeni analiz; değer "Kişi tarafından girildi" olarak eklenir; okunmuş bir değeri ikinci kez eklemek reddedilir |
| 22 | Aynı rapor + aynı teknik resmi **Resim ekle…** ile tekrar ekle | Önceki düzeltme ve onaylar, okuma değişmediyse yeniden uygulanır |
| 23 | Gleason raporu + Materials m2 veya m3 teknik resmi (Tesseract kurulu) | Dişli verileri OCR ile okunur ("OCR okumaları uyumlu"); m3'te bir değer "Okumalar çelişkili" olarak değersiz kalır ve özet satırında çelişki yazar |
| 24 | Gleason raporu + Materials p05 teknik resmi | İki ayrı teknik resim (Teknik resim 1 ve 2); tablo ile şekil açıklaması arasındaki modül çelişkileri özet satırında "açık, program tarafından çözülmedi" olarak görünür |
| 25 | Materials teknik resmi, Tesseract olmadan | "Teknik resim taranmış görüntü; kullanılabilir OCR motoru yok. Analiz kaydedilmedi." |
| 26 | Teknik resim yerine makale/katalog sayfası ekle (ör. Tandler, Torino) | "Teknik resim biçimi tanınmadı …"; analiz kaydedilmez |
| 27 | Teknik resmi ölçüm raporu olarak seç (ör. DamenCNC) | "Rapor biçimi tanınmadı; desteklenmeyen biçimlerden değer okunmaz."; analiz kaydedilmez |
| 28 | Kütüphane sayfası | Belge içe aktarma ve arama çalışır |
| 29 | Programı kapatıp yeniden açın | Geçmişteki tüm analizler, düzeltmeler ve onaylar durur |

Geri bildirim için her testte not edin: test numarası, dosya, gördüğünüz mesaj/karar, ekran
görüntüsü (gerçek değer içeriyorsa paylaşmadan önce karar verin) ve beklenenden farkı.

## 6. Bilinen sınırlamalar (bu sürüm)
- Tüm gerçek veri okuyucuları **adaydır** (Klingelnberg `04a1.0-candidate`, Gleason
  `04b0.1-candidate`, teknik resim `04c0.1-candidate`); üretim doğrulaması yapılmadı. Gerçek
  raporlarda program kararı inceleme gerektirir; otomatik kalite onayı yoktur.
- Teknik resim tek başına analiz edilemez; bir ölçüm raporuna eklenir. Gerçek teknik
  resimden gereksinim/limit türetilmez, bu yüzden teknik resim kararı YETERSİZ VERİ olur.
- Teknik resim ile rapor otomatik eşleştirilmez; teknik resim/rapor tolerans karşılaştırması
  arayüzde henüz yoktur.
- Antetten parça no/revizyon, sertlik, ısıl işlem, pürüzlülük okunmuyor; görünüşteki ölçüler
  (ör. kesitte verilen delik çapı) parametreye atanmıyor; GD&T okunmuyor.
- Gleason: LEAD, pitch, runout ve waviness değerlendirmesi yok; başka GAMA şablonları reddedilir.
- Klingelnberg: bazı Cα/ffβ toleransları, L/R işaret kuralı, MdK Soll, Kon ve MfHβ açık.
- Standart formülleri (ISO/DIN tolerans hesabı) yok; geçme kodları (H7) ve genel tolerans
  sınıfları yalnızca metin olarak saklanır. Sınıf (grade) hesabı yalnızca SENTETİK test kuralıyla.
- Aynı anda tek dosya analiz edilir (toplu işlem yok). OCR'lı dosyalar yavaştır (dosya başına
  yaklaşık 10–40 sn).
- Yerel yapay zekâ isteğe bağlıdır (Ollama, yalnızca bu bilgisayar); kapalıyken açıklamalar
  sabit şablonlardan gelir.
- Paket imzasızdır (SmartScreen uyarısı); kullanıcı girişi yoktur, girilen adlar beyan esaslıdır.
- 04D (bağımsız doğrulama) ve Görev 05 başlamadı.

## 7. Güncelleme ve yedekleme
- Kayıtlar program klasöründe değil, veri klasöründedir. Yeni sürüme geçerken: programı
  kapatın → eski program klasörünü silin (veya yeniden adlandırın) → yeni ZIP'i çıkarın →
  çalıştırın. Veri klasörüne dokunmayın.
- Veritabanı şeması yükseltilmeden önce program otomatik yedek alır (`backups`).
- Elle yedek: programı **kapatın**, `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data`
  klasörünün tamamını (database, documents, exports dahil) tarihli bir adla başka bir diske
  veya klasöre kopyalayın, ör. `D:\Yedek\GearInspectAI_Data_2026-12-18`.
- Geri yükleme: programı kapatın, mevcut veri klasörünü yeniden adlandırın, yedeği aynı ada
  kopyalayın. Eski bir yedeği daha yeni bir sürümle açabilirsiniz (şema yükseltilir, öncesinde
  yedek alınır); yeni sürümün veritabanını eski programla açmayın.
- Gerçek ölçüm dosyaları `documents` klasörüne kopyalanır; yedekleri buna göre koruyun.
