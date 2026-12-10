# Mobil ↔ yer istasyonu bağlantısı (telsiz köprüsü)

Telefon, bilgisayardaki **telsiz köprüsüne** (`ros2_ws/src/mobile_bridge`) tek bir WebSocket ile
bağlanır. Telefon ROS'u, topic adlarını, komut şemasını ya da yürütücünün durum adlarını
**bilmez**; hepsini köprü çevirir. (Eskiden rosbridge ile ROS'a doğrudan bağlanıyordu; o yol ve
`mobil_kopru/ses_koprusu.py` kaldırıldı. `SOHBET_API.md`'deki HTTP sözleşmesi de kullanılmıyor.)

```
Telefon ──wss://<PC>:8765/telsiz──> telsiz_koprusu ──> /voice/text, /voice/stt ──> parser ──> executor
          (TLS + token + 1 sn ping)                 <── /drone/command, /drone/feedback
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
ros2 launch mobile_bridge telsiz.launch.py tls:=false     # şifresiz ws:// (yalnızca test)
```

Köprü açılınca terminale telefonun gireceği adresi basar:

```
📻 Telsiz köprüsü hazır. Telefonda "Sunucu adresi" olarak gir:
   wss://192.168.1.20:8765/telsiz?token=Ab3dE9xYk2Pq&parmakizi=2A43942A08AAB926
🔒 TLS açık. Sertifika SHA-256: 2A:43:94:2A:08:AA:B9:26:...
```

Uygulamada sağ üst menü → **Sunucu adresi** → bu satırın tamamını gir. Şema yazılmazsa
`wss://` varsayılır. `parmakizi` sertifika üretildiğinde bir kez belirlenir; köprü yeniden
açılınca değişmez (token değişir, sabit token için `token:=...`).

## Protokol (özet — tamamı: `ros2_ws/src/mobile_bridge/mobile_bridge/protokol.py`)

| Telefon → köprü | Köprü → telefon |
|---|---|
| `merhaba {surum, token, rol}` | `hos_geldin {rol, operator, kullanici, yetki, yer_stt, ...}` / `hata {kod: yetkisiz}` |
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

`hos_geldin` alanları: `rol` bu oturumun rolü (`operator` / `izleyici` / `admin`), `operator` komut verebilir mi,
`kullanici` kişisel token'ın sahibinin adı (ortak token ve yönetici anahtarında boş), `yetki` token'ın rolü
(`yonetici` / `operator` / `izleyici`). Telefon rozette `yetki`'yi, kısıtlarda `rol`'ü kullanır: operatör yetkili
biri operatör yuvası doluyken `rol: izleyici` alır (rozet "Operatör", komutlar kapalı). Rol değişince köprü
oturumu 1008 ile kapatır; telefon kendiliğinden yeniden bağlanır ve yeni `hos_geldin` rozeti günceller.

## Güvenlik

- **TLS (`wss://`):** bağlantı şifrelidir; TLS 1.2+ ve ECDHE şifre takımları.
- **Sertifika sabitleme:** telefon, köprü sertifikasının SHA-256 özetini adresteki
  `parmakizi` (en az 16 hex karakter) ile karşılaştırır. Eşleşmezse token gönderilmez,
  bağlantı kesilir, yeniden denenmez ve "GÜVENLİK" uyarısı gösterilir. `parmakizi` olmayan
  `wss://` adreslerinde normal CA doğrulaması yapılır (kendinden imzalı sertifika reddedilir).
- **Sertifika dosyaları:** `~/.config/drone_telsiz/sertifika.pem`, `anahtar.pem` (izin 600).
  Silinirse yeni sertifika (ve yeni parmak izi) üretilir.
- **Token:** yanlış token ile bağlanan reddedilir; aynı IP'den art arda 5 yanlış deneme
  (`hatali_deneme_siniri`, 0 = kapalı) IP'yi **süresiz yasaklar**. Yasak kendiliğinden
  kalkmaz; yönetici ekranından kaldırılır. Yasaklar `~/.config/drone_telsiz/yasaklar.json`
  (izin 600) dosyasında saklanır, köprü yeniden başlasa da korunur (`yasak_dosyasi`).
- **Yönetici (admin):** `merhaba`da `rol: "admin"` ile girilir. İki yolu var: köprü açılışında
  terminalde basılan **yönetici anahtarı** (`admin_token`, `-p admin_token:=...` ile sabitlenir;
  ilk kurulum / kurtarma anahtarı) ya da rolü `yonetici` olan bir **kişisel token** (`admin_token`
  göndermeden). Yönetici drone'a komut veremez ve drone geri bildirimi almaz; günlüğü, yasakları ve
  kullanıcıları yönetir. Doğru yönetici girişi yasaklı IP'den bile girer (kendini kilitlememek için).
  Yanlış yönetici girişi de aynı hatalı-deneme sayacına yazılır.
- **Kişisel kullanıcılar (rol token'a bağlı):** her kullanıcının kendi token'ı vardır. Roller:
  `yonetici` ≥ `operator` ≥ `izleyici`. Telefonun `merhaba`daki `rol` isteği yalnızca *tavanı aşmadan*
  uygulanır: izleyici token'ı `operator` isterse izleyici olarak girer. Aynı anda tek operatör kuralı
  geçerlidir (ikinci operatör-yetkili bağlantı izleyici olur). Kullanıcılar
  `~/.config/drone_telsiz/kullanicilar.json` (izin 600, token'lar düz metin) dosyasında saklanır ve
  köprü yeniden başlasa da korunur (`kullanici_dosyasi`). IP'ye bakılmaz.
  - **İptal** token'ı geçersiz kılar (kayıt kalır), açık oturumları kapatır (komut vermiş operatörse
    drone durdurulur). İptal edilmiş token ile gelenler IP yasağına **sayılmaz** (tahmin değil).
  - **Token yenile** eski token'ı öldürür, yenisini üretir, iptali kaldırır.
  - **Rol değişikliği** açık oturumu kapatır; kullanıcı yeni rolle yeniden bağlanır.
  - Ban IP'ye, iptal token'a bağlıdır; ikisi ayrı çalışır (yasaklı IP'den geçerli token da girmez;
    iptal IP yasağı koymaz).
- **Ortak token geçişi (`ortak_token_modu`):** eski ortak `token`: `izleyici` (varsayılan; komut
  veremez), `operator` (eski davranış) ya da `kapali` (reddedilir; bu da IP yasağına sayılmaz).
  Önerilen geçiş: `izleyici` → kişisel kullanıcılar dağıtılınca `kapali`.
- **Bağlantı sınırı:** aynı anda en çok `en_cok_baglanti` (8) bağlantı; fazlası HTTP 503.
- **Tek operatör:** komutu yalnızca ilk bağlanan telefon verir; diğerleri *izleyici*dir
  (yalnızca ACİL DUR).
- **Telsiz koptu → dur:** komut vermiş telefondan 3 sn ping gelmezse (Wi-Fi koptu, uygulama
  kapandı) köprü drone'u durdurur (`baglanti_koparsa_dur`, `olum_s` parametreleri).
- `tls:=false` ile açılırsa bağlantı şifresizdir (`ws://`): yalnızca test için.

## Testler

```bash
python3 -m pytest ros2_ws/src/mobile_bridge/test     # köprü (gerçek soket, sahte ROS)
cd mobil && flutter test                             # uygulama (önce flutter pub get)
```
