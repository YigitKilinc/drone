import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:drone_voice_control/baglanti/telsiz_istemcisi.dart';
import 'package:drone_voice_control/durum/modeller.dart';
import 'package:drone_voice_control/protokol/baglanti_adresi.dart';
import 'package:crypto/crypto.dart' show sha256;

class TestSunucusu {
  TestSunucusu({this.guvenlik});

  final SecurityContext? guvenlik;
  late HttpServer _http;
  final List<Object> gelen = [];
  final List<WebSocket> baglantilar = [];
  bool cevapVer = true;

  int get port => _http.port;

  Future<void> baslat() async {
    final g = guvenlik;
    _http = g == null
        ? await HttpServer.bind(InternetAddress.loopbackIPv4, 0)
        : await HttpServer.bindSecure(InternetAddress.loopbackIPv4, 0, g);
    _http.listen((istek) async {
      final ws = await WebSocketTransformer.upgrade(istek);
      baglantilar.add(ws);
      ws.listen((veri) {
        gelen.add(veri);
        if (!cevapVer || veri is! String) return;
        final m = jsonDecode(veri) as Map<String, dynamic>;
        if (m['tip'] == 'merhaba') {
          ws.add(
            jsonEncode(
              m['token'] == 'T'
                  ? {'tip': 'hos_geldin', 'rol': m['rol'], 'yer_stt': false}
                  : {'tip': 'hata', 'kod': 'yetkisiz', 'mesaj': 'token hatalı'},
            ),
          );
        } else if (m['tip'] == 'ping') {
          ws.add(jsonEncode({'tip': 'pong', 't': m['t']}));
        }
      });
    });
  }

  Future<void> kapat() async {
    for (final b in baglantilar) {
      await b.close();
    }
    await _http.close(force: true);
  }
}

Future<void> bekle(bool Function() kosul, {Duration sure = const Duration(seconds: 5)}) async {
  final son = DateTime.now().add(sure);
  while (!kosul()) {
    if (DateTime.now().isAfter(son)) throw TimeoutException('koşul sağlanmadı');
    await Future<void>.delayed(const Duration(milliseconds: 20));
  }
}

void main() {
  late TestSunucusu s;
  setUp(() async {
    s = TestSunucusu();
    await s.baslat();
  });
  tearDown(() => s.kapat());

  BaglantiAdresi adres(String token) => BaglantiAdresi.coz('ws://127.0.0.1:${s.port}', token: token)!;

  test('merhaba -> hos_geldin -> bağlı, ping ölçülür', () async {
    final i = TelsizIstemcisi(pingAraligi: const Duration(milliseconds: 50), cihazAdi: 'test');
    await i.baglan(adres('T'), izleyici: false);
    await bekle(() => i.durum.value == BaglantiDurumu.bagli);
    final merhaba = jsonDecode(s.gelen.first as String);
    expect(merhaba, {'tip': 'merhaba', 'surum': 1, 'token': 'T', 'rol': 'operator', 'cihaz': 'test'});
    await bekle(() => i.pingMs != null);
    await i.kopar();
    expect(i.durum.value, BaglantiDurumu.kopuk);
  });

  test('yanlış token: tekrar denemez', () async {
    final i = TelsizIstemcisi(pingAraligi: const Duration(milliseconds: 50));
    await i.baglan(adres('X'), izleyici: true);
    await bekle(() => i.sonHata == 'token hatalı');
    await Future<void>.delayed(const Duration(milliseconds: 300));
    expect(s.baglantilar.length, 1);
    await i.kopar();
  });

  test('sunucu susarsa bağlantı ölü sayılır ve yeniden bağlanır', () async {
    final i = TelsizIstemcisi(
      pingAraligi: const Duration(milliseconds: 50),
      olumSuresi: const Duration(milliseconds: 300),
    );
    await i.baglan(adres('T'), izleyici: false);
    await bekle(() => i.durum.value == BaglantiDurumu.bagli);
    s.cevapVer = false;
    await bekle(() => i.durum.value != BaglantiDurumu.bagli);
    s.cevapVer = true;
    await bekle(() => i.durum.value == BaglantiDurumu.bagli, sure: const Duration(seconds: 6));
    expect(s.baglantilar.length, greaterThanOrEqualTo(2));
    await i.kopar();
  });

  group('TLS (wss://) ve sertifika sabitleme', () {
    late Directory dizin;
    late String izi;
    late TestSunucusu tls;

    setUpAll(() async {
      dizin = await Directory.systemTemp.createTemp('telsiz_tls');
      final sonuc = await Process.run('openssl', [
        'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes',
        '-days', '1', '-subj', '/CN=test', '-keyout', '${dizin.path}/a.pem', '-out', '${dizin.path}/s.pem',
      ]);
      expect(sonuc.exitCode, 0, reason: '${sonuc.stderr}');
      final pem = File('${dizin.path}/s.pem').readAsStringSync();
      final b64 = pem.split('\n').where((l) => l.isNotEmpty && !l.startsWith('-----')).join();
      izi = sha256.convert(base64.decode(b64)).toString().toUpperCase();
    });
    tearDownAll(() => dizin.delete(recursive: true));

    setUp(() async {
      tls = TestSunucusu(
        guvenlik: SecurityContext()
          ..useCertificateChain('${dizin.path}/s.pem')
          ..usePrivateKey('${dizin.path}/a.pem'),
      );
      await tls.baslat();
    });
    tearDown(() => tls.kapat());

    BaglantiAdresi wss(String parmak) =>
        BaglantiAdresi.coz('wss://127.0.0.1:${tls.port}/telsiz?token=T&parmakizi=$parmak')!;

    test('parmakIziUyusur: önek ve tam eşleşme', () {
      expect(parmakIziUyusur(utf8.encode('x'), sha256.convert(utf8.encode('x')).toString().toUpperCase()), isTrue);
      expect(parmakIziUyusur(utf8.encode('x'), '0000000000000000'), isFalse);
      expect(parmakIziUyusur(utf8.encode('x'), ''), isFalse);
    });

    test('doğru parmak izi: şifreli bağlanır', () async {
      final i = TelsizIstemcisi(pingAraligi: const Duration(milliseconds: 50));
      await i.baglan(wss(izi.substring(0, 16)), izleyici: false);
      await bekle(() => i.durum.value == BaglantiDurumu.bagli);
      expect(jsonDecode(tls.gelen.first as String)['token'], 'T');
      await i.kopar();
    });

    test('yanlış parmak izi (araya giren sunucu): bağlanmaz, tekrar denemez', () async {
      final i = TelsizIstemcisi(pingAraligi: const Duration(milliseconds: 50));
      await i.baglan(wss('0123456789ABCDEF'), izleyici: false);
      await bekle(() => i.durum.value == BaglantiDurumu.hata);
      expect(i.sonHata, contains('GÜVENLİK'));
      await Future<void>.delayed(const Duration(milliseconds: 1500));
      expect(i.durum.value, BaglantiDurumu.hata);
      expect(tls.gelen, isEmpty); // token hiç gönderilmedi
      await i.kopar();
    });

    test('wss ama parmak izi yok: kendinden imzalı sertifika reddedilir', () async {
      final i = TelsizIstemcisi(pingAraligi: const Duration(milliseconds: 50));
      await i.baglan(BaglantiAdresi.coz('wss://127.0.0.1:${tls.port}/telsiz?token=T')!, izleyici: false);
      await bekle(() => i.durum.value == BaglantiDurumu.hata);
      expect(tls.gelen, isEmpty);
      await i.kopar();
    });
  });
}
