#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws.py: ek paket gerektirmeyen küçük bir WebSocket sunucusu (rfc 6455, asyncio)"""

import asyncio
import base64
import hashlib
import ssl
import struct
from typing import Awaitable, Callable, Optional, Union
from urllib.parse import urlsplit

_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
METIN, IKILI, KAPAT, PING, PONG, DEVAM = 0x1, 0x2, 0x8, 0x9, 0xA, 0x0


class WSHatasi(Exception):
    """protokol ihlali: bağlantı kapatılır"""


def kabul_anahtari(istemci_anahtari: str) -> str:
    return base64.b64encode(hashlib.sha1((istemci_anahtari + _GUID).encode()).digest()).decode()


def _maske_coz(veri: bytes, maske: bytes) -> bytes:
    if not veri:
        return veri
    tekrar = (maske * (len(veri) // 4 + 1))[:len(veri)]
    return (int.from_bytes(veri, 'big') ^ int.from_bytes(tekrar, 'big')).to_bytes(len(veri), 'big')


def cerceve(opkod: int, veri: bytes) -> bytes:
    """sunucudan istemciye tek parça (fin) maskesiz çerçeve"""
    n = len(veri)
    if n < 126:
        baslik = struct.pack('!BB', 0x80 | opkod, n)
    elif n < 1 << 16:
        baslik = struct.pack('!BBH', 0x80 | opkod, 126, n)
    else:
        baslik = struct.pack('!BBQ', 0x80 | opkod, 127, n)
    return baslik + veri


class WSBaglanti:
    """el sıkışması tamamlanmış tek bir WebSocket bağlantısı"""

    def __init__(self, okuyucu: asyncio.StreamReader, yazici: asyncio.StreamWriter,
                 en_buyuk_mesaj: int = 1 << 20):
        self._okuyucu, self._yazici = okuyucu, yazici
        self.en_buyuk_mesaj = en_buyuk_mesaj
        self._kilit = asyncio.Lock()
        self.kapali = False
        adres = yazici.get_extra_info('peername')
        self.ip = str(adres[0]) if adres else '?'
        self.uzak = f"{adres[0]}:{adres[1]}" if adres else '?'
        self.sifreli = yazici.get_extra_info('ssl_object') is not None

    async def _yaz(self, veri: bytes):
        if self.kapali:
            return
        async with self._kilit:
            try:
                self._yazici.write(veri)
                await self._yazici.drain()
            except (ConnectionError, RuntimeError):
                self.kapali = True

    async def metin_gonder(self, metin: str):
        await self._yaz(cerceve(METIN, metin.encode('utf-8')))

    async def ikili_gonder(self, veri: bytes):
        await self._yaz(cerceve(IKILI, veri))

    async def kapat(self, kod: int = 1000, sebep: str = ''):
        if self.kapali:
            return
        await self._yaz(cerceve(KAPAT, struct.pack('!H', kod) + sebep.encode('utf-8')[:120]))
        self.kapali = True
        try:
            self._yazici.close()
        except Exception:  # noqa: BLE001
            pass

    async def _cerceve_oku(self):
        b1, b2 = await self._okuyucu.readexactly(2)
        fin, opkod = bool(b1 & 0x80), b1 & 0x0F
        if b1 & 0x70:
            raise WSHatasi('RSV bitleri desteklenmiyor')
        if not b2 & 0x80:
            raise WSHatasi('istemci çerçevesi maskesiz')
        n = b2 & 0x7F
        if n == 126:
            (n,) = struct.unpack('!H', await self._okuyucu.readexactly(2))
        elif n == 127:
            (n,) = struct.unpack('!Q', await self._okuyucu.readexactly(8))
        if n > self.en_buyuk_mesaj:
            raise WSHatasi('mesaj çok büyük')
        maske = await self._okuyucu.readexactly(4)
        return fin, opkod, _maske_coz(await self._okuyucu.readexactly(n), maske)

    async def al(self) -> Optional[Union[str, bytes]]:
        """sıradaki metin (str) ya da ikili (bytes) mesaj; bağlantı kapandıysa None"""
        parcalar, tur = [], None
        try:
            while True:
                fin, opkod, veri = await self._cerceve_oku()
                if opkod == PING:
                    await self._yaz(cerceve(PONG, veri))
                    continue
                if opkod == PONG:
                    continue
                if opkod == KAPAT:
                    await self.kapat()
                    return None
                if opkod in (METIN, IKILI):
                    if tur is not None:
                        raise WSHatasi('parçalı mesaj bitmeden yeni mesaj')
                    tur = opkod
                elif opkod != DEVAM or tur is None:
                    raise WSHatasi(f'bilinmeyen çerçeve {opkod}')
                parcalar.append(veri)
                if sum(map(len, parcalar)) > self.en_buyuk_mesaj:
                    raise WSHatasi('mesaj çok büyük')
                if fin:
                    tum = b''.join(parcalar)
                    return tum.decode('utf-8') if tur == METIN else tum
        except WSHatasi as e:
            await self.kapat(1002, str(e))
            return None
        except UnicodeDecodeError:
            await self.kapat(1007, 'geçersiz UTF-8')
            return None
        except (asyncio.IncompleteReadError, ConnectionError):
            self.kapali = True
            return None


async def _el_sikis(okuyucu, yazici, yol: str) -> Optional[str]:
    """başarılıysa istenen yolu döner; değilse http hatası yazıp None döner"""
    try:
        ham = await asyncio.wait_for(okuyucu.readuntil(b'\r\n\r\n'), 5.0)
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        return None
    satirlar = ham.decode('latin-1').split('\r\n')
    try:
        yontem, hedef, _ = satirlar[0].split(' ', 2)
    except ValueError:
        return None
    basliklar = {}
    for s in satirlar[1:]:
        if ':' in s:
            k, v = s.split(':', 1)
            basliklar[k.strip().lower()] = v.strip()

    def cevap(durum: str, govde: str = ''):
        yazici.write(f'HTTP/1.1 {durum}\r\nContent-Length: {len(govde.encode())}\r\n'
                     f'Connection: close\r\n\r\n{govde}'.encode())

    istenen = urlsplit(hedef).path
    if yontem != 'GET' or istenen != yol:
        cevap('404 Not Found', f'telsiz köprüsü burada: {yol}\n')
        return None
    if ('websocket' not in basliklar.get('upgrade', '').lower()
            or 'sec-websocket-key' not in basliklar
            or basliklar.get('sec-websocket-version') != '13'):
        cevap('426 Upgrade Required', 'WebSocket (sürüm 13) gerekli\n')
        return None
    yazici.write(('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                  f'Sec-WebSocket-Accept: {kabul_anahtari(basliklar["sec-websocket-key"])}\r\n\r\n').encode())
    await yazici.drain()
    return istenen


async def sunucu_baslat(isleyici: Callable[[WSBaglanti], Awaitable[None]], host: str, port: int,
                        yol: str = '/telsiz', en_buyuk_mesaj: int = 1 << 20,
                        ssl_baglami: Optional[ssl.SSLContext] = None,
                        en_cok_baglanti: int = 0) -> asyncio.AbstractServer:
    """her yeni WebSocket bağlantısı için 'isleyici(baglanti)' çağrılır

    ssl_baglami verilirse sunucu wss:// (TLS) konuşur; en_cok_baglanti > 0 ise fazlası 503 alır.
    """
    acik = 0

    async def _istemci(okuyucu, yazici):
        nonlocal acik
        acik += 1
        try:
            if en_cok_baglanti and acik > en_cok_baglanti:
                yazici.write(b'HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n'
                             b'Connection: close\r\n\r\n')
                return
            if await _el_sikis(okuyucu, yazici, yol) is None:
                return
            await isleyici(WSBaglanti(okuyucu, yazici, en_buyuk_mesaj))
        except (ConnectionError, ssl.SSLError):
            pass
        finally:
            acik -= 1
            try:
                yazici.close()
            except Exception:  # noqa: BLE001
                pass

    if ssl_baglami is None:
        return await asyncio.start_server(_istemci, host, port)
    return await asyncio.start_server(_istemci, host, port, ssl=ssl_baglami, ssl_handshake_timeout=5.0)
