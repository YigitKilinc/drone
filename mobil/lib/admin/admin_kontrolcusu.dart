import 'dart:async';

import 'package:flutter/foundation.dart';

import '../baglanti/telsiz_istemcisi.dart';
import '../durum/modeller.dart';
import '../protokol/baglanti_adresi.dart';
import 'admin_modelleri.dart';

/// Yönetici ekranının durumu: köprünün günlüğü ve yasak listesi, yasaklama/kaldırma komutları.
/// Köprüye 'admin' rolüyle bağlanır; drone'a komut gönderemez.
class AdminKontrolcusu extends ChangeNotifier {
  AdminKontrolcusu({required this.baglanti, required this.adres, this.enFazlaLog = 1000});

  final TelsizBaglantisi baglanti;
  final BaglantiAdresi adres;
  final int enFazlaLog;

  /// Eskiden yeniye.
  final List<LogKaydi> loglar = [];
  List<YasakKaydi> yasaklar = const [];
  List<KullaniciKaydi> kullanicilar = const [];

  /// 'izleyici' | 'operator' | 'kapali': ortak token'ın geçiş modu (köprü parametresi).
  String ortakTokenModu = '';

  /// Köprünün son verdiği kişisel adres (ekleme/yenileme/adres isteme cevabı); ekran gösterince temizler.
  KullaniciAdresi? verilenAdres;

  /// Son işlemin (ör. geçersiz IP) köprüden dönen hatası; sonraki başarılı işlemde silinir.
  String? uyari;
  int? hataliDenemeSiniri;

  StreamSubscription<Map<String, dynamic>>? _abonelik;

  BaglantiDurumu get durum => baglanti.durum.value;
  bool get bagli => durum == BaglantiDurumu.bagli;
  String? get baglantiHatasi => baglanti.sonHata;

  Future<void> baslat() async {
    _abonelik ??= baglanti.mesajlar.listen(_gelen);
    baglanti.durum.addListener(notifyListeners);
    await baglanti.baglan(adres, izleyici: false);
  }

  void _gelen(Map<String, dynamic> m) {
    switch (m['tip']) {
      case 'admin_durum':
        loglar
          ..clear()
          ..addAll(_liste(m['loglar'], LogKaydi.fromJson));
        yasaklar = _liste(m['yasaklar'], YasakKaydi.fromJson);
        hataliDenemeSiniri = m['hatali_deneme_siniri'] as int?;
        kullanicilar = _liste(m['kullanicilar'], KullaniciKaydi.fromJson);
        ortakTokenModu = m['ortak_token_modu'] is String ? m['ortak_token_modu'] as String : '';
        uyari = null;
      case 'admin_log':
        final k = LogKaydi.fromJson(m);
        if (k == null) return;
        loglar.add(k);
        if (loglar.length > enFazlaLog) loglar.removeRange(0, loglar.length - enFazlaLog);
      case 'admin_yasaklar':
        yasaklar = _liste(m['yasaklar'], YasakKaydi.fromJson);
        uyari = null;
      case 'admin_kullanicilar':
        kullanicilar = _liste(m['kullanicilar'], KullaniciKaydi.fromJson);
        uyari = null;
      case 'kullanici_adresi':
        verilenAdres = KullaniciAdresi.fromJson(m);
      case 'hata':
        uyari = m['mesaj'] as String?;
      default:
        return;
    }
    notifyListeners();
  }

  static List<T> _liste<T extends Object>(Object? ham, T? Function(Object?) coz) {
    final sonuc = <T>[];
    if (ham is List) {
      for (final e in ham) {
        final k = coz(e);
        if (k != null) sonuc.add(k);
      }
    }
    return sonuc;
  }

  void yenile() => baglanti.gonder('admin_durum_iste');

  void yasakla(String ip) => baglanti.gonder('yasakla', {'ip': ip.trim()});

  void yasagiKaldir(String ip) => baglanti.gonder('yasak_kaldir', {'ip': ip});

  void kullaniciEkle(String ad, KullaniciRolu rol) =>
      baglanti.gonder('kullanici_ekle', {'ad': ad.trim(), 'rol': rol.kod});

  void rolDegistir(String id, KullaniciRolu rol) => baglanti.gonder('kullanici_rol', {'id': id, 'rol': rol.kod});

  /// Kullanıcının token'ını geçersiz kılar (kayıt kalır, bağlı oturumları düşer).
  void tokenIptal(String id) => baglanti.gonder('kullanici_iptal', {'id': id});

  /// Eski token'ı öldürür, yenisini üretir (iptali de kaldırır); yeni adres [verilenAdres]'e düşer.
  void tokenYenile(String id) => baglanti.gonder('token_yenile', {'id': id});

  void adresIste(String id) => baglanti.gonder('kullanici_adresi_iste', {'id': id});

  void adresiTemizle() => verilenAdres = null;

  Future<void> kopar() async {
    await _abonelik?.cancel();
    _abonelik = null;
    baglanti.durum.removeListener(notifyListeners);
    await baglanti.kopar();
  }

  @override
  void dispose() {
    unawaited(kopar());
    super.dispose();
  }
}
