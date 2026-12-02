# Mobil ↔ backend bağlantısı (rosbridge)

Uygulama backend'e `rosbridge` (WebSocket, port 9090) ile bağlanır. Backend koduna ek gerekmez.
`SOHBET_API.md`'deki HTTP sözleşmesi artık kullanılmıyor.

## Çalıştırma

```bash
# 1) PX4 SITL ve MicroXRCEAgent (kök README)
# 2) Yürütücü
ros2 launch mission_executor drone_bringup.launch.py
# 3) Parser (llm/ klasörü; aynı anda command_parser paketini ÇALIŞTIRMA)
python3 llm/05_parser_node.py
# 4) Ses köprüsü (internet yokken telefondan ses için)
python3 mobil_kopru/ses_koprusu.py
# 5) rosbridge
ros2 launch rosbridge_server rosbridge_websocket_launch.xml
```

Uygulamada sağ üst menü → Sunucu adresi: `ws://<bilgisayar-ip>:9090`
(emülatörde varsayılan `ws://10.0.2.2:9090`).

## Konular

| Yön | Konu | Tip |
|---|---|---|
| telefon → | `/voice/text` | `std_msgs/String` |
| → telefon | `/drone/feedback` | `drone_interfaces/Feedback` |
| ACİL DUR → | `/drone/command` | `CommandList`, komut `dur` |

## İnternet yokken ses

Kayıt uzunluğu sınırı yoktur. Telefon sesi `/mobil/ses` ile 10 sn'lik parçalar halinde gönderir; köprü `~/drone_mobil_sesleri/` altına WAV kaydeder,
`llm/09_stt_motoru.py` ile çevirir ve metni `/mobil/stt_sonuc` ile döndürür. Metin yazı
alanına düşer; **gönder**'e basılmadan komut çalışmaz. Kayıtlar kendiliğinden silinmez.

İnternet varken bir kez kurulmalı (sonra çevrimdışı çalışır):

- `faster-whisper` Python paketi (motor `updated_drone/venv` klasörüne de bakar)
- Whisper small modeli, `llm/models/whisper-small/` klasörüne

Telefon ve bilgisayar aynı yerel ağda olmalı; internet gerekmez.

## Güvenlik

rosbridge'de kimlik doğrulama yoktur: aynı ağdaki herkes drone'a komut gönderebilir.
Yalnızca güvendiğin, kapalı bir ağda kullan.
