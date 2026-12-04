#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""saglayicilar.py: yer sağlayıcıları"""

import json
import os
import re
from typing import List, Optional
from urllib.parse import urlencode

from map_tools.turler import tur_bilgisi
from map_tools.yer import (
    HaritaHatasi, HizSinirlayici, Yer, YerSaglayici, en_yakini_sec, haversine_m, json_iste,
)

# nominatim kullanım kuralı: tanımlayıcı bir user-agent zorunlu (kişisel bilgi içermez)
KULLANICI = 'deneme-drone/0.1 (Turkce sesli komutla drone simulasyonu, egitim projesi)'


def _sade(metin: str) -> str:
    """karşılaştırma için: küçük harf, kesme ve fazla boşluk yok"""
    return re.sub(r"\s+", " ", metin.casefold().replace("'", " ").replace("’", " ")).strip()


# yerel (çevrimdışı)
class YerelSaglayici(YerSaglayici):
    ad = 'yerel'

    def __init__(self, yer_dosyasi: str):
        with open(yer_dosyasi, encoding='utf-8') as f:
            self._kayitlar = json.load(f).get('yerler', [])

    def _adaylar(self, kosul):
        return [(k['ad'], float(k['enlem']), float(k['boylam'])) for k in self._kayitlar if kosul(k)]

    def en_yakin(self, tur, enlem, boylam, yaricap_m):
        tur_bilgisi(tur)  # bilinmeyen tür -> KeyError
        yer = en_yakini_sec(self._adaylar(lambda k: k.get('tur') == tur), enlem, boylam, self.ad)
        return yer if yer is not None and yer.mesafe_m <= yaricap_m else None

    def ara(self, ad, enlem, boylam, yaricap_m):
        aranan = _sade(ad)
        yer = en_yakini_sec(self._adaylar(
            lambda k: aranan in {_sade(k['ad']), *(_sade(t) for t in k.get('takma_adlar', []))}),
            enlem, boylam, self.ad)
        return yer if yer is not None and yer.mesafe_m <= yaricap_m else None


# OpenStreetMap
OVERPASS_URL = 'https://overpass-api.de/api/interpreter'
NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search'


def overpass_sorgusu(etiketler: List[str], enlem: float, boylam: float, yaricap_m: float,
                     zaman_asimi: float) -> str:
    parcalar = ''.join(
        f'nwr(around:{int(yaricap_m)},{enlem},{boylam})["{k}"="{v}"];'
        for k, v in (e.split('=', 1) for e in etiketler))
    return f'[out:json][timeout:{int(zaman_asimi)}];({parcalar});out center tags 50;'


def overpass_adaylari(cevap: dict):
    """node kendi koordinatıyla, way/relation 'center' ile"""
    for e in cevap.get('elements', []):
        if e.get('type') == 'node':
            lat, lon = e.get('lat'), e.get('lon')
        else:
            merkez = e.get('center') or {}
            lat, lon = merkez.get('lat'), merkez.get('lon')
        if lat is None or lon is None:
            continue
        etiket = e.get('tags', {})
        yield etiket.get('name:tr') or etiket.get('name') or '', float(lat), float(lon)


class OSMSaglayici(YerSaglayici):
    ad = 'osm'

    def __init__(self, zaman_asimi: float = 8.0):
        self.zaman_asimi = zaman_asimi
        self._basliklar = {'User-Agent': KULLANICI}
        self._nominatim_sinir = HizSinirlayici(1.0)

    def en_yakin(self, tur, enlem, boylam, yaricap_m):
        bilgi = tur_bilgisi(tur)
        sorgu = overpass_sorgusu(bilgi['osm'], enlem, boylam, yaricap_m, self.zaman_asimi)
        cevap = json_iste(OVERPASS_URL, self.zaman_asimi + 2,
                          veri=urlencode({'data': sorgu}).encode('utf-8'),
                          basliklar={**self._basliklar,
                                     'Content-Type': 'application/x-www-form-urlencoded'})
        yer = en_yakini_sec(overpass_adaylari(cevap), enlem, boylam, self.ad)
        if yer is not None and not yer.ad:
            yer = Yer(bilgi['ad'], yer.enlem, yer.boylam, yer.mesafe_m, yer.kaynak)
        return yer

    def ara(self, ad, enlem, boylam, yaricap_m):
        d = yaricap_m / 111000.0
        params = {
            'q': ad, 'format': 'jsonv2', 'limit': 5, 'accept-language': 'tr', 'bounded': 1,
            'viewbox': f'{boylam - d},{enlem + d},{boylam + d},{enlem - d}',
        }
        self._nominatim_sinir.bekle()
        cevap = json_iste(NOMINATIM_URL, self.zaman_asimi, params=params, basliklar=self._basliklar)
        if not isinstance(cevap, list):
            raise HaritaHatasi("Nominatim beklenmeyen cevap döndü")
        adaylar = [((r.get('name') or r.get('display_name', '').split(',')[0]).strip(),
                    float(r['lat']), float(r['lon'])) for r in cevap if 'lat' in r and 'lon' in r]
        yer = en_yakini_sec(adaylar, enlem, boylam, self.ad)
        return yer if yer is not None and yer.mesafe_m <= yaricap_m else None


# google places (new)
YAKIN_URL = 'https://places.googleapis.com/v1/places:searchNearby'
METIN_URL = 'https://places.googleapis.com/v1/places:searchText'
ALANLAR = 'places.displayName,places.location'


class GoogleSaglayici(YerSaglayici):
    ad = 'google'

    def __init__(self, zaman_asimi: float = 8.0, anahtar: Optional[str] = None):
        anahtar = anahtar or os.environ.get('GOOGLE_MAPS_API_KEY', '')
        if not anahtar:
            raise HaritaHatasi("Google sağlayıcısı için GOOGLE_MAPS_API_KEY ortam değişkeni gerekli")
        self.zaman_asimi = zaman_asimi
        self._basliklar = {'X-Goog-Api-Key': anahtar, 'X-Goog-FieldMask': ALANLAR,
                           'Content-Type': 'application/json'}

    @staticmethod
    def _daire(enlem, boylam, yaricap_m):
        return {'circle': {'center': {'latitude': enlem, 'longitude': boylam},
                           'radius': float(min(yaricap_m, 50000.0))}}

    def _iste(self, url, govde, enlem, boylam):
        cevap = json_iste(url, self.zaman_asimi, veri=json.dumps(govde).encode('utf-8'),
                          basliklar=self._basliklar)
        adaylar = [(p.get('displayName', {}).get('text', ''), p['location']['latitude'],
                    p['location']['longitude'])
                   for p in cevap.get('places', []) if 'location' in p]
        return en_yakini_sec(adaylar, enlem, boylam, self.ad)

    def en_yakin(self, tur, enlem, boylam, yaricap_m):
        govde = {'includedTypes': tur_bilgisi(tur)['google'], 'maxResultCount': 10,
                 'rankPreference': 'DISTANCE', 'languageCode': 'tr',
                 'locationRestriction': self._daire(enlem, boylam, yaricap_m)}
        return self._iste(YAKIN_URL, govde, enlem, boylam)

    def ara(self, ad, enlem, boylam, yaricap_m):
        govde = {'textQuery': ad, 'maxResultCount': 5, 'languageCode': 'tr',
                 'locationBias': self._daire(enlem, boylam, yaricap_m)}
        yer = self._iste(METIN_URL, govde, enlem, boylam)
        return yer if yer is not None and yer.mesafe_m <= yaricap_m else None


# zincir
class ZincirSaglayici(YerSaglayici):
    """sağlayıcıları sırayla dener, hepsi hata verirse son hatayı fırlatır"""

    def __init__(self, saglayicilar: List[YerSaglayici]):
        self.saglayicilar = saglayicilar
        self.ad = ','.join(s.ad for s in saglayicilar)

    def _dene(self, yontem, *args):
        son_hata = None
        for s in self.saglayicilar:
            try:
                yer = getattr(s, yontem)(*args)
            except HaritaHatasi as e:
                son_hata = e
                continue
            if yer is not None:
                return yer
        if son_hata is not None:
            raise son_hata
        return None

    def en_yakin(self, tur, enlem, boylam, yaricap_m):
        return self._dene('en_yakin', tur, enlem, boylam, yaricap_m)

    def ara(self, ad, enlem, boylam, yaricap_m):
        return self._dene('ara', ad, enlem, boylam, yaricap_m)


__all__ = ['YerelSaglayici', 'OSMSaglayici', 'GoogleSaglayici', 'ZincirSaglayici',
           'overpass_sorgusu', 'overpass_adaylari', 'haversine_m']
