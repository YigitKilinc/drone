import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:drone_voice_control/protokol/baglanti_adresi.dart';
import 'package:drone_voice_control/protokol/mesajlar.dart';

void main() {
  group('ikili ses çerçevesi', () {
    test('ORTAK TEST VEKTÖRÜ (Python tarafında da aynı bayt dizisi)', () {
      final c = sesParcasi(0x01020304, 7, Uint8List.fromList([9, 8]));
      expect(c, [4, 3, 2, 1, 7, 0, 0, 0, 9, 8]);
    });
    test('20 ms = 640 bayt; ms -> bayt hep çift sayı', () {
      expect(parcaBayt, 640);
      expect(msToBayt(300), 9600);
      expect(msToBayt(1) % 2, 0);
    });
  });

  group('JSON kontrol mesajları', () {
    test('yaz', () {
      expect(jsonYaz('metin', {'id': 1, 'metin': 'yüksel'}), '{"tip":"metin","id":1,"metin":"yüksel"}');
      expect(jsonYaz('acil_dur'), '{"tip":"acil_dur"}');
    });
    test('çöz: sadece "tip" alanı olan nesneler kabul', () {
      expect(jsonCoz('{"tip":"pong","t":5}'), {'tip': 'pong', 't': 5});
      expect(jsonCoz('bozuk'), isNull);
      expect(jsonCoz('{"x":1}'), isNull);
      expect(jsonCoz('[1,2]'), isNull);
      expect(jsonCoz(Uint8List(3)), isNull);
    });
  });

  group('bağlantı adresi (QR / elle)', () {
    test('köprünün QR adresi', () {
      final a = BaglantiAdresi.coz('ws://192.168.1.5:8765/telsiz?token=ABC')!;
      expect(a.uri.toString(), 'ws://192.168.1.5:8765/telsiz');
      expect(a.token, 'ABC');
      expect(a.tamMetin, 'ws://192.168.1.5:8765/telsiz?token=ABC');
    });
    test('kısa yazımlar ve ayrı token', () {
      expect(BaglantiAdresi.coz('10.0.0.2')!.uri.toString(), 'wss://10.0.0.2:8765/telsiz');
      expect(BaglantiAdresi.coz('10.0.0.2:9000', token: ' T ')!.token, 'T');
      expect(BaglantiAdresi.coz('ws://h:1/telsiz?token=A', token: 'B')!.token, 'B');
    });
    test('wss + parmak izi (TLS, sertifika sabitleme)', () {
      final a = BaglantiAdresi.coz('wss://192.168.1.5:8765/telsiz?token=ABC&parmakizi=0a1b2c3d4e5f6a7b')!;
      expect(a.guvenli, isTrue);
      expect(a.parmakIzi, '0A1B2C3D4E5F6A7B');
      expect(a.tamMetin, 'wss://192.168.1.5:8765/telsiz?token=ABC&parmakizi=0A1B2C3D4E5F6A7B');
      expect(BaglantiAdresi.coz('wss://h/telsiz?parmakizi=0A:1B:2C:3D:4E:5F:6A:7B')!.parmakIzi, '0A1B2C3D4E5F6A7B');
      expect(BaglantiAdresi.coz('ws://h/telsiz?token=A')!.guvenli, isFalse);
      expect(BaglantiAdresi.coz('ws://h/telsiz?parmakizi=0A1B2C3D4E5F6A7B')!.parmakIzi, '');
    });
    test('geçersiz parmak izi reddedilir', () {
      expect(BaglantiAdresi.coz('wss://h/telsiz?parmakizi=0A1B'), isNull); // çok kısa
      expect(BaglantiAdresi.coz('wss://h/telsiz?parmakizi=XYZ0000000000000'), isNull); // hex değil
    });
    test('geçersiz', () {
      expect(BaglantiAdresi.coz(''), isNull);
      expect(BaglantiAdresi.coz('http://x'), isNull);
      expect(BaglantiAdresi.coz('ws://'), isNull);
    });
  });
}
