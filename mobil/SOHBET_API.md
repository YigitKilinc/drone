# Sohbet API (mobil ↔ LLM uygulaması)

Mobil uygulama drone bilgisi tutmaz; yalnızca metin gönderir ve gelen cevabı
sohbette gösterir. Drone/LLM tarafı bu sözleşmeyi uygulayan bir HTTP sunucusu açar.
Adres uygulamada sağ üst menü → **Sunucu adresi**. Varsayılan `http://10.0.2.2:8000`
(Android emülatöründe bilgisayarın localhost'u).

## `POST /chat`
İstek (JSON):
```json
{"id": "1731234567_0", "mesaj": "100 metre yüksel", "kaynak": "ses"}
```
`kaynak`: `ses` (mikrofonla yazıya çevrildi) veya `klavye`.

Cevap: `200`, `Content-Type: text/event-stream`. Her olay tek satır, ardından boş satır:
```
data: {"tip":"adim","metin":"Komut anlaşıldı"}

data: {"tip":"parca","metin":" : yüksel"}

data: {"tip":"bitti"}
```

| tip | alan | anlamı |
|---|---|---|
| `adim` | `metin` | Cevapta **yeni satır** açar (ör. "20 metreye yükseliyorum"). `metin` boş olabilir, sonra `parca` ile doldurulur. |
| `parca` | `metin` | **Son satırın devamı** (LLM token akışı). Hiç satır yoksa yeni satır açar. |
| `bitti` | – | Cevap tamam. Göndermeden bağlantı kapanırsa da tamam sayılır. |
| `hata` | `mesaj` | Cevabı hata olarak bitirir (kırmızı). |

- Bilinmeyen `tip` ve `data:` ile başlamayan satırlar yok sayılır.
- Kullanıcı "durdur"a basarsa istemci bağlantıyı keser; sunucu yazarken
  `BrokenPipe` alırsa işi bırakmalıdır.
- Çalışması uzun süren komutlarda (yüksel → bekle → indi) bağlantıyı açık tutup
  her aşamada bir `adim` gönderin; sohbet adım adım dolar.
- Deneme sunucusu: `python3 araclar/sahte_llm/sunucu.py`
