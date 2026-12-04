# havelsan_drone — Drone Telsizi

Drone'a telefondan Türkçe sesli ve yazılı komut vermeyi sağlayan Flutter uygulaması ve bu
uygulamayı ROS 2 sistemine bağlayan telsiz köprüsü.

```
Telefon ──ws://<PC>:8765/telsiz──> telsiz köprüsü ──> komut ayrıştırıcı ──> yürütücü ──> drone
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
```

Uygulama:

```bash
cd mobil
flutter pub get
flutter run
```

Köprü açılınca terminale `ws://192.168.1.20:8765/telsiz?token=...` biçiminde bir adres yazar.
Uygulamada sağ üst menüden **Sunucu adresi** alanına bu satırın tamamını girin.

## Testler

```bash
python3 -m pytest ros2_ws/src/mobile_bridge/test
cd mobil && flutter test
```

## Güvenlik uyarısı

Bağlantı şifresizdir (`ws://`); yalnızca güvendiğiniz yerel ağda kullanın.

## Belgeler

- [Telefon – köprü bağlantısı ve protokol](mobil/BACKEND_BAGLANTISI.md)
- [Uygulama mimarisi](mobil/MIMARI.md)
