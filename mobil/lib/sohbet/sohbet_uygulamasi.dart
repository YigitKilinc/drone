import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../geri_bildirim/geri_bildirimci.dart';
import '../ses/cihaz_tanima.dart';
import '../ses/mikrofon.dart';
import 'rosbridge_servisi.dart';
import 'sohbet_ekrani.dart';
import 'sohbet_kontrolcusu.dart';

/// Android emülatöründe 10.0.2.2 = bilgisayarın localhost'u.
const varsayilanAdres = 'ws://10.0.2.2:9090';

class SohbetUygulamasi extends StatelessWidget {
  const SohbetUygulamasi({super.key, required this.kontrolcu});

  final SohbetKontrolcusu kontrolcu;

  /// Gerçek bağımlılıklarla kontrolcü kurar (adres her istekte ayarlardan okunur).
  static Future<SohbetKontrolcusu> olustur() async {
    final p = await SharedPreferences.getInstance();
    String adres() => p.getString(SohbetKontrolcusu.adresAnahtari) ?? varsayilanAdres;
    return SohbetKontrolcusu(
      servis: RosbridgeSohbetServisi(adres),
      tanima: SistemTanima(),
      mikrofon: Mikrofon(), // internet yokken ses bilgisayara gider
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
