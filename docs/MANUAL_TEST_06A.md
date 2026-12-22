# 06A manuel Windows kontrolü — Yerel yapay zekâ (Ollama) entegrasyonu

Ollama kurulu olmadan da yapılabilir (1–3, 8). 4–7 için Ollama'yı ve bir modeli kendiniz kurun; GearInspect hiçbir şey indirmez. Ağ bağlantısını kesmeniz önerilir.

| # | Adım | Beklenen |
|---|------|----------|
| 1 | Programı açın (Ollama kapalı). | Açılış normal; hiçbir yapay zekâ isteği yapılmaz. Ayarlar sayfası kaydırılabilir; "Yerel yapay zekâ" kutusu kapalı. |
| 2 | Yapay zekâyı açın, adres `http://192.168.1.5:11434` yazıp Kaydet. | "AI_ENDPOINT_NOT_LOCAL"; hiçbir şey kaydedilmez. |
| 3 | Adresi `http://127.0.0.1:11434` yapıp Kaydet → Bağlantıyı test et (Ollama kapalı). | "kullanılamıyor (AI_UNREACHABLE)". Analizler → Açıklama sabit şablonla çalışır; Excel aktarımı normal. |
| 4 | Ollama'yı açın, Ayarlar'ı yeniden açın. | Arka planda bir kez kontrol edilir; "Bağlantı başarılı: Ollama x.y" ve kurulu modeller. Metin modeli listesinde yalnızca kurulu yerel modeller var (bulut modelleri yok). |
| 5 | Bir metin modeli seçin. | Altında parametre, nicemleme, disk boyutu ve donanım profili notu görünür. Kaydedin. |
| 6 | Süre sınırını 10 s yapın; büyük bir modelle bir NOK analizinde "Açıklama"ya basın. | Süre aşılırsa şablon açıklama gelir (neden: AI_TIMEOUT). Kararlar değişmez. |
| 7 | Süre sınırını 300 s yapın; "Açıklama"ya basın, hemen "Açıklamayı durdur"a basın. | Birkaç saniye içinde "Açıklama durduruldu; hiçbir şey değiştirilmedi." Düğme yeniden "Açıklama" olur. |
| 8 | "Boşta kalınca modeli bellekten çıkar" = her yanıttan hemen sonra; kaydedip programı yeniden açın. | Seçim korunur. (Ollama açıksa `ollama ps` yanıttan sonra modeli göstermez.) |
| 9 | Dili EN/TR değiştirin; 1366×768'de Ayarlar'ı kaydırın. | Metinler çevrilir; sayfa kaydırılarak tamamı görülür. |
