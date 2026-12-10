# Demo notları: mentörün bilgisayarı (Ubuntu 24.04) + Android telefon

## A. Kendi bilgisayarımda (USB hazırlığı)

1. Terminal aç, şunları çalıştır:

       cd ~/Desktop
       cp drone_first/mobil/build/app/outputs/flutter-apk/app-debug.apk DroneTelsizi.apk
       zip -r drone_first.zip drone_first -x "drone_first/ros2_ws/build/*" "drone_first/ros2_ws/install/*" "drone_first/ros2_ws/log/*" "drone_first/mobil/build/*" "drone_first/llm/models/*" "drone_first/scripts/yerel_ayarlar.sh"

2. drone_first.zip ve DroneTelsizi.apk dosyalarını USB belleğe at.

## B. Mentörün bilgisayarında kurulum (bir kez, internet + 25 GB + en az 1 saat)

3. drone_first.zip dosyasını ev klasörüne (Home) kopyala.
4. Terminal aç:

       cd ~
       unzip drone_first.zip
       cd drone_first
       echo 'export ROS_DISTRO=jazzy' > scripts/yerel_ayarlar.sh

5. ROS, Gazebo, PX4 ve Agent kur (sudo şifresi ister):

       ./scripts/kurulum_faz0.sh ros gazebo px4 agent

6. Oturumu kapatıp tekrar aç.
7. Projeyi ve LLM sunucusunu derle:

       cd ~/drone_first
       ./scripts/derle.sh
       ./scripts/llama_cpp_kur.sh

8. PX4'ü bir kez derle. Gazebo'da drone görününce Ctrl+C:

       cd ~/PX4-Autopilot
       make px4_sitl gz_x500

## C. Telefona kurulum

9. DroneTelsizi.apk dosyasını telefona at.
10. Telefonda Dosyalar uygulamasından APK'ya dokun.
11. "Bilinmeyen uygulamaları yükle" iznini ver, Yükle'ye bas.

## D. Çalıştırma (her demoda, 5 ayrı terminal, sırayla)

12. Her terminalde ÖNCE:

        cd ~/drone_first && source scripts/ortam.sh && ros_kaynakla

13. Terminal 1 (bekle: "Ready for takeoff!"):

        cd ~/PX4-Autopilot && make px4_sitl gz_x500

14. Terminal 2:

        MicroXRCEAgent udp4 -p 8888

15. Terminal 3:

        ./scripts/llama_server.sh

16. Terminal 4:

        ros2 launch drone_bringup all.launch.py ses_acik:=false

17. Terminal 5:

        ros2 launch mobile_bridge telsiz.launch.py token:=demo1234

## E. Bağlanma ve deneme

18. Telefon ve bilgisayar aynı Wi-Fi'da olsun.
19. Bilgisayarda: sudo ufw allow 8765/tcp
20. Terminal 5'te çıkan wss://... satırının TAMAMINI uygulamada
    sağ üst menü > Sunucu adresi alanına yaz, Kaydet.
21. "on metre kalk" yazıp Gönder. Gazebo'da drone kalkmalı.
22. Sesli deneme: mikrofona dokun, konuş, tekrar dokun, Gönder.

## Demoda söylenecekler

1. on metre kalk
2. kuzeye on metre git
3. sağa doksan derece dön
4. biraz yukarı çıkar mısın beş metre kadar
5. kuzeye kırk metre git (hemen ardından kırmızı ACİL DUR)
6. eve dön

## Unutma

- Uygulamadan çıkma, ekranı kapatma: bağlantı koparsa drone durur.
- Drone'u durduran düğme kırmızı ACİL DUR'dur.
- Sesli komut için telefonda internet olsun.
- Wi-Fi değişirse adres değişir, Terminal 5'ten tekrar bak.
