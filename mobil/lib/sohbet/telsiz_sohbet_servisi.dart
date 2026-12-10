import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';

import '../baglanti/telsiz_istemcisi.dart';
import '../durum/modeller.dart';
import '../protokol/baglanti_adresi.dart';
import '../protokol/mesajlar.dart';
import 'oturum_bilgisi.dart';
import 'sohbet_modelleri.dart';
import 'sohbet_servisi.dart';

class TelsizSohbetServisi implements SohbetServisi, AcilDurdurabilir, OturumBilgisiVeren {
  TelsizSohbetServisi(
    this.adres, {
    TelsizBaglantisi? baglanti,
    this.baglantiSuresi = const Duration(seconds: 5),
    this.cevapSuresi = const Duration(seconds: 15),
    this.sttSuresi = const Duration(seconds: 30),
    this.acilSuresi = const Duration(seconds: 3),
  }) : baglanti = baglanti ?? TelsizIstemcisi() {
    _oturumAbonesi = this.baglanti.mesajlar.listen(_oturumMesaji);
    this.baglanti.durum.addListener(_durumDegisti);
  }

  final _oturum = ValueNotifier<OturumBilgisi?>(null);
  final _erisimHatasi = ValueNotifier<String?>(null);
  StreamSubscription<Map<String, dynamic>>? _oturumAbonesi;

  @override
  ValueListenable<OturumBilgisi?> get oturum => _oturum;
  @override
  ValueListenable<String?> get erisimHatasi => _erisimHatasi;

  /// Köprü oturumu kapatıp (rol değişti / iptal) bağlantı yeniden kurulunca da buradan güncellenir.
  void _oturumMesaji(Map<String, dynamic> m) {
    final bilgi = OturumBilgisi.hosGeldin(m);
    if (bilgi != null) {
      _erisimHatasi.value = null;
      _oturum.value = bilgi;
    } else if (m['tip'] == 'hata' && m['kod'] == 'yetkisiz') {
      _oturum.value = null;
      _erisimHatasi.value = _metin(m['mesaj'], 'yer istasyonu erişimi reddetti');
    }
  }

  void _durumDegisti() {
    final o = _oturum.value;
    if (o != null && o.bagli && baglanti.durum.value != BaglantiDurumu.bagli) _oturum.value = o.kopuk();
  }

  @override
  Future<void> oturumuAc() async {
    try {
      await _baglan();
    } catch (_) {
      // adres yok / köprü kapalı: ilk kullanımda zaten anlaşılır hata gösterilir
    }
  }

  final String Function() adres;
  final TelsizBaglantisi baglanti;

  final Duration baglantiSuresi;

  final Duration cevapSuresi;

  final Duration sttSuresi;

  final Duration acilSuresi;

  BaglantiAdresi? _adres;
  int _sonId = DateTime.now().millisecondsSinceEpoch % 1000000000;

  int _yeniId() => _sonId = (_sonId + 1) % 4000000000;

  bool get _bagli => baglanti.durum.value == BaglantiDurumu.bagli;

  static String _metin(Object? deger, String yedek) =>
      (deger is String && deger.trim().isNotEmpty) ? deger.trim() : yedek;

  static String _hataMetni(Object e) => switch (e) {
    StateError(:final message) => message,
    FormatException(:final message) => message,
    _ => '$e',
  };

  Future<void> _baglan() async {
    final a = BaglantiAdresi.coz(adres());
    if (a == null) {
      throw const FormatException('wss://IP:8765/telsiz?token=...&parmakizi=... biçiminde olmalı (sağ üst menü → Sunucu adresi)');
    }
    if (_bagli && a == _adres) return;
    final simdiki = baglanti.durum.value;
    if (a != _adres || simdiki == BaglantiDurumu.kopuk || simdiki == BaglantiDurumu.hata) {
      _adres = a;
      await baglanti.baglan(a, izleyici: false);
    }
    if (_bagli) return;
    if (baglanti.durum.value == BaglantiDurumu.hata) {
      throw StateError(baglanti.sonHata ?? 'yer istasyonuna bağlanılamadı');
    }
    final hazir = Completer<void>();
    void dinle() {
      if (hazir.isCompleted) return;
      if (_bagli) {
        hazir.complete();
      } else if (baglanti.durum.value == BaglantiDurumu.hata) {
        hazir.completeError(StateError(baglanti.sonHata ?? 'yer istasyonuna bağlanılamadı'));
      }
    }

    baglanti.durum.addListener(dinle);
    try {
      await hazir.future.timeout(baglantiSuresi);
    } on TimeoutException {
      throw StateError(baglanti.sonHata ?? 'yer istasyonu cevap vermedi (telsiz_koprusu çalışıyor mu?)');
    } finally {
      baglanti.durum.removeListener(dinle);
    }
  }

  @override
  Stream<SohbetOlayi> gonder({required String id, required String mesaj, required String kaynak}) {
    late final StreamController<SohbetOlayi> akis;
    late final VoidCallback koptuMu;
    StreamSubscription<Map<String, dynamic>>? abonelik;
    Timer? zamanlayici;
    var kapandi = false;
    final kimlik = _yeniId();

    void kapat([SohbetOlayi? son]) {
      if (kapandi) return;
      kapandi = true;
      zamanlayici?.cancel();
      baglanti.durum.removeListener(koptuMu);
      unawaited(abonelik?.cancel());
      if (son != null) akis.add(son);
      unawaited(akis.close());
    }

    koptuMu = () {
      if (!_bagli) kapat(const HataOlayi('Yer istasyonu bağlantısı koptu'));
    };

    void gelen(Map<String, dynamic> m) {
      if (kapandi || m['id'] != kimlik) return;
      zamanlayici?.cancel();
      switch (m['tip']) {
        case 'komut':
          akis.add(AdimOlayi('Anlaşıldı: ${_metin(m['aciklama'], 'komut alındı')}'));
        case 'anlasilmadi':
          kapat(HataOlayi(_metin(m['sebep'], 'Anlaşılamadı')));
        case 'geri_bildirim':
          final metin = _metin(m['mesaj'], '');
          switch (m['durum']) {
            case 'tamamlandi':
              if (metin.isNotEmpty) akis.add(AdimOlayi(metin));
              kapat(const BittiOlayi());
            case 'reddedildi' || 'hata':
              kapat(HataOlayi(metin.isEmpty ? 'Reddedildi' : metin));
            default:
              if (metin.isNotEmpty) akis.add(AdimOlayi(metin));
          }
        case 'hata':
          kapat(HataOlayi(_metin(m['mesaj'], 'yer istasyonu hatası')));
      }
    }

    Future<void> basla() async {
      try {
        await _baglan();
      } on FormatException catch (e) {
        kapat(HataOlayi('Geçersiz sunucu adresi: ${e.message}'));
        return;
      } catch (e) {
        kapat(HataOlayi('Yer istasyonuna ulaşılamadı: ${_hataMetni(e)}'));
        return;
      }
      if (kapandi) return;
      abonelik = baglanti.mesajlar.listen(gelen);
      baglanti.durum.addListener(koptuMu);
      zamanlayici = Timer(
        cevapSuresi,
        () => kapat(const HataOlayi('Yer istasyonu cevap vermedi (parser çalışıyor mu?)')),
      );
      baglanti.gonder('metin', {'id': kimlik, 'metin': mesaj, 'kaynak': kaynak});
    }

    akis = StreamController<SohbetOlayi>(
      onListen: () => unawaited(basla()),
      onCancel: () {
        kapandi = true;
        zamanlayici?.cancel();
        baglanti.durum.removeListener(koptuMu);
        unawaited(abonelik?.cancel());
      },
    );
    return akis.stream;
  }

  @override
  Future<String?> sesiYaziyaCevir(Uint8List pcm16) async {
    await _baglan();
    final kimlik = _yeniId();
    final sesSuresi = Duration(seconds: pcm16.length ~/ (orneklemeHz * ornekBayt));
    final cevap = baglanti.mesajlar
        .firstWhere((m) => m['id'] == kimlik && const {'duyuldu', 'anlasilmadi', 'hata'}.contains(m['tip']))
        .timeout(
          sttSuresi + sesSuresi,
          onTimeout: () => <String, dynamic>{'tip': 'hata', 'mesaj': 'yer istasyonu sesi çeviremedi (zaman aşımı)'},
        );
    baglanti.gonder('ptt_basla', {'id': kimlik, 'yalnizca_stt': true});
    var sira = 0;
    for (var i = 0; i < pcm16.length; i += parcaBayt) {
      final son = i + parcaBayt < pcm16.length ? i + parcaBayt : pcm16.length;
      baglanti.sesGonder(sesParcasi(kimlik, sira++, Uint8List.sublistView(pcm16, i, son)));
    }
    baglanti.gonder('ptt_bitti', {'id': kimlik, 'parca_sayisi': sira});
    final m = await cevap;
    switch (m['tip']) {
      case 'duyuldu':
        final metin = (m['metin'] as String? ?? '').trim();
        return metin.isEmpty ? null : metin;
      case 'anlasilmadi':
        return null;
      default:
        throw StateError(_metin(m['mesaj'], 'ses çevrilemedi'));
    }
  }

  @override
  Future<void> acilDur() async {
    await _baglan();
    final cevap = baglanti.mesajlar
        .firstWhere((m) => m['tip'] == 'geri_bildirim' && m['acil'] == true)
        .timeout(
          acilSuresi,
          onTimeout: () => <String, dynamic>{'durum': 'hata', 'mesaj': 'yer istasyonu ACİL DUR onayı vermedi'},
        );
    baglanti.gonder('acil_dur');
    final m = await cevap;
    if (m['durum'] != 'acil_dur') throw StateError(_metin(m['mesaj'], 'ACİL DUR onaylanmadı'));
  }

  Future<void> kapat() async {
    baglanti.durum.removeListener(_durumDegisti);
    await _oturumAbonesi?.cancel();
    await baglanti.kopar();
  }
}
