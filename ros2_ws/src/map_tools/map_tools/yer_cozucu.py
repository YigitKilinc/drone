#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yer_cozucu.py: harita komutlarını (yere_git, yakin_yere_git) git_koordinat'a çevirir"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from map_tools.turler import tur_bilgisi
from map_tools.yer import HaritaHatasi, YerSaglayici

HARITA_KOMUTLARI = ('yakin_yere_git', 'yere_git')


@dataclass
class Konum:
    enlem: float
    boylam: float
    irtifa_m: Optional[float] = None  # kalkış noktasına göre; bilinmiyorsa None
    gps: bool = True  # False: varsayılan konum kullanıldı


@dataclass
class Cozum:
    adimlar: Optional[List[Dict[str, Any]]] = None
    mesajlar: List[str] = field(default_factory=list)
    hata: str = ''

    @property
    def basarili(self) -> bool:
        return self.adimlar is not None


def mesafe_yaz(m: float) -> str:
    return f"{m / 1000:.1f} km" if m >= 1000 else f"{m:.0f} m"


def _irtifa_sonrasi(adim: Dict[str, Any], irtifa: Optional[float]) -> Optional[float]:
    k, metre = adim.get('komut'), float(adim.get('metre', 0.0) or 0.0)
    if k == 'irtifaya_cik':
        return metre
    if k == 'yuksel':
        return None if irtifa is None else irtifa + metre
    if k == 'alcal':
        return None if irtifa is None else irtifa - metre
    if k == 'in':
        return 0.0
    if k == 'kalk':
        return metre or None
    if k == 'git_koordinat' and metre > 0.0:
        return metre
    return irtifa


class YerCozucu:

    def __init__(self, saglayici: YerSaglayici, arama_yaricapi_m: float = 3000.0,
                 en_uzak_m: float = 300.0, seyir_irtifasi_m: float = 30.0,
                 git_koordinata_seyir: bool = True):
        self.saglayici = saglayici
        self.arama_yaricapi_m = arama_yaricapi_m
        self.en_uzak_m = en_uzak_m
        self.seyir_irtifasi_m = seyir_irtifasi_m
        self.git_koordinata_seyir = git_koordinata_seyir

    def gerekli_mi(self, adimlar: List[Dict[str, Any]]) -> bool:
        """bu liste çözücüden geçmeli mi?"""
        komutlar = {a.get('komut') for a in adimlar}
        if komutlar & set(HARITA_KOMUTLARI):
            return True
        return bool(self.seyir_irtifasi_m > 0 and self.git_koordinata_seyir and 'git_koordinat' in komutlar)

    def _bul(self, adim, konum: Konum):
        if adim['komut'] == 'yakin_yere_git':
            tur = str(adim.get('tur', '')).strip().lower()
            aranan = tur_bilgisi(tur)['ad']
            return aranan, self.saglayici.en_yakin(tur, konum.enlem, konum.boylam, self.arama_yaricapi_m)
        ad = str(adim.get('ad', '')).strip()
        if len(ad) < 2:
            raise HaritaHatasi("yer adı boş")
        return ad, self.saglayici.ara(ad, konum.enlem, konum.boylam, self.arama_yaricapi_m)

    def coz(self, adimlar: List[Dict[str, Any]], konum: Konum) -> Cozum:
        yeni: List[Dict[str, Any]] = []
        mesajlar: List[str] = []
        irtifa = konum.irtifa_m
        harita_var = False

        for adim in adimlar:
            adim = dict(adim)
            haritadan = adim.get('komut') in HARITA_KOMUTLARI
            if haritadan:
                harita_var = True
                try:
                    aranan, yer = self._bul(adim, konum)
                except (HaritaHatasi, KeyError) as e:
                    return Cozum(hata=f"Harita: {e}".replace("'", ""))
                if yer is None:
                    return Cozum(hata=f"{mesafe_yaz(self.arama_yaricapi_m)} içinde '{aranan}' bulunamadı")
                if yer.mesafe_m > self.en_uzak_m:
                    return Cozum(hata=(f"En yakın {aranan} ({yer.ad}) {mesafe_yaz(yer.mesafe_m)} uzakta; "
                                       f"sınır {mesafe_yaz(self.en_uzak_m)}"))
                mesajlar.append(f"{mesafe_yaz(yer.mesafe_m)} uzaktaki {yer.ad} ({yer.kaynak}) için yola çıkıyorum")
                adim = {'komut': 'git_koordinat', 'enlem': yer.enlem, 'boylam': yer.boylam,
                        **({'hiz': adim['hiz']} if adim.get('hiz') else {})}

            if (adim.get('komut') == 'git_koordinat' and self.seyir_irtifasi_m > 0
                    and (haritadan or self.git_koordinata_seyir)):
                tirmanma = max(self.seyir_irtifasi_m, float(adim.get('metre', 0.0) or 0.0))
                if irtifa is None or irtifa < tirmanma - 0.5:
                    yeni.append({'komut': 'irtifaya_cik', 'metre': float(tirmanma)})
                    irtifa = tirmanma

            yeni.append(adim)
            irtifa = _irtifa_sonrasi(adim, irtifa)

        if harita_var and not konum.gps:
            mesajlar.append("GPS yok: arama varsayılan konuma göre yapıldı")
        return Cozum(adimlar=yeni, mesajlar=mesajlar)
