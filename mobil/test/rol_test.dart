import 'dart:async';

import 'package:drone_voice_control/admin/admin_modelleri.dart';
import 'package:drone_voice_control/sohbet/oturum_bilgisi.dart';
import 'package:drone_voice_control/sohbet/sohbet_ekrani.dart';
import 'package:drone_voice_control/sohbet/sohbet_kontrolcusu.dart';
import 'package:drone_voice_control/sohbet/sohbet_modelleri.dart';
import 'package:drone_voice_control/sohbet/sohbet_servisi.dart';
import 'package:drone_voice_control/sohbet/telsiz_sohbet_servisi.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sahteler.dart';

Map<String, dynamic> _hosGeldin(String rol, {String? kullanici, String? yetki}) => {
  'tip': 'hos_geldin',
  'rol': rol,
  'operator': rol == 'operator',
  if (kullanici != null) 'kullanici': kullanici,
  if (yetki != null) 'yetki': yetki,
};

OturumBilgisi _op(String ad, {KullaniciRolu yetki = KullaniciRolu.operator}) =>
    OturumBilgisi(kullanici: ad, yetki: yetki, operator: true);
OturumBilgisi _izl(String ad, {KullaniciRolu yetki = KullaniciRolu.izleyici}) =>
    OturumBilgisi(kullanici: ad, yetki: yetki, operator: false);

/// Rolü elle değiştirilebilen servis (köprü oturumu kapatıp yeniden bağlanınca olanı taklit eder).
class RolServisi implements SohbetServisi, AcilDurdurabilir, OturumBilgisiVeren {
  RolServisi([OturumBilgisi? ilk]) : _oturum = ValueNotifier(ilk);

  final ValueNotifier<OturumBilgisi?> _oturum;
  final _erisim = ValueNotifier<String?>(null);
  int acilDurSayisi = 0, acmaSayisi = 0;
  final List<String> istekler = [];

  @override
  ValueListenable<OturumBilgisi?> get oturum => _oturum;
  @override
  ValueListenable<String?> get erisimHatasi => _erisim;
  set rol(OturumBilgisi? o) => _oturum.value = o;
  set erisim(String? m) => _erisim.value = m;

  @override
  Future<void> oturumuAc() async => acmaSayisi++;
  @override
  Future<void> acilDur() async => acilDurSayisi++;
  @override
  Future<String?> sesiYaziyaCevir(Uint8List pcm16) async => 'x';
  @override
  Stream<SohbetOlayi> gonder({required String id, required String mesaj, required String kaynak}) {
    istekler.add(mesaj);
    return StreamController<SohbetOlayi>().stream;
  }
}

SohbetKontrolcusu _kur(RolServisi s, {SahteTanima? t}) =>
    SohbetKontrolcusu(servis: s, tanima: t ?? SahteTanima(), internetKontrolu: () async => true);

Future<void> _bosalt() async {
  for (var i = 0; i < 10; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('TelsizSohbetServisi: oturum bilgisi', () {
    late SahteBaglanti b;
    late TelsizSohbetServisi s;

    setUp(() {
      b = SahteBaglanti();
      s = TelsizSohbetServisi(() => 'ws://192.168.1.5:8765/telsiz?token=T', baglanti: b);
    });

    Future<void> baglan(Map<String, dynamic> hosGeldin) async {
      final acildi = s.oturumuAc();
      await _bosalt();
      b.gelsin(hosGeldin);
      await acildi;
    }

    test('hos_geldin: ad, token rolü ve oturum yetkisi okunur', () async {
      expect(s.oturum.value, isNull);
      await baglan(_hosGeldin('operator', kullanici: ' Ali ', yetki: 'operator'));
      final o = s.oturum.value!;
      expect((o.kullanici, o.yetki, o.operator, o.bagli), ('Ali', KullaniciRolu.operator, true, true));
      expect(o.rozet, KullaniciRolu.operator);
      expect(o.komutKapaliNedeni, isNull);
    });

    test('izleyici token: operatör istese de izleyici; neden izleyici metni', () async {
      await baglan(_hosGeldin('izleyici', kullanici: 'Veli', yetki: 'izleyici'));
      final o = s.oturum.value!;
      expect(o.operator, isFalse);
      expect(o.rozet, KullaniciRolu.izleyici);
      expect(o.komutKapaliNedeni, contains('İzleyici olarak bağlısınız'));
      expect(o.komutKapaliNedeni, contains('ACİL DUR'));
    });

    test('operatör yetkili ama yuva dolu: rozet yetkiyi, neden doluluğu söyler', () async {
      await baglan(_hosGeldin('izleyici', kullanici: 'Ali', yetki: 'yonetici'));
      final o = s.oturum.value!;
      expect(o.rozet, KullaniciRolu.yonetici);
      expect(o.komutKapaliNedeni, contains('Operatör yuvası dolu'));
    });

    test('eski köprü (yeni alanlar yok): ad boş, rozet oturum rolünden', () async {
      await baglan(_hosGeldin('operator'));
      final o = s.oturum.value!;
      expect((o.kullanici, o.yetki), ('', null));
      expect(o.rozet, KullaniciRolu.operator);
    });

    test('rol değişimi: köprü oturumu kapatır, yeniden bağlanınca rozet güncellenir', () async {
      await baglan(_hosGeldin('operator', kullanici: 'Ali', yetki: 'operator'));
      final gorulen = <OturumBilgisi?>[];
      s.oturum.addListener(() => gorulen.add(s.oturum.value));

      b.koptu(); // köprü oturumu kapattı
      expect(s.oturum.value!.bagli, isFalse, reason: 'bağlantı yokken son bilinen rol soluk gösterilir');
      expect(s.oturum.value!.rozet, KullaniciRolu.operator);

      b.gelsin(_hosGeldin('izleyici', kullanici: 'Ali', yetki: 'izleyici')); // yeniden bağlandı, rol düştü
      final o = s.oturum.value!;
      expect((o.bagli, o.operator, o.rozet), (true, false, KullaniciRolu.izleyici));
      expect(gorulen.length, 2);
    });

    test('yetkisiz hata: rol silinir, neden saklanır; yeniden bağlanınca temizlenir', () async {
      await baglan(_hosGeldin('operator', kullanici: 'Ali', yetki: 'operator'));
      b.gelsin({'tip': 'hata', 'kod': 'yetkisiz', 'mesaj': 'bu kullanıcının erişimi iptal edildi'});
      expect(s.oturum.value, isNull);
      expect(s.erisimHatasi.value, contains('iptal edildi'));
      b.gelsin(_hosGeldin('operator', kullanici: 'Ali', yetki: 'operator'));
      expect(s.erisimHatasi.value, isNull);
      expect(s.oturum.value, isNotNull);
    });

    test('oturumuAc: adres geçersizse hata fırlatmaz', () async {
      final bos = TelsizSohbetServisi(() => '', baglanti: SahteBaglanti());
      await bos.oturumuAc();
      expect(bos.oturum.value, isNull);
    });
  });

  group('SohbetKontrolcusu: izleyici kısıtları', () {
    test('izleyici: gönder ve mikrofon çalışmaz, neden uyarıda; ACİL DUR çalışır', () async {
      final s = RolServisi(_izl('Veli'));
      final t = SahteTanima();
      final k = _kur(s, t: t);
      expect(k.komutVerebilir, isFalse);
      k.metin.text = '10 metre yüksel';

      await k.gonder();
      expect(s.istekler, isEmpty);
      expect(k.uyari, contains('İzleyici olarak bağlısınız'));
      expect(k.mesajlar, isEmpty);

      k.uyari = null;
      await k.mikrofonDegistir();
      expect(t.dinliyor, isFalse);
      expect(k.dinliyor, isFalse);
      expect(k.uyari, isNotNull);

      await k.acilDur();
      expect(s.acilDurSayisi, 1);
      expect(k.uyari, contains('ACİL DUR: drone durduruldu'));
    });

    test('rol bilinmiyorsa (henüz bağlanmadı) kısıtlanmaz', () async {
      final s = RolServisi();
      final k = _kur(s);
      expect(k.komutVerebilir, isTrue);
      k.metin.text = 'kalk';
      await k.gonder();
      expect(s.istekler, ['kalk']);
    });

    test('dinleme sürerken rol izleyiciye düşerse kayıt bırakılır; operatöre dönünce açılır', () async {
      final s = RolServisi(_op('Ali'));
      final t = SahteTanima();
      final k = _kur(s, t: t);
      await k.mikrofonDegistir();
      expect(k.dinliyor, isTrue);

      s.rol = _izl('Ali');
      await _bosalt();
      expect(k.dinliyor, isFalse);
      expect(t.dinliyor, isFalse);
      expect(k.komutVerebilir, isFalse);

      s.rol = _op('Ali');
      expect(k.komutVerebilir, isTrue);
      await k.mikrofonDegistir();
      expect(k.dinliyor, isTrue);
    });

    test('erişim reddedildi: komut kapalı, neden hatayı içerir', () {
      final s = RolServisi();
      final k = _kur(s);
      s.erisim = 'bu adres yasaklandı';
      expect(k.komutVerebilir, isFalse);
      expect(k.komutKapaliNedeni, 'Erişim reddedildi: bu adres yasaklandı');
    });

    test('servis oturum bilgisi vermiyorsa (HTTP) kısıtlama yok', () {
      final k = SohbetKontrolcusu(servis: _SadeServis(), tanima: SahteTanima(), internetKontrolu: () async => true);
      expect(k.oturum, isNull);
      expect(k.komutVerebilir, isTrue);
      expect(k.komutKapaliNedeni, isNull);
    });
  });

  group('SohbetEkrani: rozet ve kısıtlar', () {
    Future<(RolServisi, SohbetKontrolcusu)> ac(WidgetTester t, OturumBilgisi? ilk) async {
      final s = RolServisi(ilk);
      final k = _kur(s);
      await t.pumpWidget(MaterialApp(theme: sohbetTemasi(), home: SohbetEkrani(kontrolcu: k)));
      await t.pump();
      return (s, k);
    }

    IconButton dugme(WidgetTester t, String anahtar) => t.widget<IconButton>(find.byKey(Key(anahtar)));

    testWidgets('açılışta bağlantı kurulur; operatör: ad + Operatör rozeti, kısıt yok', (t) async {
      final (s, _) = await ac(t, _op('Ali'));
      expect(s.acmaSayisi, 1);
      expect(find.byKey(const Key('kullaniciAdi')), findsOneWidget);
      expect(find.text('Ali'), findsOneWidget);
      expect(find.descendant(of: find.byKey(const Key('rolRozeti')), matching: find.text('Operatör')), findsOneWidget);
      expect(find.byKey(const Key('komutKapali')), findsNothing);
      expect(dugme(t, 'mikrofon').onPressed, isNotNull);
    });

    testWidgets('rol henüz bilinmiyorsa rozet yok', (t) async {
      await ac(t, null);
      expect(find.byKey(const Key('rolRozeti')), findsNothing);
      expect(find.text('DroneVoice'), findsOneWidget);
    });

    testWidgets('izleyici: mikrofon, yazma ve gönder kapalı; neden yazılı; ACİL DUR açık', (t) async {
      final (s, k) = await ac(t, _izl('Veli'));
      expect(find.descendant(of: find.byKey(const Key('rolRozeti')), matching: find.text('İzleyici')), findsOneWidget);
      expect(find.byKey(const Key('komutKapali')), findsOneWidget);
      expect(find.textContaining('İzleyici olarak bağlısınız'), findsOneWidget);
      expect(find.textContaining('Yalnızca ACİL DUR açık'), findsOneWidget);

      expect(dugme(t, 'mikrofon').onPressed, isNull);
      expect(dugme(t, 'mikrofon').tooltip, 'Komut verme yetkiniz yok');
      expect(t.widget<TextField>(find.byKey(const Key('metinAlani'))).enabled, isFalse);
      expect(find.text('Komut gönderemezsiniz'), findsOneWidget);
      k.metin.text = 'kalk'; // metin olsa bile gönder kapalı
      await t.pump();
      expect(dugme(t, 'gonder').onPressed, isNull);

      final acil = t.widget<FilledButton>(find.byKey(const Key('acilDur')));
      expect(acil.onPressed, isNotNull);
      await t.tap(find.byKey(const Key('acilDur')));
      await t.pump();
      expect(s.acilDurSayisi, 1);
    });

    testWidgets('rol canlı değişir: izleyici → operatör → yönetici rozeti ve kısıtlar güncellenir', (t) async {
      final (s, _) = await ac(t, _izl('Ali'));
      expect(find.byKey(const Key('komutKapali')), findsOneWidget);

      s.rol = _op('Ali'); // yönetici rolü verdi, oturum yeniden bağlandı
      await t.pump();
      expect(find.descendant(of: find.byKey(const Key('rolRozeti')), matching: find.text('Operatör')), findsOneWidget);
      expect(find.byKey(const Key('komutKapali')), findsNothing);
      expect(dugme(t, 'mikrofon').onPressed, isNotNull);
      expect(t.widget<TextField>(find.byKey(const Key('metinAlani'))).enabled, isTrue);

      s.rol = _op('Ali', yetki: KullaniciRolu.yonetici);
      await t.pump();
      expect(find.descendant(of: find.byKey(const Key('rolRozeti')), matching: find.text('Yönetici')), findsOneWidget);
      expect(find.byKey(const Key('komutKapali')), findsNothing);
    });

    testWidgets('yönetici ama operatör yuvası dolu: rozet Yönetici, kısıt "yuva dolu" der', (t) async {
      await ac(t, _izl('Ali', yetki: KullaniciRolu.yonetici));
      expect(find.descendant(of: find.byKey(const Key('rolRozeti')), matching: find.text('Yönetici')), findsOneWidget);
      expect(find.textContaining('Operatör yuvası dolu'), findsOneWidget);
      expect(dugme(t, 'mikrofon').onPressed, isNull);
    });

    testWidgets('ortak token: "Ortak giriş" yazar', (t) async {
      await ac(t, _izl('', yetki: KullaniciRolu.izleyici));
      expect(find.text('Ortak giriş'), findsOneWidget);
    });

    testWidgets('erişim reddedildi: neden ve "Yeniden dene" görünür, denemeler servisi açar', (t) async {
      final (s, _) = await ac(t, null);
      s.erisim = 'bu kullanıcının erişimi iptal edildi; yöneticiden yeni QR isteyin';
      await t.pump();
      expect(find.textContaining('Erişim reddedildi: bu kullanıcının erişimi iptal edildi'), findsOneWidget);
      expect(dugme(t, 'mikrofon').onPressed, isNull);
      final once = s.acmaSayisi;
      await t.tap(find.byKey(const Key('yenidenBaglan')));
      await t.pump();
      expect(s.acmaSayisi, once + 1);
      s.erisim = null;
      await t.pump();
      expect(find.byKey(const Key('komutKapali')), findsNothing);
    });
  });
}

class _SadeServis implements SohbetServisi {
  @override
  Stream<SohbetOlayi> gonder({required String id, required String mesaj, required String kaynak}) =>
      const Stream.empty();
  @override
  Future<String?> sesiYaziyaCevir(Uint8List pcm16) async => null;
}
