import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../durum/telsiz_kontrolcusu.dart' show TelsizKontrolcusu;
import '../geri_bildirim/geri_bildirimci.dart';
import '../ses/cihaz_tanima.dart';
import '../ses/mikrofon.dart';
import 'sohbet_modelleri.dart';
import 'sohbet_servisi.dart';

/// Sohbet ekranının beyni. Drone'a dokunmaz: metni sunucuya yollar, gelen
/// adımları mesaj olarak gösterir. Geçmiş telefonda saklanır.
class SohbetKontrolcusu extends ChangeNotifier {
  SohbetKontrolcusu({
    required this.servis,
    required this.tanima,
    this.mikrofon,
    this.geriBildirim,
    this.sesliYanit = true,
    Future<bool> Function()? internetKontrolu,
    Duration? internetAraligi,
    this.enFazlaMesaj = 200,
    this.dil = 'tr_TR',
  }) : _internetKontrolu = internetKontrolu ?? TelsizKontrolcusu.internetVarMi {
    unawaited(_internetiKontrolEt());
    if (internetAraligi != null) {
      _zamanlayici = Timer.periodic(internetAraligi, (_) => unawaited(_internetiKontrolEt()));
    }
  }

  static const _anahtar = 'sohbetGecmisi';
  /// ws://IP:8765/telsiz?token=... (eski rosbridge / http adresleri okunmasın diye yeni anahtar)
  static const adresAnahtari = 'telsizAdresi';
  static const sesliAnahtari = 'sohbetSesli';

  final SohbetServisi servis;
  final CihazTanima tanima;

  /// İnternet yokken ham ses kaynağı (backend STT için). null ise yalnızca telefon STT.
  final SesKaynagi? mikrofon;

  /// Cevap adımlarını Türkçe seslendirir. null ise sessiz.
  final GeriBildirimci? geriBildirim;
  bool sesliYanit;
  final int enFazlaMesaj;
  final String dil;
  final Future<bool> Function() _internetKontrolu;
  Timer? _zamanlayici;

  /// Yazı alanı: konuşma buraya yazılır, kullanıcı düzeltip gönderir.
  final TextEditingController metin = TextEditingController();
  final List<SohbetMesaji> mesajlar = [];

  bool internetVar = true;
  bool dinliyor = false;

  /// Ses kaydı backend'e gidip yazıya çevriliyor.
  bool yaziyaCevriliyor = false;
  bool _sunucuSttKullaniliyor = false;
  final BytesBuilder _kayit = BytesBuilder(copy: false);
  bool _tanimaHazir = false;
  String _onEk = '';
  String? uyari;
  bool _sesliGirildi = false;

  StreamSubscription<SohbetOlayi>? _abonelik;
  SohbetMesaji? _akan;
  int _sayac = 0;

  bool get bekliyor => _akan != null;

  Future<void> _internetiKontrolEt() async {
    final yeni = await _internetKontrolu();
    if (yeni != internetVar) {
      internetVar = yeni;
      notifyListeners();
    }
  }

  // ------------------------------------------------------------------ geçmiş
  Future<void> yukle() async {
    final p = await SharedPreferences.getInstance();
    final ham = p.getString(_anahtar);
    if (ham == null) return;
    try {
      mesajlar
        ..clear()
        ..addAll([
          for (final m in jsonDecode(ham) as List) SohbetMesaji.fromJson(Map<String, dynamic>.from(m as Map)),
        ]);
    } catch (_) {
      mesajlar.clear(); // bozuk kayıt: temiz başla
    }
    notifyListeners();
  }

  Future<void> _kaydet() async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_anahtar, jsonEncode([for (final m in mesajlar) m.toJson()]));
  }

  Future<void> gecmisiTemizle() async {
    await durdur();
    mesajlar.clear();
    await _kaydet();
    notifyListeners();
  }

  // ------------------------------------------------------------------ mikrofon
  /// Mikrofona bas: dinlemeyi başlat. Tekrar bas: bitir, metin alana yazılır.
  Future<void> mikrofonDegistir() async {
    if (dinliyor) {
      await _dinlemeyiBitir();
    } else {
      await _dinlemeyiBaslat();
    }
  }

  Future<void> _dinlemeyiBaslat() async {
    if (bekliyor || yaziyaCevriliyor) return;
    uyari = null;
    unawaited(geriBildirim?.sustur());
    // İnternet yok + ham ses kaynağı var: ses backend'deki STT'ye gidecek.
    if (!internetVar && mikrofon != null) return _sunucuDinlemeBaslat();
    try {
      if (!_tanimaHazir) _tanimaHazir = await tanima.hazirla();
      if (!_tanimaHazir) {
        uyari = 'Konuşma tanıma bu cihazda kullanılamıyor (mikrofon izni / Google ses servisi)';
        notifyListeners();
        return;
      }
      final onceki = metin.text.trimRight();
      _onEk = onceki.isEmpty ? '' : '$onceki ';
      dinliyor = true;
      notifyListeners();
      await tanima.basla(
        dil: dil,
        // İnternet yoksa cihaz üstü (çevrimdışı) tanıma iste.
        cevrimdisi: !internetVar,
        kismi: (m) {
          metin.text = '$_onEk$m';
          metin.selection = TextSelection.collapsed(offset: metin.text.length);
          notifyListeners();
        },
      );
    } catch (e) {
      dinliyor = false;
      uyari = 'Dinleme başlamadı: $e';
      notifyListeners();
    }
  }

  Future<void> _sunucuDinlemeBaslat() async {
    final m = mikrofon!;
    try {
      if (!await m.izinIste()) {
        uyari = 'Mikrofon izni verilmedi';
        notifyListeners();
        return;
      }
      final onceki = metin.text.trimRight();
      _onEk = onceki.isEmpty ? '' : '$onceki ';
      _kayit.clear();
      _sunucuSttKullaniliyor = true;
      dinliyor = true;
      notifyListeners();
      await m.ac(_kayit.add);
    } catch (e) {
      dinliyor = false;
      _sunucuSttKullaniliyor = false;
      uyari = 'Mikrofon açılamadı: $e';
      notifyListeners();
    }
  }

  Future<void> _sunucuDinlemeBitir() async {
    dinliyor = false;
    _sunucuSttKullaniliyor = false;
    yaziyaCevriliyor = true;
    notifyListeners();
    try {
      await mikrofon!.kapat();
      final pcm = _kayit.takeBytes();
      if (pcm.length < 16000 * 2 ~/ 5) {
        uyari = 'Ses çok kısa'; // 200 ms'den az: yanlış dokunuş
      } else {
        final sonuc = await servis.sesiYaziyaCevir(pcm);
        if (sonuc == null) {
          uyari = 'Ses anlaşılamadı';
        } else {
          metin.text = '$_onEk$sonuc';
          metin.selection = TextSelection.collapsed(offset: metin.text.length);
          _sesliGirildi = true;
        }
      }
    } catch (e) {
      uyari = 'Sunucuda ses tanıma başarısız: $e';
    }
    yaziyaCevriliyor = false;
    notifyListeners();
  }

  Future<void> _dinlemeyiBitir() async {
    if (_sunucuSttKullaniliyor) return _sunucuDinlemeBitir();
    dinliyor = false;
    notifyListeners();
    try {
      final sonuc = await tanima.bitir();
      if (sonuc == null) {
        uyari = 'Ses duyulmadı';
      } else {
        metin.text = '$_onEk${sonuc.metin}';
        metin.selection = TextSelection.collapsed(offset: metin.text.length);
        _sesliGirildi = true;
      }
    } catch (e) {
      uyari = internetVar
          ? 'Tanıma hatası: $e'
          : 'İnternet yok ve cihazda çevrimdışı Türkçe paketi yok olabilir ($e)';
    }
    notifyListeners();
  }

  // ------------------------------------------------------------------ gönder
  Future<void> gonder() async {
    if (dinliyor) await _dinlemeyiBitir();
    final temiz = metin.text.trim();
    if (temiz.isEmpty || bekliyor) return;
    unawaited(geriBildirim?.sustur());
    final kaynak = _sesliGirildi ? 'ses' : 'klavye';
    _sesliGirildi = false;
    metin.clear();
    uyari = null;

    final id = '${DateTime.now().microsecondsSinceEpoch}_${_sayac++}';
    final soru = SohbetMesaji(id: 'k$id', rol: MesajRolu.kullanici, satirlar: [temiz], kaynak: kaynak);
    final cevap = SohbetMesaji(id: 'a$id', rol: MesajRolu.asistan, durum: MesajDurumu.akiyor);
    mesajlar
      ..add(soru)
      ..add(cevap);
    while (mesajlar.length > enFazlaMesaj) {
      mesajlar.removeAt(0);
    }
    _akan = cevap;
    notifyListeners();

    // Yeni adım mı, mevcut satırın devamı mı? ("parca" son satıra eklenir)
    var yeniSatir = true;
    _abonelik = servis.gonder(id: id, mesaj: temiz, kaynak: kaynak).listen(
      (o) {
        switch (o) {
          case AdimOlayi(:final metin):
            _oku(cevap); // önceki adım tamamlandı: seslendir
            cevap.satirlar.add(metin);
            yeniSatir = false; // sonraki "parca" bu satıra eklensin
          case ParcaOlayi(:final metin):
            if (yeniSatir || cevap.satirlar.isEmpty) {
              cevap.satirlar.add(metin);
              yeniSatir = false;
            } else {
              cevap.satirlar[cevap.satirlar.length - 1] += metin;
            }
          case BittiOlayi():
            _oku(cevap);
            _bitir(cevap, MesajDurumu.tamam);
          case HataOlayi(:final mesaj):
            cevap.satirlar.add(mesaj);
            _oku(cevap);
            _bitir(cevap, MesajDurumu.hata);
        }
        notifyListeners();
      },
      onError: (Object e) {
        cevap.satirlar.add('Beklenmeyen hata: $e');
        _bitir(cevap, MesajDurumu.hata);
        notifyListeners();
      },
      onDone: () {
        if (_akan == cevap) _bitir(cevap, MesajDurumu.tamam); // "bitti" gelmeden kapandı
        notifyListeners();
      },
      cancelOnError: true,
    );
  }

  bool get acilDurVar => servis is AcilDurdurabilir;

  /// ACİL DUR: parser'a ve LLM'e uğramaz; cevap beklenirken de çalışır.
  Future<void> acilDur() async {
    final s = servis;
    if (s is! AcilDurdurabilir) return;
    unawaited(geriBildirim?.sustur());
    try {
      await (s as AcilDurdurabilir).acilDur();
      uyari = 'ACİL DUR: drone durduruldu';
    } catch (e) {
      uyari = 'ACİL DUR BAŞARISIZ: $e';
    }
    notifyListeners();
  }

  /// Cevabın son satırını (tamamlanmışsa) sesli oku. Yeni cümle eskisini keser.
  void _oku(SohbetMesaji cevap) {
    if (!sesliYanit || cevap.satirlar.isEmpty) return;
    final son = cevap.satirlar.last.trim();
    if (son.isNotEmpty) unawaited(geriBildirim?.soyle(son));
  }

  void sesliYaniti(bool acik) {
    sesliYanit = acik;
    unawaited(SharedPreferences.getInstance().then((p) => p.setBool(sesliAnahtari, acik)));
    if (!acik) unawaited(geriBildirim?.sustur());
    notifyListeners();
  }

  void _bitir(SohbetMesaji cevap, MesajDurumu durum) {
    if (_akan != cevap) return;
    cevap.durum = durum;
    _akan = null;
    _abonelik = null;
    unawaited(_kaydet());
  }

  /// Cevabı yazmayı durdur (ChatGPT'deki "durdur" düğmesi).
  Future<void> durdur() async {
    final cevap = _akan;
    if (cevap == null) return;
    await _abonelik?.cancel();
    unawaited(geriBildirim?.sustur());
    _bitir(cevap, MesajDurumu.durduruldu);
    notifyListeners();
  }

  @override
  void dispose() {
    _zamanlayici?.cancel();
    unawaited(_abonelik?.cancel());
    unawaited(tanima.iptal());
    unawaited(mikrofon?.kapat());
    metin.dispose();
    super.dispose();
  }
}
