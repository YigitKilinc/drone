#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kopru_node.py: telsiz köprüsü ros 2 düğümü (telefon <-> deneme)"""

import asyncio
import importlib.util
import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Empty, String

from drone_interfaces.msg import CommandList, DroneCommand, Feedback, VoiceText

from mobile_bridge.kopru import ACIL_METIN, ORTAK_TOKEN_MODLARI, Kopru
from mobile_bridge.protokol import adim_sozlugu
from mobile_bridge.tls import (
    KISA_PARMAK_IZI, VARSAYILAN_DIZIN, okunur_parmak_izi, parmak_izi, sertifika_hazirla, sunucu_baglami,
)
from mobile_bridge.ws import sunucu_baslat


def _stt_motoru_bul(verilen: str) -> Optional[Path]:
    """llm/09_stt_motoru.py: parametre ya da (symlink-install'da) kaynak ağacından yukarı arama"""
    if verilen:
        return Path(verilen).expanduser()
    for ata in Path(__file__).resolve().parents:
        aday = ata / 'llm' / '09_stt_motoru.py'
        if aday.is_file():
            return aday
    return None


def _yerel_ip() -> str:
    """telefonun bağlanacağı yerel ağ adresi (udp 'connect' paket göndermez)"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('10.255.255.255', 1))
            return s.getsockname()[0]
        except OSError:
            return '127.0.0.1'


class TelsizKoprusu(Node):

    def __init__(self):
        super().__init__('telsiz_koprusu')
        p = self.declare_parameter
        self.host = str(p('host', '0.0.0.0').value)
        self.port = int(p('port', 8765).value)
        self.yol = str(p('yol', '/telsiz').value)
        token = str(p('token', '').value)
        self.token_uretildi = not token
        self.token = token or secrets.token_urlsafe(9)
        admin_token = str(p('admin_token', '').value)
        self.admin_token_uretildi = not admin_token
        self.admin_token = admin_token or secrets.token_urlsafe(12)
        yasak_dosyasi = str(p('yasak_dosyasi', '').value)
        self.yasak_dosyasi = Path(yasak_dosyasi).expanduser() if yasak_dosyasi else VARSAYILAN_DIZIN / 'yasaklar.json'
        self.ortak_token_modu = str(p('ortak_token_modu', 'izleyici').value)
        if self.ortak_token_modu not in ORTAK_TOKEN_MODLARI:
            raise ValueError(f'ortak_token_modu {ORTAK_TOKEN_MODLARI} olmalı: {self.ortak_token_modu!r}')
        kullanici_dosyasi = str(p('kullanici_dosyasi', '').value)
        self.kullanici_dosyasi = (Path(kullanici_dosyasi).expanduser() if kullanici_dosyasi
                                  else VARSAYILAN_DIZIN / 'kullanicilar.json')
        self.tls = bool(p('tls', True).value)
        self.en_cok_baglanti = int(p('en_cok_baglanti', 8).value)
        self.ssl_baglami, self.parmak_izi = None, ''
        if self.tls:
            sert, anah, yeni = sertifika_hazirla(str(p('tls_sertifika', '').value),
                                                 str(p('tls_anahtar', '').value), [_yerel_ip()])
            self.ssl_baglami = sunucu_baglami(sert, anah)
            self.parmak_izi = parmak_izi(sert)
            if yeni:
                self.get_logger().info(f'🔐 yeni TLS sertifikası üretildi: {sert}')
        else:
            p('tls_sertifika', '')
            p('tls_anahtar', '')
        stt_acik = bool(p('stt_acik', True).value)
        self._stt_model = str(p('stt_model_yolu', '').value)
        self._stt_yolu = _stt_motoru_bul(str(p('stt_motoru_yolu', '').value))

        self.pub_metin = self.create_publisher(String, '/voice/text', 10)
        self.pub_ses = self.create_publisher(VoiceText, '/voice/stt', 10)
        self.pub_komut = self.create_publisher(CommandList, '/drone/command', 10)
        self.pub_iptal = self.create_publisher(Empty, '/voice/iptal', 10)
        self.create_subscription(Feedback, '/drone/feedback', self._feedback_cb, 50)
        self.create_subscription(CommandList, '/drone/command', self._komut_cb, 10)

        sema = 'wss' if self.tls else 'ws'
        adres_tabani = f'{sema}://{_yerel_ip()}:{self.port}{self.yol}'
        if self.tls:
            adres_tabani += f'?parmakizi={self.parmak_izi[:KISA_PARMAK_IZI]}'
        self.kopru = Kopru(
            ros=self, token=self.token, log=self._log,
            ortak_token_modu=self.ortak_token_modu, kullanici_dosyasi=self.kullanici_dosyasi,
            adres_tabani=adres_tabani,
            en_uzun_konusma_s=float(p('en_uzun_konusma_s', 30.0).value),
            baglanti_koparsa_dur=bool(p('baglanti_koparsa_dur', True).value),
            olum_s=float(p('olum_s', 3.0).value),
            komut_bekleme_s=float(p('komut_bekleme_s', 20.0).value),
            hatali_deneme_siniri=int(p('hatali_deneme_siniri', 5).value),
            admin_token=self.admin_token, yasak_dosyasi=self.yasak_dosyasi,
        )
        self.loop = asyncio.new_event_loop()
        self._hazir = threading.Event()
        self._hata: Optional[BaseException] = None
        threading.Thread(target=self._dongu, name='telsiz_ws', daemon=True).start()
        self._hazir.wait(5.0)
        if self._hata is not None:
            raise RuntimeError(f'WebSocket sunucusu açılamadı ({self.host}:{self.port}): {self._hata}')

        if stt_acik:
            threading.Thread(target=self._stt_yukle, name='telsiz_stt_yukle', daemon=True).start()
        else:
            self.get_logger().warning('STT kapalı (stt_acik:=false): telefon yalnızca yazılı metin gönderebilir')

        adres = f'{sema}://{_yerel_ip()}:{self.port}{self.yol}?token={self.token}'
        if self.tls:
            adres += f'&parmakizi={self.parmak_izi[:KISA_PARMAK_IZI]}'
        self.get_logger().info('=' * 64)
        self.get_logger().info('📻 Telsiz köprüsü hazır. Telefonda "Sunucu adresi" olarak gir:')
        self.get_logger().info(f'   {adres}')
        notlar = {'izleyici': 'ortak token YALNIZCA İZLEYİCİ (komut veremez): operatörler için Yönetici ekranından '
                              'kişisel kullanıcı ekleyin',
                  'operator': 'ortak token operatör yetkili (eski davranış; ortak_token_modu:=izleyici önerilir)',
                  'kapali': 'ortak token KAPALI: yalnızca kişisel kullanıcı token\'ları girer'}
        self.get_logger().info(f'   ({notlar[self.ortak_token_modu]})')
        n = len(self.kopru.kullanicilar)
        if n:
            self.get_logger().info(f'👥 {n} kişisel kullanıcı yüklendi ({self.kullanici_dosyasi})')
        if self.token_uretildi:
            self.get_logger().info('   (token her açılışta değişir; sabit için: -p token:=...)')
        self.get_logger().info(f'🛡 Yönetici anahtarı (uygulamada Yönetici ekranı): {self.admin_token}')
        if self.admin_token_uretildi:
            self.get_logger().info('   (her açılışta değişir; sabit için: -p admin_token:=...)')
        if self.kopru.yasaklar:
            self.get_logger().warning(f'🚫 {len(self.kopru.yasaklar)} yasaklı adres yüklendi ({self.yasak_dosyasi})')
        if self.tls:
            self.get_logger().info(f'🔒 TLS açık. Sertifika SHA-256: {okunur_parmak_izi(self.parmak_izi)}')
        else:
            self.get_logger().warning('⚠ TLS KAPALI (tls:=false): ses ve komutlar ağda şifresiz gider')
        self.get_logger().info('=' * 64)
        self._adres_dosyasi = self._adresi_yaz(adres)

    def _adresi_yaz(self, adres: str) -> Optional[Path]:
        """QR üretici (scripts/qr_olustur.py) için adresi yalnızca sahibine okunur dosyaya yazar"""
        yol = VARSAYILAN_DIZIN / 'adres.txt'
        try:
            yol.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as f:
                f.write(adres + '\n')
            os.chmod(yol, 0o600)
            return yol
        except OSError as e:
            self.get_logger().warning(f'adres dosyası yazılamadı ({yol}): {e}')
            return None

    # asyncio thread
    def _dongu(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(sunucu_baslat(
                self.kopru.baglanti, self.host, self.port, self.yol,
                ssl_baglami=self.ssl_baglami, en_cok_baglanti=self.en_cok_baglanti))
        except BaseException as e:  # noqa: BLE001
            self._hata = e
            self._hazir.set()
            return
        self.loop.create_task(self.kopru.bekci())
        self._hazir.set()
        self.loop.run_forever()

    def _log(self, seviye: str, mesaj: str):
        # rclpy, aynı satırdan farklı seviyede log basılmasına izin vermez: her seviye ayrı satırda
        if seviye == 'warn':
            self.get_logger().warning(mesaj)
        elif seviye == 'error':
            self.get_logger().error(mesaj)
        else:
            self.get_logger().info(mesaj)

    # stt
    def _stt_yukle(self):
        if self._stt_yolu is None or not self._stt_yolu.is_file():
            self.get_logger().error('llm/09_stt_motoru.py bulunamadı: sesli komut kapalı '
                                    '(-p stt_motoru_yolu:=... ile ver)')
            return
        try:
            spec = importlib.util.spec_from_file_location('stt_motoru', self._stt_yolu)
            modul = importlib.util.module_from_spec(spec)
            sys.modules['stt_motoru'] = modul
            spec.loader.exec_module(modul)
            model = self._stt_model or modul.VARSAYILAN_MODEL_YOLU
            t0 = time.perf_counter()
            motor = modul.FasterWhisperSTT(model_yolu=model)
            motor.isit()
        except Exception as e:  # noqa: BLE001 - köprü yazılı komutla çalışmaya devam eder
            self.get_logger().error(f'Whisper yüklenemedi: {e} (sesli komut kapalı, yazılı komut çalışır)')
            return

        def cevir(pcm: bytes):
            sonuc = motor.cevir(np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768.0)
            return sonuc.metin, sonuc.sure_ms

        self.loop.call_soon_threadsafe(self._stt_ayarla, cevir, Path(model).name)
        self.get_logger().info(f'🎤 Whisper hazır ({Path(model).name}, {time.perf_counter() - t0:.1f} sn)')

    def _stt_ayarla(self, cevir, ad):
        self.kopru.stt, self.kopru.stt_motoru = cevir, ad

    # RosArayuzu (kopru çağırır)
    def metin_yayinla(self, metin: str):
        self.pub_metin.publish(String(data=metin))

    def ses_metni_yayinla(self, metin: str, konusma_s: float):
        simdi = self.get_clock().now()
        msg = VoiceText()
        msg.metin, msg.kaynak, msg.konusma_s = metin, 'telefon', float(konusma_s)
        msg.t_konusma_bitti = msg.t_stt_bitti = simdi.to_msg()
        self.pub_ses.publish(msg)

    def iptal_yayinla(self):
        self.pub_iptal.publish(Empty())

    def acil_dur_yayinla(self):
        msg = CommandList()
        msg.adimlar = [DroneCommand(komut='dur')]
        msg.kuyruga_ekle, msg.metin, msg.kaynak = False, ACIL_METIN, 'acil'
        msg.t_metin_geldi = msg.t_komut_hazir = msg.t_konusma_bitti = self.get_clock().now().to_msg()
        self.pub_komut.publish(msg)

    # ros -> kopru (thread güvenli)
    def _feedback_cb(self, msg: Feedback):
        self.loop.call_soon_threadsafe(self.kopru.ros_geri_bildirim, msg.durum, msg.mesaj)

    def _komut_cb(self, msg: CommandList):
        adimlar = [adim_sozlugu(a) for a in msg.adimlar]
        self.loop.call_soon_threadsafe(self.kopru.ros_komut, adimlar, msg.metin, msg.kaynak,
                                       bool(msg.kuyruga_ekle))

    def kapat(self):
        if getattr(self, '_adres_dosyasi', None):
            self._adres_dosyasi.unlink(missing_ok=True)
        self.kopru.kapat()
        self.loop.call_soon_threadsafe(self.loop.stop)


def main(args=None):
    rclpy.init(args=args)
    node = TelsizKoprusu()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except Exception:
        if rclpy.ok():
            raise
    finally:
        node.kapat()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
