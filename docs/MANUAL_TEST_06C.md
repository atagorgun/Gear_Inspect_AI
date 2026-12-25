# 06C — Windows testi (yerel bilgi tabanı ve kaynaklı yanıtlar)

Yeni EXE'yi eski veri klasörünüzle açın. Veritabanı 0010'a yükselir; önce Ayarlar'dan yedek alın.
Gerçek kitap ve şirket belgeleri yalnızca kendi bilgisayarınızda kalır; GitHub'a yüklemeyin.

## 1. Eski belgeler ve yükleme (model gerekmez)
1. Standartlar ve Dokümanlar sayfasını açın. Önceden eklediğiniz belgeler kendiliğinden okunmalı
   (Durum: Bekliyor → İşleniyor → Kullanıma hazır / Kısmen okunabildi / İnceleme gerekli).
2. Birkaç PDF'i birlikte ekleyin. Aynı dosyayı tekrar ekleyin: reddedilmeli.
3. Büyük bir kitap eklerken programı kullanmaya devam edin; "Durdur" ve "Devam et" deneyin.
   Süreyi ve sayfa sayısını not edin.
4. Taranmış (metinsiz) bir PDF ekleyin (Tesseract kuruluysa okunmalı).

## 2. Arama
1. Şunları ayrı ayrı arayın: `Fα`, `F_ALPHA`, `Total profile deviation`, `Toplam profil sapması`,
   `Profil-Gesamtabweichung`.
2. Bir sonuca çift tıklayın: doğru sayfa açılmalı ve alıntı bölgesi vurgulanmalı.
3. Madde numarası ve sayfa doğru mu? Yanlış olanları (belge adı, sayfa) not edin.
4. Bir belgede "Yapay zekâda kapat" deyin: asistan ve analiz yorumu onu kullanmamalı.
   "Arşivle": aramada görünmemeli.

## 3. Asistan (sohbet modeli açık)
Sorular: "Fα ile ffα arasındaki fark nedir?", "Profil eğim sapması neden yüksek çıkabilir?",
"ISO 1328-1 bu parametreyi nasıl tanımlıyor?", "Bu Klingelnberg raporundaki x işareti ne anlama
geliyor?", "Bu parçaya benzer geçmiş ölçümler var mı?".
Kontrol: [K..] numaralı cümleler alıntıyla uyuşuyor mu; "Ayrıntılar"daki alıntı gerçekten belgede mi;
ilgisiz belge geliyor mu; belgede olmayan bir konuda "bulunamadı" deniyor mu.

## 4. Analiz
1. Bir rapor analiz edin. Genel Bakış'ta "Kullanılan kaynaklar (n)" düğmesi (kaynak bulunduysa) çıkmalı;
   bağlantılar doğru sayfayı açmalı.
2. Excel'e aktarın: "AI Yorumu" sayfasında kaynak tablosu (ad, baskı, sayfa, madde, parametre).
3. OK/NOK sonuçları ve değerler önceki sürümle aynı olmalı.

## 5. Kaynak kullanımı testi
Ayarlar → Yapay zekâ → "Yapay zekâyı test et" → "Kaynak kullanımı testi". Sentetik belgelerle çalışır.
Oluşan `logs/rag_check_*.md` dosyasını gönderin (arama ve model sonuçları ayrı yazılır).

## 6. İsteğe bağlı: anlamsal arama
Program model indirmez. Ollama'ya çok dilli bir gömme (embedding) modelini siz kurun (örnek adaylar:
`bge-m3`, `paraphrase-multilingual`; lisans ve boyutu indirmeden önce kontrol edin, burada denenmedi).
Ayarlar → Yapay zekâ → arama modeli alanından seçin, belgeler sayfasını açın (vektörler hazırlanır).
Testi 5'i tekrarlayın; farkı, bellek kullanımını ve süreyi not edin.
