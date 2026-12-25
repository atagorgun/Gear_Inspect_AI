# 06C.1 — Windows testi

Yeni EXE'yi aynı veri klasörüyle açın. Belgeleri yeniden yüklemeyin. Gerçek belgeler ve test raporları
bilgisayarınızda kalır; GitHub'a yüklemeyin.

## 1. Standart numaraları
Standartlar ve Dokümanlar sayfasını açın, birkaç saniye bekleyin. "ISO 1328-1-199" ve "TS 14253-4-201"
gibi numaralar düzelmiş olmalı. Elle yazdığınız numaralar aynı kalmalı.

## 2. Asistan, analiz seçiliyken
1. "Fα ile ffα arasındaki fark nedir?" — analiz özeti, eksik veri uyarısı olmamalı.
2. "Hangi ölçümler tolerans dışında?" — yalnızca liste (tablo) ve eksik veri uyarısı.
3. "Bu raporu mühendislik açısından detaylı yorumla." — kapsamlı değerlendirme.
4. "ISO 1328-1'e göre …" ve "Dudley'e göre …" — yalnızca o belge; yoksa açıkça "bulunamadı".
5. Kütüphanenizde olmayan bir baskı yılı isteyin — başka baskıya geçilmemeli.
6. Dört soruyu tek mesajda, her biri ayrı satırda sorun — numaralı ayrı cevaplar.

## 3. Arayüz
Kaynak paneli kapalı başlamalı; "Kaynaklar ve ayrıntılar (n)" ile açılmalı. Bir kaynağa çift tıklayın:
doğru PDF, sayfa ve bölge. Küçük pencerede (1280×720) taşma olmamalı.

## 4. RAG testi (Ayarlar → Yapay zekâ testi)
1. "Kaynak kullanımı testi": sentetik belgeler; ölçümler tablosunu gönderin.
2. "Kendi kütüphanemle test": sorularınızı satır satır yazın. `logs/rag_check_*.md` dosyasında her soru
   için kullanılan belge, sayfa, metin ve alıntı görünür. Yanlış belge/sayfa veya alıntının desteklemediği
   cümleleri işaretleyin.
