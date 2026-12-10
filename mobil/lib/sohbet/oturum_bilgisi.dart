import 'package:flutter/foundation.dart';

import '../admin/admin_modelleri.dart' show KullaniciRolu;

/// Köprünün `hos_geldin` mesajından: bu telefonun kim olduğu ve ne yapabileceği.
@immutable
class OturumBilgisi {
  const OturumBilgisi({required this.kullanici, required this.yetki, required this.operator, this.bagli = true});

  /// Kişisel token'ın sahibi; ortak token ya da eski köprüde boş.
  final String kullanici;

  /// Token'ın rolü (rozet). Eski köprü göndermediyse null.
  final KullaniciRolu? yetki;

  /// Bu oturum komut verebilir mi (köprüdeki tek operatör yuvası bu telefonda mı).
  final bool operator;

  /// false: bağlantı koptu, bilgi son bilinen (yeniden bağlanınca güncellenir).
  final bool bagli;

  /// Rozette gösterilen rol: token'ın rolü; bilinmiyorsa oturumun rolü.
  KullaniciRolu get rozet => yetki ?? (operator ? KullaniciRolu.operator : KullaniciRolu.izleyici);

  /// Komut verilemiyorsa nedeni (kullanıcıya gösterilir); verilebiliyorsa null.
  String? get komutKapaliNedeni {
    if (operator) return null;
    final yetkili = yetki == KullaniciRolu.operator || yetki == KullaniciRolu.yonetici;
    return yetkili
        ? 'Operatör yuvası dolu: şu an başka bir operatör bağlı, siz yalnızca izliyorsunuz. '
              'Yalnızca ACİL DUR açık. Operatör ayrılınca uygulamayı yeniden bağlayın.'
        : 'İzleyici olarak bağlısınız: komut veremez, yalnızca izlersiniz. '
              'Yalnızca ACİL DUR açık. Komut için yöneticiden operatör rolü isteyin.';
  }

  OturumBilgisi kopuk() => OturumBilgisi(kullanici: kullanici, yetki: yetki, operator: operator, bagli: false);

  static OturumBilgisi? hosGeldin(Map<String, dynamic> m) {
    if (m['tip'] != 'hos_geldin') return null;
    final ad = m['kullanici'];
    return OturumBilgisi(
      kullanici: ad is String ? ad.trim() : '',
      yetki: KullaniciRolu.kodundan(m['yetki']),
      operator: m['rol'] == 'operator',
    );
  }

  @override
  bool operator ==(Object other) =>
      other is OturumBilgisi &&
      other.kullanici == kullanici &&
      other.yetki == yetki &&
      other.operator == operator &&
      other.bagli == bagli;

  @override
  int get hashCode => Object.hash(kullanici, yetki, operator, bagli);
}

/// Oturum bilgisini veren servis (köprü bağlantısı). Diğer servisler (HTTP) bunu uygulamaz;
/// o zaman rol bilinmez ve hiçbir şey kısıtlanmaz.
abstract class OturumBilgisiVeren {
  /// Son `hos_geldin`; erişim reddedilince null.
  ValueListenable<OturumBilgisi?> get oturum;

  /// Köprü erişimi reddettiyse (yanlış/iptal token, yasak) mesajı; bağlanınca null.
  ValueListenable<String?> get erisimHatasi;

  /// Bağlantıyı şimdi kurar (giriş yapınca rol görünsün diye); hata fırlatmaz.
  Future<void> oturumuAc();
}
