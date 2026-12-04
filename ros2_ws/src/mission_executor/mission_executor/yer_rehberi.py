#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yer_rehberi.py: çevrimdışı yer rehberi (yer adı -> enlem/boylam)"""

import json
import os
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

# kaynak ağaçtaki varsayılan dosya (llm/ tarafı ve testler için)
VARSAYILAN_DOSYA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'config', 'yerler.json')


@dataclass(frozen=True)
class Yer:
    ad: str
    enlem: float
    boylam: float
    tur: str = ''
    takma_adlar: Tuple[str, ...] = ()


def yerleri_yukle(yol: Optional[str] = None) -> List[Yer]:
    """yerler.json'u okur ve doğrular"""
    yol = yol or VARSAYILAN_DOSYA
    with open(yol, encoding='utf-8') as f:
        veri = json.load(f)
    yerler = []
    for i, k in enumerate(veri.get('yerler', []), 1):
        try:
            enlem, boylam = float(k['enlem']), float(k['boylam'])
            ad = str(k['ad']).strip()
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{yol}: {i}. kayıt hatalı ({e})") from e
        if not ad or not (-90.0 <= enlem <= 90.0) or not (-180.0 <= boylam <= 180.0):
            raise ValueError(f"{yol}: {i}. kayıt geçersiz ({ad!r}, {enlem}, {boylam})")
        takma = tuple(sorted({t.strip().lower() for t in k.get('takma_adlar', []) if t.strip()},
                             key=len, reverse=True))
        yerler.append(Yer(ad, enlem, boylam, str(k.get('tur', '')).strip().lower(), takma))
    return yerler


# "X'e git" ayrıştırma
_YONELME = r"(?:'|\s)?(?:y?[ae]|n[ae])"
_IRTIFA = r"(?:\s+(\d+(?:\.\d+)?)\s*m(?:\s+(?:irtifada|yükseklikte|irtifayla))?)?"
_FIIL = r"\s+(?:git|uç|ilerle|gel)"


def yer_komutu_coz(metin: str, yerler: List[Yer]) -> Optional[Tuple[Yer, float]]:
    """normalize edilmiş tam cümle "<yer>'e [N m [irtifada]] git" ise (yer, irtifa_m) döner"""
    metin = metin.strip()
    for yer in yerler:
        for ad in yer.takma_adlar:
            m = re.fullmatch(re.escape(ad) + _YONELME + _IRTIFA + _FIIL, metin)
            if m:
                return yer, float(m.group(1)) if m.group(1) else 0.0
    return None


# "en yakın hastaneye git" -> 'hastane'
TUR_BICIMLERI = {
    'hastane': ('hastaneye',),
    'eczane': ('eczaneye',),
    'benzinlik': ('benzinliğe', 'benzinlige', 'benzin istasyonuna', 'akaryakıt istasyonuna'),
    'polis': ('polise', 'karakola', 'polis merkezine'),
    'itfaiye': ('itfaiyeye', 'itfaiye istasyonuna'),
    'okul': ('okula',),
    'park': ('parka',),
    'market': ('markete',),
}
_TUR_RE = re.compile(
    r'(?:bana |buraya )?en yakın ('
    + '|'.join(sorted({b for bs in TUR_BICIMLERI.values() for b in bs}, key=len, reverse=True))
    + r')(?: kadar| doğru)?\s+(?:git|uç|götür|gidelim mi|gidelim|gider misin|uçar mısın|ilerle|gel)')


def yakin_yer_komutu_coz(metin: str) -> Optional[str]:
    """'en yakın hastaneye git' -> 'hastane'; eşleşmezse None"""
    m = _TUR_RE.fullmatch(metin.strip())
    if not m:
        return None
    for tur, bicimler in TUR_BICIMLERI.items():
        if m.group(1) in bicimler:
            return tur
    return None
