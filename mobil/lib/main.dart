import 'package:flutter/material.dart';

import 'sohbet/sohbet_uygulamasi.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(SohbetUygulamasi(kontrolcu: await SohbetUygulamasi.olustur()));
}
