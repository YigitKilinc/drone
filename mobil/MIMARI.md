# DroneVoice Mobil — Mimari

Flutter uygulaması, Android kimliği `com.atobasgan.telsiz`. Tek ekranlı sohbet:
kullanıcı yazar ya da mikrofona basıp konuşur, cevap sohbette akar. Mobil uygulama
drone bilgisi tutmaz; metni bir HTTP sunucusuna gönderir. Sözleşme: [SOHBET_API.md](SOHBET_API.md).

```
yaz / konuş ──▶ SohbetEkrani ──▶ SohbetKontrolcusu ──▶ HttpSohbetServisi ──POST /chat (SSE)──▶ LLM / drone sunucusu
                                   │  ▲
                 SistemTanima (STT) ┘  └ cevap akışı: adim / parca / bitti / hata
                 Mikrofon, CihazGeriBildirimci (TTS)
```

Giriş noktası [lib/main.dart](lib/main.dart): `SohbetUygulamasi.olustur()` bağımlılıkları kurar
(sunucu adresi `shared_preferences`'ta, varsayılan `http://10.0.2.2:8000`) ve uygulamayı açar.

## lib/
| Klasör | İçerik |
|---|---|
| `sohbet/` | ekran, kontrolcü (`ChangeNotifier`), modeller, HTTP/SSE servisi |
| `ses/` | mikrofon, cihaz üstü konuşma tanıma, PCM parçalama, halka tampon, ses seviyesi |
| `geri_bildirim/` | sesli yanıt (TTS) ve titreşim |
| `durum/`, `baglanti/`, `protokol/`, `ayarlar/` | telsiz protokolü (WebSocket) kodu ve ayarlar; sohbetin bağımlılıkları |

Kontrolcüler arayüzlerle çalışır, testler `test/sahteler.dart` içindeki sahte nesneleri kullanır.

## Çalıştırma ve test
```bash
flutter pub get
flutter analyze
flutter test
flutter run
```
Deneme sunucusu: `python3 ../araclar/sahte_llm/sunucu.py`
