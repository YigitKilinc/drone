#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
protokol.py: Telsiz protokolü, sürüm 1 (telefon: mobil/lib/protokol/mesajlar.dart).

Tek WebSocket bağlantısı (ws://<PC>:8765/telsiz):
  - metin çerçevesi = JSON, her mesajda "tip"
  - ikili çerçeve   = ses parçası: [uint32 id LE][uint32 sıra LE][PCM16 LE mono 16 kHz]

Telefon -> köprü                         Köprü -> telefon
  merhaba {surum, token, rol, cihaz}       hos_geldin {rol, operator, yer_stt, ...}
  ping {t}                                 pong {t}
  metin {id, metin, kaynak}                komut {id, adimlar, aciklama, kaynak, ...}
  ptt_basla {id, yalnizca_stt?}            isleniyor {id, kayip_parca}
  <ikili ses parçaları>                    duyuldu {id, metin, kaynak, stt_ms}
  ptt_bitti {id, parca_sayisi}             anlasilmadi {id, sebep}
  ptt_iptal {id}                           geri_bildirim {id?, durum, mesaj}
  acil_dur {}                              hata {id?, kod, mesaj}

geri_bildirim.durum: yurutuyor | tamamlandi | reddedildi | hata | bilgi | acil_dur | telsiz_koptu
Telefon ROS'u, topic adlarını ya da executor'ın durum adlarını BİLMEZ; çeviri burada yapılır.
"""

import json
import struct
from typing import Any, Dict, Iterable, Optional, Tuple

PROTOKOL_SURUMU = 1
ORNEKLEME_HZ = 16000
ORNEK_BAYT = 2
SES_BASLIK = struct.Struct('<II')


def json_yaz(tip: str, **alanlar) -> str:
    return json.dumps({'tip': tip, **alanlar}, ensure_ascii=False)


def json_coz(ham: str) -> Optional[Dict[str, Any]]:
    try:
        m = json.loads(ham)
    except ValueError:
        return None
    return m if isinstance(m, dict) and isinstance(m.get('tip'), str) else None


def ses_parcasi_coz(cerceve: bytes) -> Optional[Tuple[int, int, bytes]]:
    """(konuşma_id, sıra, pcm) ya da bozuksa None."""
    if len(cerceve) < SES_BASLIK.size:
        return None
    kimlik, sira = SES_BASLIK.unpack_from(cerceve)
    pcm = cerceve[SES_BASLIK.size:]
    return (kimlik, sira, pcm) if len(pcm) % ORNEK_BAYT == 0 else None


# ------------------------------------------------------------------ executor durumu -> protokol
# mission_executor ve command_parser küçük harfli, llm/05_parser_node büyük harfli yayınlar.
YURUTME_DURUMLARI = {'kabul', 'yurutuyor', 'KALKIYOR', 'YURUTULUYOR', 'INIYOR', 'EVE_DONUYOR'}
DURGUN_DURUMLAR = {'tamamlandi', 'HAVADA', 'BEKLEMEDE'}   # bir adım bitti (sırada başka adım olabilir)
RED_DURUMLARI = {'reddedildi': 'reddedildi', 'hata': 'hata', 'REDDEDILDI': 'reddedildi', 'HATA': 'hata'}
ACIL_DURUMLARI = {'acil_dur', 'ACIL_DURDURULDU'}


# ------------------------------------------------------------------ komut açıklaması
_YONLER = {'ileri': 'ileri', 'geri': 'geri', 'sag': 'sağa', 'sol': 'sola', 'kuzey': 'kuzeye',
           'guney': 'güneye', 'dogu': 'doğuya', 'bati': 'batıya'}


def _sayi(v) -> str:
    v = float(v or 0.0)
    return str(int(v)) if v == int(v) else f'{v:g}'


def adim_aciklamasi(a: Dict[str, Any]) -> str:
    """DroneCommand alanlarından okunur Türkçe ('kuzeye 50 m git')."""
    k = a.get('komut', '')
    yon = _YONLER.get(a.get('yon', ''), a.get('yon', ''))
    metre = a.get('metre', 0.0)
    metin = {
        'kalk': lambda: f"{_sayi(metre)} m'ye kalk" if metre else 'kalk',
        'in': lambda: 'in',
        'yuksel': lambda: f'{_sayi(metre)} m yüksel',
        'alcal': lambda: f'{_sayi(metre)} m alçal',
        'irtifaya_cik': lambda: f'{_sayi(metre)} m irtifaya çık',
        'git_yon': lambda: f'{yon} {_sayi(metre)} m git' if metre else f"{yon} {_sayi(a.get('saniye'))} sn git",
        'don': lambda: (f"{'sola' if float(a.get('derece', 0)) < 0 or a.get('yon') == 'sol' else 'sağa'} "
                        f"{_sayi(abs(float(a.get('derece', 0))))}° dön"),
        'git_koordinat': lambda: f"koordinata git ({a.get('enlem', 0):.5f}, {a.get('boylam', 0):.5f})",
        'yakin_yere_git': lambda: f"en yakın {a.get('tur', '?')} noktasına git",
        'yere_git': lambda: f"{a.get('ad', '?')} konumuna git",
        'bekle': lambda: f"{_sayi(a.get('saniye'))} sn bekle",
        'hiz_ayarla': lambda: f"hızı {_sayi(a.get('mps'))} m/s yap",
        'eve_don': lambda: 'eve dön',
        'dur': lambda: 'dur',
    }.get(k, lambda: k or '?')()
    return metin


def adimlar_aciklamasi(adimlar: Iterable[Dict[str, Any]]) -> str:
    return ' → '.join(adim_aciklamasi(a) for a in adimlar)


# DroneCommand -> sözlük (yalnızca dolu alanlar)
_METIN_ALANLARI = ('komut', 'yon', 'tur', 'ad')
_SAYI_ALANLARI = ('metre', 'derece', 'enlem', 'boylam', 'saniye', 'mps')


def adim_sozlugu(cmd) -> Dict[str, Any]:
    a: Dict[str, Any] = {}
    for alan in _METIN_ALANLARI:
        v = str(getattr(cmd, alan, '') or '').strip()
        if v:
            a[alan] = v
    for alan in _SAYI_ALANLARI:
        v = float(getattr(cmd, alan, 0.0) or 0.0)
        if v:
            a[alan] = v
    return a
