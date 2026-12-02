import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../geri_bildirim/geri_bildirimci.dart';
import '../ses/cihaz_tanima.dart';
import '../ses/mikrofon.dart';
import 'sohbet_ekrani.dart';
import 'sohbet_kontrolcusu.dart';
import 'telsiz_sohbet_servisi.dart';

/// Android emülatöründe 10.0.2.2 = bilgisayarın localhost'u. Token'ı köprü açılışta
/// terminale basar; gerçek adres sağ üst menü → "Sunucu adresi"nden girilir:
///   ws://<PC-IP>:8765/telsiz?token=...
const varsayilanAdres = 'ws://10.0.2.2:8765/telsiz';

class SohbetUygulamasi extends StatelessWidget {
  const SohbetUygulamasi({super.key, required this.kontrolcu});

  final SohbetKontrolcusu kontrolcu;

  /// Gerçek bağımlılıklarla kontrolcü kurar (adres her istekte ayarlardan okunur).
  static Future<SohbetKontrolcusu> olustur() async {
    final p = await SharedPreferences.getInstance();
    String adres() => p.getString(SohbetKontrolcusu.adresAnahtari) ?? varsayilanAdres;
    return SohbetKontrolcusu(
      // Yer istasyonundaki telsiz köprüsü (ros2_ws/src/mobile_bridge): telefon ROS'u görmez.
      servis: TelsizSohbetServisi(adres),
      tanima: SistemTanima(), // internet varken telefonun kendi tanıyıcısı
      mikrofon: Mikrofon(), // internet yokken ham ses köprüye -> Whisper
      geriBildirim: CihazGeriBildirimci(titresimAcik: false),
      sesliYanit: p.getBool(SohbetKontrolcusu.sesliAnahtari) ?? true,
      internetAraligi: const Duration(seconds: 10),
    );
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'DroneVoice',
    debugShowCheckedModeBanner: false,
    theme: sohbetTemasi(),
    home: SohbetEkrani(kontrolcu: kontrolcu),
  );
}
