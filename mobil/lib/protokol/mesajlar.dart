library;

import 'dart:convert';
import 'dart:typed_data';

const int protokolSurumu = 1;
const int orneklemeHz = 16000;
const int ornekBayt = 2;

const int parcaBayt = orneklemeHz * ornekBayt ~/ 50;

int msToBayt(int ms) => orneklemeHz * ornekBayt * ms ~/ 1000 ~/ 2 * 2;

String jsonYaz(String tip, [Map<String, Object?> alanlar = const {}]) => jsonEncode({'tip': tip, ...alanlar});

Map<String, dynamic>? jsonCoz(Object? ham) {
  if (ham is! String) return null;
  try {
    final m = jsonDecode(ham);
    if (m is Map<String, dynamic> && m['tip'] is String) return m;
  } on FormatException {
    return null;
  }
  return null;
}

Uint8List sesParcasi(int konusmaId, int sira, Uint8List pcm) {
  final cerceve = Uint8List(8 + pcm.length);
  ByteData.sublistView(cerceve)
    ..setUint32(0, konusmaId, Endian.little)
    ..setUint32(4, sira, Endian.little);
  cerceve.setRange(8, cerceve.length, pcm);
  return cerceve;
}
