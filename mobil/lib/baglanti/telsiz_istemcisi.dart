import 'dart:async';
import 'dart:io' show HandshakeException, HttpClient, Platform, SecurityContext, TlsException, X509Certificate;

import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter/foundation.dart';
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../durum/modeller.dart';
import '../protokol/baglanti_adresi.dart';
import '../protokol/mesajlar.dart';

abstract class TelsizBaglantisi {
  ValueListenable<BaglantiDurumu> get durum;
  Stream<Map<String, dynamic>> get mesajlar;

  int? get pingMs;
  String? get sonHata;

  Future<void> baglan(BaglantiAdresi adres, {required bool izleyici});
  Future<void> kopar();
  void gonder(String tip, [Map<String, Object?> alanlar = const {}]);
  void sesGonder(Uint8List cerceve);
}

typedef KanalAcici = WebSocketChannel Function(BaglantiAdresi adres);

/// Sertifikanın (DER) SHA-256 özeti beklenen parmak izi (ya da öneki) ile eşleşiyor mu.
bool parmakIziUyusur(List<int> der, String beklenen) {
  if (beklenen.length < BaglantiAdresi.enKisaParmakIzi) return false;
  final izi = sha256.convert(der).toString().toUpperCase();
  return izi.startsWith(beklenen);
}

class TelsizIstemcisi implements TelsizBaglantisi {
  TelsizIstemcisi({
    KanalAcici? kanalAcici,
    this.pingAraligi = const Duration(seconds: 1),
    this.olumSuresi = const Duration(seconds: 4),
    this.cihazAdi,
    this.merhabaEk = const {},
  }) : _ozelKanalAcici = kanalAcici;

  final KanalAcici? _ozelKanalAcici;
  bool _sertifikaReddedildi = false;
  final Duration pingAraligi;
  final Duration olumSuresi;
  final String? cihazAdi;

  /// 'merhaba' mesajına eklenen/üzerine yazılan alanlar (ör. yönetici girişi: rol + admin_token).
  final Map<String, Object?> merhabaEk;

  final _durum = ValueNotifier(BaglantiDurumu.kopuk);
  final _mesajlar = StreamController<Map<String, dynamic>>.broadcast();
  WebSocketChannel? _kanal;
  StreamSubscription<dynamic>? _abonelik;
  Timer? _pingZamanlayici;
  Timer? _yenidenZamanlayici;
  DateTime _sonGelen = DateTime.now();
  int _deneme = 0;
  bool _istenen = false;
  BaglantiAdresi? _adres;
  bool _izleyici = false;

  @override
  int? pingMs;
  @override
  String? sonHata;

  @override
  ValueListenable<BaglantiDurumu> get durum => _durum;
  @override
  Stream<Map<String, dynamic>> get mesajlar => _mesajlar.stream;

  @override
  Future<void> baglan(BaglantiAdresi adres, {required bool izleyici}) async {
    await _temizle();
    _istenen = true;
    _adres = adres;
    _izleyici = izleyici;
    _deneme = 0;
    await _ac();
  }

  Future<void> _ac() async {
    final adres = _adres;
    if (adres == null || !_istenen) return;
    _durum.value = BaglantiDurumu.baglaniyor;
    _sertifikaReddedildi = false;
    try {
      final kanal = (_ozelKanalAcici ?? _kanalAc)(adres);
      await kanal.ready.timeout(const Duration(seconds: 5));
      _kanal = kanal;
      _sonGelen = DateTime.now();
      _abonelik = kanal.stream.listen(_gelen, onDone: _kapandi, onError: (_) => _kapandi());
      gonder('merhaba', {
        'surum': protokolSurumu,
        'token': adres.token,
        'rol': _izleyici ? 'izleyici' : 'operator',
        'cihaz': cihazAdi ?? _platformAdi(),
        ...merhabaEk,
      });
      _pingZamanlayici = Timer.periodic(pingAraligi, (_) => _pingAt());
    } catch (e) {
      if (_sertifikaReddedildi) {
        // olası araya girme (MITM): sessizce yeniden denemek yerine kullanıcıyı uyar
        sonHata = 'GÜVENLİK: yer istasyonunun sertifikası adresteki parmak izi ile eşleşmiyor. '
            'Bağlantı kesildi; adresi köprünün terminalinden yeniden kopyalayın.';
        _istenen = false;
      } else if (e is HandshakeException || e is TlsException || _tlsHatasiMi(e)) {
        sonHata = 'TLS el sıkışması başarısız: $e';
      } else {
        sonHata = 'bağlanılamadı: $e';
      }
      await _temizle();
      _durum.value = BaglantiDurumu.hata;
      _yenidenPlanla();
    }
  }

  static bool _tlsHatasiMi(Object e) {
    final m = '$e';
    return m.contains('HandshakeException') || m.contains('CERTIFICATE_VERIFY_FAILED');
  }

  /// wss:// + parmak izi: CA köklerine hiç güvenmeyen bir bağlamla, sunucu sertifikası yalnızca
  /// SHA-256 parmak izine göre kabul edilir (sertifika sabitleme). Parmak izi yoksa normal CA
  /// doğrulaması yapılır (ör. gerçek bir alan adı ve Let's Encrypt sertifikası).
  WebSocketChannel _kanalAc(BaglantiAdresi adres) {
    if (!adres.guvenli || adres.parmakIzi.isEmpty) {
      return IOWebSocketChannel.connect(adres.uri, connectTimeout: const Duration(seconds: 5));
    }
    final istemci = HttpClient(context: SecurityContext(withTrustedRoots: false))
      ..connectionTimeout = const Duration(seconds: 5)
      ..badCertificateCallback = (X509Certificate sertifika, String host, int port) {
        final uygun = parmakIziUyusur(sertifika.der, adres.parmakIzi);
        if (!uygun) _sertifikaReddedildi = true;
        return uygun;
      };
    return IOWebSocketChannel.connect(adres.uri, customClient: istemci);
  }

  void _gelen(dynamic veri) {
    _sonGelen = DateTime.now();
    final m = jsonCoz(veri);
    if (m == null) return;
    switch (m['tip']) {
      case 'hos_geldin':
        _deneme = 0;
        sonHata = null;
        _durum.value = BaglantiDurumu.bagli;
      case 'pong':
        final t = m['t'];
        if (t is int) pingMs = DateTime.now().millisecondsSinceEpoch - t;
      case 'hata':
        if (m['kod'] == 'yetkisiz' || m['kod'] == 'surum') {
          sonHata = m['mesaj'] as String?;
          _istenen = false;
        }
    }
    _mesajlar.add(m);
  }

  void _pingAt() {
    if (DateTime.now().difference(_sonGelen) > olumSuresi) {
      sonHata = 'yer istasyonundan ${olumSuresi.inSeconds} sn yanıt yok';
      _kapandi();
      return;
    }
    gonder('ping', {'t': DateTime.now().millisecondsSinceEpoch});
  }

  void _kapandi() {
    unawaited(_temizle());
    if (_istenen) {
      _durum.value = BaglantiDurumu.hata;
      _yenidenPlanla();
    } else {
      _durum.value = sonHata != null ? BaglantiDurumu.hata : BaglantiDurumu.kopuk;
    }
  }

  void _yenidenPlanla() {
    if (!_istenen) return;
    _yenidenZamanlayici?.cancel();
    final bekle = Duration(seconds: 1 << _deneme.clamp(0, 3));
    _deneme++;
    _yenidenZamanlayici = Timer(bekle, _ac);
  }

  Future<void> _temizle() async {
    _pingZamanlayici?.cancel();
    _pingZamanlayici = null;
    _yenidenZamanlayici?.cancel();
    _yenidenZamanlayici = null;
    final abonelik = _abonelik;
    final kanal = _kanal;
    _abonelik = null;
    _kanal = null;
    pingMs = null;
    await abonelik?.cancel();
    await kanal?.sink.close();
  }

  @override
  Future<void> kopar() async {
    _istenen = false;
    sonHata = null;
    await _temizle();
    _durum.value = BaglantiDurumu.kopuk;
  }

  @override
  void gonder(String tip, [Map<String, Object?> alanlar = const {}]) {
    _kanal?.sink.add(jsonYaz(tip, alanlar));
  }

  @override
  void sesGonder(Uint8List cerceve) => _kanal?.sink.add(cerceve);

  static String _platformAdi() {
    try {
      return Platform.operatingSystem;
    } catch (_) {
      return 'telefon';
    }
  }
}
