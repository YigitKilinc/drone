/// Sohbet arayüzünün veri tipleri. Drone bilgisi TUTMAZ: yalnızca metin.
library;

enum MesajRolu { kullanici, asistan }

/// Asistan cevabının durumu: akıyor (yazılıyor), tamam, hata, durduruldu.
enum MesajDurumu { akiyor, tamam, hata, durduruldu }

class SohbetMesaji {
  SohbetMesaji({
    required this.id,
    required this.rol,
    List<String>? satirlar,
    this.durum = MesajDurumu.tamam,
    this.kaynak = 'klavye',
    DateTime? zaman,
  }) : satirlar = satirlar ?? [],
       zaman = zaman ?? DateTime.now();

  final String id;
  final MesajRolu rol;

  /// Kullanıcıda tek satır; asistanda her adım ayrı satır
  /// ("Kalkış yapılıyor", "100 m'ye yükseliyorum", ...).
  final List<String> satirlar;
  MesajDurumu durum;

  /// klavye | ses (kullanıcı mesajı nasıl girildi)
  final String kaynak;
  final DateTime zaman;

  String get metin => satirlar.join('\n');

  Map<String, dynamic> toJson() => {
    'id': id,
    'rol': rol.name,
    'satirlar': satirlar,
    'durum': durum.name,
    'kaynak': kaynak,
    'zaman': zaman.millisecondsSinceEpoch,
  };

  factory SohbetMesaji.fromJson(Map<String, dynamic> j) => SohbetMesaji(
    id: j['id'] as String,
    rol: MesajRolu.values.asNameMap()[j['rol']] ?? MesajRolu.asistan,
    satirlar: [for (final s in (j['satirlar'] as List? ?? const [])) s as String],
    // Kayıttan yüklenen "akıyor" mesaj yarım kalmıştır.
    durum: switch (MesajDurumu.values.asNameMap()[j['durum']]) {
      null || MesajDurumu.akiyor => MesajDurumu.durduruldu,
      final d => d,
    },
    kaynak: j['kaynak'] as String? ?? 'klavye',
    zaman: DateTime.fromMillisecondsSinceEpoch((j['zaman'] as num?)?.toInt() ?? 0),
  );
}

/// Sunucudan gelen olaylar (bkz. SOHBET_API.md).
sealed class SohbetOlayi {
  const SohbetOlayi();

  /// Bilinmeyen tip null döner (ileriye uyumluluk).
  static SohbetOlayi? fromJson(Map<String, dynamic> j) => switch (j['tip']) {
    'adim' => AdimOlayi(j['metin'] as String? ?? ''),
    'parca' => ParcaOlayi(j['metin'] as String? ?? ''),
    'bitti' => const BittiOlayi(),
    'hata' => HataOlayi(j['mesaj'] as String? ?? j['metin'] as String? ?? 'bilinmeyen hata'),
    _ => null,
  };
}

/// Yeni bir adım satırı ("20 metre yükseliyorum").
class AdimOlayi extends SohbetOlayi {
  const AdimOlayi(this.metin);
  final String metin;
}

/// Mevcut satırın devamı (LLM token akışı).
class ParcaOlayi extends SohbetOlayi {
  const ParcaOlayi(this.metin);
  final String metin;
}

class BittiOlayi extends SohbetOlayi {
  const BittiOlayi();
}

class HataOlayi extends SohbetOlayi {
  const HataOlayi(this.mesaj);
  final String mesaj;
}
