import 'package:flutter/material.dart';

import 'sohbet/sohbet_uygulamasi.dart';

/// Uygulama artık tek ekranlı bir sohbet: yaz ya da konuş, cevap sohbette akar.
/// (Eski uçuş paneli ve telsiz ekranı kodu repoda duruyor ama burada açılmıyor.)
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(SohbetUygulamasi(kontrolcu: await SohbetUygulamasi.olustur()));
}
