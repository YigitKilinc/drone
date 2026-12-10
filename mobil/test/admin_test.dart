import 'dart:convert';
import 'dart:io';

import 'package:drone_voice_control/admin/admin_ekrani.dart';
import 'package:drone_voice_control/admin/admin_kontrolcusu.dart';
import 'package:drone_voice_control/admin/admin_modelleri.dart';
import 'package:drone_voice_control/baglanti/telsiz_istemcisi.dart';
import 'package:drone_voice_control/protokol/baglanti_adresi.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sahteler.dart';

const _adres = 'wss://10.0.0.5:8765/telsiz?token=abc&parmakizi=0123456789ABCDEF';

Map<String, dynamic> _durum({
  List<Map<String, Object?>> yasaklar = const [],
  List<Map<String, Object?>> loglar = const [],
  List<Map<String, Object?>> kullanicilar = const [],
  String mod = 'izleyici',
}) => {
  'tip': 'admin_durum',
  'yasaklar': yasaklar,
  'loglar': loglar,
  'hatali_deneme_siniri': 5,
  'kullanicilar': kullanicilar,
  'ortak_token_modu': mod,
};

Map<String, Object?> _kisi(String id, String ad, String rol, {bool iptal = false}) =>
    {'id': id, 'ad': ad, 'rol': rol, 'olusturma': 1700000000.0, 'iptal': iptal};

Map<String, Object?> _adresMesaji(String id, String ad, String rol) => {
  'tip': 'kullanici_adresi',
  'id': id,
  'ad': ad,
  'rol': rol,
  'token': 'TOKEN-$id',
  'adres': 'wss://10.0.0.5:8765/telsiz?parmakizi=ABCDEF0123456789&token=TOKEN-$id',
};

Map<String, Object?> _yasak(String ip, {bool otomatik = true, int deneme = 0}) => {
  'ip': ip,
  'sebep': 'art arda 5 hatalı token',
  'zaman': 1700000000.0,
  'otomatik': otomatik,
  'deneme': deneme,
};

Map<String, Object?> _log(String seviye, String mesaj, [int t = 1700000000000]) =>
    {'tip': 'admin_log', 't': t, 'seviye': seviye, 'mesaj': mesaj};

void main() {
  group('AdminKontrolcusu', () {
    late SahteBaglanti b;
    late AdminKontrolcusu k;

    setUp(() async {
      b = SahteBaglanti();
      k = AdminKontrolcusu(baglanti: b, adres: BaglantiAdresi.coz(_adres)!, enFazlaLog: 3);
      await k.baslat();
      b.gelsin({'tip': 'hos_geldin', 'rol': 'admin'});
    });

    test('admin_durum günlüğü ve yasakları doldurur', () {
      b.gelsin(_durum(yasaklar: [_yasak('1.2.3.4', deneme: 7)], loglar: [_log('warn', 'x')]));
      expect(k.bagli, isTrue);
      expect(k.yasaklar.single.ip, '1.2.3.4');
      expect(k.yasaklar.single.deneme, 7);
      expect(k.yasaklar.single.otomatik, isTrue);
      expect(k.loglar.single.seviye, LogSeviyesi.uyari);
      expect(k.hataliDenemeSiniri, 5);
    });

    test('canlı log eklenir, en fazla enFazlaLog tutulur', () {
      for (var i = 1; i <= 5; i++) {
        b.gelsin(_log('info', 'satır $i'));
      }
      expect([for (final l in k.loglar) l.mesaj], ['satır 3', 'satır 4', 'satır 5']);
    });

    test('admin_yasaklar listeyi değiştirir', () {
      b.gelsin(_durum(yasaklar: [_yasak('1.2.3.4')]));
      b.gelsin({'tip': 'admin_yasaklar', 'yasaklar': <Object>[]});
      expect(k.yasaklar, isEmpty);
    });

    test('yasakla / yasagiKaldir / yenile köprüye doğru mesajı yollar', () {
      k.yasakla(' 10.0.0.9 ');
      k.yasagiKaldir('1.2.3.4');
      k.yenile();
      expect(b.giden.map((m) => m['tip']), ['yasakla', 'yasak_kaldir', 'admin_durum_iste']);
      expect(b.giden[0]['ip'], '10.0.0.9');
      expect(b.giden[1]['ip'], '1.2.3.4');
    });

    test('köprüden gelen hata uyarı olur, sonraki güncelleme siler', () {
      b.gelsin({'tip': 'hata', 'kod': 'gecersiz_ip', 'mesaj': 'geçersiz IP: abc'});
      expect(k.uyari, 'geçersiz IP: abc');
      b.gelsin({'tip': 'admin_yasaklar', 'yasaklar': <Object>[]});
      expect(k.uyari, isNull);
    });

    test('admin_durum kullanıcıları ve ortak token modunu doldurur', () {
      b.gelsin(_durum(kullanicilar: [_kisi('a1', 'Ali', 'operator'), _kisi('b2', 'Veli', 'izleyici', iptal: true)], mod: 'kapali'));
      expect([for (final u in k.kullanicilar) (u.ad, u.rol, u.iptal)], [
        ('Ali', KullaniciRolu.operator, false),
        ('Veli', KullaniciRolu.izleyici, true),
      ]);
      expect(k.ortakTokenModu, 'kapali');
    });

    test('admin_kullanicilar listeyi, kullanici_adresi verilen adresi günceller', () {
      b.gelsin({'tip': 'admin_kullanicilar', 'kullanicilar': [_kisi('a1', 'Ali', 'yonetici')]});
      expect(k.kullanicilar.single.rol, KullaniciRolu.yonetici);
      b.gelsin(_adresMesaji('a1', 'Ali', 'yonetici'));
      expect(k.verilenAdres!.token, 'TOKEN-a1');
      expect(k.verilenAdres!.adres, contains('&token=TOKEN-a1'));
      k.adresiTemizle();
      expect(k.verilenAdres, isNull);
    });

    test('kullanıcı komutları köprüye doğru mesajı yollar', () {
      k.kullaniciEkle('  Ali  ', KullaniciRolu.izleyici);
      k.rolDegistir('a1', KullaniciRolu.yonetici);
      k.tokenIptal('a1');
      k.tokenYenile('a1');
      k.adresIste('a1');
      expect(b.giden, [
        {'tip': 'kullanici_ekle', 'ad': 'Ali', 'rol': 'izleyici'},
        {'tip': 'kullanici_rol', 'id': 'a1', 'rol': 'yonetici'},
        {'tip': 'kullanici_iptal', 'id': 'a1'},
        {'tip': 'token_yenile', 'id': 'a1'},
        {'tip': 'kullanici_adresi_iste', 'id': 'a1'},
      ]);
    });

    test('bilinmeyen rol ve bozuk kullanıcı kayıtları atlanır; eksik alanlı adres yok sayılır', () {
      b.gelsin(_durum(kullanicilar: [_kisi('a1', 'Ali', 'root'), {'id': 5}, _kisi('b2', 'Veli', 'operator')]));
      expect(k.kullanicilar.single.ad, 'Veli');
      b.gelsin({'tip': 'kullanici_adresi', 'id': 'x', 'ad': 'X', 'rol': 'operator'});
      expect(k.verilenAdres, isNull);
    });

    test('bozuk kayıtlar atlanır', () {
      b.gelsin({'tip': 'admin_durum', 'yasaklar': [1, {'ip': 5}, _yasak('9.9.9.9')], 'loglar': ['x', {}]});
      expect(k.yasaklar.single.ip, '9.9.9.9');
      expect(k.loglar, isEmpty);
    });
  });

  group('AdminEkrani', () {
    late SahteBaglanti b;
    String? kullanilanAnahtar;

    setUp(() {
      SharedPreferences.setMockInitialValues({});
      b = SahteBaglanti();
      kullanilanAnahtar = null;
    });

    Future<void> ac(WidgetTester t, {String adres = _adres}) async {
      await t.pumpWidget(MaterialApp(
        home: AdminEkrani(
          adres: adres,
          baglantiUretici: (anahtar) {
            kullanilanAnahtar = anahtar;
            return b;
          },
        ),
      ));
      await t.pumpAndSettle();
    }

    testWidgets('boş anahtar: kişisel token (yönetici rolü) modu; başarılı girişte mod saklanır', (t) async {
      await ac(t);
      expect(find.byKey(const Key('adminAnahtari')), findsOneWidget);
      expect(kullanilanAnahtar, isNull); // giriş yapılmadan bağlanılmaz
      await t.tap(find.byKey(const Key('adminGiris')));
      await t.pump();
      expect(kullanilanAnahtar, '');
      b.gelsin({'tip': 'hos_geldin', 'rol': 'admin'});
      b.gelsin(_durum());
      await t.pumpAndSettle();
      final p = await SharedPreferences.getInstance();
      expect(p.getBool(adminKullaniciModuKaydi), isTrue);
      expect(p.getString(adminAnahtariKaydi), isNull);
    });

    testWidgets('kullanıcı modu kayıtlıysa açılışta otomatik bağlanır', (t) async {
      SharedPreferences.setMockInitialValues({adminKullaniciModuKaydi: true});
      await ac(t);
      expect(kullanilanAnahtar, '');
    });

    testWidgets('yönetici yetkisi olmayan token: giriş formuna hata ile dönülür', (t) async {
      await ac(t);
      await t.tap(find.byKey(const Key('adminGiris')));
      await t.pump();
      b.sonHata = 'yönetici yetkisi (token) yanlış';
      b.koptu();
      await t.pumpAndSettle();
      expect(find.text('yönetici yetkisi (token) yanlış'), findsOneWidget);
      expect((await SharedPreferences.getInstance()).getBool(adminKullaniciModuKaydi), isNull);
    });

    testWidgets('doğru anahtar: bağlanır, anahtar saklanır, günlük ve yasaklar görünür', (t) async {
      await ac(t);
      await t.enterText(find.byKey(const Key('adminAnahtari')), 'GIZLI');
      await t.tap(find.byKey(const Key('adminGiris')));
      await t.pump();
      expect(kullanilanAnahtar, 'GIZLI');
      b.gelsin({'tip': 'hos_geldin', 'rol': 'admin'});
      b.gelsin(_durum(
        yasaklar: [_yasak('1.2.3.4', deneme: 3), _yasak('5.6.7.8', otomatik: false)],
        loglar: [_log('info', 'bilgi satırı'), _log('warn', '1.2.3.4:5555: yanlış token')],
      ));
      await t.pumpAndSettle();
      expect((await SharedPreferences.getInstance()).getString(adminAnahtariKaydi), 'GIZLI');
      expect(find.textContaining('bilgi satırı', findRichText: true), findsOneWidget);
      expect(find.text('Yasaklar (2)'), findsOneWidget);

      await t.tap(find.byKey(const Key('yalnizcaUyari')));
      await t.pump();
      expect(find.textContaining('bilgi satırı', findRichText: true), findsNothing);
      expect(find.textContaining('yanlış token', findRichText: true), findsOneWidget);

      await t.tap(find.text('Yasaklar (2)'));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('yasak_1.2.3.4')), findsOneWidget);
      await t.tap(find.byKey(const Key('kaldir_1.2.3.4')));
      expect(b.giden.last, {'tip': 'yasak_kaldir', 'ip': '1.2.3.4'});
    });

    testWidgets('elle yasaklama onay ister', (t) async {
      await ac(t);
      await t.enterText(find.byKey(const Key('adminAnahtari')), 'GIZLI');
      await t.tap(find.byKey(const Key('adminGiris')));
      await t.pump();
      b.gelsin({'tip': 'hos_geldin', 'rol': 'admin'});
      b.gelsin(_durum());
      await t.pumpAndSettle();
      await t.tap(find.text('Yasaklar (0)'));
      await t.pumpAndSettle();
      await t.enterText(find.byKey(const Key('yasakIp')), '10.0.0.9');
      await t.tap(find.byKey(const Key('yasakla')));
      await t.pumpAndSettle();
      expect(b.giden.where((m) => m['tip'] == 'yasakla'), isEmpty); // onaydan önce gitmez
      await t.tap(find.byKey(const Key('yasakOnay')));
      await t.pumpAndSettle();
      expect(b.giden.last, {'tip': 'yasakla', 'ip': '10.0.0.9'});
    });

    testWidgets('yanlış anahtar: giriş formuna hata ile dönülür, anahtar saklanmaz', (t) async {
      await ac(t);
      await t.enterText(find.byKey(const Key('adminAnahtari')), 'YANLIS');
      await t.tap(find.byKey(const Key('adminGiris')));
      await t.pump();
      b.sonHata = 'yönetici anahtarı yanlış';
      b.koptu();
      await t.pumpAndSettle();
      expect(find.text('yönetici anahtarı yanlış'), findsOneWidget);
      expect(find.byKey(const Key('adminAnahtari')), findsOneWidget);
      expect((await SharedPreferences.getInstance()).getString(adminAnahtariKaydi), isNull);
    });

    testWidgets('kayıtlı anahtar varsa doğrudan bağlanır; çıkış anahtarı unutur', (t) async {
      SharedPreferences.setMockInitialValues({adminAnahtariKaydi: 'KAYITLI'});
      await ac(t);
      expect(kullanilanAnahtar, 'KAYITLI');
      b.gelsin({'tip': 'hos_geldin', 'rol': 'admin'});
      b.gelsin(_durum());
      await t.pumpAndSettle();
      await t.tap(find.byIcon(Icons.logout));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('adminAnahtari')), findsOneWidget);
      expect((await SharedPreferences.getInstance()).getString(adminAnahtariKaydi), isNull);
    });

    Future<void> girisYap(WidgetTester t, {List<Map<String, Object?>> kullanicilar = const [], String mod = 'izleyici'}) async {
      await ac(t);
      await t.enterText(find.byKey(const Key('adminAnahtari')), 'GIZLI');
      await t.tap(find.byKey(const Key('adminGiris')));
      await t.pump();
      b.gelsin({'tip': 'hos_geldin', 'rol': 'admin'});
      b.gelsin(_durum(kullanicilar: kullanicilar, mod: mod));
      await t.pumpAndSettle();
      await t.tap(find.textContaining('Kullanıcılar ('));
      await t.pumpAndSettle();
    }

    testWidgets('kullanıcılar sekmesi: liste, roller, iptal işareti ve ortak token modu görünür', (t) async {
      await girisYap(t, kullanicilar: [_kisi('a1', 'Ali', 'operator'), _kisi('b2', 'Veli', 'izleyici', iptal: true)]);
      expect(find.text('Kullanıcılar (2)'), findsOneWidget);
      expect(find.text('Ali'), findsOneWidget);
      expect(find.text('Operatör'), findsOneWidget);
      expect(find.text('İzleyici · erişim iptal edildi'), findsOneWidget);
      expect(find.textContaining('yalnızca izleyici'), findsOneWidget);
    });

    testWidgets('kullanıcı ekle: ad ve rol seçilir, boş ad gönderilmez', (t) async {
      await girisYap(t);
      await t.tap(find.byKey(const Key('kullaniciEkle')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const Key('kullaniciEkleOnay')));
      await t.pumpAndSettle();
      expect(b.giden.where((m) => m['tip'] == 'kullanici_ekle'), isEmpty);
      await t.enterText(find.byKey(const Key('kullaniciAd')), 'Ayşe');
      await t.tap(find.byKey(const Key('kullaniciRol')));
      await t.pumpAndSettle();
      await t.tap(find.text('İzleyici').last);
      await t.pumpAndSettle();
      await t.tap(find.byKey(const Key('kullaniciEkleOnay')));
      await t.pumpAndSettle();
      expect(b.giden.last, {'tip': 'kullanici_ekle', 'ad': 'Ayşe', 'rol': 'izleyici'});
    });

    testWidgets('köprü kişisel adresi verince diyalog açılır ve kopyalanır', (t) async {
      String? panoya;
      t.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') panoya = (call.arguments as Map)['text'] as String;
        return null;
      });
      addTearDown(() => t.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
      await girisYap(t);
      b.gelsin(_adresMesaji('a1', 'Ali', 'operator'));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('adresDialogu')), findsOneWidget);
      expect(find.textContaining('&token=TOKEN-a1'), findsOneWidget);
      expect(find.textContaining('qr_olustur.py --kullanici "Ali"'), findsOneWidget);
      await t.tap(find.byKey(const Key('adresKopyala')));
      expect(panoya, endsWith('&token=TOKEN-a1'));
      await t.tap(find.text('Kapat'));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('adresDialogu')), findsNothing);
    });

    testWidgets('kullanıcı menüsü: adres iste; iptal, yenile ve rol değişikliği onay ister', (t) async {
      await girisYap(t, kullanicilar: [_kisi('a1', 'Ali', 'operator')]);
      Future<void> sec(String metin) async {
        await t.tap(find.byKey(const Key('menu_a1')));
        await t.pumpAndSettle();
        await t.tap(find.text(metin));
        await t.pumpAndSettle();
      }

      await sec('Kişisel adresi göster');
      expect(b.giden.last, {'tip': 'kullanici_adresi_iste', 'id': 'a1'});

      for (final (menu, tip, ek) in [
        ('Token\'ı iptal et', 'kullanici_iptal', <String, Object?>{}),
        ('Token\'ı yenile', 'token_yenile', <String, Object?>{}),
        ('Rol: Yönetici yap', 'kullanici_rol', <String, Object?>{'rol': 'yonetici'}),
      ]) {
        final once = b.giden.length;
        await sec(menu);
        expect(b.giden.length, once, reason: '$menu onaydan önce gitmemeli');
        await t.tap(find.text('Vazgeç'));
        await t.pumpAndSettle();
        expect(b.giden.length, once, reason: '$menu vazgeçilince gitmemeli');
        await sec(menu);
        await t.tap(find.byKey(const Key('onayEvet')));
        await t.pumpAndSettle();
        expect(b.giden.last, {'tip': tip, 'id': 'a1', ...ek});
      }
    });

    testWidgets('iptal edilmiş kullanıcıda adres/iptal yok, yenile var', (t) async {
      await girisYap(t, kullanicilar: [_kisi('b2', 'Veli', 'izleyici', iptal: true)]);
      await t.tap(find.byKey(const Key('menu_b2')));
      await t.pumpAndSettle();
      expect(find.text('Kişisel adresi göster'), findsNothing);
      expect(find.text('Token\'ı iptal et'), findsNothing);
      expect(find.text('Token\'ı yenile'), findsOneWidget);
    });

    testWidgets('sunucu adresi yoksa anlaşılır hata verir', (t) async {
      await ac(t, adres: '');
      await t.enterText(find.byKey(const Key('adminAnahtari')), 'X');
      await t.tap(find.byKey(const Key('adminGiris')));
      await t.pump();
      expect(find.textContaining('sunucu adresini girin'), findsOneWidget);
      expect(kullanilanAnahtar, isNull);
    });
  });

  test('TelsizIstemcisi: merhabaEk rol ve admin_token alanlarını merhaba mesajına koyar', () async {
    final gelen = <Map<String, dynamic>>[];
    final http = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    http.listen((istek) async {
      final ws = await WebSocketTransformer.upgrade(istek);
      ws.listen((veri) {
        final m = jsonDecode(veri as String) as Map<String, dynamic>;
        gelen.add(m);
        if (m['tip'] == 'merhaba') ws.add(jsonEncode({'tip': 'hos_geldin', 'rol': m['rol']}));
      });
    });
    final i = TelsizIstemcisi(cihazAdi: 'test', merhabaEk: {'rol': 'admin', 'admin_token': 'A'});
    await i.baglan(BaglantiAdresi.coz('ws://127.0.0.1:${http.port}/telsiz?token=T')!, izleyici: false);
    final son = DateTime.now().add(const Duration(seconds: 5));
    while (gelen.isEmpty && DateTime.now().isBefore(son)) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    expect(gelen.first, {'tip': 'merhaba', 'surum': 1, 'token': 'T', 'rol': 'admin', 'admin_token': 'A', 'cihaz': 'test'});
    await i.kopar();
    await http.close(force: true);
  });
}
