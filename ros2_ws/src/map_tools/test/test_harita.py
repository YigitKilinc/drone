# -*- coding: utf-8 -*-
"""map_tools birim testleri: ağa çıkmaz (http sahte, sağlayıcı sahte)"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from map_tools import saglayicilar  # noqa: E402
from map_tools.onbellek import OnbellekliSaglayici  # noqa: E402
from map_tools.saglayicilar import (  # noqa: E402
    OSMSaglayici, YerelSaglayici, ZincirSaglayici, overpass_adaylari, overpass_sorgusu,
)
from map_tools.yer import HaritaHatasi, Yer, YerSaglayici, haversine_m  # noqa: E402
from map_tools.yer_cozucu import Konum, YerCozucu  # noqa: E402

YER_DOSYASI = os.path.join(os.path.dirname(__file__), '..', '..', 'mission_executor', 'config', 'yerler.json')
ORIJIN = (39.9120, 32.8080)


class Sahte(YerSaglayici):
    ad = 'sahte'

    def __init__(self, yer=None, hata=None):
        self.yer, self.hata, self.cagri = yer, hata, 0

    def _don(self, *a):
        self.cagri += 1
        if self.hata:
            raise self.hata
        return self.yer

    en_yakin = ara = _don


def yer(m=200.0):
    return Yer('Örnek', 39.914, 32.809, m, 'sahte')


# yer_cozucu
def test_yere_git_koordinata_ve_seyir_irtifasina_cevrilir():
    c = YerCozucu(Sahte(yer()), seyir_irtifasi_m=30)
    z = c.coz([{'komut': 'yere_git', 'ad': 'armada'}], Konum(*ORIJIN, irtifa_m=10))
    assert z.basarili
    assert z.adimlar == [{'komut': 'irtifaya_cik', 'metre': 30.0},
                         {'komut': 'git_koordinat', 'enlem': 39.914, 'boylam': 32.809}]
    assert 'Örnek' in z.mesajlar[0]


def test_zaten_yuksekte_ise_irtifa_eklenmez():
    c = YerCozucu(Sahte(yer()), seyir_irtifasi_m=30)
    z = c.coz([{'komut': 'yakin_yere_git', 'tur': 'hastane'}], Konum(*ORIJIN, irtifa_m=40))
    assert [a['komut'] for a in z.adimlar] == ['git_koordinat']


def test_onceki_adimin_irtifasi_hesaba_katilir():
    c = YerCozucu(Sahte(yer()), seyir_irtifasi_m=30)
    z = c.coz([{'komut': 'irtifaya_cik', 'metre': 35.0}, {'komut': 'yere_git', 'ad': 'x y'}],
              Konum(*ORIJIN, irtifa_m=5))
    assert [a['komut'] for a in z.adimlar] == ['irtifaya_cik', 'git_koordinat']


@pytest.mark.parametrize('saglayici, parca', [
    (Sahte(None), 'bulunamadı'),
    (Sahte(yer(900)), 'sınır'),
    (Sahte(hata=HaritaHatasi('harita servisine ulaşılamadı (URLError)')), 'ulaşılamadı'),
])
def test_hatada_tum_liste_reddedilir(saglayici, parca):
    z = YerCozucu(saglayici, en_uzak_m=300).coz(
        [{'komut': 'kalk'}, {'komut': 'yere_git', 'ad': 'armada'}], Konum(*ORIJIN))
    assert not z.basarili and parca in z.hata


def test_bilinmeyen_tur_reddedilir():
    z = YerCozucu(Sahte(yer())).coz([{'komut': 'yakin_yere_git', 'tur': 'kafe'}], Konum(*ORIJIN))
    assert not z.basarili and 'kafe' in z.hata


def test_harita_disi_liste_gerekli_degil():
    c = YerCozucu(Sahte(yer()))
    assert not c.gerekli_mi([{'komut': 'kalk'}, {'komut': 'git_yon', 'yon': 'kuzey', 'metre': 10}])
    assert c.gerekli_mi([{'komut': 'git_koordinat', 'enlem': 1, 'boylam': 1}])


def test_gps_yoksa_uyari():
    z = YerCozucu(Sahte(yer())).coz([{'komut': 'yere_git', 'ad': 'ab'}], Konum(*ORIJIN, gps=False))
    assert any('GPS yok' in m for m in z.mesajlar)


# yerel sağlayıcı
def test_yerel_ad_ve_tur():
    s = YerelSaglayici(YER_DOSYASI)
    a = s.ara("Armada", *ORIJIN, 3000)
    assert a.ad == 'Armada AVM' and 150 < a.mesafe_m < 300
    h = s.en_yakin('hastane', *ORIJIN, 3000)
    assert h.ad.startswith('TEST Hastanesi')
    assert s.ara('olmayan yer', *ORIJIN, 3000) is None
    assert s.ara('anıtkabir', *ORIJIN, 1000) is None  # yarıçap dışı


# osm (sahte http)
def test_overpass_sorgusu_ve_ayristirma():
    q = overpass_sorgusu(['shop=supermarket', 'shop=convenience'], 39.9, 32.8, 1500.4, 8)
    assert q == ('[out:json][timeout:8];(nwr(around:1500,39.9,32.8)["shop"="supermarket"];'
                 'nwr(around:1500,39.9,32.8)["shop"="convenience"];);out center tags 50;')
    cevap = {'elements': [
        {'type': 'node', 'lat': 1.0, 'lon': 2.0, 'tags': {'name': 'A', 'name:tr': 'A-tr'}},
        {'type': 'way', 'center': {'lat': 3.0, 'lon': 4.0}, 'tags': {}},
        {'type': 'relation', 'tags': {'name': 'merkezsiz'}},
    ]}
    assert list(overpass_adaylari(cevap)) == [('A-tr', 1.0, 2.0), ('', 3.0, 4.0)]


def test_osm_en_yakin_ve_ara(monkeypatch):
    istekler = []

    def sahte_json_iste(url, zaman_asimi, **kw):
        istekler.append((url, kw))
        if 'overpass' in url:
            return {'elements': [{'type': 'way', 'center': {'lat': 39.9135, 'lon': 32.8065}, 'tags': {}},
                                 {'type': 'node', 'lat': 39.95, 'lon': 32.9, 'tags': {'name': 'Uzak'}}]}
        return [{'lat': '39.9135', 'lon': '32.8096', 'name': 'Armada'},
                {'lat': '39.99', 'lon': '32.99', 'display_name': 'Başka, Ankara'}]

    monkeypatch.setattr(saglayicilar, 'json_iste', sahte_json_iste)
    s = OSMSaglayici()
    s._nominatim_sinir.bekle = lambda: None
    h = s.en_yakin('hastane', *ORIJIN, 3000)
    assert h.ad == 'hastane' and h.kaynak == 'osm'  # adsız -> tür adı
    assert b'amenity%22%3D%22hospital' in istekler[0][1]['veri']
    a = s.ara('armada', *ORIJIN, 3000)
    assert a.ad == 'Armada'
    assert istekler[1][1]['params']['bounded'] == 1
    assert 'User-Agent' in istekler[1][1]['basliklar']


# önbellek / zincir
def test_onbellek_hata_saklamaz_none_saklar():
    ic = Sahte(None)
    o = OnbellekliSaglayici(ic, sure_s=600, saat=lambda: 0.0)
    assert o.ara('x', *ORIJIN, 1000) is None and o.ara('X', *ORIJIN, 1000) is None
    assert ic.cagri == 1
    ic2 = Sahte(hata=HaritaHatasi('yok'))
    o2 = OnbellekliSaglayici(ic2, saat=lambda: 0.0)
    for _ in range(2):
        with pytest.raises(HaritaHatasi):
            o2.ara('x', *ORIJIN, 1000)
    assert ic2.cagri == 2


def test_onbellek_mesafeyi_yeniden_hesaplar():
    o = OnbellekliSaglayici(Sahte(yer(123.0)), saat=lambda: 0.0)
    o.ara('a', *ORIJIN, 1000)
    tekrar = o.ara('a', *ORIJIN, 1000)
    assert tekrar.mesafe_m == pytest.approx(haversine_m(*ORIJIN, 39.914, 32.809))


def test_zincir_ilk_bulani_doner_hata_varsa_sonrakini_dener():
    z = ZincirSaglayici([Sahte(hata=HaritaHatasi('x')), Sahte(None), Sahte(yer())])
    assert z.ara('a', *ORIJIN, 1000).ad == 'Örnek'
    with pytest.raises(HaritaHatasi):
        ZincirSaglayici([Sahte(None), Sahte(hata=HaritaHatasi('son'))]).ara('a', *ORIJIN, 1000)


def test_yerler_json_gecerli():
    with open(YER_DOSYASI, encoding='utf-8') as f:
        assert len(json.load(f)['yerler']) > 0
