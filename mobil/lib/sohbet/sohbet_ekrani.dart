import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sohbet_kontrolcusu.dart';
import '../admin/admin_ekrani.dart';
import '../admin/admin_modelleri.dart' show KullaniciRolu;
import 'oturum_bilgisi.dart';
import 'qr_tarayici.dart';
import 'sohbet_modelleri.dart';

const _zemin = Color(0xFF212121);
const _kutu = Color(0xFF2F2F2F);
const _yazi = Color(0xFFECECEC);
const _soluk = Color(0xFF9B9B9B);

ThemeData sohbetTemasi() => ThemeData(
  brightness: Brightness.dark,
  scaffoldBackgroundColor: _zemin,
  colorScheme: const ColorScheme.dark(primary: Colors.white, surface: _zemin, error: Color(0xFFFF6B6B)),
  appBarTheme: const AppBarTheme(backgroundColor: _zemin, elevation: 0, scrolledUnderElevation: 0),
  useMaterial3: true,
);

class SohbetEkrani extends StatefulWidget {
  const SohbetEkrani({super.key, required this.kontrolcu});

  final SohbetKontrolcusu kontrolcu;

  @override
  State<SohbetEkrani> createState() => _SohbetEkraniState();
}

class _SohbetEkraniState extends State<SohbetEkrani> {
  final _kaydirma = ScrollController();
  int _sonUzunluk = 0;

  SohbetKontrolcusu get k => widget.kontrolcu;

  @override
  void initState() {
    super.initState();
    k.yukle();
    unawaited(k.oturumuAc()); // giriş yapınca rol rozeti hemen görünsün
    k.addListener(_asagiKaydir);
  }

  @override
  void dispose() {
    k.removeListener(_asagiKaydir);
    _kaydirma.dispose();
    super.dispose();
  }

  void _asagiKaydir() {
    final uzunluk = k.mesajlar.fold<int>(0, (t, m) => t + m.satirlar.length + 1);
    if (uzunluk == _sonUzunluk) return;
    _sonUzunluk = uzunluk;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_kaydirma.hasClients) {
        _kaydirma.animateTo(
          _kaydirma.position.maxScrollExtent,
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _adresDialogu() async {
    final p = await SharedPreferences.getInstance();
    final c = TextEditingController(text: p.getString(SohbetKontrolcusu.adresAnahtari) ?? '');
    if (!mounted) return;
    final yeni = await showDialog<String>(
      context: context,
      builder: (_) => AlertDialog(
        title: const Text('Sunucu adresi'),
        content: TextField(
          controller: c,
          autofocus: true,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
            hintText: 'wss://192.168.1.20:8765/telsiz?token=...&parmakizi=...',
            helperText: 'Köprünün terminalde bastığı wss:// satırını aynen girin.\nws:// şifresizdir.',
            helperMaxLines: 2,
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Vazgeç')),
          TextButton(onPressed: () => Navigator.pop(context, c.text.trim()), child: const Text('Kaydet')),
        ],
      ),
    );
    if (yeni != null) {
      await p.setString(SohbetKontrolcusu.adresAnahtari, yeni);
      unawaited(k.oturumuAc());
    }
  }

  Future<void> _yoneticiEkrani() async {
    final p = await SharedPreferences.getInstance();
    if (!mounted) return;
    await Navigator.of(context).push<void>(
      MaterialPageRoute(builder: (_) => AdminEkrani(adres: p.getString(SohbetKontrolcusu.adresAnahtari) ?? '')),
    );
  }

  Future<void> _qrIleBaglan() async {
    final adres = await Navigator.of(context).push<String>(
      MaterialPageRoute(builder: (_) => const QrTarayici()),
    );
    if (adres == null || !mounted) return;
    final p = await SharedPreferences.getInstance();
    await p.setString(SohbetKontrolcusu.adresAnahtari, adres);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Adres kaydedildi; bağlanılıyor…')),
    );
    unawaited(k.oturumuAc());
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: k,
      builder: (context, _) => Scaffold(
        appBar: AppBar(
          title: _Kimlik(oturum: k.oturum),
          actions: [
            if (!k.internetVar)
              const Tooltip(
                message: 'İnternet yok: ses sunucuda yazıya çevrilir',
                child: Padding(padding: EdgeInsets.only(right: 4), child: Icon(Icons.cloud_off, size: 20)),
              ),
            if (k.acilDurVar)
              Padding(
                padding: const EdgeInsets.only(right: 4),
                child: FilledButton(
                  key: const Key('acilDur'),
                  style: FilledButton.styleFrom(backgroundColor: const Color(0xFFD32F2F), foregroundColor: Colors.white),
                  onPressed: k.acilDur,
                  child: const Text('ACİL DUR'),
                ),
              ),
            PopupMenuButton<String>(
              onSelected: (v) {
                if (v == 'qr') _qrIleBaglan();
                if (v == 'yonetici') _yoneticiEkrani();
                if (v == 'adres') _adresDialogu();
                if (v == 'temizle') k.gecmisiTemizle();
                if (v == 'sesli') k.sesliYaniti(!k.sesliYanit);
              },
              itemBuilder: (_) => [
                CheckedPopupMenuItem(value: 'sesli', checked: k.sesliYanit, child: const Text('Sesli yanıt')),
                const PopupMenuItem(value: 'qr', child: Text('QR ile bağlan')),
                const PopupMenuItem(value: 'adres', child: Text('Sunucu adresi')),
                const PopupMenuItem(value: 'yonetici', child: Text('Yönetici')),
                const PopupMenuItem(value: 'temizle', child: Text('Geçmişi temizle')),
              ],
            ),
          ],
        ),
        body: Column(
          children: [
            Expanded(
              child: k.mesajlar.isEmpty
                  ? const _Bos()
                  : ListView.builder(
                      controller: _kaydirma,
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                      itemCount: k.mesajlar.length,
                      itemBuilder: (_, i) => MesajGorunumu(mesaj: k.mesajlar[i]),
                    ),
            ),
            if (k.komutKapaliNedeni != null) _KisitBandi(k: k),
            if (k.uyari != null && k.uyari != k.komutKapaliNedeni)
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 6),
                child: Text(k.uyari!, style: const TextStyle(color: Color(0xFFFF6B6B), fontSize: 13)),
              ),
            _Yazici(k: k),
          ],
        ),
      ),
    );
  }
}

const _rolRenkleri = {
  KullaniciRolu.yonetici: Color(0xFFB39DDB),
  KullaniciRolu.operator: Color(0xFF81C784),
  KullaniciRolu.izleyici: Color(0xFFFFB74D),
};

/// Üst çubuk başlığı: uygulama adı, altında kullanıcı adı ve rol rozeti.
class _Kimlik extends StatelessWidget {
  const _Kimlik({required this.oturum});

  final OturumBilgisi? oturum;

  @override
  Widget build(BuildContext context) {
    final o = oturum;
    if (o == null) return const Text('DroneVoice');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        const Text('DroneVoice'),
        const SizedBox(height: 2),
        Row(
          children: [
            Flexible(
              child: Text(
                o.kullanici.isEmpty ? 'Ortak giriş' : o.kullanici,
                key: const Key('kullaniciAdi'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.normal, color: _soluk),
              ),
            ),
            const SizedBox(width: 6),
            _RolRozeti(oturum: o),
          ],
        ),
      ],
    );
  }
}

class _RolRozeti extends StatelessWidget {
  const _RolRozeti({required this.oturum});

  final OturumBilgisi oturum;

  @override
  Widget build(BuildContext context) {
    final renk = _rolRenkleri[oturum.rozet]!.withValues(alpha: oturum.bagli ? 1 : 0.45);
    return Tooltip(
      message: oturum.bagli ? 'Rolünüz: ${oturum.rozet.etiket}' : 'Bağlantı yok; son bilinen rol',
      child: Container(
        key: const Key('rolRozeti'),
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 1),
        decoration: BoxDecoration(
          border: Border.all(color: renk),
          borderRadius: BorderRadius.circular(10),
        ),
        child: Text(oturum.rozet.etiket, style: TextStyle(fontSize: 11, color: renk, fontWeight: FontWeight.w600)),
      ),
    );
  }
}

/// Komut verilemiyorsa (izleyici, dolu operatör yuvası, reddedilmiş erişim) nedenini söyler.
class _KisitBandi extends StatelessWidget {
  const _KisitBandi({required this.k});

  final SohbetKontrolcusu k;

  @override
  Widget build(BuildContext context) => Container(
    key: const Key('komutKapali'),
    width: double.infinity,
    margin: const EdgeInsets.fromLTRB(12, 0, 12, 6),
    padding: const EdgeInsets.fromLTRB(12, 8, 8, 8),
    decoration: BoxDecoration(color: const Color(0xFF3A3326), borderRadius: BorderRadius.circular(12)),
    child: Row(
      children: [
        const Icon(Icons.visibility_outlined, size: 18, color: Color(0xFFFFB74D)),
        const SizedBox(width: 8),
        Expanded(child: Text(k.komutKapaliNedeni!, style: const TextStyle(fontSize: 13, color: _yazi))),
        if (k.erisimHatasi != null)
          TextButton(key: const Key('yenidenBaglan'), onPressed: k.oturumuAc, child: const Text('Yeniden dene')),
      ],
    ),
  );
}

class _Bos extends StatelessWidget {
  const _Bos();

  @override
  Widget build(BuildContext context) => const Center(
    child: Padding(
      padding: EdgeInsets.all(32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.flight, size: 44, color: _soluk),
          SizedBox(height: 12),
          Text('Ne yapmamı istersin?', style: TextStyle(fontSize: 22, fontWeight: FontWeight.w600)),
          SizedBox(height: 8),
          Text(
            'Yaz ya da mikrofona basıp konuş.\nÖrnek: "100 metre yüksel"',
            textAlign: TextAlign.center,
            style: TextStyle(color: _soluk),
          ),
        ],
      ),
    ),
  );
}

class MesajGorunumu extends StatelessWidget {
  const MesajGorunumu({super.key, required this.mesaj});

  final SohbetMesaji mesaj;

  @override
  Widget build(BuildContext context) {
    if (mesaj.rol == MesajRolu.kullanici) {
      return Align(
        alignment: Alignment.centerRight,
        child: Container(
          margin: const EdgeInsets.only(top: 14, left: 48),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
          decoration: BoxDecoration(color: _kutu, borderRadius: BorderRadius.circular(20)),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (mesaj.kaynak == 'ses')
                const Padding(
                  padding: EdgeInsets.only(right: 6, top: 3),
                  child: Icon(Icons.mic, size: 15, color: _soluk),
                ),
              Flexible(child: SelectableText(mesaj.metin, style: const TextStyle(fontSize: 16, color: _yazi))),
            ],
          ),
        ),
      );
    }
    final akiyor = mesaj.durum == MesajDurumu.akiyor;
    final hata = mesaj.durum == MesajDurumu.hata;
    return Padding(
      padding: const EdgeInsets.only(top: 14, right: 24),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 28,
            height: 28,
            margin: const EdgeInsets.only(right: 10, top: 2),
            decoration: BoxDecoration(shape: BoxShape.circle, border: Border.all(color: _soluk)),
            child: const Icon(Icons.flight, size: 16, color: _yazi),
          ),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final satir in mesaj.satirlar)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: SelectableText(
                      satir,
                      style: TextStyle(
                        fontSize: 16,
                        height: 1.4,
                        color: hata && satir == mesaj.satirlar.last ? const Color(0xFFFF6B6B) : _yazi,
                      ),
                    ),
                  ),
                if (akiyor) const _Yaziyor(),
                if (mesaj.durum == MesajDurumu.durduruldu)
                  const Text('durduruldu', style: TextStyle(color: _soluk, fontSize: 12)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _Yaziyor extends StatefulWidget {
  const _Yaziyor();

  @override
  State<_Yaziyor> createState() => _YaziyorState();
}

class _YaziyorState extends State<_Yaziyor> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 700))
    ..repeat(reverse: true);

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FadeTransition(
    opacity: Tween(begin: 0.25, end: 1.0).animate(_c),
    child: Container(
      key: const Key('yaziyor'),
      width: 10,
      height: 10,
      margin: const EdgeInsets.only(top: 4),
      decoration: const BoxDecoration(color: _yazi, shape: BoxShape.circle),
    ),
  );
}

class _Yazici extends StatelessWidget {
  const _Yazici({required this.k});

  final SohbetKontrolcusu k;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 10),
        child: Container(
          padding: const EdgeInsets.fromLTRB(18, 4, 6, 4),
          decoration: BoxDecoration(color: _kutu, borderRadius: BorderRadius.circular(28)),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Expanded(
                child: TextField(
                  key: const Key('metinAlani'),
                  controller: k.metin,
                  minLines: 1,
                  maxLines: 5,
                  textInputAction: TextInputAction.send,
                  onSubmitted: (_) => k.gonder(),
                  style: const TextStyle(fontSize: 16),
                  enabled: k.komutVerebilir,
                  decoration: InputDecoration(
                    border: InputBorder.none,
                    hintText: !k.komutVerebilir
                        ? 'Komut gönderemezsiniz'
                        : k.yaziyaCevriliyor
                        ? 'Ses yazıya çevriliyor…'
                        : k.dinliyor
                        ? (k.internetVar ? 'Dinleniyor…' : 'Dinleniyor… (sunucu yazıya çevirecek)')
                        : 'Mesaj yaz',
                    hintStyle: const TextStyle(color: _soluk),
                  ),
                ),
              ),
              _Mikrofon(
                dinliyor: k.dinliyor,
                etkin: k.komutVerebilir && !k.bekliyor && !k.yaziyaCevriliyor,
                basildi: k.mikrofonDegistir,
                kapaliNedeni: k.komutVerebilir ? null : 'Komut verme yetkiniz yok',
              ),
              const SizedBox(width: 4),
              ListenableBuilder(
                listenable: k.metin,
                builder: (context, child) => _GonderDugmesi(k: k),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Mikrofon extends StatelessWidget {
  const _Mikrofon({required this.dinliyor, required this.etkin, required this.basildi, this.kapaliNedeni});

  final bool dinliyor, etkin;
  final VoidCallback basildi;
  final String? kapaliNedeni;

  @override
  Widget build(BuildContext context) => IconButton(
    key: const Key('mikrofon'),
    tooltip: kapaliNedeni ?? (dinliyor ? 'Dinlemeyi bitir' : 'Konuş'),
    onPressed: etkin ? basildi : null,
    style: IconButton.styleFrom(
      backgroundColor: dinliyor ? const Color(0xFFE53935) : Colors.transparent,
      foregroundColor: dinliyor ? Colors.white : _yazi,
    ),
    icon: Icon(dinliyor ? Icons.stop : Icons.mic),
  );
}

class _GonderDugmesi extends StatelessWidget {
  const _GonderDugmesi({required this.k});

  final SohbetKontrolcusu k;

  @override
  Widget build(BuildContext context) {
    final bekliyor = k.bekliyor;
    final dolu = k.metin.text.trim().isNotEmpty;
    return IconButton(
      key: const Key('gonder'),
      tooltip: bekliyor ? 'Durdur' : (k.komutVerebilir ? 'Gönder' : 'Komut verme yetkiniz yok'),
      onPressed: bekliyor ? k.durdur : (dolu && k.komutVerebilir ? k.gonder : null),
      style: IconButton.styleFrom(
        backgroundColor: (dolu || bekliyor) ? Colors.white : const Color(0xFF4A4A4A),
        foregroundColor: Colors.black,
        disabledBackgroundColor: const Color(0xFF4A4A4A),
        disabledForegroundColor: _soluk,
      ),
      icon: Icon(bekliyor ? Icons.stop : Icons.arrow_upward),
    );
  }
}
