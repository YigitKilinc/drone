library;

import 'dart:convert';

enum PttDurumu {
  bos,

  dinliyor,

  isleniyor,
}

enum BaglantiDurumu { kopuk, baglaniyor, bagli, hata }

enum KartDurumu { dinleniyor, isleniyor, duyuldu, komut, yurutuyor, tamamlandi, reddedildi, anlasilmadi }

class Telemetri {
  const Telemetri({
    this.hazir = false,
    this.irtifa,
    this.hiz,
    this.yaw,
    this.batarya,
    this.arm = false,
    this.havada = false,
    this.mod,
    this.enlem,
    this.boylam,
  });

  factory Telemetri.fromJson(Map<String, dynamic> j) {
    double? d(String k) => (j[k] as num?)?.toDouble();
    return Telemetri(
      hazir: j['hazir'] == true,
      irtifa: d('irtifa'),
      hiz: d('hiz'),
      yaw: d('yaw'),
      batarya: d('batarya'),
      arm: j['arm'] == true,
      havada: j['havada'] == true,
      mod: j['mod'] as String?,
      enlem: d('enlem'),
      boylam: d('boylam'),
    );
  }

  final bool hazir;
  final double? irtifa, hiz, yaw, batarya, enlem, boylam;
  final bool arm, havada;
  final String? mod;
}

class KonusmaKarti {
  KonusmaKarti({required this.id, required this.giris, DateTime? zaman}) : zaman = zaman ?? DateTime.now();

  final int id;

  final String giris;
  final DateTime zaman;

  KartDurumu durum = KartDurumu.dinleniyor;
  String? duyulan;
  String? normalize;
  int? sttMs;
  String? sttKaynagi;
  List<Map<String, dynamic>> adimlar = const [];
  String? komutKaynagi;
  bool kuyrugaEklendi = false;
  double? parserMs;

  int? toplamGecikmeMs;
  final List<String> olaylar = [];
  String? sebep;

  String get komutJson => const JsonEncoder.withIndent('  ').convert({'adimlar': adimlar});
}

enum SttModu {
  otomatik,

  telefon,

  yer,
}
