#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kopru_node.py: Telsiz köprüsü ROS 2 düğümü (telefon <-> deneme).

    Telefon ──ws://<PC>:8765/telsiz──> [telsiz_koprusu] ──> /voice/text   (std_msgs/String)
                                                        ──> /voice/stt    (VoiceText, kaynak=telefon)
                                                        ──> /drone/command ('dur', ACİL DUR)
                                       <── /drone/command (parser çıktısı -> 'komut' kartı)
                                       <── /drone/feedback (executor/parser/harita -> 'geri_bildirim')

Telefon ROS'u görmez; protokol: mobile_bridge/protokol.py. Whisper: llm/09_stt_motoru.py
(mobil_kopru/ses_koprusu.py'nin işi artık burada).

    ros2 run mobile_bridge telsiz_koprusu
    ros2 run mobile_bridge telsiz_koprusu --ros-args -p token:=GIZLI -p stt_acik:=false
"""

import asyncio
import importlib.util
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
from std_msgs.msg import String

from drone_interfaces.msg import CommandList, DroneCommand, Feedback, VoiceText

from mobile_bridge.kopru import ACIL_METIN, Kopru
from mobile_bridge.protokol import adim_sozlugu
from mobile_bridge.ws import sunucu_baslat


def _stt_motoru_bul(verilen: str) -> Optional[Path]:
    """llm/09_stt_motoru.py: parametre ya da (symlink-install'da) kaynak ağacından yukarı arama."""
    if verilen:
        return Path(verilen).expanduser()
    for ata in Path(__file__).resolve().parents:
        aday = ata / 'llm' / '09_stt_motoru.py'
        if aday.is_file():
            return aday
    return None


def _yerel_ip() -> str:
    """Telefonun bağlanacağı yerel ağ adresi (UDP 'connect' paket göndermez)."""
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
        self.token = token or secrets.token_urlsafe(6)
        stt_acik = bool(p('stt_acik', True).value)
        self._stt_model = str(p('stt_model_yolu', '').value)
        self._stt_yolu = _stt_motoru_bul(str(p('stt_motoru_yolu', '').value))

        self.pub_metin = self.create_publisher(String, '/voice/text', 10)
        self.pub_ses = self.create_publisher(VoiceText, '/voice/stt', 10)
        self.pub_komut = self.create_publisher(CommandList, '/drone/command', 10)
        self.create_subscription(Feedback, '/drone/feedback', self._feedback_cb, 50)
        self.create_subscription(CommandList, '/drone/command', self._komut_cb, 10)

        self.kopru = Kopru(
            ros=self, token=self.token, log=self._log,
            en_uzun_konusma_s=float(p('en_uzun_konusma_s', 30.0).value),
            baglanti_koparsa_dur=bool(p('baglanti_koparsa_dur', True).value),
            olum_s=float(p('olum_s', 3.0).value),
            komut_bekleme_s=float(p('komut_bekleme_s', 20.0).value),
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

        adres = f'ws://{_yerel_ip()}:{self.port}{self.yol}?token={self.token}'
        self.get_logger().info('=' * 64)
        self.get_logger().info('📻 Telsiz köprüsü hazır. Telefonda "Sunucu adresi" olarak gir:')
        self.get_logger().info(f'   {adres}')
        if self.token_uretildi:
            self.get_logger().info('   (token her açılışta değişir; sabit için: -p token:=...)')
        self.get_logger().info('=' * 64)

    # ------------------------------------------------------------------ asyncio thread
    def _dongu(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(sunucu_baslat(self.kopru.baglanti, self.host, self.port, self.yol))
        except BaseException as e:  # noqa: BLE001
            self._hata = e
            self._hazir.set()
            return
        self.loop.create_task(self.kopru.bekci())
        self._hazir.set()
        self.loop.run_forever()

    def _log(self, seviye: str, mesaj: str):
        # rclpy, AYNI satırdan farklı seviyede log basılmasına izin vermez: her seviye ayrı satırda.
        if seviye == 'warn':
            self.get_logger().warning(mesaj)
        elif seviye == 'error':
            self.get_logger().error(mesaj)
        else:
            self.get_logger().info(mesaj)

    # ------------------------------------------------------------------ STT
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

    # ------------------------------------------------------------------ RosArayuzu (kopru çağırır)
    def metin_yayinla(self, metin: str):
        self.pub_metin.publish(String(data=metin))

    def ses_metni_yayinla(self, metin: str, konusma_s: float):
        simdi = self.get_clock().now()
        msg = VoiceText()
        msg.metin, msg.kaynak, msg.konusma_s = metin, 'telefon', float(konusma_s)
        msg.t_konusma_bitti = msg.t_stt_bitti = simdi.to_msg()
        self.pub_ses.publish(msg)

    def acil_dur_yayinla(self):
        msg = CommandList()
        msg.adimlar = [DroneCommand(komut='dur')]
        msg.kuyruga_ekle, msg.metin, msg.kaynak = False, ACIL_METIN, 'acil'
        msg.t_metin_geldi = msg.t_komut_hazir = msg.t_konusma_bitti = self.get_clock().now().to_msg()
        self.pub_komut.publish(msg)

    # ------------------------------------------------------------------ ROS -> kopru (thread güvenli)
    def _feedback_cb(self, msg: Feedback):
        self.loop.call_soon_threadsafe(self.kopru.ros_geri_bildirim, msg.durum, msg.mesaj)

    def _komut_cb(self, msg: CommandList):
        adimlar = [adim_sozlugu(a) for a in msg.adimlar]
        self.loop.call_soon_threadsafe(self.kopru.ros_komut, adimlar, msg.metin, msg.kaynak,
                                       bool(msg.kuyruga_ekle))

    def kapat(self):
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
