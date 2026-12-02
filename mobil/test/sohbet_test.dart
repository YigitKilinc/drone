import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:drone_voice_control/sohbet/sohbet_ekrani.dart';
import 'package:drone_voice_control/sohbet/sohbet_kontrolcusu.dart';
import 'package:drone_voice_control/sohbet/sohbet_modelleri.dart';
import 'package:drone_voice_control/sohbet/sohbet_servisi.dart';

import 'sahteler.dart';

class SahteServis implements SohbetServisi {
  final List<Map<String, String>> istekler = [];
  late StreamController<SohbetOlayi> akis;
  String? sttSonucu = 'yer stt metni';
  int sttBayt = 0;

  @override
  Future<String?> sesiYaziyaCevir(Uint8List pcm16) async {
    sttBayt = pcm16.length;
    return sttSonucu;
  }

  @override
  Stream<SohbetOlayi> gonder({required String id, required String mesaj, required String kaynak}) {
    istekler.add({'mesaj': mesaj, 'kaynak': kaynak});
    akis = StreamController<SohbetOlayi>();
    return akis.stream;
  }
}

SohbetKontrolcusu kur(
  SahteServis s, {
  SahteTanima? t,
  bool internet = true,
  SahteMikrofon? m,
  SahteGeriBildirim? g,
}) => SohbetKontrolcusu(
  servis: s,
  tanima: t ?? SahteTanima(),
  mikrofon: m,
  geriBildirim: g,
  internetKontrolu: () async => internet,
);

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('mikrofon -> metin alanına yazar -> gönder -> adımlar sohbette akar', (tester) async {
    final s = SahteServis();
    final k = kur(s);
    await tester.pumpWidget(MaterialApp(theme: sohbetTemasi(), home: SohbetEkrani(kontrolcu: k)));
    await tester.pump();
    expect(find.text('Ne yapmamı istersin?'), findsOneWidget);
    expect(find.text('10 metre yüksel'), findsNothing);

    // Mikrofona bas: canlı metin soldaki alana yazılır
    await tester.tap(find.byKey(const Key('mikrofon')));
    await tester.pump();
    expect(k.dinliyor, isTrue);
    expect(find.text('20 metre'), findsOneWidget, reason: 'ara sonuç alanda');

    // Tekrar bas: bitir, son metin alanda; gönderilmedi
    await tester.tap(find.byKey(const Key('mikrofon')));
    await tester.pump();
    expect(k.dinliyor, isFalse);
    expect(find.text('20 metre yüksel'), findsOneWidget);
    expect(s.istekler, isEmpty);

    // Gönder
    await tester.tap(find.byKey(const Key('gonder')));
    await tester.pump();
    expect(s.istekler.single, {'mesaj': '20 metre yüksel', 'kaynak': 'ses'});
    expect(k.metin.text, isEmpty);
    expect(find.text('20 metre yüksel'), findsOneWidget, reason: 'kullanıcı baloncuğu');
    expect(find.byKey(const Key('yaziyor')), findsOneWidget);

    // Sunucudan adım adım cevap
    s.akis.add(const AdimOlayi('Motorlar çalışıyor'));
    s.akis.add(const AdimOlayi('')); // boş satır açıp token ile doldur
    s.akis.add(const ParcaOlayi('20 metreye '));
    s.akis.add(const ParcaOlayi('yükseliyorum'));
    await tester.pump();
    expect(find.text('Motorlar çalışıyor'), findsOneWidget);
    expect(find.text('20 metreye yükseliyorum'), findsOneWidget);

    s.akis.add(const BittiOlayi());
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('yaziyor')), findsNothing);
    expect(k.bekliyor, isFalse);
    await s.akis.close();
  });

  test('geçmiş kalıcı: yeni kontrolcü eski mesajları yükler', () async {
    final s = SahteServis();
    final k = kur(s);
    k.metin.text = '100 metre yüksel';
    await k.gonder();
    s.akis.add(const AdimOlayi('Yükseliyorum'));
    s.akis.add(const BittiOlayi());
    await pumpEventQueue();

    final k2 = kur(SahteServis());
    await k2.yukle();
    expect(k2.mesajlar.map((m) => m.metin), ['100 metre yüksel', 'Yükseliyorum']);
    expect(k2.mesajlar.last.durum, MesajDurumu.tamam);
  });

  test('hata olayı ve durdur', () async {
    final s = SahteServis();
    final k = kur(s);
    k.metin.text = 'a';
    await k.gonder();
    s.akis.add(const HataOlayi('sunucu yok'));
    await pumpEventQueue();
    expect(k.mesajlar.last.durum, MesajDurumu.hata);
    expect(k.mesajlar.last.metin, 'sunucu yok');

    k.metin.text = 'b';
    await k.gonder();
    expect(k.bekliyor, isTrue);
    await k.durdur();
    expect(k.bekliyor, isFalse);
    expect(k.mesajlar.last.durum, MesajDurumu.durduruldu);
  });

  test('internet yoksa cihaz üstü tanıma istenir', () async {
    final t = SahteTanima();
    final k = kur(SahteServis(), t: t, internet: false);
    await pumpEventQueue();
    expect(k.internetVar, isFalse);
    await k.mikrofonDegistir();
    expect(t.sonCevrimdisi, isTrue);
  });

  test('internet yoksa ses kaydı backend STT\'ye gider, metin alana yazılır', () async {
    final s = SahteServis();
    final m = SahteMikrofon();
    final t = SahteTanima();
    final k = kur(s, t: t, internet: false, m: m);
    await pumpEventQueue();
    await k.mikrofonDegistir();
    expect(k.dinliyor, isTrue);
    expect(m.acik, isTrue);
    expect(t.dinliyor, isFalse, reason: 'telefon STT kullanılmaz');
    m.besle(1000);
    await k.mikrofonDegistir();
    expect(k.metin.text, 'yer stt metni');
    expect(s.sttBayt, 32000, reason: '1 sn = 16000 örnek x 2 bayt');
    expect(m.acik, isFalse);
    expect(k.yaziyaCevriliyor, isFalse);
  });

  test('internet varsa telefon STT kullanılır (mikrofon açılmaz)', () async {
    final m = SahteMikrofon();
    final k = kur(SahteServis(), internet: true, m: m);
    await pumpEventQueue();
    await k.mikrofonDegistir();
    expect(m.acik, isFalse);
    await k.mikrofonDegistir();
    expect(k.metin.text, '20 metre yüksel');
  });

  test('cevap adımları sesli okunur; kapalıysa okunmaz', () async {
    final s = SahteServis();
    final g = SahteGeriBildirim();
    final k = kur(s, g: g);
    k.metin.text = 'x';
    await k.gonder();
    s.akis.add(const AdimOlayi('Kalkıyorum'));
    s.akis.add(const AdimOlayi('20 metreye çıkıyorum'));
    s.akis.add(const BittiOlayi());
    await pumpEventQueue();
    expect(g.soylenen, ['Kalkıyorum', '20 metreye çıkıyorum']);

    g.soylenen.clear();
    k.sesliYaniti(false);
    k.metin.text = 'y';
    await k.gonder();
    s.akis.add(const AdimOlayi('sessiz'));
    s.akis.add(const BittiOlayi());
    await pumpEventQueue();
    expect(g.soylenen, isEmpty);
  });
}
