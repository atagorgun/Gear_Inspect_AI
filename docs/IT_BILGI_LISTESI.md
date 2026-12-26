# IT biriminden istenecek bilgiler

GearInspect AI programını kurumun yapay zekâ sunucusuna bağlamak için gerekenler. Bu listeyi IT biriminize iletebilirsiniz. **API anahtarını e-postayla veya sohbetle istemeyin**; kurumun güvenli yöntemiyle teslim alın ve doğrudan programa girin.

## 1. Önce sorulacak

- [ ] Kurumda yalnızca bir web sayfası mı var, yoksa **programların bağlanabildiği bir API** de var mı? (API yoksa bağlantı kurulamaz.)
- [ ] Bir masaüstü programının bu API'yi kullanmasına izin var mı?
- [ ] Ölçüm raporu verisinin bu servise gönderilmesine izin var mı? Hangi içerik, hangi koşulla?

## 2. Bağlantı bilgileri

| Bilgi | Örnek (uydurma) | Yanıt |
|---|---|---|
| Sunucu adresi (Base URL) | `https://ai.example.internal/v1` | |
| API protokolü: Anthropic Messages, OpenAI Chat Completions, OpenAI Responses veya Ollama | OpenAI Chat Completions | |
| Uç nokta yolu | `/chat/completions` | |
| Model listesi yolu (varsa) | `/models` | |
| Model veya dağıtım adı | `kurum-model-1` | |
| API sürümü (gerekiyorsa) | `2026-01-01` | |
| Ek HTTP başlıkları (gizli olmayan) | `X-Department: quality` | |

## 3. Kimlik doğrulama

- [ ] Yöntem: anahtar yok / Bearer anahtarı / özel başlıkta anahtar / kullanıcı adı ve parola
- [ ] Özel başlık kullanılıyorsa adı (ör. `x-api-key`)
- [ ] Anahtar kişiye mi, programa mı özel? Süresi ne zaman doluyor, nasıl yenileniyor?

Program şunları desteklemez: istemci sertifikası, NTLM/Kerberos vekil sunucu, Microsoft Entra ID ile oturum açma, Amazon Bedrock imzası. Kurum bunlardan birini kullanıyorsa anahtarla erişilen bir ağ geçidi gerekir.

## 4. Ağ ve sertifika

- [ ] Kullanıcı bilgisayarından bu adrese erişim açık mı? VPN gerekiyor mu?
- [ ] Vekil sunucu (proxy) gerekiyor mu? Adresi ve portu nedir? Kullanıcı adı ve parola isteniyor mu?
- [ ] Sunucu kurumun kendi sertifikasını mı kullanıyor? Öyleyse kurum CA sertifikası (PEM dosyası)
- [ ] Bağlantı HTTPS mi?

## 5. Model sınırları

- [ ] Bağlam penceresi (token)
- [ ] En uzun yanıt (token)
- [ ] Dakikalık veya günlük kullanım sınırı
- [ ] JSON şemasıyla yapılandırılmış yanıt destekleniyor mu?
- [ ] Belgelerde arama için ayrı bir gömme (embedding) modeli var mı?

## 6. Veri güvenliği

Adresin kurum içinde olması, verinin kurumda kaldığını tek başına göstermez.

- [ ] İstekler kurum dışındaki bir sağlayıcıya iletiliyor mu? Hangisine, hangi bölgede?
- [ ] İstek ve yanıtlar saklanıyor mu? Ne kadar süre, kim görebiliyor?
- [ ] Veriler model eğitiminde kullanılıyor mu?
- [ ] Harici servisleri tamamen kapatmak ister misiniz? (`ai_policy.json`, bkz. `ENTERPRISE_AI_SETUP.md`)

## 7. Kurulum

- [ ] İmzasız `GearInspect.exe` programının çalışmasına izin var mı?
- [ ] Tesseract OCR 5 (İngilizce, Almanca, Türkçe) kurulabilir mi?
