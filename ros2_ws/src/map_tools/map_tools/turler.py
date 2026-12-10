#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""turler.py: yakin_yere_git {tur} -> sağlayıcı etiketleri"""

TURLER = {
    'hastane':   {'osm': ['amenity=hospital'], 'google': ['hospital'], 'ad': 'hastane'},
    'eczane':    {'osm': ['amenity=pharmacy'], 'google': ['pharmacy'], 'ad': 'eczane'},
    'benzinlik': {'osm': ['amenity=fuel'], 'google': ['gas_station'], 'ad': 'benzinlik'},
    'polis':     {'osm': ['amenity=police'], 'google': ['police'], 'ad': 'polis merkezi'},
    'itfaiye':   {'osm': ['amenity=fire_station'], 'google': ['fire_station'], 'ad': 'itfaiye'},
    'okul':      {'osm': ['amenity=school'], 'google': ['school'], 'ad': 'okul'},
    'park':      {'osm': ['leisure=park'], 'google': ['park'], 'ad': 'park'},
    'market':    {'osm': ['shop=supermarket', 'shop=convenience'],
                  'google': ['supermarket', 'grocery_store'], 'ad': 'market'},
}


def tur_bilgisi(tur: str) -> dict:
    try:
        return TURLER[tur]
    except KeyError:
        raise KeyError(f"bilinmeyen yer türü: {tur}") from None
