# Mobil ↔ yer istasyonu bağlantısı (telsiz köprüsü)

Telefon, bilgisayardaki **telsiz köprüsüne** (`ros2_ws/src/mobile_bridge`) tek bir WebSocket ile
bağlanır. Telefon ROS'u, topic adlarını, komut şemasını ya da yürütücünün durum adlarını
**bilmez**; hepsini köprü çevirir. (Eskiden rosbridge ile ROS'a doğrudan bağlanıyordu; o yol ve
`mobil_kopru/ses_koprusu.py` kaldırıldı. `SOHBET_API.md`'deki HTTP sözleşmesi de kullanılmıyor.)

```
Telefon ──ws://<PC>:8765/telsiz──> telsiz_koprusu ──> /voice/text, /voice/stt ──> parser ──> executor
          (token + 1 sn ping)                      <── /drone/command, /drone/feedback
```

## Çalıştırma

```bash
# 1) PX4 SITL ve MicroXRCEAgent (kök README)
# 2) Yürütücü
ros2 launch drone_bringup executor.launch.py
# 3) Parser (llm/05_parser_node.py ile AYNI ANDA çalıştırma)
ros2 launch drone_bringup parser.launch.py
# (harita komutları için 2 + 3 yerine: ros2 launch drone_bringup harita.launch.py)
# 4) Telsiz köprüsü (Whisper'ı da yükler)
ros2 launch mobile_bridge telsiz.launch.py            # token her açılışta rastgele
ros2 launch mobile_bridge telsiz.launch.py token:=GIZLI   # sabit token
```

Köprü açılınca terminale telefonun gireceği adresi basar:

```
📻 Telsiz köprüsü hazır. Telefonda "Sunucu adresi" olarak gir:
   ws://192.168.1.20:8765/telsiz?token=Ab3dE9xY
```

Uygulamada sağ üst menü → **Sunucu adresi** → bu satırın tamamını gir. (Diyalogdaki örnek
`ws://...:9090` eski rosbridge adresidir; port **8765** ve `?token=` gerekir.)

## Protokol (özet — tamamı: `ros2_ws/src/mobile_bridge/mobile_bridge/protokol.py`)

| Telefon → köprü | Köprü → telefon |
|---|---|
| `merhaba {surum, token, rol}` | `hos_geldin {rol, yer_stt, ...}` / `hata {kod: yetkisiz}` |
| `metin {id, metin, kaynak}` | `komut {id, aciklama}` → `geri_bildirim {id, durum, mesaj}` |
| `ptt_basla {id, yalnizca_stt}` + ikili ses + `ptt_bitti` | `isleniyor` → `duyuldu {id, metin}` / `anlasilmadi` |
| `acil_dur` | `geri_bildirim {acil: true, durum: acil_dur \| hata}` |
| `ping {t}` (1 sn'de bir) | `pong {t}` |

`geri_bildirim.durum`: `yurutuyor`, `tamamlandi`, `reddedildi`, `hata`, `bilgi`, `telsiz_koptu`.

## Ses (STT)

- **İnternet varken:** telefonun kendi tanıyıcısı (Android/iOS) yazıya çevirir.
- **İnternet yokken:** telefon ham sesi (16 kHz mono PCM16, 20 ms parçalar) köprüye yollar;
  köprü `llm/09_stt_motoru.py` (faster-whisper, `llm/models/whisper-small`) ile çevirir.
  Ses **diske kaydedilmez** (eski köprü `~/drone_mobil_sesleri/` altına WAV yazıyordu).

İki durumda da metin önce yazı alanına düşer; **gönder**'e basılmadan komut çalışmaz.

## Güvenlik

- **Token:** yanlış token ile bağlanan reddedilir.
- **Tek operatör:** komutu yalnızca ilk bağlanan telefon verir; diğerleri *izleyici*dir
  (yalnızca ACİL DUR).
- **Telsiz koptu → dur:** komut vermiş telefondan 3 sn ping gelmezse (Wi-Fi koptu, uygulama
  kapandı) köprü drone'u durdurur (`baglanti_koparsa_dur`, `olum_s` parametreleri).
- Bağlantı şifresizdir (`ws://`): yalnızca güvendiğin yerel ağda kullan.

## Testler

```bash
python3 -m pytest ros2_ws/src/mobile_bridge/test     # köprü (gerçek soket, sahte ROS)
cd mobil && flutter test                             # uygulama (önce flutter pub get)
```
