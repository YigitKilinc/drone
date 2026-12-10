#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adım 3: fast-path (hızlı yol ve acil durum bypass motoru)"""

import re
import time
import os
import sys
from typing import Dict, Any, Optional, List, Tuple


# 1. adım 2'deki normalizasyon modülünü bağlama
import importlib.util
_LLM_DIZINI = os.path.dirname(os.path.abspath(__file__))
norm_path = os.path.join(_LLM_DIZINI, "02_turkce_normalizasyon.py")
spec = importlib.util.spec_from_file_location("normalizer", norm_path)
norm_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(norm_mod)
normalize_et = norm_mod.normalize_et
normalize = normalize_et

# acil kelimelerin tek kaynağı (stt filtresi de aynı listeyi kullanır)
if _LLM_DIZINI not in sys.path:
    sys.path.insert(0, _LLM_DIZINI)
from acil_kelimeler import ACIL_KELIMELER, acil_mi  # noqa: E402,F401


# 2. sabitler ve kelime havuzları

# cümlenin başında/sonunda anlam değiştirmeyen dolgu kelimeleri
DOLGU = frozenset({'lütfen', 'lutfen', 'hemen', 'şimdi', 'simdi', 'hadi', 'drone', 'tamam', 'haydi'})

# üçüncü tekil emir ekleri: "drone 10 metre yükselsin" -> "10 m yüksel"
EMIR_EKLERI = {
    'yükselsin': 'yüksel', 'alçalsın': 'alçal', 'tırmansın': 'tırman', 'çıksın': 'çık',
    'insin': 'in', 'kalksın': 'kalk', 'havalansın': 'havalan', 'gitsin': 'git',
    'uçsun': 'uç', 'dönsün': 'dön', 'beklesin': 'bekle'
}

# zincirli cümlede adımları ayıran bağlaç ("ardından", "daha sonra" normalizasyonda 'sonra' olur)
ZINCIR_AYRACI = re.compile(r'(?:\s+ve)?(?:\s+ondan)?\s+sonra\s+')

# sayı yakalama deseni
N = r'(\d+(?:\.\d+)?)'

# yön haritaları
DUNYA = {
    'kuzey': 'kuzey', 'kuzeye': 'kuzey',
    'güney': 'guney', 'guneye': 'guney', 'güneye': 'guney',
    'doğu': 'dogu', 'doguya': 'dogu', 'doğuya': 'dogu',
    'batı': 'bati', 'batiya': 'bati', 'batıya': 'bati'
}

GOVDE = {
    'ileri': 'ileri', 'ileriye': 'ileri',
    'geri': 'geri', 'geriye': 'geri',
    'sağ': 'sag', 'sag': 'sag', 'sağa': 'sag',
    'sol': 'sol', 'sola': 'sol'
}

YONLER = {**DUNYA, **GOVDE}
YON_RE = '(' + '|'.join(YONLER.keys()) + ')'

GIT = r'(?: (?:git|ilerle|uç))?'
YUKSEL = r'(?:yüksel|yukarı çık|tırman|yukarı)'
ALCAL = r'(?:alçal|aşağı in|aşağı|in)'
YONELME = r"m'(?:ye|ya|e|a)"


def _adim(**kw) -> Dict[str, Any]:
    """standart json çıktı biçimini oluşturur"""
    return {'adimlar': [kw]}


def _m(g: str) -> float:
    """sayı grubunu float'a çevirir"""
    return float(g)


# 3. kural tablosu (desen ve üretici çiftleri)
_KURALLAR = [
    # 1. kalkış (kalk)
    (r'(?:kalk|kalkış yap|havalan|kalkışa geç|uçuşa başla)',
     lambda m: _adim(komut='kalk')),
    (rf'{N} {YONELME} (?:kalk|havalan|kalkış yap)',
     lambda m: _adim(komut='kalk', irtifa_m=_m(m.group(1)))),
    (rf'{N} m (?:kalk|havalan|kalkış yap)',
     lambda m: _adim(komut='kalk', irtifa_m=_m(m.group(1)))),

    # 2. iniş (in)
    (r'(?:in|iniş yap|yere in|inişe geç|aşağı in ve dur)',
     lambda m: _adim(komut='in')),

    # 3. göreli yükselme (yuksel): "50 m yüksel", "yukarı 20 m çık"
    (rf'{N} m {YUKSEL}',
     lambda m: _adim(komut='yuksel', metre=_m(m.group(1)))),
    (rf'yukarı {N} m(?: çık)?',
     lambda m: _adim(komut='yuksel', metre=_m(m.group(1)))),
    (rf'irtifayı {N} m artır',
     lambda m: _adim(komut='yuksel', metre=_m(m.group(1)))),

    # 4. göreli alçalma (alcal): "20 m alçal", "aşağı 10 m in"
    (rf'{N} m {ALCAL}',
     lambda m: _adim(komut='alcal', metre=_m(m.group(1)))),
    (rf'aşağı {N} m(?: in)?',
     lambda m: _adim(komut='alcal', metre=_m(m.group(1)))),
    (rf'irtifayı {N} m azalt',
     lambda m: _adim(komut='alcal', metre=_m(m.group(1)))),

    # 5. mutlak irtifaya çıkış (irtifaya_cik): "500 m'ye çık", "irtifayı 100 m'ye getir"
    (rf'{N} {YONELME} (?:çık|yüksel|alçal|in|tırman)',
     lambda m: _adim(komut='irtifaya_cik', metre=_m(m.group(1)))),
    (rf"irtifayı {N} (?:{YONELME}|m) (?:çıkar|yap|ayarla|getir)",
     lambda m: _adim(komut='irtifaya_cik', metre=_m(m.group(1)))),
    (rf'{N} m irtifaya (?:çık|git|yüksel)',
     lambda m: _adim(komut='irtifaya_cik', metre=_m(m.group(1)))),

    # 6. yöne gitme (git_yon - mesafe bazlı ve değişken hız destekli)
    (rf'{YON_RE} {N} m{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(1)], metre=_m(m.group(2)))),
    (rf'{N} m {YON_RE}{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(2)], metre=_m(m.group(1)))),
    # değişken hız ile yöne gitme: "10 m s hızla kuzey 40 m git", "20 m ileri 6.94 m s ile git"
    (rf'{N} m s (?:hızla |hızında |ile )?{YON_RE} {N} m{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(2)], metre=_m(m.group(3)), hiz=_m(m.group(1)))),
    (rf'{N} m s (?:hızla |hızında |ile )?{N} m {YON_RE}{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(3)], metre=_m(m.group(2)), hiz=_m(m.group(1)))),
    (rf'{YON_RE} {N} m {N} m s(?: hızla| hızında| ile)?{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(1)], metre=_m(m.group(2)), hiz=_m(m.group(3)))),
    (rf'{N} m {YON_RE} {N} m s(?: hızla| hızında| ile)?{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(2)], metre=_m(m.group(1)), hiz=_m(m.group(3)))),
    # değişken hız ile yükselme/alçalma: "8 m s hızla 20 m yüksel"
    (rf'{N} m s (?:hızla |hızında |ile )?{N} m {YUKSEL}',
     lambda m: _adim(komut='yuksel', metre=_m(m.group(2)), hiz=_m(m.group(1)))),
    (rf'{N} m {YUKSEL} {N} m s(?: hızla| hızında| ile)?',
     lambda m: _adim(komut='yuksel', metre=_m(m.group(1)), hiz=_m(m.group(2)))),
    (rf'{N} m s (?:hızla |hızında |ile )?{N} m {ALCAL}',
     lambda m: _adim(komut='alcal', metre=_m(m.group(2)), hiz=_m(m.group(1)))),

    # 7. yöne gitme (git_yon - Süre/Zaman bazlı)
    (rf'{YON_RE} {N} saniye{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(1)], saniye=_m(m.group(2)))),
    (rf'{N} saniye {YON_RE}{GIT}',
     lambda m: _adim(komut='git_yon', yon=YONLER[m.group(2)], saniye=_m(m.group(1)))),

    # 8. dönüş (don): "sağa 90 ° dön", "sola dön" (varsayılan 90.0)
    (rf'(sağa|sağ|sola|sol) {N} ° dön',
     lambda m: _adim(komut='don', yon=GOVDE[m.group(1)], derece=_m(m.group(2)))),
    (rf'{N} ° (sağa|sağ|sola|sol) dön',
     lambda m: _adim(komut='don', yon=GOVDE[m.group(2)], derece=_m(m.group(1)))),
    (r'(sağa|sağ|sola|sol) dön',
     lambda m: _adim(komut='don', yon=GOVDE[m.group(1)], derece=90.0)),

    # 9. eve dönüş (eve_don)
    (r'(?:eve dön|eve git|üsse dön|kalkış noktasına dön|başlangıç noktasına dön|eve geri dön)',
     lambda m: _adim(komut='eve_don')),

    # 10. bekleme (bekle)
    (rf'{N} saniye bekle',
     lambda m: _adim(komut='bekle', saniye=_m(m.group(1)))),

    # 11. kalıcı hız ayarlama (hiz_ayarla)
    (rf'(?:uçuş hızını|hızını|hızı) {N}(?: m s| m saniye)? (?:olarak )?(?:yap|ayarla|belirle)',
     lambda m: _adim(komut='hiz_ayarla', mps=_m(m.group(1)))),
]

# modül yüklenirken tüm regex kalıplarını tek seferde önceden derliyoruz (re.compile)
_DERLENMIS: List[Tuple[re.Pattern, Any]] = []
for desen, uretici in _KURALLAR:
    _DERLENMIS.append((re.compile(desen), uretici))


# 4. kontrol ve çözüm fonksiyonları

# acil_mi() artık acil_kelimeler.py'den gelir (yukarıdaki import)


def _dolgu_temizle(metin: str) -> str:
    """cümlenin başındaki ve sonundaki nezaket/dolgu sözcüklerini temizler"""
    tokenler = metin.split()
    while len(tokenler) > 0 and tokenler[0] in DOLGU:
        tokenler.pop(0)
    while len(tokenler) > 0 and tokenler[-1] in DOLGU:
        tokenler.pop()
    return ' '.join(tokenler)


def coz(metin: str) -> Optional[Dict[str, Any]]:
    """normalize edilmiş metni komut sözlüğüne çevirir; eşleşmezse None (llm'e gider)"""
    if not metin or not metin.strip():
        return None

    # 1. acil kelime kontrolü
    if acil_mi(metin):
        return _adim(komut='dur')

    # 2. baştaki ve sondaki dolguları temizleme, emir eklerini sadeleştirme
    temiz = ' '.join(EMIR_EKLERI.get(t, t) for t in _dolgu_temizle(metin).split())

    # 3. tek adımlık komut
    tek = _tek_adim(temiz)
    if tek is not None:
        return tek

    # 4. zincirli komut: "önce X sonra Y"; adımların HEPSİ tanınmazsa cümle llm'e gider
    parcalar = ZINCIR_AYRACI.split(re.sub(r'^önce\s+', '', temiz))
    if len(parcalar) < 2:
        return None
    adimlar = []
    for parca in parcalar:
        sonuc = _tek_adim(_dolgu_temizle(parca))
        if sonuc is None:
            return None
        adimlar.extend(sonuc['adimlar'])
    return {'adimlar': adimlar}


def _tek_adim(metin: str) -> Optional[Dict[str, Any]]:
    """önceden derlenmiş kuralları sırayla dener"""
    for desen, uretici in _DERLENMIS:
        m = desen.fullmatch(metin)
        if m is not None:
            return uretici(m)
    return None


def fast_path_coz(ham_metin: str, normalize_uygula: bool = True) -> Optional[Dict[str, Any]]:
    """kullanıcıdan gelen ham metni alır, gerekirse normalize eder ve coz() çağırır"""
    if not ham_metin or not ham_metin.strip():
        return None
    if acil_mi(ham_metin):
        return _adim(komut='dur')
    metin = normalize_et(ham_metin) if normalize_uygula else ham_metin
    return coz(metin)


# 5. repo ile birebir aynı test suite (32 basit + 12 karmaşık)

if __name__ == "__main__":
    import json

    print("=" * 70)
    print(" 🚀 FAST-PATH TEST SUITE (Repo Standartları + Süre Desteği)")
    print("=" * 70)

    # repodaki 32 temel basit komut + süreli uçuş vakası
    BASIT_TESTLER = [
        ('kalk', {'komut': 'kalk'}),
        ('kalkış yap', {'komut': 'kalk'}),
        ('havalan', {'komut': 'kalk'}),
        ('on metreye kalk', {'komut': 'kalk', 'irtifa_m': 10.0}),
        ('in', {'komut': 'in'}),
        ('iniş yap', {'komut': 'in'}),
        ('lütfen yere in', {'komut': 'in'}),
        ('beş yüz metre yüksel', {'komut': 'yuksel', 'metre': 500.0}),
        ('20 metre yukarı çık', {'komut': 'yuksel', 'metre': 20.0}),
        ('elli metre tırman', {'komut': 'yuksel', 'metre': 50.0}),
        ('yukarı 15 metre', {'komut': 'yuksel', 'metre': 15.0}),
        ('yirmi metre alçal', {'komut': 'alcal', 'metre': 20.0}),
        ('10 metre aşağı in', {'komut': 'alcal', 'metre': 10.0}),
        ('aşağı 5 metre', {'komut': 'alcal', 'metre': 5.0}),
        ('yüz metreye çık', {'komut': 'irtifaya_cik', 'metre': 100.0}),
        ('30 metreye in', {'komut': 'irtifaya_cik', 'metre': 30.0}),
        ('irtifayı elli metreye getir', {'komut': 'irtifaya_cik', 'metre': 50.0}),
        ('kuzeye 50 metre git', {'komut': 'git_yon', 'yon': 'kuzey', 'metre': 50.0}),
        ('kuzeye 50 saniye git', {'komut': 'git_yon', 'yon': 'kuzey', 'saniye': 50.0}),
        ('güneye yüz metre git', {'komut': 'git_yon', 'yon': 'guney', 'metre': 100.0}),
        ('200 metre doğuya git', {'komut': 'git_yon', 'yon': 'dogu', 'metre': 200.0}),
        ('batıya 70 metre uç', {'komut': 'git_yon', 'yon': 'bati', 'metre': 70.0}),
        ('ileri 30 metre', {'komut': 'git_yon', 'yon': 'ileri', 'metre': 30.0}),
        ('15 metre geri git', {'komut': 'git_yon', 'yon': 'geri', 'metre': 15.0}),
        ('sağa 10 metre git', {'komut': 'git_yon', 'yon': 'sag', 'metre': 10.0}),
        ('sağa doksan derece dön', {'komut': 'don', 'yon': 'sag', 'derece': 90.0}),
        ('45 derece sola dön', {'komut': 'don', 'yon': 'sol', 'derece': 45.0}),
        ('sola dön', {'komut': 'don', 'yon': 'sol', 'derece': 90.0}),
        ('eve dön', {'komut': 'eve_don'}),
        ('beş saniye bekle', {'komut': 'bekle', 'saniye': 5.0}),
        ('36 km/saat hızla kuzeye 40 metre git', {'komut': 'git_yon', 'yon': 'kuzey', 'metre': 40.0, 'hiz': 10.0}),
        ('20 metre ileri 25 km/sa ile git', {'komut': 'git_yon', 'yon': 'ileri', 'metre': 20.0, 'hiz': 6.94}),
        ('8 m/sn hızla 20 metre yüksel', {'komut': 'yuksel', 'metre': 20.0, 'hiz': 8.0}),
        ('hızı 10 m/s yap', {'komut': 'hiz_ayarla', 'mps': 10.0}),
        ('dur', {'komut': 'dur'}),
        ('acil', {'komut': 'dur'}),
        ('hemen iptal', {'komut': 'dur'}),
    ]

    # repodaki 12 karmaşık komut (fast-path bunları llm'e devretmelidir -> None)
    KARMASIK_TESTLER = [
        '5 saniye sonra in',
        'önce 20 metre yüksel sonra en yakın hastaneye git',
        'kalk ve otuz metre ileri git',
        'biraz yükselsene kırk metre kadar',
        'yüksekliği iki yüz metreye ayarla',
        'batı tarafına doğru seksen metre uç',
        'kendi etrafında sağa kırk beş derece dön',
        'geldiğin yere geri dön',
        'en yakın hastaneye git',
        'bugün hava nasıl',
        'yüz metre yükselip doğuya iki yüz metre git',
        'geri dön',
        'ileri git',
    ]

    # zincirli ve emir ekli komutlar
    def _a(komut, **kw):
        return {'komut': komut, **kw}

    ZINCIR_TESTLER = [
        ('drone 10 metre yükselsin', [_a('yuksel', metre=10.0)]),
        ('5 metre alçalsın', [_a('alcal', metre=5.0)]),
        ('drone insin', [_a('in')]),
        ('önce 10 metre Yüksel sonra 5 metre alçal', [_a('yuksel', metre=10.0), _a('alcal', metre=5.0)]),
        ('önce 20 metre yüksel sonra kuzeye 50 metre git',
         [_a('yuksel', metre=20.0), _a('git_yon', yon='kuzey', metre=50.0)]),
        ('kalk, ardından 10 metre yüksel ve sonra in',
         [_a('kalk'), _a('yuksel', metre=10.0), _a('in')]),
        ('drone 10 metre yükselsin daha sonra eve dönsün', [_a('yuksel', metre=10.0), _a('eve_don')]),
    ]

    basarili = 0
    toplam_test = len(BASIT_TESTLER) + len(KARMASIK_TESTLER) + len(ZINCIR_TESTLER)

    t0 = time.perf_counter()

    # 1. basit komut testleri
    for cumle, beklenen in BASIT_TESTLER:
        norm = normalize(cumle)
        sonuc = coz(norm)
        eslesti = (sonuc == {'adimlar': [beklenen]})
        if eslesti:
            basarili += 1
        else:
            print(f"❌ [Hata - Basit] '{cumle}' (Normalize: '{norm}')")
            print(f"   -> Çıktı:    {sonuc}")
            print(f"   -> Beklenen: {{'adimlar': [{beklenen}]}}")

    # 2. karmaşık komut testleri (llm'e devir)
    for cumle in KARMASIK_TESTLER:
        norm = normalize(cumle)
        sonuc = coz(norm)
        eslesti = (sonuc is None)
        if eslesti:
            basarili += 1
        else:
            print(f"❌ [Hata - Karmaşık] '{cumle}' (Normalize: '{norm}')")
            print(f"   -> Çıktı: {sonuc} (Beklenen: None -> LLM)")

    # 3. zincirli ve emir ekli komut testleri
    for cumle, beklenen in ZINCIR_TESTLER:
        sonuc = coz(normalize(cumle))
        if sonuc == {'adimlar': beklenen}:
            basarili += 1
        else:
            print(f"❌ [Hata - Zincir] '{cumle}' -> {sonuc} (Beklenen: {beklenen})")

    dt_ms = (time.perf_counter() - t0) * 1000

    print(f"\n📊 SONUÇ: {basarili}/{toplam_test} test başarılı geçti!")
    print(f"⚡ Toplam Süre: {dt_ms:.2f} ms (Ortalama: {dt_ms / toplam_test * 1000:.2f} µs/cümle)")
    print("=" * 70)
