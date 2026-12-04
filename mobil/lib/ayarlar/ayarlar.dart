import 'package:shared_preferences/shared_preferences.dart';

import '../durum/modeller.dart';

class Ayarlar {
  const Ayarlar({
    this.sunucuAdresi = '',
    this.token = '',
    this.izleyici = false,
    this.cevrimdisiTanima = false,
    this.dil = 'tr_TR',
    this.sttModu = SttModu.otomatik,
    this.onKayit = true,
    this.sonKayitMs = 150,
    this.gurultuBastirma = false,
    this.sesliYanit = true,
    this.titresim = true,
  });

  final String sunucuAdresi;
  final String token;

  final bool izleyici;

  final bool cevrimdisiTanima;

  final String dil;

  final SttModu sttModu;

  final bool onKayit;

  final int sonKayitMs;
  final bool gurultuBastirma;

  final bool sesliYanit;
  final bool titresim;

  Ayarlar copyWith({
    String? sunucuAdresi,
    String? token,
    bool? izleyici,
    bool? cevrimdisiTanima,
    SttModu? sttModu,
    bool? onKayit,
    int? sonKayitMs,
    bool? gurultuBastirma,
    bool? sesliYanit,
    bool? titresim,
  }) => Ayarlar(
    sunucuAdresi: sunucuAdresi ?? this.sunucuAdresi,
    token: token ?? this.token,
    izleyici: izleyici ?? this.izleyici,
    cevrimdisiTanima: cevrimdisiTanima ?? this.cevrimdisiTanima,
    dil: dil,
    sttModu: sttModu ?? this.sttModu,
    onKayit: onKayit ?? this.onKayit,
    sonKayitMs: sonKayitMs ?? this.sonKayitMs,
    gurultuBastirma: gurultuBastirma ?? this.gurultuBastirma,
    sesliYanit: sesliYanit ?? this.sesliYanit,
    titresim: titresim ?? this.titresim,
  );
}

class AyarDeposu {
  static Future<Ayarlar> yukle() async {
    final p = await SharedPreferences.getInstance();
    return Ayarlar(
      sunucuAdresi: p.getString('sunucuAdresi') ?? '',
      token: p.getString('token') ?? '',
      izleyici: p.getBool('izleyici') ?? false,
      cevrimdisiTanima: p.getBool('cevrimdisiTanima') ?? false,
      sttModu: SttModu.values.asNameMap()[p.getString('sttModu')] ?? SttModu.otomatik,
      onKayit: p.getBool('onKayit') ?? true,
      sonKayitMs: p.getInt('sonKayitMs') ?? 150,
      gurultuBastirma: p.getBool('gurultuBastirma') ?? false,
      sesliYanit: p.getBool('sesliYanit') ?? true,
      titresim: p.getBool('titresim') ?? true,
    );
  }

  static Future<void> kaydet(Ayarlar a) async {
    final p = await SharedPreferences.getInstance();
    await p.setString('sunucuAdresi', a.sunucuAdresi);
    await p.setString('token', a.token);
    await p.setBool('izleyici', a.izleyici);
    await p.setBool('cevrimdisiTanima', a.cevrimdisiTanima);
    await p.setString('sttModu', a.sttModu.name);
    await p.setBool('onKayit', a.onKayit);
    await p.setInt('sonKayitMs', a.sonKayitMs);
    await p.setBool('gurultuBastirma', a.gurultuBastirma);
    await p.setBool('sesliYanit', a.sesliYanit);
    await p.setBool('titresim', a.titresim);
  }
}
