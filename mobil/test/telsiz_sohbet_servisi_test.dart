import 'dart:async';
import 'dart:typed_data';

import 'package:drone_voice_control/sohbet/sohbet_modelleri.dart';
import 'package:drone_voice_control/sohbet/telsiz_sohbet_servisi.dart';
import 'package:flutter_test/flutter_test.dart';

import 'sahteler.dart';

const _adres = 'ws://192.168.1.5:8765/telsiz?token=T';

/// Bekleyen mikro görevleri boşalt (bağlantı -> hos_geldin -> gönderim zinciri).
Future<void> bosalt() async {
  for (var i = 0; i < 10; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

/// Servisi kur, sahte köprüye "hos_geldin" dedir.
Future<(TelsizSohbetServisi, SahteBaglanti)> kur({String adres = _adres}) async {
  final b = SahteBaglanti();
  return (TelsizSohbetServisi(() => adres, baglanti: b), b);
}

void main() {
  test('metin: komut + yürütme + tamamlandı; başka id yok sayılır', () async {
    final (s, b) = await kur();
    final olaylar = <SohbetOlayi>[];
    final bitti = Completer<void>();
    s.gonder(id: 'x', mesaj: 'kuzeye 50 metre git', kaynak: 'klavye').listen(olaylar.add, onDone: bitti.complete);
    await bosalt();
    b.gelsin({'tip': 'hos_geldin', 'rol': 'operator'});
    await bosalt();
    final giden = b.giden.last;
    expect(giden['tip'], 'metin');
    expect(giden['metin'], 'kuzeye 50 metre git');
    expect(giden['kaynak'], 'klavye');
    final id = giden['id'];
    b.gelsin({'tip': 'komut', 'id': id, 'aciklama': 'kuzeye 50 m git'});
    b.gelsin({'tip': 'geri_bildirim', 'id': 999, 'durum': 'yurutuyor', 'mesaj': 'başkasının'});
    b.gelsin({'tip': 'geri_bildirim', 'id': id, 'durum': 'yurutuyor', 'mesaj': 'kuzey yönünde 50.0 m ilerleniyor.'});
    b.gelsin({'tip': 'geri_bildirim', 'id': id, 'durum': 'tamamlandi', 'mesaj': ''});
    await bitti.future;
    expect([for (final o in olaylar) o.runtimeType], [AdimOlayi, AdimOlayi, BittiOlayi]);
    expect((olaylar[0] as AdimOlayi).metin, 'Anlaşıldı: kuzeye 50 m git');
    expect((olaylar[1] as AdimOlayi).metin, 'kuzey yönünde 50.0 m ilerleniyor.');
  });

  test('anlaşılmadı ve reddedildi hata olarak biter', () async {
    final (s, b) = await kur();
    final birinci = <SohbetOlayi>[];
    final f1 = Completer<void>();
    s.gonder(id: 'a', mesaj: 'bugün hava nasıl', kaynak: 'klavye').listen(birinci.add, onDone: f1.complete);
    await bosalt();
    b.gelsin({'tip': 'hos_geldin', 'rol': 'operator'});
    await bosalt();
    b.gelsin({'tip': 'anlasilmadi', 'id': b.giden.last['id'], 'sebep': "Anlaşılamadı: 'bugün hava nasıl'"});
    await f1.future;
    expect((birinci.single as HataOlayi).mesaj, "Anlaşılamadı: 'bugün hava nasıl'");

    final ikinci = <SohbetOlayi>[];
    final f2 = Completer<void>();
    s.gonder(id: 'b', mesaj: 'kuzeye 80 metre git', kaynak: 'ses').listen(ikinci.add, onDone: f2.complete);
    await bosalt(); // zaten bağlı: hemen gönderir
    final id = b.giden.last['id'];
    b.gelsin({'tip': 'komut', 'id': id, 'aciklama': 'kuzeye 80 m git'});
    b.gelsin({'tip': 'geri_bildirim', 'id': id, 'durum': 'reddedildi', 'mesaj': 'Tek adımda maksimum 50 m'});
    await f2.future;
    expect((ikinci.last as HataOlayi).mesaj, 'Tek adımda maksimum 50 m');
  });

  test('bağlantı koparsa tur hata ile biter', () async {
    final (s, b) = await kur();
    final olaylar = <SohbetOlayi>[];
    final bitti = Completer<void>();
    s.gonder(id: 'x', mesaj: 'kalk', kaynak: 'klavye').listen(olaylar.add, onDone: bitti.complete);
    await bosalt();
    b.gelsin({'tip': 'hos_geldin', 'rol': 'operator'});
    await bosalt();
    b.koptu();
    await bitti.future;
    expect((olaylar.single as HataOlayi).mesaj, contains('koptu'));
  });

  test('geçersiz adres', () async {
    final (s, _) = await kur(adres: 'http://yanlis');
    final olaylar = await s.gonder(id: 'x', mesaj: 'kalk', kaynak: 'klavye').toList();
    expect((olaylar.single as HataOlayi).mesaj, startsWith('Geçersiz sunucu adresi'));
  });

  test('ses yazıya çevrilir: yalnizca_stt, 20 ms parçalar, komut çalışmaz', () async {
    final (s, b) = await kur();
    final pcm = Uint8List(16000 * 2); // 1 sn
    final sonuc = s.sesiYaziyaCevir(pcm);
    await bosalt();
    b.gelsin({'tip': 'hos_geldin', 'rol': 'operator'});
    await bosalt();
    expect(b.tipler, ['ptt_basla', 'ptt_bitti']);
    expect(b.giden.first['yalnizca_stt'], true);
    expect(b.ses, hasLength(50));
    expect(b.giden.last['parca_sayisi'], 50);
    b.gelsin({'tip': 'duyuldu', 'id': b.giden.first['id'], 'metin': ' kuzeye 50 metre git '});
    expect(await sonuc, 'kuzeye 50 metre git');
    expect(b.tipler, isNot(contains('metin')));
  });

  test('ses anlaşılamadıysa null', () async {
    final (s, b) = await kur();
    final sonuc = s.sesiYaziyaCevir(Uint8List(16000));
    await bosalt();
    b.gelsin({'tip': 'hos_geldin', 'rol': 'operator'});
    await bosalt();
    b.gelsin({'tip': 'anlasilmadi', 'id': b.giden.first['id'], 'sebep': 'ses anlaşılamadı'});
    expect(await sonuc, isNull);
  });

  test('ACİL DUR: onay gelirse başarılı, hata gelirse istisna', () async {
    final (s, b) = await kur();
    final basarili = s.acilDur();
    await bosalt();
    b.gelsin({'tip': 'hos_geldin', 'rol': 'operator'});
    await bosalt();
    expect(b.tipler.last, 'acil_dur');
    b.gelsin({'tip': 'geri_bildirim', 'acil': true, 'durum': 'acil_dur', 'mesaj': 'Drone sabitlendi.'});
    await basarili;

    final basarisiz = s.acilDur();
    await bosalt();
    b.gelsin({'tip': 'geri_bildirim', 'acil': true, 'durum': 'hata', 'mesaj': 'onay gelmedi'});
    await expectLater(basarisiz, throwsA(isA<StateError>()));
  });
}
