import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'sohbet_modelleri.dart';

/// Mesajı LLM uygulamasına yollar, cevabı olay akışı olarak döndürür.
/// Testlerde sahtesi kullanılır. Gerçeği: TelsizSohbetServisi (telsiz_sohbet_servisi.dart).
abstract class SohbetServisi {
  Stream<SohbetOlayi> gonder({required String id, required String mesaj, required String kaynak});

  /// Ham ses (16 kHz mono PCM16) -> yazı. İnternet yokken backend'deki STT.
  /// Başarısızlıkta istisna fırlatır; boş sonuç null döner.
  Future<String?> sesiYaziyaCevir(Uint8List pcm16);
}

/// Drone'u hemen durdurabilen servis (ekranda ACİL DUR düğmesi bununla açılır).
/// Yürütücünün onayı gelmezse istisna fırlatır.
abstract class AcilDurdurabilir {
  Future<void> acilDur();
}

/// POST {adres}/chat  ->  text/event-stream (SSE). Sözleşme: SOHBET_API.md
class HttpSohbetServisi implements SohbetServisi {
  HttpSohbetServisi(this.adres);

  /// Her istekte okunur: ayarlardan değişince yeniden başlatmaya gerek kalmaz.
  final String Function() adres;

  @override
  Future<String?> sesiYaziyaCevir(Uint8List pcm16) async {
    final istemci = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final taban = adres().trim().replaceAll(RegExp(r'/+$'), '');
      if (taban.isEmpty) throw const HttpException('sunucu adresi ayarlı değil');
      final istek = await istemci.postUrl(Uri.parse('$taban/stt'));
      istek.headers
        ..contentType = ContentType('audio', 'L16', parameters: {'rate': '16000', 'channels': '1'})
        ..contentLength = pcm16.length;
      istek.add(pcm16);
      final cevap = await istek.close().timeout(const Duration(seconds: 30));
      final govde = await cevap.transform(utf8.decoder).join();
      if (cevap.statusCode != 200) throw HttpException('HTTP ${cevap.statusCode}');
      final metin = (jsonDecode(govde) as Map<String, dynamic>)['metin'] as String?;
      return (metin == null || metin.trim().isEmpty) ? null : metin.trim();
    } finally {
      istemci.close(force: true);
    }
  }

  @override
  Stream<SohbetOlayi> gonder({required String id, required String mesaj, required String kaynak}) async* {
    final istemci = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final taban = adres().trim().replaceAll(RegExp(r'/+$'), '');
      if (taban.isEmpty) {
        yield const HataOlayi('Sunucu adresi ayarlı değil (sağ üst menü → Sunucu adresi)');
        return;
      }
      final istek = await istemci.postUrl(Uri.parse('$taban/chat'));
      final govde = utf8.encode(jsonEncode({'id': id, 'mesaj': mesaj, 'kaynak': kaynak}));
      istek.headers
        ..contentType = ContentType.json
        ..contentLength = govde.length // chunked yerine Content-Length: basit sunucular da okuyabilsin
        ..set(HttpHeaders.acceptHeader, 'text/event-stream');
      istek.add(govde);
      final cevap = await istek.close();
      if (cevap.statusCode != 200) {
        yield HataOlayi('Sunucu hatası: HTTP ${cevap.statusCode}');
        return;
      }
      var bitti = false;
      await for (final satir in cevap.transform(utf8.decoder).transform(const LineSplitter())) {
        if (!satir.startsWith('data:')) continue; // yorum / boş satır / event: alanı
        try {
          final o = SohbetOlayi.fromJson(jsonDecode(satir.substring(5).trim()) as Map<String, dynamic>);
          if (o == null) continue;
          yield o;
          if (o is BittiOlayi || o is HataOlayi) bitti = true;
        } on FormatException {
          continue; // bozuk satırı atla
        }
      }
      if (!bitti) yield const BittiOlayi(); // sunucu "bitti" göndermeden kapattı
    } on SocketException catch (e) {
      yield HataOlayi('Sunucuya ulaşılamadı: ${e.message}');
    } on TimeoutException {
      yield const HataOlayi('Sunucuya ulaşılamadı: zaman aşımı');
    } on HttpException catch (e) {
      yield HataOlayi('Bağlantı hatası: ${e.message}');
    } on FormatException catch (e) {
      yield HataOlayi('Geçersiz sunucu adresi: ${e.message}');
    } finally {
      istemci.close(force: true);
    }
  }
}
