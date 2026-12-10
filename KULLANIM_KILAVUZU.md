# Kullanım Kılavuzu — Türkçe Sesli/Yazılı Komutla Drone

Bu dosya sistemi **sıfırdan çalıştırmak** için gereken her şeyi tek yerde toplar:
ne neye bağlı, hangi sırayla ne başlatılır, telefon nasıl bağlanır, sorun çıkarsa ne yapılır.

---

## 1. Sistem nasıl bağlı?

Evet: **mobil uygulama, LLM ve drone birbirine bağlı.** Bağlantı zinciri:

```
 TELEFON (Flutter, mobil/)
   │  wss://<PC-IP>:8765/telsiz   (TLS + token, aynı Wi-Fi)
   ▼
 telsiz_koprusu  (ros2_ws/src/mobile_bridge)
   │  yazılı metin  → /voice/text   (std_msgs/String)
   │  ses (Whisper) → /voice/stt    (VoiceText)
   │  ACİL DUR      → /drone/command {komut: dur}  +  /voice/iptal
   ▼
 command_parser  (ros2_ws/src/command_parser)
   │  normalize → acil kelime → hızlı yol (regex, <5 ms) → LLM
   │                                                    │ HTTP
   │                                                    ▼
   │                                   llama-server :8080  (Qwen3-0.6B, models/)
   ▼
 /drone/command (CommandList)
   │   [harita modunda: harita_node → /drone/command_harita]
   ▼
 mission_executor  (ros2_ws/src/mission_executor)  güvenlik kontrolü + 20 Hz durum makinesi
   │  /fmu/in/*                                ▲ /fmu/out/*
   ▼                                           │
 MicroXRCEAgent (udp 8888)  ⇄  PX4 SITL + Gazebo (x500)

 Geri bildirim: executor/parser → /drone/feedback → köprü → telefon ekranı
```

- Telefon ROS'u bilmez; tüm çeviriyi köprü yapar.
- LLM kapalıysa sistem **çalışmaya devam eder**, sadece hızlı yolun tanıdığı basit cümleler
  ("on metre yüksel", "dur", "in") işlenir.
- PX4 kapalıysa executor her komutu "PX4 konum verisi yok" diye **reddeder** (güvenli davranış).

---

## 2. Bu makinede hazır olanlar / eksikler

| Bileşen | Durum | Yol |
|---|---|---|
| ROS 2 Lyrical | ✅ kurulu | `/opt/ros/lyrical` |
| ROS çalışma alanı | ✅ derlendi (9 paket) | `ros2_ws/install` |
| PX4-Autopilot (v1.15.0) | ✅ derlenmiş | `~/Desktop/deneme/PX4-Autopilot` (klasör dışında) |
| MicroXRCEAgent | ✅ | `~/.local/bin/MicroXRCEAgent` |
| llama-server | ✅ derlenmiş | `~/Desktop/deneme/llm/llama.cpp/build/bin/llama-server` (klasör dışında) |
| LLM modelleri | ✅ | `models/Qwen3-0.6B-Q8_0.gguf`, `models/Qwen3-0.6B_FT.Q8_0.gguf` |
| Whisper modeli | ✅ | `llm/models/whisper-small` |
| Flutter | ✅ | `~/development/flutter` |
| **tmux** | ❌ yok | `sudo apt install tmux` (tek komutla başlatma için) |
| **faster-whisper** (Python) | ❌ yok | telefondan **internetsiz** sesli komut için gerekli (aşağıya bakın) |
| **Flutter paketleri** | ❌ indirilmemiş | `cd mobil && flutter pub get` |

Makineye özel yollar `scripts/yerel_ayarlar.sh` dosyasında (git'e girmez). Başka bir
bilgisayarda bu dosyayı kendi yollarınızla düzenleyin.

---

## 3. Bir kerelik kurulum

```bash
cd ~/Desktop/drone_first

# 3.1 eksik sistem araçları
sudo apt install tmux

# 3.2 internetsiz sesli komut için (isteğe bağlı; yoksa telefonun kendi tanıyıcısı kullanılır)
pip install --user --break-system-packages faster-whisper

# 3.3 ROS çalışma alanını derle (px4_msgs ilk seferde ~7 dk sürer)
./scripts/derle.sh

# 3.4 telefon uygulamasının paketleri
cd mobil && flutter pub get && cd ..
```

### 3.5 Başka bir bilgisayarda sıfırdan kurulum (internet gerekir)

PX4, Micro XRCE-DDS Agent ve llama.cpp bu klasörde **yoktur**; betikler bunları internetten
indirip derler. Sürümler `scripts/ortam.sh`'te sabitlenmiştir:

| Bileşen | Sürüm | Nereye |
|---|---|---|
| PX4-Autopilot | `v1.15.0` (`PX4_VERSION`) | `~/PX4-Autopilot` |
| Micro XRCE-DDS Agent | `v2.4.2` (`XRCE_AGENT_VERSION`) | `~/Micro-XRCE-DDS-Agent` |
| llama.cpp | en güncel (`LLAMA_CPP_VERSION` ile sabitlenebilir) | `~/llama.cpp` |
| px4_msgs | depoda hazır (`ros2_ws/src/px4_msgs`) | — |

Gereken: Ubuntu + ROS 2 Lyrical'ın desteklediği sürüm, ~25 GB boş disk, internet.

```bash
unzip drone_first.zip && cd drone_first

# 1) bu makineye ait yolları içeren dosyayı silin (ya da kendi yollarınızla düzenleyin)
rm -f scripts/yerel_ayarlar.sh

# 2) ROS 2 + Gazebo + PX4 v1.15.0 + XRCE Agent v2.4.2 + ros2_ws derlemesi
./scripts/kurulum_faz0.sh                     # sudo şifresi ister, 30-60 dk
#    PX4'ün bağımlılık kurulumundan sonra oturumu kapatıp açın, sonra PX4'ü bir kez derleyin:
cd ~/PX4-Autopilot && make px4_sitl gz_x500   # ilk derleme 15-30 dk; Gazebo açılınca Ctrl+C
cd -

# 3) llama.cpp (llama-server, statik derlenir)
./scripts/llama_cpp_kur.sh                    # 5-10 dk
#    yeni sürümde sorun çıkarsa belirli bir etiketle: LLAMA_CPP_VERSION=b6500 ./scripts/llama_cpp_kur.sh

# 4) diğerleri
sudo apt install tmux
pip install --user --break-system-packages faster-whisper   # internetsiz sesli komut için
cd mobil && flutter pub get && cd ..

# 5) kontrol
./scripts/testleri_calistir.sh
curl -s 127.0.0.1:8080/health                 # llama_server.sh çalışırken {"status":"ok"}
```

Sonra 4. bölümdeki gibi çalıştırın. Kendi yollarınız farklıysa betiklerden önce
`export PX4_DIR=... LLAMA_CPP_DIR=...` verin ya da `scripts/yerel_ayarlar.sh` oluşturun.

Klasörü zip'lerken derleme çıktılarını koymayın (başka makinede çalışmazlar):

```bash
cd ~/Desktop
zip -r drone_first.zip drone_first \
  -x "drone_first/ros2_ws/build/*" "drone_first/ros2_ws/install/*" "drone_first/ros2_ws/log/*" \
     "drone_first/llm/models/Qwen3-0.6B-Q8_0.gguf" "*/__pycache__/*" "*/.pytest_cache/*"
```

> `derle.sh`'i kullanın, çıplak `colcon build` değil: bu makinede `~/.local/bin/python3.12`
> (uv) PATH'te önde olduğu için cmake yanlış Python'u seçip `No module named 'em'` hatası
> veriyor. `derle.sh` sistem Python'unu (`/usr/bin/python3`) zorlar.
> Elle derlemek isterseniz: `colcon build --symlink-install --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3`

---

## 4. Çalıştırma

Her yeni terminalde önce:

```bash
cd ~/Desktop/drone_first
source scripts/ortam.sh && ros_kaynakla
```

### 4.1 Tam sistem — simülasyon + LLM + telefon (5 terminal)

| Terminal | Komut | Ne yapar |
|---|---|---|
| 1 | `cd $PX4_DIR && PX4_HOME_LAT=$PX4_HOME_LAT PX4_HOME_LON=$PX4_HOME_LON PX4_HOME_ALT=$PX4_HOME_ALT make px4_sitl gz_x500` | PX4 + Gazebo (Ankara/Kızılay) |
| 2 | `MicroXRCEAgent udp4 -p 8888` | PX4 ⇄ ROS 2 köprüsü |
| 3 | `MODEL=$FT_MODEL CTX=1024 ./scripts/llama_server.sh` | LLM sunucusu (:8080) |
| 4 | `ros2 launch drone_bringup all.launch.py ft:=true ses_acik:=false` | executor + parser + gecikme ölçer |
| 5 | `ros2 launch mobile_bridge telsiz.launch.py` | telefon köprüsü |

Notlar:
- **`ft:=true` ile `FT_MODEL` birlikte kullanılmalı.** Fine-tune'lu model kısa prompt
  ("Drone komutunu JSON'a çevir.") ile eğitildi. Ham modeli kullanacaksanız terminal 3'te
  `./scripts/llama_server.sh` (MODEL = `Qwen3-0.6B-Q8_0.gguf`) ve terminal 4'te `ft:=false`.
- `ses_acik:=false`: bilgisayar mikrofonunu (stt_node) kapatır; komutlar telefondan gelir.
  Bilgisayar mikrofonundan da konuşmak isterseniz `ses_acik:=true` (faster-whisper gerekir).
- Harita komutları ("en yakın hastaneye git", "Kızılay meydanına git") için terminal 4'te
  `all.launch.py` yerine: `ros2 launch drone_bringup harita.launch.py ft:=true ses_acik:=false`
  (OSM için internet gerekir; Google için `GOOGLE_MAPS_API_KEY` ve `harita:=.../harita_google.yaml`).

**tmux ile tek komut** (tmux kurulduktan sonra; terminal 1–4'ü açar):

```bash
FT=1 ./scripts/hepsini_baslat.sh      # ya da harita için: FT=1 ./scripts/harita_baslat.sh
# ardından ayrı bir terminalde köprü:
ros2 launch mobile_bridge telsiz.launch.py
```

`tmux` içinde pencereler arası geçiş: `Ctrl+b` sonra `0..4`; tümünü kapatmak: `tmux kill-session -t drone`.

### 4.2 Simülasyonsuz deneme (PX4/Gazebo yok)

Parser'ı, LLM'i ve telefonu denemek için yeterli. Executor komutları reddeder ama zincirin
tamamı görülür:

```bash
# T1
MODEL=$FT_MODEL CTX=1024 ./scripts/llama_server.sh
# T2
ros2 launch drone_bringup all.launch.py ft:=true ses_acik:=false
# T3
ros2 launch mobile_bridge telsiz.launch.py
# T4 - izle
ros2 topic echo /drone/command
ros2 topic echo /drone/feedback
```

### 4.3 Terminalden komut (telefonsuz)

```bash
./scripts/metin_gonder.sh "önce yirmi metre yüksel sonra kuzeye otuz metre git"   # parser + LLM
./scripts/komut_gonder.sh "{komut: 'kalk', metre: 10.0}"                         # doğrudan executor
./scripts/komut_gonder.sh "{komut: 'dur'}"
./scripts/llm_curl_test.sh "500 m yüksel"                                         # LLM ayakta mı?
```

---

## 5. Telefonu bağlama

1. Telefon ve bilgisayar **aynı Wi-Fi**'da olsun. Güvenlik duvarı varsa: `sudo ufw allow 8765/tcp`.
2. Uygulamayı yükleyin:
   ```bash
   cd mobil
   flutter devices                 # telefon USB hata ayıklama ile bağlı olmalı
   flutter run                     # geliştirme
   # ya da kurulum dosyası:
   flutter build apk --release     # build/app/outputs/flutter-apk/app-release.apk
   ```
3. Köprü (terminal 5) açılınca şu satırı basar:
   ```
   📻 Telsiz köprüsü hazır. Telefonda "Sunucu adresi" olarak gir:
      wss://192.168.1.20:8765/telsiz?token=Ab3dE9xYk2Pq&parmakizi=2A43942A08AAB926
   ```
4. Uygulamada sağ üst menü → **Sunucu adresi** → satırın **tamamını** girin.
   - Token her açılışta değişir. Sabit token: `ros2 launch mobile_bridge telsiz.launch.py token:=GIZLI`
   - `parmakizi` sertifikanın özetidir, köprü yeniden açılınca değişmez
     (sertifika `~/.config/drone_telsiz/` altında).
   - Sadece test için şifresiz: `tls:=false` → adres `ws://...` olur.

### Uygulamada kullanım

- **Bas-konuş (PTT):** basılı tutup konuşun. İnternet varsa telefonun tanıyıcısı, yoksa
  bilgisayardaki Whisper (faster-whisper kurulu olmalı) yazıya çevirir.
- Tanınan metin önce yazı alanına düşer; **Gönder**'e basmadan komut çalışmaz.
- **ACİL DUR** her zaman çalışır; bekleyen LLM işlerini de iptal eder, drone olduğu yerde asılı kalır.
- İlk bağlanan telefon **operatördür**; diğerleri yalnızca izler ve ACİL DUR kullanabilir.
- Operatör telefonundan 3 sn ping gelmezse (Wi-Fi koptu) köprü drone'u durdurur.

### Örnek komutlar

| Söyleyin / yazın | Ne olur |
|---|---|
| `kalk` / `on metre kalk` | kalkış (verilmezse 3 m) |
| `yirmi metre yüksel`, `beş metre alçal` | irtifa değişimi |
| `kuzeye otuz metre git`, `ileri on metre git` | yatay hareket (en çok 50 m/adım) |
| `sağa doksan derece dön` | dönüş |
| `hızını 8 yap` | varsayılan hızı 8 m/s yapar (0.5–12) |
| `önce ... sonra ...` | çok adımlı görev |
| `sonra eve dön` | "sonra" ile başlayan cümle kuyruğa **eklenir** |
| `dur` | her şeyi keser, havada asılı kalır |
| `in`, `eve dön` | iniş / kalkış noktasına dönüş |
| `en yakın hastaneye git` | (harita modu) |

Güvenlik sınırları `ros2_ws/src/drone_bringup/config/guvenlik.yaml`'da: tavan 50 m,
adım 50 m, geofence 300 m, hız 0.5–12 m/s. Değiştirince yeniden derlemek gerekmez
(`--symlink-install`), launch'u yeniden başlatmak yeter.

---

## 6. Testler

```bash
./scripts/testleri_calistir.sh            # ROS gerektirmez (~5 sn)
cd mobil && flutter test                  # flutter pub get sonrası
```

Beklenen: command_parser 156, voice_input 14, latency_monitor 4, mobile_bridge 25,
finetune 39, map_tools 16 test geçer.

---

## 7. Sorun giderme

| Belirti | Sebep / çözüm |
|---|---|
| `colcon build` → `No module named 'em'` | Yanlış Python. `./scripts/derle.sh` kullanın (bkz. 3. bölüm). |
| `MicroXRCEAgent: libmicroxrcedds_agent.so.2.4 not found` | `source scripts/ortam.sh` yapın (LD_LIBRARY_PATH'e `~/.local/lib` ekler). |
| Executor: "PX4 konum verisi yok ya da bayat" | PX4 ya da Agent çalışmıyor; `ros2 topic list \| grep fmu` boşsa terminal 1–2'yi kontrol edin. |
| Parser: "llama-server'a ulaşılamadı" | Terminal 3 kapalı ya da model yüklenmedi. `curl 127.0.0.1:8080/health`. |
| LLM saçma JSON üretiyor | Model ile `ft:` uyumsuz: FT modeli → `ft:=true`, ham model → `ft:=false`. |
| Köprü: "Whisper yüklenemedi: No module named 'faster_whisper'" | Telefonda yalnızca yazılı komut + telefonun kendi tanıyıcısı çalışır. `pip install faster-whisper`. |
| Telefon bağlanamıyor | Aynı Wi-Fi mi? `ufw` portu açık mı? Adresi **tamamen** (token + parmakizi) girdiniz mi? Köprü yeniden açıldıysa token değişmiştir. |
| Telefonda "GÜVENLİK" uyarısı | Sertifika değişmiş (`~/.config/drone_telsiz/` silinmiş). Köprünün bastığı yeni adresi girin. |
| Komut hiç gelmiyor | İki parser aynı anda çalışıyor olabilir: `llm/05_parser_node.py` ile `command_parser` **birlikte çalıştırılmamalı**. |

---

## 8. Bilinen sorunlar (henüz çözülmedi)

- **Sahte simülasyonlar eski:** `araclar/sahte_sim/sim.py` ve `sim_harita.py`, executor'ın
  eski sürümüne (`ExecutorNode`, `mission_executor/geo.py`, `/latency/olcum`) göre yazılmış;
  şu anki executor ile çalışmıyor. `testleri_calistir.sh` bunları çalıştırıp hatayı gösterir
  ama durmaz.
- **Gecikme ölçümü boş kalır:** `latency_monitor` çalışıyor fakat mevcut executor
  `/latency/olcum` yayınlamıyor; CSV dosyaları yalnızca başlık içerir.
- **`README_sistem.md` güncel değil:** `ros2 run mission_executor konum_izleyici` ve
  `/drone/emergency_stop` artık yok (durdurmak için `./scripts/komut_gonder.sh "{komut: 'dur'}"`
  ya da telefondaki ACİL DUR). Silinmiş `KAVRAMLAR.txt`, `YOL_HARITASI.txt`,
  `LLM_API_SENARYOSU.txt` dosyalarına bağlantı veriyor.
- **İki parser var:** `ros2_ws/src/command_parser` (launch dosyalarının kullandığı) ve
  `llm/05_parser_node.py` (bağımsız, daha gelişmiş iş kuyruğu). Tek birinde birleştirilmesi iyi olur.
- Telefon uygulaması bu makinede derlenip test edilmedi (Flutter paketleri indirilmemiş).

---

## 9. Bu sürümde düzeltilenler

| Dosya | Sorun | Düzeltme |
|---|---|---|
| `drone_bringup/launch/executor.launch.py` | `executable='executor_node'` yok → `executor.launch.py`, `all.launch.py`, `harita.launch.py` açılmıyordu | `executor` |
| `latency_monitor/COLCON_IGNORE` | paket derlenmiyordu → `all/harita/ses_test.launch.py` "package not found" ile çöküyordu | kaldırıldı |
| `command_parser/schema.py` | `hiz_ayarla` LLM'den `mps` ile gelir ama `DroneCommand`'da alan `hiz` → parser `AttributeError` ile o cümlede çöküyordu | `mps → hiz` eşlemesi (+ test) |
| `command_parser/parser_node.py` | köprünün `/voice/iptal`'ini ve dışarıdan gelen `dur`'u dinlemiyordu: ACİL DUR'dan sonra LLM'deki eski cümle yine de yayınlanabiliyordu | iptal nesli eklendi |
| `mission_executor/executor_node.py` + `guvenlik.yaml` | YAML'daki limitler hiç okunmuyordu (YAML 600 m derken gerçek tavan 50 m'ydi) | parametreler okunuyor; YAML değerleri kodun **mevcut** limitlerine eşitlendi (davranış değişmedi) |
| `drone_bringup/config/harita*.yaml` | `en_uzak_m: 1000` ama geofence 300 m → harita 1000 m'lik yeri kabul edip executor reddediyordu | 300 |
| `scripts/derle.sh` | cmake yanlış Python'u seçip derleme çöküyordu | `-DPython3_EXECUTABLE=/usr/bin/python3` |
| `scripts/ortam.sh`, `hepsini_baslat.sh`, `harita_baslat.sh` | PX4/llama.cpp yolları bu makinede yanlış, Agent kütüphanesi bulunamıyordu | `scripts/yerel_ayarlar.sh` + `LD_LIBRARY_PATH` |
| `scripts/testleri_calistir.sh` | mission_executor'da çöküyor; ROS eklentisi yüzünden 39 finetune testi sessizce atlanıyordu; mobile_bridge testleri yoktu | düzeltildi |
| `voice_input/ses_testi.py` | `mps` alanını okuyordu | `hiz` |
