#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kopru.py: telsiz köprüsünün çekirdeği (ros'tan bağımsız; asyncio döngüsünde çalışır)"""

import asyncio
import hmac
import itertools
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple

from mobile_bridge.protokol import (
    DURGUN_DURUMLAR, ORNEK_BAYT, ORNEKLEME_HZ, PROTOKOL_SURUMU, RED_DURUMLARI, YURUTME_DURUMLARI,
    adimlar_aciklamasi, json_coz, json_yaz, ses_parcasi_coz,
)

ACIL_METIN = 'ACİL DUR (telsiz)'  # köprünün kendi 'dur' mesajını tanımak için
SttFonksiyonu = Callable[[bytes], Tuple[str, float]]  # pcm16 -> (metin, süre_ms)


class RosArayuzu(Protocol):
    def metin_yayinla(self, metin: str) -> None: ...
    def ses_metni_yayinla(self, metin: str, konusma_s: float) -> None: ...
    def acil_dur_yayinla(self) -> None: ...
    def iptal_yayinla(self) -> None: ...  # parser: bekleyen (llm'deki) cümleleri yayınlama


@dataclass
class PttKaydi:
    yalnizca_stt: bool
    pcm: bytearray = field(default_factory=bytearray)
    beklenen: int = 0
    kayip: int = 0
    tasti: bool = False


@dataclass(eq=False)
class Oturum:
    ws: Any
    no: int
    son_gelen: float
    rol: str = ''  # '' = henüz merhaba yok
    cihaz: str = '?'
    komut_verdi: bool = False
    ptt: Dict[int, PttKaydi] = field(default_factory=dict)


@dataclass(eq=False)
class Tur:
    id: int
    oturum: Oturum
    asama: str = 'komut'  # 'komut' (parser bekleniyor) | 'yurutme'
    zaman_asimi: Optional[asyncio.TimerHandle] = None
    bitis: Optional[asyncio.TimerHandle] = None


class Kopru:

    def __init__(self, ros: RosArayuzu, token: str = '', stt: Optional[SttFonksiyonu] = None,
                 stt_motoru: str = '', log: Callable[[str, str], None] = lambda s, m: None,
                 en_uzun_konusma_s: float = 30.0, baglanti_koparsa_dur: bool = True,
                 olum_s: float = 3.0, merhaba_s: float = 5.0, komut_bekleme_s: float = 20.0,
                 bitis_sessizlik_s: float = 1.5, acil_onay_s: float = 2.0,
                 hatali_deneme_siniri: int = 5, engel_s: float = 60.0, saat=time.monotonic):
        self.ros, self.token, self.stt, self.stt_motoru, self.log = ros, token, stt, stt_motoru, log
        self.en_buyuk_pcm = int(en_uzun_konusma_s * ORNEKLEME_HZ * ORNEK_BAYT)
        self.en_uzun_konusma_s = en_uzun_konusma_s
        self.baglanti_koparsa_dur, self.olum_s, self.merhaba_s = baglanti_koparsa_dur, olum_s, merhaba_s
        self.komut_bekleme_s, self.bitis_sessizlik_s, self.acil_onay_s = (
            komut_bekleme_s, bitis_sessizlik_s, acil_onay_s)
        self._saat = saat
        # token deneme-yanılma koruması: ip -> (art arda hatalı deneme, engelin bittiği an)
        self.hatali_deneme_siniri, self.engel_s = hatali_deneme_siniri, engel_s
        self._hatalar: Dict[str, Tuple[int, float]] = {}
        self.oturumlar: List[Oturum] = []
        self.operator: Optional[Oturum] = None
        self.aktif: Optional[Tur] = None
        self._acil_bekleyen: List[Tuple[Oturum, asyncio.TimerHandle]] = []
        self._sayac = itertools.count(1)
        self._gorevler = set()
        self._stt_havuzu = ThreadPoolExecutor(max_workers=1, thread_name_prefix='telsiz_stt')

    # gönderim
    def _yolla(self, oturum: Oturum, tip: str, **alanlar):
        """senkron bağlamdan (zamanlayıcı, ros callback'i) sıralı gönderim"""
        g = asyncio.ensure_future(oturum.ws.metin_gonder(json_yaz(tip, **alanlar)))
        self._gorevler.add(g)
        g.add_done_callback(self._gorevler.discard)

    def _herkese(self, tip: str, **alanlar):
        for o in self.oturumlar:
            if o.rol:
                self._yolla(o, tip, **alanlar)

    # bağlantı yaşam döngüsü
    async def baglanti(self, ws):
        oturum = Oturum(ws, next(self._sayac), self._saat())
        self.oturumlar.append(oturum)
        try:
            if not await self._merhaba(oturum):
                return
            while True:
                mesaj = await ws.al()
                if mesaj is None:
                    break
                oturum.son_gelen = self._saat()
                try:
                    if isinstance(mesaj, bytes):
                        self._ses_parcasi(oturum, mesaj)
                    else:
                        self._mesaj(oturum, json_coz(mesaj))
                except Exception as e:  # noqa: BLE001 - tek bozuk mesaj bağlantıyı (ve drone'u) düşürmesin
                    self.log('error', f'#{oturum.no}: mesaj işlenemedi: {e!r}')
                    self._yolla(oturum, 'hata', kod='ic_hata', mesaj=f'köprü iç hatası: {e}')
        finally:
            self._oturum_bitti(oturum, 'bağlantı kapandı')

    async def _merhaba(self, oturum: Oturum) -> bool:
        ws = oturum.ws
        try:
            ilk = await asyncio.wait_for(ws.al(), self.merhaba_s)
        except asyncio.TimeoutError:
            ilk = None
        m = json_coz(ilk) if isinstance(ilk, str) else None
        if m is None or m['tip'] != 'merhaba':
            await ws.metin_gonder(json_yaz('hata', kod='protokol', mesaj='ilk mesaj merhaba olmalı'))
            await ws.kapat(1002)
            return False
        if m.get('surum') != PROTOKOL_SURUMU:
            await ws.metin_gonder(json_yaz('hata', kod='surum',
                                           mesaj=f'protokol sürümü {PROTOKOL_SURUMU} gerekli'))
            await ws.kapat(1002)
            return False
        ip = getattr(ws, 'ip', ws.uzak)
        sayi, engel_bitis = self._hatalar.get(ip, (0, 0.0))
        if engel_bitis > self._saat():
            self.log('warn', f'#{oturum.no} {ws.uzak}: engelli adres (çok fazla hatalı token)')
            await ws.metin_gonder(json_yaz('hata', kod='yetkisiz', mesaj='çok fazla hatalı deneme, '
                                           f'{int(engel_bitis - self._saat()) + 1} sn sonra tekrar deneyin'))
            await ws.kapat(1008)
            return False
        if self.token and not hmac.compare_digest(str(m.get('token', '')).encode(), self.token.encode()):
            sayi += 1
            if self.hatali_deneme_siniri and sayi >= self.hatali_deneme_siniri:
                self._hatalar[ip] = (0, self._saat() + self.engel_s)
                self.log('warn', f'#{oturum.no} {ws.uzak}: {sayi} hatalı token, adres '
                                 f'{self.engel_s:g} sn engellendi')
            else:
                self._hatalar[ip] = (sayi, 0.0)
                self.log('warn', f'#{oturum.no} {ws.uzak}: yanlış token, reddedildi')
            await ws.metin_gonder(json_yaz('hata', kod='yetkisiz', mesaj='token yanlış'))
            await ws.kapat(1008)
            return False
        self._hatalar.pop(ip, None)
        oturum.cihaz = str(m.get('cihaz', '?'))[:40]
        if m.get('rol', 'operator') == 'operator' and self.operator is None:
            self.operator, oturum.rol = oturum, 'operator'
        else:
            oturum.rol = 'izleyici'
        oturum.son_gelen = self._saat()
        kilit = '🔒' if getattr(ws, 'sifreli', False) else '⚠ şifresiz'
        self.log('info', f'#{oturum.no} {ws.uzak} ({oturum.cihaz}) bağlandı: {oturum.rol} [{kilit}]')
        await ws.metin_gonder(json_yaz(
            'hos_geldin', rol=oturum.rol, operator=oturum.rol == 'operator',
            yer_stt=self.stt is not None, stt_motoru=self.stt_motoru,
            en_uzun_konusma_s=self.en_uzun_konusma_s, sunucu_saati=int(time.time() * 1000)))
        return True

    def _oturum_bitti(self, oturum: Oturum, sebep: str):
        if oturum not in self.oturumlar:
            return
        self.oturumlar.remove(oturum)
        oturum.ptt.clear()
        if self.aktif is not None and self.aktif.oturum is oturum:
            self._tur_kapat(self.aktif)
        if oturum is self.operator:
            self.operator = None
            if self.baglanti_koparsa_dur and oturum.komut_verdi:
                self.log('warn', f'operatör telsizi koptu ({sebep}): drone DURDURULUYOR')
                self.ros.iptal_yayinla()  # parser'da bekleyen cümle sonradan yayınlanmasın
                self.ros.acil_dur_yayinla()
                self._herkese('geri_bildirim', durum='telsiz_koptu',
                              mesaj='Operatör telsizi koptu: drone durduruldu')
            else:
                self.log('info', f'operatör ayrıldı ({sebep})')

    async def bekci(self, aralik_s: float = 0.5):
        """sessiz kalan (ping atmayan) oturumları kapatır"""
        while True:
            await asyncio.sleep(aralik_s)
            simdi = self._saat()
            for o in list(self.oturumlar):
                if o.rol and simdi - o.son_gelen > self.olum_s:
                    self.log('warn', f'#{o.no}: {self.olum_s:g} sn ses yok, bağlantı ölü sayıldı')
                    self._oturum_bitti(o, 'zaman aşımı')
                    await o.ws.kapat(1001, 'zaman aşımı')

    # telefondan gelenler
    def _mesaj(self, oturum: Oturum, m: Optional[Dict[str, Any]]):
        if m is None:
            return
        tip = m['tip']
        if tip == 'ping':
            self._yolla(oturum, 'pong', t=m.get('t'))
        elif tip == 'acil_dur':
            self._acil_dur(oturum)
        elif tip in ('metin', 'ptt_basla', 'ptt_bitti', 'ptt_iptal', 'iptal'):
            kimlik = m.get('id')
            if not isinstance(kimlik, int):
                self._yolla(oturum, 'hata', kod='protokol', mesaj=f'{tip}: id eksik')
            elif oturum is not self.operator:
                self._yolla(oturum, 'hata', id=kimlik, kod='izleyici',
                            mesaj='izleyici komut veremez (yalnızca ACİL DUR)')
            else:
                getattr(self, '_' + tip)(oturum, kimlik, m)
        elif tip != 'merhaba':
            self._yolla(oturum, 'hata', kod='bilinmeyen_tip', mesaj=f'bilinmeyen mesaj: {tip}')

    def _metin(self, oturum: Oturum, kimlik: int, m):
        metin = str(m.get('metin', '')).strip()[:500]
        if not metin:
            self._yolla(oturum, 'anlasilmadi', id=kimlik, sebep='boş metin')
            return
        self.log('info', f'📱 metin #{kimlik}: "{metin}"')
        self.ros.metin_yayinla(metin)
        self._tur_baslat(oturum, kimlik)

    def _iptal(self, oturum: Oturum, kimlik: int, m):
        """telefon henüz anlaşılmamış komuttan vazgeçti (■ ya da zaman aşımı)"""
        tur = self.aktif
        if tur is None or tur.id != kimlik or tur.asama != 'komut':
            return  # zaten yürütülüyor: durdurmak acil dur'un işi
        self.log('info', f'📱 #{kimlik} iptal edildi (komut gelmeden)')
        self._tur_kapat(tur)
        self.ros.iptal_yayinla()

    def _ptt_basla(self, oturum: Oturum, kimlik: int, m):
        if self.stt is None:
            self._yolla(oturum, 'hata', id=kimlik, kod='stt_yok', mesaj='yer istasyonunda STT hazır değil')
            return
        oturum.ptt.clear()  # aynı anda tek konuşma
        oturum.ptt[kimlik] = PttKaydi(yalnizca_stt=bool(m.get('yalnizca_stt')))

    def _ptt_iptal(self, oturum: Oturum, kimlik: int, m):
        oturum.ptt.pop(kimlik, None)

    def _ptt_bitti(self, oturum: Oturum, kimlik: int, m):
        kayit = oturum.ptt.pop(kimlik, None)
        if kayit is None:
            self._yolla(oturum, 'hata', id=kimlik, kod='bilinmeyen_konusma', mesaj='ptt_basla gelmemişti')
            return
        beklenen = m.get('parca_sayisi')
        if isinstance(beklenen, int) and beklenen > kayit.beklenen:
            kayit.kayip += beklenen - kayit.beklenen  # sondan kaybolanlar
        g = asyncio.ensure_future(self._ptt_isle(oturum, kimlik, kayit))
        self._gorevler.add(g)
        g.add_done_callback(self._gorevler.discard)

    def _ses_parcasi(self, oturum: Oturum, cerceve: bytes):
        cozum = ses_parcasi_coz(cerceve)
        if cozum is None:
            return
        kimlik, sira, pcm = cozum
        kayit = oturum.ptt.get(kimlik)
        if kayit is None or sira < kayit.beklenen:  # bilinmeyen konuşma / yinelenen parça
            return
        kayit.kayip += sira - kayit.beklenen
        kayit.beklenen = sira + 1
        if len(kayit.pcm) + len(pcm) > self.en_buyuk_pcm:
            kayit.tasti = True
            return
        kayit.pcm += pcm

    async def _ptt_isle(self, oturum: Oturum, kimlik: int, kayit: PttKaydi):
        await oturum.ws.metin_gonder(json_yaz('isleniyor', id=kimlik, kayip_parca=kayit.kayip))
        pcm = bytes(kayit.pcm)
        if len(pcm) < ORNEKLEME_HZ * ORNEK_BAYT // 5:  # 200 ms'den kısa
            await oturum.ws.metin_gonder(json_yaz('anlasilmadi', id=kimlik, sebep='ses çok kısa'))
            return
        try:
            metin, sure_ms = await asyncio.get_running_loop().run_in_executor(self._stt_havuzu, self.stt, pcm)
        except Exception as e:  # noqa: BLE001 - telefon sebebi görsün, köprü ölmesin
            self.log('error', f'STT hatası #{kimlik}: {e}')
            await oturum.ws.metin_gonder(json_yaz('hata', id=kimlik, kod='stt', mesaj=f'ses çevrilemedi: {e}'))
            return
        metin = (metin or '').strip()
        konusma_s = len(pcm) / (ORNEKLEME_HZ * ORNEK_BAYT)
        self.log('info', f'🎤 #{kimlik} {konusma_s:.1f} sn -> "{metin}" ({sure_ms:.0f} ms)'
                         + (' [yalnızca yazı]' if kayit.yalnizca_stt else ''))
        if not metin:
            await oturum.ws.metin_gonder(json_yaz('anlasilmadi', id=kimlik, sebep='ses anlaşılamadı'))
            return
        await oturum.ws.metin_gonder(json_yaz('duyuldu', id=kimlik, metin=metin, kaynak='yer_stt',
                                              stt_ms=int(sure_ms), kesildi=kayit.tasti))
        if not kayit.yalnizca_stt and oturum is self.operator:
            self.ros.ses_metni_yayinla(metin, konusma_s)
            self._tur_baslat(oturum, kimlik)

    def _acil_dur(self, oturum: Oturum):
        self.log('warn', f'🛑 ACİL DUR (#{oturum.no} {oturum.rol})')
        self.ros.iptal_yayinla()  # parser'da çözülmekte olan cümle de çöpe
        self.ros.acil_dur_yayinla()
        zaman = asyncio.get_running_loop().call_later(self.acil_onay_s, self._acil_zaman_asimi, oturum)
        self._acil_bekleyen.append((oturum, zaman))

    def _acil_zaman_asimi(self, oturum: Oturum):
        for i, (o, _) in enumerate(self._acil_bekleyen):
            if o is oturum:
                del self._acil_bekleyen[i]
                self._yolla(o, 'geri_bildirim', acil=True, durum='hata',
                            mesaj="dur gönderildi ama yürütücüden onay gelmedi (executor çalışıyor mu?)")
                return

    # turlar
    def _tur_baslat(self, oturum: Oturum, kimlik: int):
        if self.aktif is not None:
            self._tur_kapat(self.aktif)
        oturum.komut_verdi = True
        tur = Tur(kimlik, oturum)
        tur.zaman_asimi = asyncio.get_running_loop().call_later(
            self.komut_bekleme_s, self._komut_zaman_asimi, tur)
        self.aktif = tur

    def _tur_kapat(self, tur: Tur):
        for h in (tur.zaman_asimi, tur.bitis):
            if h is not None:
                h.cancel()
        if self.aktif is tur:
            self.aktif = None

    def _tur_bitir(self, tur: Tur, durum: str, mesaj: str):
        if self.aktif is not tur:
            return
        self._tur_kapat(tur)
        self._yolla(tur.oturum, 'geri_bildirim', id=tur.id, durum=durum, mesaj=mesaj)

    def _komut_zaman_asimi(self, tur: Tur):
        if self.aktif is tur and tur.asama == 'komut':
            self._tur_kapat(tur)
            self.ros.iptal_yayinla()  # telefon vazgeçti: geç gelen cevap yürütülmesin
            self._yolla(tur.oturum, 'anlasilmadi', id=tur.id,
                        sebep='yer istasyonu cevap vermedi (parser çalışıyor mu?)')

    # ros'tan gelenler
    def ros_komut(self, adimlar: List[Dict[str, Any]], metin: str, kaynak: str, kuyruga_ekle: bool):
        """parser'ın /drone/command'a yayınladığı liste"""
        if metin == ACIL_METIN:
            return
        alanlar = dict(adimlar=adimlar, aciklama=adimlar_aciklamasi(adimlar), kaynak=kaynak,
                       metin=metin, kuyruga_ekle=kuyruga_ekle)
        tur = self.aktif
        if tur is not None and tur.asama == 'komut':
            tur.zaman_asimi.cancel()
            tur.asama = 'yurutme'
            self._yolla(tur.oturum, 'komut', id=tur.id, **alanlar)
        else:
            self._herkese('komut', **alanlar)  # başka kaynaktan (terminal vb.)

    def ros_geri_bildirim(self, durum: str, mesaj: str):
        """/drone/feedback (executor, parser, harita_node)"""
        if mesaj.startswith('Komut işlendi'):  # parser'ın "yayınladım" bilgisi: 'komut' zaten gitti
            return
        tur = self.aktif

        if durum == 'ACIL_DURDURULDU':
            for o, zaman in self._acil_bekleyen:
                zaman.cancel()
                self._yolla(o, 'geri_bildirim', acil=True, durum='acil_dur', mesaj=mesaj)
            self._acil_bekleyen.clear()
            if tur is not None:
                self._tur_bitir(tur, 'tamamlandi', mesaj)
            return

        if durum in RED_DURUMLARI:
            for o, zaman in self._acil_bekleyen:  # executor 'dur'u reddettiyse
                zaman.cancel()
                self._yolla(o, 'geri_bildirim', acil=True, durum='hata', mesaj=mesaj)
            self._acil_bekleyen.clear()
            if tur is None:
                self._herkese('geri_bildirim', durum=RED_DURUMLARI[durum], mesaj=mesaj)
            elif tur.asama == 'komut':  # parser anlayamadı / meşgul
                self._tur_kapat(tur)
                self._yolla(tur.oturum, 'anlasilmadi', id=tur.id, sebep=mesaj)
            else:  # executor güvenlikten reddetti
                self._tur_bitir(tur, RED_DURUMLARI[durum], mesaj)
            return

        yeni = 'bilgi' if durum not in YURUTME_DURUMLARI | DURGUN_DURUMLAR else 'yurutuyor'
        if tur is None or tur.asama != 'yurutme':
            self._herkese('geri_bildirim', durum=yeni, mesaj=mesaj)
            return
        if tur.bitis is not None:
            tur.bitis.cancel()
            tur.bitis = None
        self._yolla(tur.oturum, 'geri_bildirim', id=tur.id, durum=yeni, mesaj=mesaj)
        if durum in DURGUN_DURUMLAR:
            # sırada başka adım yoksa executor bir süre susar: tur biter
            tur.bitis = asyncio.get_running_loop().call_later(
                self.bitis_sessizlik_s, self._tur_bitir, tur, 'tamamlandi', '')

    def kapat(self):
        self._stt_havuzu.shutdown(wait=False, cancel_futures=True)
