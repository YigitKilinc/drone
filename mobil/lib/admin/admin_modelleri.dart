library;

/// Köprünün yasakladığı bir IP (admin_durum / admin_yasaklar mesajları).
class YasakKaydi {
  const YasakKaydi({
    required this.ip,
    required this.sebep,
    required this.zaman,
    required this.otomatik,
    required this.deneme,
  });

  final String ip;
  final String sebep;
  final DateTime zaman;

  /// true: art arda hatalı token yüzünden köprü yasakladı; false: yönetici elle yasakladı.
  final bool otomatik;

  /// Yasaklıyken kapıyı çalma sayısı.
  final int deneme;

  static YasakKaydi? fromJson(Object? j) {
    if (j is! Map || j['ip'] is! String) return null;
    final saniye = j['zaman'];
    return YasakKaydi(
      ip: j['ip'] as String,
      sebep: j['sebep'] is String ? j['sebep'] as String : '',
      zaman: DateTime.fromMillisecondsSinceEpoch(saniye is num ? (saniye * 1000).round() : 0),
      otomatik: j['otomatik'] == true,
      deneme: j['deneme'] is int ? j['deneme'] as int : 0,
    );
  }
}

enum LogSeviyesi { bilgi, uyari, hata }

/// Köprünün günlüğünden bir satır (admin_durum.loglar / admin_log).
class LogKaydi {
  const LogKaydi({required this.zaman, required this.seviye, required this.mesaj});

  final DateTime zaman;
  final LogSeviyesi seviye;
  final String mesaj;

  static LogKaydi? fromJson(Object? j) {
    if (j is! Map || j['mesaj'] is! String) return null;
    final t = j['t'];
    return LogKaydi(
      zaman: DateTime.fromMillisecondsSinceEpoch(t is num ? t.round() : 0),
      seviye: switch (j['seviye']) {
        'warn' => LogSeviyesi.uyari,
        'error' => LogSeviyesi.hata,
        _ => LogSeviyesi.bilgi,
      },
      mesaj: j['mesaj'] as String,
    );
  }
}

enum KullaniciRolu {
  yonetici('yonetici', 'Yönetici'),
  operator('operator', 'Operatör'),
  izleyici('izleyici', 'İzleyici');

  const KullaniciRolu(this.kod, this.etiket);
  final String kod;
  final String etiket;

  static KullaniciRolu? kodundan(Object? kod) {
    for (final r in values) {
      if (r.kod == kod) return r;
    }
    return null;
  }
}

/// Köprüdeki kişisel kullanıcı (token listede gelmez; yalnızca [KullaniciAdresi] taşır).
class KullaniciKaydi {
  const KullaniciKaydi({required this.id, required this.ad, required this.rol, required this.iptal});

  final String id;
  final String ad;
  final KullaniciRolu rol;

  /// true: token iptal edilmiş, bu kullanıcı bağlanamaz.
  final bool iptal;

  static KullaniciKaydi? fromJson(Object? j) {
    if (j is! Map || j['id'] is! String || j['ad'] is! String) return null;
    final rol = KullaniciRolu.kodundan(j['rol']);
    if (rol == null) return null;
    return KullaniciKaydi(id: j['id'] as String, ad: j['ad'] as String, rol: rol, iptal: j['iptal'] == true);
  }
}

/// Bir kullanıcıya verilecek kişisel bağlantı (kullanici_ekle / token_yenile / kullanici_adresi_iste cevabı).
class KullaniciAdresi {
  const KullaniciAdresi({required this.id, required this.ad, required this.rol, required this.token, required this.adres});

  final String id;
  final String ad;
  final KullaniciRolu rol;
  final String token;

  /// wss://IP:8765/telsiz?parmakizi=...&token=... (köprü adres tabanını bilmiyorsa boş).
  final String adres;

  static KullaniciAdresi? fromJson(Map<String, dynamic> j) {
    final rol = KullaniciRolu.kodundan(j['rol']);
    if (j['id'] is! String || j['ad'] is! String || j['token'] is! String || rol == null) return null;
    return KullaniciAdresi(
      id: j['id'] as String,
      ad: j['ad'] as String,
      rol: rol,
      token: j['token'] as String,
      adres: j['adres'] is String ? j['adres'] as String : '',
    );
  }
}
