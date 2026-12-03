# -*- coding: utf-8 -*-
"""
Telsiz köprüsü testleri: GERÇEK soket üzerinden telefonu taklit eden istemci + sahte ROS.
Ağa (internete) çıkmaz; yalnızca 127.0.0.1. Ek paket gerekmez (pytest-asyncio yok).
"""

import asyncio
import base64
import json
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from mobile_bridge.kopru import ACIL_METIN, Kopru  # noqa: E402
from mobile_bridge.protokol import adimlar_aciklamasi, ses_parcasi_coz  # noqa: E402
from mobile_bridge.ws import kabul_anahtari, sunucu_baslat  # noqa: E402


# ------------------------------------------------------------------ sahte ROS ve telefon
class SahteRos:
    def __init__(self):
        self.metinler, self.sesler, self.acil = [], [], 0

    def metin_yayinla(self, metin):
        self.metinler.append(metin)

    def ses_metni_yayinla(self, metin, konusma_s):
        self.sesler.append((metin, konusma_s))

    def acil_dur_yayinla(self):
        self.acil += 1


class Telefon:
    """Maskeli çerçeveler yollayan minimal WebSocket istemcisi (Flutter'ın yaptığı gibi)."""

    async def baglan(self, port, yol='/telsiz'):
        self.r, self.w = await asyncio.open_connection('127.0.0.1', port)
        anahtar = base64.b64encode(os.urandom(16)).decode()
        self.w.write((f'GET {yol} HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                      f'Sec-WebSocket-Key: {anahtar}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        baslik = (await self.r.readuntil(b'\r\n\r\n')).decode()
        assert baslik.startswith('HTTP/1.1 101'), baslik
        assert kabul_anahtari(anahtar) in baslik
        return self

    def _cerceve(self, opkod, veri):
        maske = os.urandom(4)
        n = len(veri)
        baslik = (struct.pack('!BB', 0x80 | opkod, 0x80 | n) if n < 126
                  else struct.pack('!BBH', 0x80 | opkod, 0x80 | 126, n))
        self.w.write(baslik + maske + bytes(b ^ maske[i % 4] for i, b in enumerate(veri)))

    def yolla(self, tip, **alanlar):
        self._cerceve(0x1, json.dumps({'tip': tip, **alanlar}).encode())

    def ses(self, kimlik, sira, pcm):
        self._cerceve(0x2, struct.pack('<II', kimlik, sira) + pcm)

    async def al(self, zaman=2.0):
        b1, b2 = await asyncio.wait_for(self.r.readexactly(2), zaman)
        n = b2 & 0x7F
        if n == 126:
            (n,) = struct.unpack('!H', await self.r.readexactly(2))
        veri = await self.r.readexactly(n)
        if b1 & 0x0F == 0x8:
            return {'tip': '__kapandi__', 'kod': struct.unpack('!H', veri[:2])[0] if veri else None}
        return json.loads(veri)

    async def bekle(self, tip, zaman=2.0):
        """'tip' gelene kadar diğerlerini atla (ör. herkese giden bilgiler)."""
        while True:
            m = await self.al(zaman)
            if m['tip'] == tip:
                return m

    async def merhaba(self, token='T', rol='operator'):
        self.yolla('merhaba', surum=1, token=token, rol=rol, cihaz='test')
        return await self.al()

    def kapat(self):
        self.w.close()


def calistir(senaryo, **kopru_ayari):
    """Köprüyü rastgele portta açıp senaryoyu (async) çalıştırır."""
    async def ana():
        ros = SahteRos()
        ayar = dict(token='T', bitis_sessizlik_s=0.1, acil_onay_s=0.3, komut_bekleme_s=1.0)
        ayar.update(kopru_ayari)
        kopru = Kopru(ros, **ayar)
        sunucu = await sunucu_baslat(kopru.baglanti, '127.0.0.1', 0)
        port = sunucu.sockets[0].getsockname()[1]
        bekci = asyncio.ensure_future(kopru.bekci(0.05))
        try:
            await senaryo(port, kopru, ros)
        finally:
            bekci.cancel()
            sunucu.close()
            kopru.kapat()
    asyncio.run(ana())


async def bir_an():
    await asyncio.sleep(0.05)


# ------------------------------------------------------------------ bağlantı ve yetki
def test_yanlis_token_reddedilir():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        assert (await t.merhaba(token='yanlis')) == {'tip': 'hata', 'kod': 'yetkisiz', 'mesaj': 'token yanlış'}
        assert (await t.al())['tip'] == '__kapandi__'
    calistir(s)


def test_yanlis_yol_404():
    async def s(port, kopru, ros):
        r, w = await asyncio.open_connection('127.0.0.1', port)
        w.write(b'GET /baska HTTP/1.1\r\nHost: x\r\n\r\n')
        assert (await r.readline()).startswith(b'HTTP/1.1 404')
        w.close()
    calistir(s)


def test_tek_operator_ikincisi_izleyici_ve_ping():
    async def s(port, kopru, ros):
        a = await Telefon().baglan(port)
        h = await a.merhaba()
        assert h['tip'] == 'hos_geldin' and h['rol'] == 'operator' and h['yer_stt'] is False
        b = await Telefon().baglan(port)
        assert (await b.merhaba())['rol'] == 'izleyici'
        b.yolla('metin', id=5, metin='kalk')
        assert (await b.al()) == {'tip': 'hata', 'id': 5, 'kod': 'izleyici',
                                  'mesaj': 'izleyici komut veremez (yalnızca ACİL DUR)'}
        assert ros.metinler == []
        b.yolla('ping', t=123)
        assert (await b.al()) == {'tip': 'pong', 't': 123}
    calistir(s)


# ------------------------------------------------------------------ metin turu
def test_metin_komut_yurutme_tamamlandi():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('metin', id=7, metin='kuzeye 50 metre git', kaynak='klavye')
        await bir_an()
        assert ros.metinler == ['kuzeye 50 metre git']
        kopru.ros_komut([{'komut': 'git_yon', 'yon': 'kuzey', 'metre': 50.0}], 'kuzey 50 m git', 'hizli_yol', False)
        k = await t.al()
        assert k['tip'] == 'komut' and k['id'] == 7 and k['aciklama'] == 'kuzeye 50 m git'
        kopru.ros_geri_bildirim('YURUTULUYOR', 'Komut işlendi (hizli_yol): 1 adım.')   # yok sayılır
        kopru.ros_geri_bildirim('YURUTULUYOR', 'kuzey yönünde 50.0 m ilerleniyor.')
        assert (await t.al()) == {'tip': 'geri_bildirim', 'id': 7, 'durum': 'yurutuyor',
                                  'mesaj': 'kuzey yönünde 50.0 m ilerleniyor.'}
        kopru.ros_geri_bildirim('HAVADA', "'git_yon' adımı tamamlandı.")
        assert (await t.al())['durum'] == 'yurutuyor'
        assert (await t.al()) == {'tip': 'geri_bildirim', 'id': 7, 'durum': 'tamamlandi', 'mesaj': ''}
        assert kopru.aktif is None
    calistir(s)


def test_cok_adimda_havada_sonrasi_yeni_adim_turu_bitirmez():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('metin', id=1, metin='kalk ve yüksel')
        await bir_an()
        kopru.ros_komut([{'komut': 'kalk', 'metre': 3.0}, {'komut': 'yuksel', 'metre': 5.0}], 'm', 'llm', False)
        await t.bekle('komut')
        kopru.ros_geri_bildirim('HAVADA', "'kalk' adımı tamamlandı.")
        kopru.ros_geri_bildirim('YURUTULUYOR', "'yuksel': hedef irtifa 8.0 m.")   # 1.5 sn dolmadan
        await asyncio.sleep(0.2)
        assert kopru.aktif is not None                     # bitiş zamanlayıcısı iptal edildi
    calistir(s)


def test_parser_anlamazsa_anlasilmadi_executor_reddederse_reddedildi():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('metin', id=2, metin='bugün hava nasıl')
        await bir_an()
        kopru.ros_geri_bildirim('REDDEDILDI', "Anlaşılamadı: 'bugün hava nasıl'")
        assert (await t.al()) == {'tip': 'anlasilmadi', 'id': 2, 'sebep': "Anlaşılamadı: 'bugün hava nasıl'"}
        t.yolla('metin', id=3, metin='kuzeye 80 metre git')
        await bir_an()
        kopru.ros_komut([{'komut': 'git_yon'}], 'm', 'hizli_yol', False)
        await t.bekle('komut')
        kopru.ros_geri_bildirim('REDDEDILDI', 'Tek adımda maksimum 50 m gidilebilir')
        assert (await t.al()) == {'tip': 'geri_bildirim', 'id': 3, 'durum': 'reddedildi',
                                  'mesaj': 'Tek adımda maksimum 50 m gidilebilir'}
    calistir(s)


def test_parser_cevap_vermezse_zaman_asimi():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('metin', id=4, metin='kalk')
        m = await t.al(zaman=3)
        assert m['tip'] == 'anlasilmadi' and 'parser' in m['sebep']
    calistir(s, komut_bekleme_s=0.2)


def test_kendi_acil_mesaji_komut_sayilmaz():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('metin', id=9, metin='kalk')
        await bir_an()
        kopru.ros_komut([{'komut': 'dur'}], ACIL_METIN, 'acil', False)
        await bir_an()
        assert kopru.aktif.asama == 'komut'                # hâlâ parser bekleniyor
    calistir(s)


def test_yerel_yurutucu_durumlari():
    """mission_executor'ın küçük harfli durumları: tur kapanır, ACİL DUR onaylanır."""
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('metin', id=5, metin='20 metre yüksel')
        await bir_an()
        kopru.ros_komut([{'komut': 'yuksel', 'metre': 20.0}], '20 m yüksel', 'hizli_yol', False)
        assert (await t.al())['tip'] == 'komut'
        for durum in ('kabul', 'yurutuyor', 'tamamlandi'):
            kopru.ros_geri_bildirim(durum, durum)
        assert [(await t.al())['durum'] for _ in range(3)] == ['yurutuyor'] * 3
        assert (await t.al()) == {'tip': 'geri_bildirim', 'id': 5, 'durum': 'tamamlandi', 'mesaj': ''}
        t.yolla('acil_dur')
        await bir_an()
        kopru.ros_geri_bildirim('acil_dur', 'duruyorum')
        assert (await t.al()) == {'tip': 'geri_bildirim', 'acil': True, 'durum': 'acil_dur', 'mesaj': 'duruyorum'}
    calistir(s, bitis_sessizlik_s=0.1)


# ------------------------------------------------------------------ ACİL DUR
def test_acil_dur_onayi_ve_zaman_asimi():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('acil_dur')
        await bir_an()
        assert ros.acil == 1
        kopru.ros_geri_bildirim('ACIL_DURDURULDU', 'Acil durdurma tetiklendi. Drone sabitlendi.')
        assert (await t.al()) == {'tip': 'geri_bildirim', 'acil': True, 'durum': 'acil_dur',
                                  'mesaj': 'Acil durdurma tetiklendi. Drone sabitlendi.'}
        t.yolla('acil_dur')                                # bu sefer executor cevap vermiyor
        m = await t.al()
        assert m['acil'] is True and m['durum'] == 'hata' and 'onay' in m['mesaj']
    calistir(s)


def test_izleyici_de_acil_dur_verebilir():
    async def s(port, kopru, ros):
        a = await Telefon().baglan(port)
        await a.merhaba()
        b = await Telefon().baglan(port)
        await b.merhaba(rol='izleyici')
        b.yolla('acil_dur')
        await bir_an()
        assert ros.acil == 1
    calistir(s)


# ------------------------------------------------------------------ ses (Whisper)
def sahte_stt(pcm):
    return ('kuzeye 50 metre git', 123.0) if len(pcm) > 0 else ('', 0.0)


def test_ses_yalnizca_yazi_komut_calistirmaz():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        assert (await t.merhaba())['yer_stt'] is True
        t.yolla('ptt_basla', id=11, yalnizca_stt=True)
        for i in range(25):                                # 25 x 20 ms = 0,5 sn
            t.ses(11, i, bytes(640))
        t.yolla('ptt_bitti', id=11, parca_sayisi=25)
        assert (await t.al()) == {'tip': 'isleniyor', 'id': 11, 'kayip_parca': 0}
        d = await t.al()
        assert d['tip'] == 'duyuldu' and d['metin'] == 'kuzeye 50 metre git' and d['stt_ms'] == 123
        await bir_an()
        assert ros.sesler == [] and kopru.aktif is None
    calistir(s, stt=sahte_stt)


def test_ses_telsiz_modu_parsera_gider_ve_kayip_parca_sayilir():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('ptt_basla', id=12)
        for i in (0, 1, 3, 4):                             # 2 numaralı parça kayıp
            t.ses(12, i, bytes(640 * 5))
        t.yolla('ptt_bitti', id=12, parca_sayisi=6)        # 5 numara da hiç gelmedi
        assert (await t.al())['kayip_parca'] == 2
        assert (await t.al())['tip'] == 'duyuldu'
        await bir_an()
        assert ros.sesler == [('kuzeye 50 metre git', pytest.approx(0.4))]
        assert kopru.aktif.id == 12
    calistir(s, stt=sahte_stt)


def test_kisa_ses_ve_stt_yoksa():
    async def s(port, kopru, ros):
        t = await Telefon().baglan(port)
        await t.merhaba()
        t.yolla('ptt_basla', id=13)
        t.ses(13, 0, bytes(640))
        t.yolla('ptt_bitti', id=13, parca_sayisi=1)
        await t.bekle('isleniyor')
        assert (await t.al()) == {'tip': 'anlasilmadi', 'id': 13, 'sebep': 'ses çok kısa'}
        kopru.stt = None
        t.yolla('ptt_basla', id=14)
        assert (await t.al())['kod'] == 'stt_yok'
    calistir(s, stt=sahte_stt)


# ------------------------------------------------------------------ telsiz koptu
def test_operator_koparsa_drone_durur_izleyiciye_bildirilir():
    async def s(port, kopru, ros):
        a = await Telefon().baglan(port)
        await a.merhaba()
        b = await Telefon().baglan(port)
        await b.merhaba()                                  # izleyici
        a.yolla('metin', id=1, metin='kalk')
        await bir_an()
        a.kapat()
        m = await b.bekle('geri_bildirim')
        assert m['durum'] == 'telsiz_koptu'
        assert ros.acil == 1 and kopru.operator is None
    calistir(s)


def test_komut_vermeyen_operator_ayrilirsa_dur_yok():
    async def s(port, kopru, ros):
        a = await Telefon().baglan(port)
        await a.merhaba()
        a.kapat()
        await asyncio.sleep(0.2)
        assert ros.acil == 0 and kopru.operator is None
    calistir(s)


def test_bekci_sessiz_operatoru_dusurur():
    async def s(port, kopru, ros):
        a = await Telefon().baglan(port)
        await a.merhaba()
        a.yolla('metin', id=1, metin='kalk')               # sonra hiç ping yok
        m = await a.bekle('__kapandi__', zaman=2)
        assert m['kod'] == 1001 and ros.acil == 1
    calistir(s, olum_s=0.3, komut_bekleme_s=5)


# ------------------------------------------------------------------ protokol yardımcıları
def test_aciklama_ve_ses_parcasi():
    assert adimlar_aciklamasi([{'komut': 'kalk', 'metre': 3.0}, {'komut': 'don', 'derece': -45.0},
                               {'komut': 'git_yon', 'yon': 'ileri', 'metre': 20.0},
                               {'komut': 'hiz_ayarla', 'mps': 6.0},
                               {'komut': 'yere_git', 'ad': 'armada'}]) == \
        "3 m'ye kalk → sola 45° dön → ileri 20 m git → hızı 6 m/s yap → armada konumuna git"
    assert ses_parcasi_coz(struct.pack('<II', 7, 3) + b'\x01\x00') == (7, 3, b'\x01\x00')
    assert ses_parcasi_coz(b'\x00\x01') is None
    assert ses_parcasi_coz(struct.pack('<II', 7, 3) + b'\x01') is None      # tek bayt PCM
