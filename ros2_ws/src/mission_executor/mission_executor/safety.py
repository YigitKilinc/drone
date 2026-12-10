#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""safety.py: güvenlik ve doğrulama katmanı (safety validator)"""

import math
from dataclasses import dataclass, replace
from typing import List, Optional, Tuple


# veri tipleri
@dataclass(frozen=True)
class Poz:
    """ned konum (x=kuzey, y=doğu, z=aşağı, metre) + yaw (radyan, 0=kuzey)"""
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0

    @property
    def irtifa(self) -> float:
        return -self.z


@dataclass(frozen=True)
class AracDurumu:
    """kontrol anında (ya da simülasyonda) aracın durumu"""
    poz: Poz
    havada: bool
    batarya: float = 1.0  # 0..1 (bilinmiyorsa 1)
    ref_latlon: Optional[Tuple[float, float]] = None  # ned orijininin enlem/boylamı
    hiz: float = 5.0  # varsayılan uçuş hızı (m/s)
    yerler: tuple = ()  # yakin_yere_git adayları (.ad .tur .enlem .boylam)


@dataclass(frozen=True)
class Hedef:
    """bir komutun yürütücüde ne yapacağı"""
    tip: str
    poz: Poz
    saniye: float = 0.0
    hiz: float = 0.0


class Reddedildi(Exception):
    """komut güvenlik kontrolünden geçemedi; mesaj kullanıcıya söylenir"""


# yardımcı dönüşümler
DUNYA_YONLERI = {
    'kuzey': (1.0, 0.0), 'guney': (-1.0, 0.0), 'güney': (-1.0, 0.0),
    'dogu': (0.0, 1.0), 'doğu': (0.0, 1.0), 'bati': (0.0, -1.0), 'batı': (0.0, -1.0),
}
GOVDE_YONLERI = {
    'ileri': (1.0, 0.0), 'geri': (-1.0, 0.0),
    'sag': (0.0, 1.0), 'sağ': (0.0, 1.0), 'sol': (0.0, -1.0),
}
SAG_YONLER = ('sag', 'sağ', 'saga', 'sağa')
SOL_YONLER = ('sol', 'sola')


def aci_sar(aci: float) -> float:
    """açıyı [-pi, pi] aralığına sarar"""
    return math.atan2(math.sin(aci), math.cos(aci))


def govde_to_ned(ileri: float, sag: float, yaw: float) -> Tuple[float, float]:
    """gövde eksenindeki (ileri, sağ) yer değiştirmeyi ned (kuzey, doğu)'ya çevirir"""
    c, s = math.cos(yaw), math.sin(yaw)
    return ileri * c - sag * s, ileri * s + sag * c


def enlem_boylam_to_ned(lat: float, lon: float, ref_lat: float, ref_lon: float) -> Tuple[float, float]:
    """Enlem/boylamı, PX4 yerel çerçevesinin orijinine (ref_lat, ref_lon) göre ned metreye çevirir"""
    R = 6371000.0
    lat_r, lon_r = math.radians(lat), math.radians(lon)
    rlat, rlon = math.radians(ref_lat), math.radians(ref_lon)
    sin_lat, cos_lat = math.sin(lat_r), math.cos(lat_r)
    sin_ref, cos_ref = math.sin(rlat), math.cos(rlat)
    cos_dlon = math.cos(lon_r - rlon)
    arg = max(-1.0, min(1.0, sin_ref * sin_lat + cos_ref * cos_lat * cos_dlon))
    c = math.acos(arg)
    k = c / math.sin(c) if abs(c) > 1e-12 else 1.0
    x = k * (cos_ref * sin_lat - sin_ref * cos_lat * cos_dlon) * R
    y = k * cos_lat * math.sin(lon_r - rlon) * R
    return x, y


def ned_to_enlem_boylam(x: float, y: float, ref_lat: float, ref_lon: float) -> Tuple[float, float]:
    """enlem_boylam_to_ned'in tersi (PX4 map_projection reproject ile aynı izdüşüm)"""
    R = 6371000.0
    xr, yr = x / R, y / R
    c = math.hypot(xr, yr)
    if c < 1e-12:
        return ref_lat, ref_lon
    rlat, rlon = math.radians(ref_lat), math.radians(ref_lon)
    sin_c, cos_c = math.sin(c), math.cos(c)
    sin_ref, cos_ref = math.sin(rlat), math.cos(rlat)
    lat = math.asin(max(-1.0, min(1.0, cos_c * sin_ref + xr * sin_c * cos_ref / c)))
    lon = rlon + math.atan2(yr * sin_c, c * cos_ref * cos_c - xr * sin_ref * sin_c)
    return math.degrees(lat), math.degrees(lon)


def en_yakin_yer(tur: str, durum: 'AracDurumu'):
    """durum.yerler içinden 'tur' türündeki, baz poza (durum.poz) yatayda en yakın kaydı bulur"""
    if durum.ref_latlon is None:
        raise Reddedildi("GPS referansı (PX4 NED orijini) henüz yok; yer aranamaz")
    adaylar = [y for y in durum.yerler if y.tur == tur]
    if not adaylar:
        raise Reddedildi(f"Kayıtlı '{tur}' yok (config/yerler.json'a eklenmeli)")
    b = durum.poz
    en_iyi = None
    for yer in adaylar:
        x, y = enlem_boylam_to_ned(yer.enlem, yer.boylam, *durum.ref_latlon)
        d = math.hypot(x - b.x, y - b.y)
        if en_iyi is None or d < en_iyi[3]:
            en_iyi = (yer, x, y, d)
    return en_iyi


def _sayi(cmd, alan: str) -> float:
    """mesaj alanını güvenle float'a çevirir; NaN/inf/eksik -> 0"""
    try:
        deger = float(getattr(cmd, alan, 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return deger if math.isfinite(deger) else 0.0


def _metin(cmd, alan: str) -> str:
    return str(getattr(cmd, alan, '') or '').lower().strip()


# güvenlik doğrulayıcı
class DroneSafetyValidator:
    """uçuş güvenliği ve komut doğrulama sınıfı"""

    GECERLI_KOMUTLAR = {
        "kalk", "in", "yuksel", "alcal", "irtifaya_cik",
        "git_yon", "don", "git_koordinat", "yakin_yere_git", "bekle", "dur", "eve_don", "hiz_ayarla"
    }
    GECERLI_YONLER = set(DUNYA_YONLERI) | set(GOVDE_YONLERI)
    # hedefi mutlak konum olan komutlar: tek adım mesafe sınırı yok, geofence var
    KONUMA_GIT_KOMUTLARI = {"git_koordinat", "yakin_yere_git"}

    # havadayken drone'un hareket ettirdiği komutlar (batarya / yerde kontrolü için)
    HAREKET_KOMUTLARI = {"kalk", "yuksel", "alcal", "irtifaya_cik", "git_yon", "don",
                         "git_koordinat", "yakin_yere_git"}
    # yerdeyken kabul edilen komutlar
    YERDE_SERBEST = {"kalk", "bekle", "hiz_ayarla", "dur"}

    # varsayılan güvenlik limitleri
    MAX_IRTIFA: float = 50.0  # maksimum tavan irtifası (metre, ned orijinine göre)
    MIN_UCUS_IRTIFA: float = 2.0  # havadaki her hedefin en alt irtifası (iniş için 'in')
    VARSAYILAN_KALKIS: float = 3.0  # "kalk" irtifa verilmezse
    MAX_TEKIL_MESAFE: float = 50.0  # tek bir adımda izin verilen azami mesafe (metre)
    GEOFENCE_YARICAP: float = 300.0  # kalkış noktasından (ned orijini) yatay azami uzaklık
    MAX_BEKLEME_SURESI: float = 60.0  # azami bekleme süresi (saniye)
    MIN_HIZ: float = 0.5  # asgari uçuş hızı (m/s)
    MAX_HIZ: float = 12.0  # azami güvenli uçuş hızı (m/s)
    MIN_BATARYA: float = 0.25  # 0..1; altında yeni hareket kabul edilmez

    # hedef
    @classmethod
    def hedef_hesapla(cls, cmd, durum: AracDurumu) -> Hedef:
        """komutu, 'durum.poz' referansına göre bir hedef'e çevirir (limit kontrolü yapmaz)"""
        ad = _metin(cmd, 'komut')
        b = durum.poz
        metre = _sayi(cmd, 'metre')

        if ad == 'kalk':
            irtifa = metre if metre > 0.0 else cls.VARSAYILAN_KALKIS
            return Hedef('konum', replace(b, z=b.z - irtifa))
        if ad == 'yuksel':
            return Hedef('konum', replace(b, z=b.z - metre))
        if ad == 'alcal':
            return Hedef('konum', replace(b, z=b.z + metre))
        if ad == 'irtifaya_cik':
            return Hedef('konum', replace(b, z=-metre))
        if ad == 'git_yon':
            yon = _metin(cmd, 'yon')
            mesafe = cls.git_yon_mesafesi(cmd, durum)
            if yon in DUNYA_YONLERI:
                k, d = DUNYA_YONLERI[yon]
                dx, dy = k * mesafe, d * mesafe
            elif yon in GOVDE_YONLERI:
                i, s = GOVDE_YONLERI[yon]
                dx, dy = govde_to_ned(i * mesafe, s * mesafe, b.yaw)
            else:
                raise Reddedildi(f"Geçersiz yön: '{yon}'")
            return Hedef('konum', replace(b, x=b.x + dx, y=b.y + dy))
        if ad == 'don':
            return Hedef('konum', replace(b, yaw=aci_sar(b.yaw + math.radians(cls.don_acisi(cmd)))))
        if ad == 'git_koordinat':
            if durum.ref_latlon is None:
                raise Reddedildi("GPS referansı (PX4 NED orijini) henüz yok; koordinata gidilemez")
            x, y = enlem_boylam_to_ned(_sayi(cmd, 'enlem'), _sayi(cmd, 'boylam'), *durum.ref_latlon)
            z = -metre if metre > 0.0 else b.z
            return Hedef('konum', replace(b, x=x, y=y, z=z))
        if ad == 'yakin_yere_git':
            _, x, y, _ = en_yakin_yer(_metin(cmd, 'tur'), durum)
            return Hedef('konum', replace(b, x=x, y=y))
        if ad == 'bekle':
            return Hedef('bekle', b, saniye=_sayi(cmd, 'saniye'))
        if ad == 'hiz_ayarla':
            return Hedef('hiz', b, hiz=cls.hiz_ayari(cmd))
        if ad == 'dur':
            return Hedef('dur', b)
        if ad == 'in':
            return Hedef('in', b)
        if ad == 'eve_don':
            return Hedef('eve_don', Poz(0.0, 0.0, 0.0, b.yaw))
        raise Reddedildi(f"Bilinmeyen veya desteklenmeyen komut türü: '{ad}'")

    @staticmethod
    def git_yon_mesafesi(cmd, durum: AracDurumu) -> float:
        """git_yon için mesafe: 'metre' ya da 'saniye' x hız"""
        metre = _sayi(cmd, 'metre')
        if metre > 0.0:
            return metre
        hiz = _sayi(cmd, 'hiz')
        return _sayi(cmd, 'saniye') * (hiz if hiz > 0.0 else durum.hiz)

    @staticmethod
    def don_acisi(cmd) -> float:
        """işaretli dönüş açısı (derece): sağ +, sol -; yön yoksa derecenin işareti"""
        yon = _metin(cmd, 'yon')
        derece = _sayi(cmd, 'derece')
        if yon in SAG_YONLER:
            return abs(derece)
        if yon in SOL_YONLER:
            return -abs(derece)
        return derece

    @staticmethod
    def hiz_ayari(cmd) -> float:
        hiz = _sayi(cmd, 'hiz')
        return hiz if hiz != 0.0 else _sayi(cmd, 'metre')

    # kontroller
    @classmethod
    def _parametreler(cls, cmd, durum: AracDurumu):
        ad = _metin(cmd, 'komut')
        if ad == 'yere_git':
            raise Reddedildi(
                f"'{_metin(cmd, 'ad')}' yer adı koordinata çevrilemedi: harita düğümü "
                "(map_tools/harita_node) çalışmıyor")
        if ad not in cls.GECERLI_KOMUTLAR:
            raise Reddedildi(f"Bilinmeyen veya desteklenmeyen komut türü: '{ad}'")

        # komuta özel hız verilmişse (herhangi bir komut)
        hiz = _sayi(cmd, 'hiz')
        if ad != 'hiz_ayarla' and hiz != 0.0:
            if hiz < cls.MIN_HIZ or hiz > cls.MAX_HIZ:
                raise Reddedildi(
                    f"Uçuş hızı sınır dışı ({hiz:.1f} m/s); izin verilen {cls.MIN_HIZ}-{cls.MAX_HIZ} m/s")

        metre = _sayi(cmd, 'metre')
        if ad == 'kalk' and metre < 0.0:
            raise Reddedildi("Kalkış irtifası negatif olamaz")
        if ad in ('yuksel', 'alcal', 'irtifaya_cik') and metre <= 0.0:
            raise Reddedildi(f"{ad}: mesafe/irtifa pozitif olmalıdır (girilen: {metre})")
        if ad == 'git_yon':
            if _metin(cmd, 'yon') not in cls.GECERLI_YONLER:
                raise Reddedildi(f"Geçersiz yön: '{cmd.yon}'")
            mesafe = cls.git_yon_mesafesi(cmd, durum)
            if mesafe <= 0.0:
                raise Reddedildi("Mesafe veya süre pozitif olmalıdır")
            if mesafe > cls.MAX_TEKIL_MESAFE:
                raise Reddedildi(
                    f"Tek adımda maksimum {cls.MAX_TEKIL_MESAFE:g} m gidilebilir (hesaplanan: {mesafe:.1f} m)")
        if ad == 'don':
            yon = _metin(cmd, 'yon')
            if yon and yon not in SAG_YONLER + SOL_YONLER:
                raise Reddedildi(f"Dönüş yönü geçersiz: '{yon}' (sağ/sol)")
            aci = abs(cls.don_acisi(cmd))
            if aci == 0.0 or aci > 360.0:
                raise Reddedildi(f"Dönüş açısı 0-360 derece aralığında olmalıdır: {cmd.derece}")
        if ad == 'bekle':
            s = _sayi(cmd, 'saniye')
            if s <= 0.0 or s > cls.MAX_BEKLEME_SURESI:
                raise Reddedildi(f"Bekleme süresi 0-{cls.MAX_BEKLEME_SURESI:g} saniye olmalıdır (girilen: {s})")
        if ad == 'git_koordinat':
            lat, lon = _sayi(cmd, 'enlem'), _sayi(cmd, 'boylam')
            if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0) or (lat == 0.0 and lon == 0.0):
                raise Reddedildi(f"Geçersiz koordinat: ({lat}, {lon})")
            if metre < 0.0:
                raise Reddedildi("git_koordinat: irtifa negatif olamaz")
        if ad == 'yakin_yere_git' and not _metin(cmd, 'tur'):
            raise Reddedildi("yakin_yere_git: yer türü (tur) boş")
        if ad == 'hiz_ayarla':
            v = cls.hiz_ayari(cmd)
            if v < cls.MIN_HIZ or v > cls.MAX_HIZ:
                raise Reddedildi(
                    f"Hız ayarı sınır dışı ({v:.1f} m/s); izin verilen {cls.MIN_HIZ}-{cls.MAX_HIZ} m/s")

    @classmethod
    def _durum(cls, cmd, durum: AracDurumu):
        ad = _metin(cmd, 'komut')
        if not durum.havada:
            if ad in ('in', 'eve_don'):
                raise Reddedildi("Zaten yerdeyim")
            if ad not in cls.YERDE_SERBEST:
                raise Reddedildi("Yerdeyim, önce kalkış yapmalıyım")
        elif ad == 'kalk':
            raise Reddedildi("Zaten havadayım")
        if ad in cls.HAREKET_KOMUTLARI and durum.batarya < cls.MIN_BATARYA:
            raise Reddedildi(
                f"Batarya düşük (%{durum.batarya * 100:.0f}); yalnızca in / eve dön / dur kabul edilir")

    @classmethod
    def _hedef(cls, cmd, durum: AracDurumu, hedef: Hedef):
        if hedef.tip != 'konum':
            return
        ad = _metin(cmd, 'komut')
        p, b = hedef.poz, durum.poz
        if p.irtifa > cls.MAX_IRTIFA:
            raise Reddedildi(f"İrtifa tavanı ({cls.MAX_IRTIFA:g} m) aşılacak! Hedef irtifa: {p.irtifa:.1f} m")
        if p.irtifa < cls.MIN_UCUS_IRTIFA:
            raise Reddedildi(
                f"Hedef irtifa {p.irtifa:.1f} m çok alçak (en az {cls.MIN_UCUS_IRTIFA:g} m); "
                "yere inmek için 'in' deyin")
        if ad not in cls.KONUMA_GIT_KOMUTLARI:
            mesafe = math.dist((p.x, p.y, p.z), (b.x, b.y, b.z))
            if mesafe > cls.MAX_TEKIL_MESAFE:
                raise Reddedildi(
                    f"Tek adımda {mesafe:.0f} m, sınır {cls.MAX_TEKIL_MESAFE:g} m")
        uzaklik = math.hypot(p.x, p.y)
        if uzaklik > cls.GEOFENCE_YARICAP:
            raise Reddedildi(
                f"Hedef kalkış noktasına {uzaklik:.0f} m uzakta; geofence {cls.GEOFENCE_YARICAP:g} m")

    # dışarıya açık
    @classmethod
    def kontrol_et(cls, cmd, durum: AracDurumu) -> Hedef:
        """tek komutu kontrol eder, geçmezse Reddedildi fırlatır"""
        cls._parametreler(cmd, durum)
        cls._durum(cmd, durum)
        hedef = cls.hedef_hesapla(cmd, durum)
        cls._hedef(cmd, durum, hedef)
        return hedef

    @classmethod
    def liste_kontrol_et(cls, komutlar, durum: AracDurumu) -> List[Hedef]:
        """çok adımlı listeyi baştan sona simüle ederek kontrol eder"""
        hedefler = []
        for i, cmd in enumerate(komutlar, 1):
            try:
                hedef = cls.kontrol_et(cmd, durum)
            except Reddedildi as e:
                onek = f"{i}. adım: " if len(komutlar) > 1 else ""
                raise Reddedildi(f"{onek}{e}") from e
            hedefler.append(hedef)
            durum = cls.sonraki_durum(durum, hedef)
        return hedefler

    @staticmethod
    def sonraki_durum(durum: AracDurumu, hedef: Hedef) -> AracDurumu:
        """hedef tamamlandıktan sonraki tahmini durum"""
        if hedef.tip == 'konum':
            return replace(durum, poz=hedef.poz, havada=True)
        if hedef.tip == 'in':
            return replace(durum, poz=replace(hedef.poz, z=0.0), havada=False)
        if hedef.tip == 'eve_don':
            return replace(durum, poz=hedef.poz, havada=False)
        if hedef.tip == 'hiz':
            return replace(durum, hiz=hedef.hiz)
        return durum

    # eski api
    @classmethod
    def dogrula(cls, cmd, mevcut_irtifa: float = 0.0) -> Tuple[bool, str]:
        """geriye uyumlu tekil kontrol (06_degerlendir.py ve 12_faz3_entegrasyon_testi.py kullanır)"""
        havada = mevcut_irtifa > 0.3
        ref = None
        if _metin(cmd, 'komut') == 'git_koordinat':
            ref = (_sayi(cmd, 'enlem'), _sayi(cmd, 'boylam'))
        durum = AracDurumu(poz=Poz(z=-mevcut_irtifa), havada=havada, ref_latlon=ref)
        try:
            cls.kontrol_et(cmd, durum)
        except Reddedildi as e:
            return False, str(e)
        return True, "Komut güvenlik filtresinden başarıyla geçti."
