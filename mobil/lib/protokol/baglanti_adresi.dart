library;

class BaglantiAdresi {
  const BaglantiAdresi({required this.uri, required this.token, this.parmakIzi = ''});

  static const int varsayilanPort = 8765;
  static const String varsayilanYol = '/telsiz';

  /// Sertifika sabitlemede kabul edilen en kısa parmak izi öneki (hex, 16 = 64 bit).
  static const int enKisaParmakIzi = 16;

  final Uri uri;
  final String token;

  /// Köprü sertifikasının SHA-256 parmak izi (ya da öneki), büyük harf hex; boşsa CA doğrulaması.
  final String parmakIzi;

  /// wss:// (TLS) ise true.
  bool get guvenli => uri.scheme == 'wss';

  String get tamMetin => uri
      .replace(queryParameters: {'token': token, if (parmakIzi.isNotEmpty) 'parmakizi': parmakIzi})
      .toString();

  /// 'AB:12 cd...' -> 'AB12CD...'; boş girdi -> ''; geçersizse null.
  static String? parmakIziniCoz(String girdi) {
    final temiz = girdi.replaceAll(RegExp(r'[\s:]'), '').toUpperCase();
    if (temiz.isEmpty) return '';
    if (!RegExp(r'^[0-9A-F]+$').hasMatch(temiz)) return null;
    if (temiz.length < enKisaParmakIzi || temiz.length > 64) return null;
    return temiz;
  }

  static BaglantiAdresi? coz(String girdi, {String? token}) {
    var metin = girdi.trim();
    if (metin.isEmpty) return null;
    if (!metin.contains('://')) metin = 'wss://$metin';
    final Uri ham;
    try {
      ham = Uri.parse(metin);
    } on FormatException {
      return null;
    }
    if (!(ham.scheme == 'ws' || ham.scheme == 'wss') || ham.host.isEmpty) return null;
    final secilenToken = (token != null && token.trim().isNotEmpty)
        ? token.trim()
        : (ham.queryParameters['token'] ?? '');
    final izi = parmakIziniCoz(ham.queryParameters['parmakizi'] ?? '');
    if (izi == null) return null;
    final uri = Uri(
      scheme: ham.scheme,
      host: ham.host,
      port: ham.hasPort ? ham.port : varsayilanPort,
      path: (ham.path.isEmpty || ham.path == '/') ? varsayilanYol : ham.path,
    );
    return BaglantiAdresi(uri: uri, token: secilenToken, parmakIzi: ham.scheme == 'wss' ? izi : '');
  }

  @override
  bool operator ==(Object other) =>
      other is BaglantiAdresi && other.uri == uri && other.token == token && other.parmakIzi == parmakIzi;

  @override
  int get hashCode => Object.hash(uri, token, parmakIzi);
}
