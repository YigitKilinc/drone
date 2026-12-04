import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../geri_bildirim/geri_bildirimci.dart';
import '../ses/cihaz_tanima.dart';
import '../ses/mikrofon.dart';
import 'sohbet_ekrani.dart';
import 'sohbet_kontrolcusu.dart';
import 'telsiz_sohbet_servisi.dart';

const varsayilanAdres = 'wss://10.0.2.2:8765/telsiz';

class SohbetUygulamasi extends StatelessWidget {
  const SohbetUygulamasi({super.key, required this.kontrolcu});

  final SohbetKontrolcusu kontrolcu;

  static Future<SohbetKontrolcusu> olustur() async {
    final p = await SharedPreferences.getInstance();
    String adres() => p.getString(SohbetKontrolcusu.adresAnahtari) ?? varsayilanAdres;
    return SohbetKontrolcusu(
      servis: TelsizSohbetServisi(adres),
      tanima: SistemTanima(),
      mikrofon: Mikrofon(),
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
