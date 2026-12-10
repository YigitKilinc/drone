import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../protokol/baglanti_adresi.dart';

/// Köprünün QR'ındaki adresi okur. Geçerli bir ws:// / wss:// adresi bulunca onu (metin olarak) döndürür.
class QrTarayici extends StatefulWidget {
  const QrTarayici({super.key});

  @override
  State<QrTarayici> createState() => _QrTarayiciState();
}

class _QrTarayiciState extends State<QrTarayici> {
  final _kamera = MobileScannerController(formats: const [BarcodeFormat.qrCode]);
  bool _bitti = false;
  String? _uyari;

  @override
  void dispose() {
    _kamera.dispose();
    super.dispose();
  }

  void _okundu(BarcodeCapture yakalama) {
    if (_bitti) return;
    for (final kod in yakalama.barcodes) {
      final ham = kod.rawValue;
      if (ham == null) continue;
      final adres = BaglantiAdresi.coz(ham);
      if (adres == null || adres.token.isEmpty) {
        setState(() => _uyari = 'Bu QR bir telsiz köprüsü adresi değil');
        continue;
      }
      _bitti = true;
      Navigator.pop(context, adres.tamMetin);
      return;
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('QR ile bağlan')),
    body: Stack(
      children: [
        MobileScanner(
          controller: _kamera,
          onDetect: _okundu,
          errorBuilder: (context, hata, _) => Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Text(
                hata.errorCode == MobileScannerErrorCode.permissionDenied
                    ? 'Kamera izni verilmedi. Ayarlardan izin verin ya da adresi elle girin.'
                    : 'Kamera açılamadı: ${hata.errorCode.name}',
                textAlign: TextAlign.center,
              ),
            ),
          ),
        ),
        Positioned(
          left: 16,
          right: 16,
          bottom: 32,
          child: Text(
            _uyari ?? 'Bilgisayarda scripts/qr_olustur.py ile açılan QR\'ı okutun',
            textAlign: TextAlign.center,
            style: TextStyle(color: _uyari == null ? Colors.white : const Color(0xFFFF6B6B), fontSize: 15),
          ),
        ),
      ],
    ),
  );
}
