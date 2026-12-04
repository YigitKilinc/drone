#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""acil_kelimeler.py: acil durdurma kelimelerinin tek kaynağı"""

import re

ACIL_KELIMELER = frozenset({
    'dur', 'durun', 'dursun', 'dursana',
    'durdur', 'durdurun',
    'stop',
    'acil',
    'iptal',
    'vazgeç', 'vazgec',
    'fren',
})

_NOKTALAMA = re.compile(r"[^\w\s]")


def tr_kucuk(metin: str) -> str:
    """türkçe küçük harf: python'da 'İ'.lower() 'i' + birleşik nokta verir, 'I' -> 'i' olur"""
    return metin.replace('İ', 'i').replace('I', 'ı').lower()


def kelimeler(metin: str) -> list:
    """küçük harfe çevrilmiş, noktalaması atılmış kelime listesi"""
    return _NOKTALAMA.sub(' ', tr_kucuk(metin or '')).split()


def acil_mi(metin: str) -> bool:
    """metinde acil durdurma kelimesi varsa True"""
    return not ACIL_KELIMELER.isdisjoint(kelimeler(metin))


if __name__ == '__main__':
    ornekler = {
        'DUR!': True, 'Durun lütfen': True, 'fren yap': True, 'Vazgeç.': True,
        'İPTAL': True, 'acil dur': True, 'durum nedir': False, 'kuzeye 50 m git': False,
    }
    hata = 0
    for cumle, beklenen in ornekler.items():
        sonuc = acil_mi(cumle)
        if sonuc != beklenen:
            hata += 1
            print(f'❌ {cumle!r}: {sonuc} (beklenen {beklenen})')
    print(f'{len(ornekler) - hata}/{len(ornekler)} geçti')
