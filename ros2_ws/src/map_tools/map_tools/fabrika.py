#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fabrika.py: 'saglayici' parametresinden sağlayıcı kurar"""

from typing import Optional

from map_tools.onbellek import OnbellekliSaglayici
from map_tools.saglayicilar import GoogleSaglayici, OSMSaglayici, YerelSaglayici, ZincirSaglayici
from map_tools.yer import YerSaglayici


def varsayilan_yer_dosyasi() -> str:
    from ament_index_python.packages import get_package_share_directory
    import os
    return os.path.join(get_package_share_directory('mission_executor'), 'config', 'yerler.json')


def saglayici_olustur(ad: str, zaman_asimi: float = 8.0, onbellek_s: float = 600.0,
                      yer_dosyasi: Optional[str] = None) -> YerSaglayici:
    parcalar = []
    for parca in (p.strip().lower() for p in ad.split(',') if p.strip()):
        if parca == 'yerel':
            parcalar.append(YerelSaglayici(yer_dosyasi or varsayilan_yer_dosyasi()))
        elif parca == 'osm':
            parcalar.append(OSMSaglayici(zaman_asimi))
        elif parca == 'google':
            parcalar.append(GoogleSaglayici(zaman_asimi))
        else:
            raise ValueError(f"bilinmeyen harita sağlayıcısı: '{parca}' (yerel|osm|google)")
    if not parcalar:
        raise ValueError("harita sağlayıcısı boş")
    saglayici = parcalar[0] if len(parcalar) == 1 else ZincirSaglayici(parcalar)
    return OnbellekliSaglayici(saglayici, onbellek_s) if onbellek_s > 0 else saglayici
