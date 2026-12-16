# SENTETİK örnek PDF'ler / SYNTHETIC example PDFs

**Bu dosyalar gerçek ölçüm raporu DEĞİLDİR.** GearInspect AI'yi denemek için uydurulmuş
GI-SYNTH-1 test biçimindedir. Değerler yalnızca test amaçlıdır; hiçbir parça, makine,
üretici (Klingelnberg, Gleason) veya standart ile ilgisi yoktur. Her sayfanın üstünde
`GEARINSPECT SYNTHETIC TEST REPORT - NOT REAL DATA` yazar ve program bunları SENTETİK
olarak işaretler.

**These files are NOT real measurement reports.** They use the invented GI-SYNTH-1 test
format. Values are for testing only and are not related to any part, machine, vendor or
standard.

| Dosya / File | Beklenen program kararı / Expected program verdict | Senaryo |
|---|---|---|
| `SYNTHETIC_OK_{TR,EN,DE}.pdf` | UYGUN (OK) | Tüm değerler rapor limitleri içinde |
| `SYNTHETIC_NOK_{TR,EN,DE}.pdf` | UYGUN DEĞİL (NOK) | F_ALPHA sağ 12,4 µm > 10 µm; FH_ALPHA −12 µm < −10 µm |
| `SYNTHETIC_INSUFFICIENT_DATA_{TR,EN,DE}.pdf` | EKSİK VERİ (INSUFFICIENT_DATA) | Zorunlu F_BETA ve FH_ALPHA raporda yok |
| `SYNTHETIC_REVIEW_REQUIRED_{TR,EN,DE}.pdf` | İNCELEME GEREKLİ (REVIEW_REQUIRED) | Cihaz "OK" diyor, değer limiti aşıyor (cihaz/program uyuşmazlığı) |

Dil: `TR` Türkçe (ondalık virgül), `EN` İngilizce (ondalık nokta), `DE` Almanca (ondalık virgül).

Kullanım: Uygulamada **Yeni analiz → Ölçüm PDF'i seç** (dosya seçici bu klasörle açılır) veya
dosyayı pencereye sürükleyin. Windows paketinde bu klasör `GearInspect.exe` yanında `examples\`
olarak bulunur.

Dosyalar `python -m gearinspect.synthetic --examples examples --overwrite` ile üretilir; otomatik
testler, buradaki dosyaların üreticinin çıktısıyla bayt bayt aynı olduğunu ve beklenen kararları
verdiğini kontrol eder. Gömülü yazı tipi: Liberation Sans (SIL OFL 1.1), alt küme.
