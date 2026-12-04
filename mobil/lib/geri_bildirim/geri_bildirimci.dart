import 'package:flutter/services.dart';
import 'package:flutter_tts/flutter_tts.dart';

abstract class GeriBildirimci {
  Future<void> soyle(String metin);
  Future<void> sustur();
  void titresim(Titresim tur);
}

enum Titresim { basla, birak, kabul, red, acil }

class CihazGeriBildirimci implements GeriBildirimci {
  CihazGeriBildirimci({this.sesAcik = true, this.titresimAcik = true}) {
    _tts.setLanguage('tr-TR');
    _tts.setSpeechRate(0.55);
    _tts.awaitSpeakCompletion(false);
  }

  final FlutterTts _tts = FlutterTts();
  bool sesAcik;
  bool titresimAcik;

  @override
  Future<void> soyle(String metin) async {
    if (!sesAcik || metin.isEmpty) return;
    await _tts.stop();
    await _tts.speak(metin);
  }

  @override
  Future<void> sustur() async => _tts.stop();

  @override
  void titresim(Titresim tur) {
    if (!titresimAcik) return;
    switch (tur) {
      case Titresim.basla:
        HapticFeedback.mediumImpact();
      case Titresim.birak:
        HapticFeedback.lightImpact();
      case Titresim.kabul:
        HapticFeedback.selectionClick();
      case Titresim.red:
        HapticFeedback.heavyImpact();
      case Titresim.acil:
        HapticFeedback.vibrate();
    }
  }
}
