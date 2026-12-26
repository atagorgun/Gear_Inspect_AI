# GearInspect AI Kullanım Kılavuzu

Sürüm 0.4.0 · Aralık 2026 · Windows 10/11 x64

> Ekran görüntülerindeki bütün parça adları, kişiler ve ölçümler uydurmadır.

## İçindekiler

1. Programın amacı ve sınırları
2. Kurulum ve ilk açılış
3. Tesseract kurulumu (taranmış raporlar için)
4. Ölçüm raporu analiz etme
5. Sonuçları okuma
6. Ölçüm düzeltme ve doğrulama
7. Teknik resimler ve parçalar
8. Standarda göre değerlendirme
9. Standart ve kitap yükleme
10. Yapay zekâ ayarları
11. Asistan ve yapay zekâ yorumları
12. Excel raporu
13. Yedekleme, geri yükleme ve güncelleme
14. Sık karşılaşılan durumlar
15. Bilinen sınırlamalar

## 1. Programın amacı ve sınırları

GearInspect AI, dişli ölçüm raporlarını okur, ölçülen değerleri raporda yazan sınırlarla karşılaştırır ve sonucu kaynağıyla birlikte gösterir. Teknik resim eklerseniz resimdeki gereksinimleri ayrıca değerlendirir.

Program parça kabul etmez. Üç karar her zaman ayrı durur:

| Karar | Kim verir? |
|---|---|
| Cihaz kararı | Ölçüm cihazı; rapordan okunur |
| Program kararı | Programın sayısal karşılaştırması |
| İnsan kararı | Siz |

"Uygun" sonucu yalnızca raporda yazan sınırlara göre uygun demektir. Resme veya bir standarda uygunluk anlamına gelmez.

Rapor okuyucuları **aday** durumundadır: üretimde bağımsız olarak doğrulanmamıştır. Okunan değerleri kaynak raporla karşılaştırmadan karar vermeyin.

## 2. Kurulum ve ilk açılış

1. İndirdiğiniz ZIP dosyasını bir klasöre **tamamen çıkarın**, örneğin `C:\Programlar\GearInspect`. ZIP'in içinden çalıştırmayın.
2. `GearInspect.exe` dosyasına çift tıklayın. Python gerekmez, yönetici izni istenmez.
3. Windows "Bilgisayarınızı korudu" derse **Ek bilgi → Yine de çalıştır** seçin. Program dijital olarak imzalı değildir. Şirket bilgisayarında önce IT biriminize danışın.
4. Adınızı, soyadınızı ve size verilen ortak şifreyi girin.

![Oturum açma penceresi](img/giris.png)

Girdiğiniz ad, yaptığınız düzeltme ve onayların yanına yazılır. Bu ekran bir güvenlik önlemi değildir; veriler Windows klasör izinleriyle korunur.

![Ana sayfa](img/ana_sayfa.png)

Ana sayfada son analizler ve sizi bekleyen işler görünür. Dil ve açık/koyu tema: **Ayarlar → Görünüm ve dil**.

## 3. Tesseract kurulumu (taranmış raporlar için)

Metin içeren PDF'ler için ek bir şey gerekmez. Rapor taranmış bir görüntüyse program ücretsiz Tesseract programını kullanır. Tesseract pakete dahil değildir.

1. Tesseract 5'i kurun. Şirket bilgisayarında kurulumu IT biriminizden isteyin.
2. Kurulumda **İngilizce, Almanca ve Türkçe** dil dosyalarını seçin (`eng`, `deu`, `tur`).
3. Program Tesseract'ı `Program Files` klasöründe veya PATH'te kendisi bulur. Başka bir yerdeyse **Ayarlar → OCR → Tesseract.exe konumunu seç…** ile gösterin. Bunun için yönetici izni gerekmez.

Pencerenin altındaki durum çubuğunda **OCR: hazır** yazıyorsa kurulum tamamdır. OCR ile okunan her değer, siz onaylayana kadar "doğrulanmamış" kalır.

## 4. Ölçüm raporu analiz etme

![Yeni analiz](img/yeni_analiz.png)

1. **Yeni analiz** sayfasını açın.
2. Ölçüm cihazının **markasını** seçin. Rapor yalnızca o markanın okuyucusuyla okunur.
3. **Ölçüm PDF'i seç** düğmesine basın veya dosyayı alana sürükleyin.
4. İsterseniz **Teknik resim PDF'i ekle** ile parçanın resmini ekleyin.
5. **Analizi başlat** düğmesine basın. İşlem arka planda sürer; **İptal** ile durdurabilirsiniz.

| Marka | Durum |
|---|---|
| Klingelnberg | Okunur: DIN 3962 silindirik, DIN 3965 konik ve P65 profil/helis düzenleri (aday) |
| Gleason | GAMA raporları okunur (aday) |
| Höfler | Okuyucu yok; gerçek örnek rapor gerekiyor |
| Wenzel | Okuyucu yok; gerçek örnek rapor gerekiyor |

Aynı markanın farklı bir rapor düzeni de tanınmayabilir. Bu durumda program tahmin yapmaz, nedenini yazar.

**Birden çok dosya:** **Toplu içe aktarma** sekmesinde dosya veya klasör ekleyip **Kuyruğu başlat** düğmesine basın.

## 5. Sonuçları okuma

Analiz bitince **Analizler** sayfasından açılır.

![Genel Bakış](img/genel_bakis.png)

**Genel Bakış** şunları gösterir:

- tolerans içinde, tolerans dışında ve okunamayan ölçümlerin sayısı,
- cihaz, program ve insan kararı,
- kısa değerlendirme ve önerilen kontroller,
- toleransını en çok kullanan ölçümler.

"Tolerans kullanımı %124", ölçülen değerin sınırın %24 üzerinde olduğu anlamına gelir.

![Ölçümler ve kaynak kanıtı](img/olcumler.png)

**Ölçümler** sekmesinde bir satır seçtiğinizde değerin PDF'te okunduğu yer sağda işaretlenir. Kontrol etmenin en hızlı yolu budur.

| Sekme | İçerik |
|---|---|
| Teknik Resim | Resimdeki gereksinimlere göre ayrı değerlendirme |
| PDF Önizleme | Raporun kendisi |
| Standart | Şirketinizin girdiği standart kuralına göre hesap (bölüm 8) |
| Geçmiş | Analizin sürümleri, kim ne zaman ne değiştirdi |

## 6. Ölçüm düzeltme ve doğrulama

**Bir değeri doğrulamak:** Satırı seçin, sağdaki kaynakla karşılaştırın, **Değeri onayla…** düğmesine basın.

**Bir değeri düzeltmek:** Satırı seçip **Ölçümü düzelt…** düğmesine basın. Yeni değeri, birimi, ondalık ayracını ve gerekçeyi yazın. Diş numarası, yanak ve rapor sınırları da buradan düzeltilir.

![Değer düzeltme penceresi](img/duzeltme.png)

**Diş numaraları:** Bir sütunun diş numarası okunamadıysa **Sütuna diş no ver** ile o sütunun tamamına girebilirsiniz.

**Hepsini birden doğrulamak:** Raporu baştan sona kontrol ettiyseniz üstteki **Tümünü doğrula** düğmesini kullanın. Okunamayan ve çelişkili ölçümler bu işleme girmez; onları tek tek düzeltin.

Her düzeltme ve onay **yeni bir analiz sürümü** oluşturur. Önceki sürüm değişmez ve **Geçmiş** sekmesinden görülebilir. Program kararı yeni değerlere göre yeniden hesaplanır.

## 7. Teknik resimler ve parçalar

- **Teknik resimler** sayfasında resim yükleyip okunan dişli verilerini kontrol edebilirsiniz. Çelişkili okunan alanlar açıkça gösterilir ve hesaplarda siz onaylamadan kullanılmaz.
- **Parça kütüphanesi** aynı parçanın raporlarını, resimlerini ve notlarını bir arada tutar.
- Parça numarası uyuşmayan bir raporu bağlarken program sizden onay ve gerekçe ister.

![Parça kartı](img/parca.png)

## 8. Standarda göre değerlendirme

Raporda yazan toleranslardan bağımsız bir hesap yapmak için **Standart** sekmesini kullanın.

> **Program hiçbir gerçek standardın formülünü veya tablosunu içermez.** ISO 1328, DIN 3962 ve AGMA için hazır kural yoktur. Kuralı, standardı kullanma hakkı olan şirketiniz girer.

Hazırlık bir kez yapılır:

1. **Standart → Kuralları yönet → Örnek dosyayı kaydet**. İçindeki sayılar uydurmadır; hepsini standarttan alınan değerlerle değiştirin.
2. Her parametre için en az iki örnek hesap yazın. Örnekler bağımsız bir kaynaktan olmalıdır.
3. **Kural dosyası ekle** ile dosyayı yükleyin. Program bütün örnekleri hesaplar.
4. Örneklerin tamamı birebir tutarsa ayrıntıları standartla karşılaştırıp **Kuralı onayla** düğmesine basın.

Biçimin ayrıntısı `docs/STANDARD_RULES.md` belgesindedir.

![Standart sekmesi (uydurma kural)](img/standart.png)

Hesap için kuralı, dişli türünü ve kalite sınıfını seçin, geometri değerlerini girin ve **Hesapla** düğmesine basın. Teknik resimden doğrulanmış değerler hazır gelir. Sonuç cihaz, program ve insan kararını değiştirmez; rapordaki toleransla farkı ayrı sütunda gösterilir.

Yüklediğiniz standart PDF'leri ve yapay zekâ yanıtları hiçbir zaman kural olmaz.

## 9. Standart ve kitap yükleme

![Standartlar ve Dokümanlar](img/belgeler.png)

1. **Standartlar ve Dokümanlar → Belge ekle…**
2. Başlığı, türü ve belgede yazıyorsa baskıyı girin. Kullanım hakkınız olduğunu onaylayın.
3. Program belgeyi arka planda okur. **Durdur** ve **Devam et** kullanılabilir; kaldığı yerden sürer.

| Durum | Ne yapmalı? |
|---|---|
| Kullanıma hazır | Bir şey gerekmez |
| Kısmen okunabildi | **Diğer → Okunamayan sayfaları yeniden oku** (OCR gerekir) |
| İnceleme gerekli | Ayrıntıdaki uyarıya bakın |
| İşlenemedi | Neden yazar; dosyayı veya OCR kurulumunu kontrol edin |

Asistan bu belgelerden kısa alıntılar gösterir ve kaynağını, maddesini, sayfasını yazar. Bir belgeyi asistanda kullanmamak için **Yapay zekâda kapat** düğmesine basın. Formül ve karmaşık tablo alıntılarını mutlaka belgenin kendisinden kontrol edin.

## 10. Yapay zekâ ayarları

Yapay zekâ isteğe bağlıdır. Kapalıyken okuma, karşılaştırma, düzeltme, Excel ve yedekleme aynen çalışır. Yapay zekâ hiçbir değeri, sınırı veya kararı değiştiremez.

**Ayarlar → Yapay zekâ** sayfasında önce çalışma modunu seçin:

| Mod | Nereye bağlanır? |
|---|---|
| Yerel / çevrimdışı (varsayılan) | Yalnızca bu bilgisayardaki modele |
| Kurum içi sunucu | Yalnızca sizin tanımladığınız kurum sunucusuna |
| Harici servis (API) | Tanımladığınız internet servisine; kurum izni gerekir |

![Yapay zekâ ayarları](img/ayar_yz.png)

### Yerel model: Ollama

1. Ollama'yı ve bir sohbet modelini kurun. Program model indirmez.
2. **Yapay zekâyı kullan** kutusunu işaretleyin, **Ollama modeli** listesinden modeli seçin.
3. **Kaydet**, ardından **Bağlantıyı test et** düğmesine basın.

LM Studio ve llama.cpp server için aynı sayfadan **Sağlayıcı ekle…** seçin.

### Claude API

1. Çalışma modunu **Harici servis (API)** yapın ve uyarıyı okuyup onaylayın.
2. **Sağlayıcı ekle… → Anthropic Claude API** seçin.
3. Profil adını ve API anahtarını girin, **Modelleri getir** ile listeden model seçin. Liste gelmezse model adını elle yazabilirsiniz.
4. **Bağlantıyı test et** ve **Örnek yanıt al** düğmelerini deneyin. Bu iki işlem ölçüm verisi göndermez.
5. Profili kaydedin, sonra **Sohbet ve yorum modeli** listesinden seçip sayfayı kaydedin.

claude.ai web hesabı bunun için yeterli değildir; bir API anahtarı gerekir.

### Kurum içi sunucu

Bilgileri IT biriminizden alın. İstenecek bilgilerin listesi: `docs/IT_BILGI_LISTESI.md`.

![Kurumsal sunucu tanımlama](img/saglayici.png)

**Kurumsal sunucu / ağ geçidi** türünü seçip adresi, anahtarı ve modeli girin. API protokolü, vekil sunucu ve kurum sertifikası gibi alanlar **Gelişmiş ayarları göster** altındadır. Kurumunuzda yalnızca bir web sayfası varsa bağlantı kurulamaz; IT biriminizden bir API adresi isteyin.

### Ne gönderilir?

- **Gönderilebilecek içerik** alanı üst sınırı belirler. Harici servislerde başlangıç değeri yalnızca anonim sayısal özettir.
- Parça, müşteri, seri no, kişi ve dosya adları gönderilmeden önce etiketlerle değiştirilir. Serbest metindeki her ayrıntı tanınamayabilir.
- Her gönderimden önce metin size gösterilir; siz onaylamadan gitmez.
- PDF'in, resmin veya standardın tamamı hiçbir zaman gönderilmez.
- Bir sunucu yanıt vermezse program başka bir sağlayıcıya geçmez.

> Kurum içi bir adres, verinin kurum dışına aktarılmadığını kanıtlamaz. Bunu IT biriminizle doğrulayın.

API anahtarları Windows Kimlik Bilgisi Yöneticisi'nde saklanır; veri klasörüne, günlüklere ve yedeklere yazılmaz. Başka bir bilgisayara geçerseniz yeniden girmeniz gerekir.

### Modeli değiştirme

Modeli veya sağlayıcıyı istediğiniz zaman değiştirebilirsiniz. Analizler, düzeltmeler, belgeler ve eski yorumlar korunur. Her yorumda hangi modelin yazdığı görünür.

### Arama modeli (isteğe bağlı)

Belgelerde anlamca arama için ayrı bir **Arama modeli** seçilebilir. Boş bırakırsanız kelime ve Türkçe/İngilizce/Almanca terim sözlüğü ile arama yapılır. Harici servisler bu iş için kullanılmaz.

### Yapay zekâ testi

**Yapay zekâyı test et** düğmesi seçili modele sabit sorular sorar ve yanıtları kayıtlarla karşılaştırır. **Kaynak kullanımı testi** belgeden doğru alıntı yapılıp yapılmadığını ölçer. Yeni bir modele geçtiğinizde ikisini de çalıştırın.

## 11. Asistan ve yapay zekâ yorumları

![Asistan](img/asistan.png)

Üstteki **Kapsam** listesinden bir analiz seçip sorunuzu yazın. Örnekler:

- Fα nedir?
- Bu parça neden uygunsuz?
- En kritik 5 ölçümü göster.
- Hangi dişlerde problem var?
- Bu raporu detaylı yorumla.
- Bu ölçümü önceki ölçümle karşılaştır.

Kısa soruya kısa yanıt gelir; ayrıntı isterseniz ayrıntılı yanıt gelir. Tablodaki sayıları model değil, program kayıtlardan yazar. **Kaynaklar ve ayrıntılar** bağlantısı yanıtın dayandığı kayıtları açar. Hangi analizi sorduğunuz belli değilse program tahmin etmez, size sorar.

"Olası neden" başlığındaki cümleler doğrulanmamış önerilerdir. Modelin yanıtı kayıtlarla çelişirse gösterilmez; yerine programın kendi metni gelir ve bu açıkça yazılır.

Analiz bitince otomatik yorum oluşturulabilir (**Ayarlar → Yapay zekâ**). Gönderim öncesi onay isteyen sunucularda otomatik yorum yapılmaz.

## 12. Excel raporu

Analizi açın, **Rapor dili**ni seçin, **Excel'e aktar…** düğmesine basın.

| Sayfa | İçerik |
|---|---|
| Özet | Kararlar, sayılar, en yüksek tolerans kullanımları ve grafik |
| Ölçümler | Bütün satırlar; süzülebilir |
| Program değerlendirmesi | Programın bulguları |
| Yapay zekâ yorumu | Yorum, modeli ve ait olduğu analiz sürümü |
| Teknik resim | Yalnızca resim eklendiyse |
| Standart değerlendirmesi | Yalnızca hesap yapıldıysa |
| Kaynaklar ve kayıtlar | Kaynak belgeler ve düzeltmeler |

Dosya kaydedildikten sonra program kararları analizle yeniden karşılaştırır. Bilinmeyen değerler boş kalır; sıfır yazılmaz.

## 13. Yedekleme, geri yükleme ve güncelleme

Verileriniz program klasöründe değil, `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data` klasöründedir.

**Yedek almak:** **Ayarlar → Veri depolama → Yedek al**. Program yedeği yazdıktan sonra doğrular. Yedeği ayrıca başka bir diske kopyalayın.

**Geri yüklemek:** **Yedekten geri yükle…** ile yedek klasörünü seçin. Yedek yeni bir klasöre açılır, mevcut verileriniz değişmez. Ardından **Geri yüklenen klasörü etkin yap** düğmesine basıp programı yeniden başlatın.

**Güncellemek:**

1. Programı kapatın.
2. Yeni ZIP'i yeni bir klasöre çıkarın ve oradaki `GearInspect.exe` dosyasını açın.
3. Veritabanı yükseltilmeden önce otomatik yedek alınır. Belgeleri yeniden yüklemeniz gerekmez.
4. Her şey yerindeyse eski program klasörünü silebilirsiniz.

Yükseltilmiş verileri eski bir sürümle açamazsınız.

## 14. Sık karşılaşılan durumlar

| Görünen | Nedeni | Çözüm |
|---|---|---|
| Rapor biçimi tanınmadı | Bu düzen için okuyucu yok | Markayı kontrol edin; örnek raporu geliştiriciye iletin |
| Rapor başka bir markaya ait | Yanlış marka seçildi | Doğru markayı seçip yeniden başlatın |
| OCR kullanılamıyor | Tesseract veya dil dosyası yok | Bölüm 3 |
| Yetersiz veri | Karar için gereken değerler eksik veya doğrulanmamış | Ölçümler sekmesinde eksik satırları tamamlayın |
| Bellek yetersiz (yapay zekâ) | Model boş belleğe sığmıyor | Diğer programları kapatın, bağlam penceresini küçültün veya daha küçük model seçin |
| Model zamanında yanıt vermedi | Model bu bilgisayarda yavaş | Daha kısa soru sorun veya süre sınırını artırın |
| Modele ulaşılamadı | Ollama veya sunucu kapalı | Ollama'yı açın veya IT biriminize danışın |
| Anahtar kabul edilmedi | Yanlış veya süresi dolmuş anahtar | Profili düzenleyip yeni anahtarı girin |
| Sertifika doğrulanamadı | Kurum kendi sertifikasını kullanıyor | IT biriminizden CA sertifikasını (PEM) alıp profilde seçin. Doğrulama kapatılamaz |
| Kurum ilkesi izin vermiyor | IT bu sunucuyu engellemiş | IT biriminize danışın |

Program günlüğü veri klasöründeki `logs\gearinspect.log` dosyasındadır.

**Kurulum kontrolü:** PowerShell'i program klasöründe açıp çalıştırın. `"ok": true` görmelisiniz; kendi verilerinize dokunmaz.

```powershell
.\GearInspect.exe --self-test --report selftest.json
Get-Content selftest.json
```

## 15. Bilinen sınırlamalar

- Okuyucular aday durumdadır. Okunan değerleri kaynakla karşılaştırın.
- Höfler ve Wenzel raporları okunmaz.
- Gerçek standart kuralı programla gelmez.
- Gerçek Claude, OpenAI ve kurum sunucusu bağlantıları geliştirme sırasında denenemedi; yalnızca taklit sunucularla denendi.
- Yapay zekânın mühendislik değerlendirmeleri doğrulanmamış görüştür.

Tam liste: `docs/KNOWN_LIMITATIONS.md`.
