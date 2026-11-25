import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'sohbet_modelleri.dart';
import 'sohbet_servisi.dart';

/// Drone'u hemen durdurabilen servis (ekranda ACİL DUR düğmesi bununla açılır).
abstract class AcilDurdurabilir {
  Future<void> acilDur();
}

/// Backend'e rosbridge (WebSocket) üzerinden doğrudan ROS 2 konularıyla bağlanır.
///
///   yazılan cümle -> /voice/text     (std_msgs/String)          parser dinler
///   cevap         <- /drone/feedback (drone_interfaces/Feedback)
///   ACİL DUR      -> /drone/command  (CommandList, komut "dur")  yürütücü dinler
///   internet yok  -> /mobil/ses, <- /mobil/stt_sonuc  (mobil_kopru/ses_koprusu.py)
///
/// Feedback mesajında istek kimliği yoktur: gelen her geri bildirim, o an
/// bekleyen cümlenin cevabı sayılır.
class RosbridgeSohbetServisi implements SohbetServisi, AcilDurdurabilir {
  RosbridgeSohbetServisi(
    this.adres, {
    this.cevapSuresi = const Duration(seconds: 15),
    this.sessizlikSuresi = const Duration(milliseconds: 1500),
    this.kesifSuresi = const Duration(milliseconds: 700),
    this.sttSuresi = const Duration(seconds: 30),
  });

  final String Function() adres;

  /// Bu sürede hiç geri bildirim gelmezse hata.
  final Duration cevapSuresi;

  /// BEKLEMEDE / HAVADA sonrası bu kadar sessizlik "görev bitti" demek.
  final Duration sessizlikSuresi;

  /// Yeni bağlantıda ROS'un yayıncıyı keşfetmesi için bekleme.
  final Duration kesifSuresi;

  /// Yazıya çevirme için taban bekleme; üstüne kaydın süresinin iki katı eklenir.
  final Duration sttSuresi;

  final _sttSonucu = StreamController<Map<String, dynamic>>.broadcast();
  WebSocket? _soket;
  String? _bagliAdres;
  Future<WebSocket>? _baglaniyor;
  final _geriBildirim = StreamController<Map<String, dynamic>?>.broadcast(); // null: bağlantı koptu

  /// "192.168.1.5", "192.168.1.5:9090" ve "ws://..." biçimlerini kabul eder.
  static Uri adresCoz(String ham) {
    var metin = ham.trim();
    if (metin.isEmpty) throw const FormatException('sunucu adresi boş');
    if (!metin.contains('://')) metin = 'ws://$metin';
    final u = Uri.parse(metin);
    if ((u.scheme != 'ws' && u.scheme != 'wss') || u.host.isEmpty) {
      throw FormatException('ws://IP:9090 biçiminde olmalı: $ham');
    }
    return u.hasPort ? u : u.replace(port: 9090);
  }

  Future<WebSocket> _baglan() {
    final hedef = adres();
    final acik = _soket;
    if (acik != null && acik.readyState == WebSocket.open && _bagliAdres == hedef) {
      return Future.value(acik);
    }
    return _baglaniyor ??= _yeniBaglanti(hedef).whenComplete(() => _baglaniyor = null);
  }

  Future<WebSocket> _yeniBaglanti(String hedef) async {
    unawaited(_soket?.close());
    final s = await WebSocket.connect(adresCoz(hedef).toString()).timeout(const Duration(seconds: 5));
    s.pingInterval = const Duration(seconds: 5);
    _soket = s;
    _bagliAdres = hedef;
    s.listen(
      _mesaj,
      onError: (Object _) {},
      onDone: () {
        if (_soket != s) return;
        _soket = null;
        _geriBildirim.add(null);
      },
    );
    _yolla(s, {'op': 'advertise', 'topic': '/voice/text', 'type': 'std_msgs/msg/String'});
    _yolla(s, {'op': 'advertise', 'topic': '/drone/command', 'type': 'drone_interfaces/msg/CommandList'});
    _yolla(s, {'op': 'subscribe', 'topic': '/drone/feedback', 'type': 'drone_interfaces/msg/Feedback'});
    _yolla(s, {'op': 'advertise', 'topic': '/mobil/ses', 'type': 'std_msgs/msg/String'});
    _yolla(s, {'op': 'subscribe', 'topic': '/mobil/stt_sonuc', 'type': 'std_msgs/msg/String'});
    await Future<void>.delayed(kesifSuresi);
    return s;
  }

  void _yolla(WebSocket s, Map<String, Object?> veri) => s.add(jsonEncode(veri));

  void _mesaj(Object? ham) {
    if (ham is! String) return;
    try {
      final m = jsonDecode(ham);
      if (m is! Map<String, dynamic> || m['op'] != 'publish') return;
      if (m['topic'] == '/drone/feedback') {
        _geriBildirim.add(Map<String, dynamic>.from(m['msg'] as Map));
      } else if (m['topic'] == '/mobil/stt_sonuc') {
        _sttSonucu.add(jsonDecode((m['msg'] as Map)['data'] as String) as Map<String, dynamic>);
      }
    } on FormatException {
      return; // bozuk çerçeveyi atla
    }
  }

  @override
  Stream<SohbetOlayi> gonder({required String id, required String mesaj, required String kaynak}) {
    late final StreamController<SohbetOlayi> akis;
    StreamSubscription<Map<String, dynamic>?>? abonelik;
    Timer? zamanlayici;
    var kapandi = false;

    void kapat([SohbetOlayi? son]) {
      if (kapandi) return;
      kapandi = true;
      zamanlayici?.cancel();
      unawaited(abonelik?.cancel());
      if (son != null) akis.add(son);
      unawaited(akis.close());
    }

    Future<void> basla() async {
      try {
        final s = await _baglan();
        if (kapandi) return;
        abonelik = _geriBildirim.stream.listen((fb) {
          if (fb == null) return kapat(const HataOlayi('Bağlantı koptu'));
          zamanlayici?.cancel();
          final durum = fb['durum'] as String? ?? '';
          final metin = fb['mesaj'] as String? ?? durum;
          switch (durum) {
            case 'REDDEDILDI' || 'HATA':
              kapat(HataOlayi(metin));
            // Parser, yürütücü karar vermeden ACIL_DURDURULDU yayınlar; ardından
            // REDDEDILDI gelebilir. Bu yüzden hemen "tamam" denmez.
            case 'ACIL_DURDURULDU' || 'BEKLEMEDE' || 'HAVADA':
              akis.add(AdimOlayi(metin));
              zamanlayici = Timer(sessizlikSuresi, () => kapat(const BittiOlayi()));
            default: // KALKIYOR, YURUTULUYOR, INIYOR, EVE_DONUYOR: görev sürüyor
              akis.add(AdimOlayi(metin));
          }
        });
        zamanlayici = Timer(
          cevapSuresi,
          () => kapat(const HataOlayi('Backend cevap vermedi (parser ve yürütücü çalışıyor mu?)')),
        );
        _yolla(s, {
          'op': 'publish',
          'topic': '/voice/text',
          'msg': {'data': mesaj},
        });
      } on FormatException catch (e) {
        kapat(HataOlayi('Geçersiz sunucu adresi: ${e.message}'));
      } catch (e) {
        kapat(HataOlayi('Sunucuya ulaşılamadı: $e'));
      }
    }

    akis = StreamController<SohbetOlayi>(
      onListen: () => unawaited(basla()),
      onCancel: () {
        kapandi = true;
        zamanlayici?.cancel();
        unawaited(abonelik?.cancel());
      },
    );
    return akis.stream;
  }

  @override
  Future<void> acilDur() async {
    final s = await _baglan();
    // Yürütücünün cevabı beklenir: "gönderildi" demek durduğu anlamına gelmez.
    final cevap = _geriBildirim.stream
        .firstWhere((fb) => fb == null || fb['durum'] == 'ACIL_DURDURULDU' || fb['durum'] == 'REDDEDILDI')
        .timeout(const Duration(seconds: 3), onTimeout: () => {'mesaj': 'yürütücü cevap vermedi'});
    _yolla(s, {
      'op': 'publish',
      'topic': '/drone/command',
      'msg': {
        'adimlar': [
          {'komut': 'dur'},
        ],
        'kuyruga_ekle': false,
        'metin': 'dur',
        'kaynak': 'acil',
      },
    });
    final fb = await cevap;
    if (fb == null) throw StateError('bağlantı koptu');
    if (fb['durum'] != 'ACIL_DURDURULDU') throw StateError('${fb['mesaj']}');
  }

  /// İnternet yokken: ham sesi bilgisayara yollar, yazıya çevrilmiş metni bekler.
  /// Komut çalıştırmaz; metin yazı alanına düşer, kullanıcı gönderir.
  @override
  Future<String?> sesiYaziyaCevir(Uint8List pcm16) async {
    final soket = await _baglan();
    final id = '${DateTime.now().microsecondsSinceEpoch}';
    final cevap = _sttSonucu.stream
        .firstWhere((m) => m['id'] == id)
        .timeout(
          sttSuresi + Duration(seconds: pcm16.length ~/ 16000), // 16000 bayt = 0,5 sn ses
          onTimeout: () => {'hata': 'ses köprüsü cevap vermedi (ses_koprusu.py çalışıyor mu?)'},
        );
    // Parça parça: uzunluk ne olursa olsun mesaj boyutu sınırına takılmaz.
    const parcaBayt = 320000; // 10 sn
    final toplam = (pcm16.length + parcaBayt - 1) ~/ parcaBayt;
    for (var i = 0; i < toplam; i++) {
      final son = (i + 1) * parcaBayt < pcm16.length ? (i + 1) * parcaBayt : pcm16.length;
      _yolla(soket, {
        'op': 'publish',
        'topic': '/mobil/ses',
        'msg': {
          'data': jsonEncode({
            'id': id,
            'parca': i,
            'toplam': toplam,
            'pcm': base64Encode(Uint8List.sublistView(pcm16, i * parcaBayt, son)),
          }),
        },
      });
      await Future<void>.delayed(const Duration(milliseconds: 20)); // kuyruk taşmasın
    }
    final m = await cevap;
    if (m['hata'] != null) throw StateError('${m['hata']}');
    final metin = (m['metin'] as String? ?? '').trim();
    return metin.isEmpty ? null : metin;
  }

  Future<void> kapat() async {
    final s = _soket;
    _soket = null;
    await s?.close();
  }
}
