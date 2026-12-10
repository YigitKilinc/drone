import 'package:drone_voice_control/protokol/baglanti_adresi.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('köprünün QR metni çözülür ve tamMetin ile aynı kalır', () {
    const qr = 'wss://192.168.1.20:8765/telsiz?token=abc123&parmakizi=0123456789ABCDEF';
    final a = BaglantiAdresi.coz(qr)!;
    expect(a.token, 'abc123');
    expect(a.parmakIzi, '0123456789ABCDEF');
    expect(BaglantiAdresi.coz(a.tamMetin), a);
  });

  test('token içermeyen ya da ws olmayan metin reddedilir', () {
    expect(BaglantiAdresi.coz('https://example.com')?.token ?? '', isEmpty);
    expect(BaglantiAdresi.coz('wss://10.0.0.1:8765/telsiz')!.token, isEmpty);
  });
}
