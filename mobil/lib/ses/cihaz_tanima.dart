import 'dart:async';

import 'package:speech_to_text/speech_recognition_error.dart';
import 'package:speech_to_text/speech_recognition_result.dart';
import 'package:speech_to_text/speech_to_text.dart';

const droneSozlugu = [
  'kalk',
  'kalkış yap',
  'in',
  'iniş yap',
  'yüksel',
  'alçal',
  'metre',
  'metreye çık',
  'ileri',
  'geri',
  'sağa',
  'sola',
  'dön',
  'derece',
  'kuzeye',
  'güneye',
  'doğuya',
  'batıya',
  'dur',
  'bekle',
  'saniye',
  'eve dön',
  'en yakın hastane',
];

class TanimaSonucu {
  const TanimaSonucu(this.metin, this.guven);
  final String metin;
  final double? guven;
}

abstract class CihazTanima {
  Future<bool> hazirla();

  Future<void> basla({required String dil, required bool cevrimdisi, void Function(String)? kismi});

  Future<TanimaSonucu?> bitir({Duration bekle});
  Future<void> iptal();
}

class SistemTanima implements CihazTanima {
  final SpeechToText _stt = SpeechToText();
  SpeechRecognitionResult? _son;
  Completer<void>? _final;
  String? _hata;

  void _hataGeldi(SpeechRecognitionError e) {
    _hata = e.errorMsg;
    if (!(_final?.isCompleted ?? true)) _final!.complete();
  }

  void _durumGeldi(String durum) {
    if (durum == SpeechToText.doneStatus && !(_final?.isCompleted ?? true)) _final!.complete();
  }

  @override
  Future<bool> hazirla() => _stt.initialize(onError: _hataGeldi, onStatus: _durumGeldi);

  @override
  Future<void> basla({required String dil, required bool cevrimdisi, void Function(String)? kismi}) async {
    _son = null;
    _hata = null;
    _final = Completer<void>();
    _stt.errorListener = _hataGeldi;
    _stt.statusListener = _durumGeldi;
    await _stt.listen(
      onResult: (r) {
        _son = r;
        kismi?.call(r.recognizedWords);
        if (r.finalResult && !(_final?.isCompleted ?? true)) _final!.complete();
      },
      listenOptions: SpeechListenOptions(
        localeId: dil,
        onDevice: cevrimdisi,
        partialResults: true,
        listenMode: ListenMode.dictation,
        cancelOnError: true,
        pauseFor: const Duration(seconds: 15),
        listenFor: const Duration(seconds: 20),
        contextualPhrases: droneSozlugu,
      ),
    );
  }

  @override
  Future<TanimaSonucu?> bitir({Duration bekle = const Duration(milliseconds: 1500)}) async {
    await _stt.stop();
    final f = _final;
    if (f != null && !f.isCompleted) {
      await f.future.timeout(bekle, onTimeout: () {});
    }
    final r = _son;
    if (r == null || r.recognizedWords.trim().isEmpty) {
      if (_hata != null) throw StateError(_hata!);
      return null;
    }
    return TanimaSonucu(r.recognizedWords, r.hasConfidenceRating ? r.confidence : null);
  }

  @override
  Future<void> iptal() => _stt.cancel();
}
