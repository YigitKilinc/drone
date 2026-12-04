# havelsan_drone — Drone Telsizi

Drone'a telefondan Türkçe sesli ve yazılı komut vermeyi sağlayan Flutter uygulaması ve bu
uygulamayı ROS 2 sistemine bağlayan telsiz köprüsü.

```
Telefon ──wss://<PC>:8765/telsiz (TLS)──> telsiz köprüsü ──> komut ayrıştırıcı ──> yürütücü ──> drone
                                   <── geri bildirim
```

## İçerik

| Klasör | Açıklama |
|---|---|
| `mobil/` | Flutter uygulaması (bas-konuş, yazılı komut, ACİL DUR) |
| `ros2_ws/src/mobile_bridge/` | WebSocket telsiz köprüsü (ROS 2 paketi) |

## Özellikler

- **Sesli komut:** İnternet varken telefonun konuşma tanıyıcısı, yokken bilgisayardaki
  faster-whisper kullanılır.
- **Onaylı gönderim:** Tanınan metin önce yazı alanına düşer; gönderilmeden komut çalışmaz.
- **Tek operatör:** Komutu yalnızca ilk bağlanan telefon verir. Diğerleri izleyicidir ve
  yalnızca ACİL DUR kullanabilir.
- **Bağlantı koparsa dur:** Operatör telefonundan 3 saniye ping gelmezse köprü drone'u durdurur.
- **Token ile erişim:** Yanlış token ile bağlanan reddedilir.

## Gereksinimler

- Flutter (Dart SDK 3.2 veya üzeri)
- ROS 2 çalışma alanı

Bu depo tek başına uçuş sistemi değildir. Köprü; `drone_interfaces` paketine, komut
ayrıştırıcıya, yürütücüye ve çevrimdışı ses tanıma için `llm/` altındaki STT motoru ile Whisper
modeline ihtiyaç duyar. Bunlar bu depoda yer almaz.

## Çalıştırma

Köprü (diğer paketlerin bulunduğu ROS 2 çalışma alanında):

```bash
colcon build --packages-up-to mobile_bridge
source install/setup.bash
ros2 launch mobile_bridge telsiz.launch.py                # token her açılışta rastgele
ros2 launch mobile_bridge telsiz.launch.py token:=GIZLI   # sabit token
ros2 launch mobile_bridge telsiz.launch.py tls:=false     # şifresiz ws:// (yalnızca test)
```

Uygulama:

```bash
cd mobil
flutter pub get
flutter run
```

Köprü açılınca terminale `wss://192.168.1.20:8765/telsiz?token=...&parmakizi=...` biçiminde bir adres yazar.
Uygulamada sağ üst menüden **Sunucu adresi** alanına bu satırın tamamını girin.

## Testler

```bash
python3 -m pytest ros2_ws/src/mobile_bridge/test
cd mobil && flutter test
```

## Güvenlik (TLS)

Telefon ile köprü arasındaki bağlantı varsayılan olarak **TLS ile şifrelidir** (`wss://`): ses,
token, komutlar ve telemetri ağda okunamaz ve değiştirilemez.

- **Sertifika:** ilk açılışta kendinden imzalı bir sertifika (EC P-256) üretilir ve
  `~/.config/drone_telsiz/` altında saklanır (anahtar dosyası yalnızca sahibine okunur).
  Kendi sertifikanız için: `-p tls_sertifika:=... -p tls_anahtar:=...`
- **Sertifika sabitleme:** adresteki `parmakizi`, sertifikanın SHA-256 özetidir. Uygulama
  sertifikayı yalnızca bu değerle eşleşirse kabul eder; eşleşmezse (araya giren biri) token
  gönderilmeden bağlantı kesilir ve uyarı gösterilir.
- **Yalnızca TLS 1.2+**, ileri gizlilikli (ECDHE) AES-GCM / ChaCha20 şifreleri.
- **Token:** her açılışta 72 bitlik rastgele token. Aynı adresten art arda 5 yanlış deneme
  60 sn engellenir (`hatali_deneme_siniri`, `engel_s`).
- **Bağlantı sınırı:** aynı anda en çok 8 bağlantı (`en_cok_baglanti`).

`tls:=false` ile eski şifresiz `ws://` moduna dönülebilir; yalnızca test için kullanın.

## Belgeler

- [Telefon – köprü bağlantısı ve protokol](mobil/BACKEND_BAGLANTISI.md)
- [Uygulama mimarisi](mobil/MIMARI.md)
