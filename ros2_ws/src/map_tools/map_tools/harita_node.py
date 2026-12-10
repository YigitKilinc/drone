#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""harita_node.py: harita komutlarını koordinata çeviren ara düğüm"""

import queue
import threading
from typing import Any, Dict, List

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy

from drone_interfaces.msg import CommandList, DroneCommand, Feedback
from px4_msgs.msg import VehicleLocalPosition

from mission_executor.safety import ned_to_enlem_boylam
from map_tools.fabrika import saglayici_olustur
from map_tools.yer_cozucu import Konum, YerCozucu

# DroneCommand alanları (sözlük <-> mesaj dönüşümü)
METIN_ALANLARI = ('komut', 'yon', 'tur', 'ad')
SAYI_ALANLARI = ('metre', 'derece', 'enlem', 'boylam', 'saniye', 'hiz')


def msg_to_adim(cmd: DroneCommand) -> Dict[str, Any]:
    adim: Dict[str, Any] = {}
    for a in METIN_ALANLARI:
        v = str(getattr(cmd, a, '') or '').strip()
        if v:
            adim[a] = v.lower() if a == 'komut' else v
    for a in SAYI_ALANLARI:
        v = float(getattr(cmd, a, 0.0) or 0.0)
        if v:
            adim[a] = v
    return adim


def adim_to_msg(adim: Dict[str, Any]) -> DroneCommand:
    cmd = DroneCommand()
    for a, v in adim.items():
        if a in METIN_ALANLARI:
            setattr(cmd, a, str(v))
        elif a in SAYI_ALANLARI:
            setattr(cmd, a, float(v))
    return cmd


def dur_mu(msg: CommandList) -> bool:
    return any(a.komut.lower().strip() == 'dur' for a in msg.adimlar)


class HaritaNode(Node):

    def __init__(self):
        super().__init__('harita_node')
        p = self.declare_parameter
        saglayici_adi = str(p('saglayici', 'osm').value)
        zaman_asimi = float(p('zaman_asimi_s', 8.0).value)
        onbellek_s = float(p('onbellek_s', 600.0).value)
        yer_dosyasi = str(p('yer_dosyasi', '').value) or None
        self.varsayilan = (float(p('varsayilan_enlem', 39.9120).value),
                           float(p('varsayilan_boylam', 32.8080).value))
        self.konum_zaman_asimi_s = float(p('konum_zaman_asimi_s', 1.0).value)
        giris = str(p('giris_topic', '/drone/command').value)
        cikis = str(p('cikis_topic', '/drone/command_harita').value)

        # sağlayıcı kurulamazsa (bilinmeyen ad, google anahtarı yok) düğüm açılmaz
        self.cozucu = YerCozucu(
            saglayici_olustur(saglayici_adi, zaman_asimi, onbellek_s, yer_dosyasi),
            arama_yaricapi_m=float(p('arama_yaricapi_m', 3000.0).value),
            en_uzak_m=float(p('en_uzak_m', 300.0).value),
            seyir_irtifasi_m=float(p('seyir_irtifasi_m', 30.0).value),
            git_koordinata_seyir=bool(p('git_koordinata_seyir', True).value),
        )

        self.pub_cikis = self.create_publisher(CommandList, cikis, 10)
        self.pub_feedback = self.create_publisher(Feedback, '/drone/feedback', 10)
        self.create_subscription(CommandList, giris, self._komut_cb, 10)

        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                         durability=DurabilityPolicy.TRANSIENT_LOCAL,
                         history=HistoryPolicy.KEEP_LAST, depth=1)
        for ek in ('', '_v1'):
            self.create_subscription(VehicleLocalPosition, f'/fmu/out/vehicle_local_position{ek}',
                                     self._konum_cb, qos)
        self._son_konum = None  # (VehicleLocalPosition, alındığı an [ns])

        self._kilit = threading.Lock()
        self._nesil = 0
        self._bekleyen = 0
        self._is_kuyrugu: 'queue.Queue' = queue.Queue()
        threading.Thread(target=self._isci, daemon=True).start()

        self.get_logger().info(
            f"harita_node hazır: sağlayıcı='{self.cozucu.saglayici.ad}', {giris} -> {cikis}")

    # yardımcılar
    def _feedback(self, durum: str, mesaj: str):
        fb = Feedback()
        fb.durum, fb.mesaj = durum, mesaj
        self.pub_feedback.publish(fb)

    def _konum_cb(self, msg: VehicleLocalPosition):
        self._son_konum = (msg, self.get_clock().now().nanoseconds)

    def konum(self) -> Konum:
        son = self._son_konum
        if son is not None:
            msg, an = son
            taze = (self.get_clock().now().nanoseconds - an) / 1e9 <= self.konum_zaman_asimi_s
            if taze and msg.xy_valid and msg.xy_global:
                lat, lon = ned_to_enlem_boylam(msg.x, msg.y, msg.ref_lat, msg.ref_lon)
                return Konum(lat, lon, float(-msg.z) if msg.z_valid else None, gps=True)
        return Konum(*self.varsayilan, irtifa_m=None, gps=False)

    @staticmethod
    def yeni_liste(eski: CommandList, adimlar: List[Dict[str, Any]]) -> CommandList:
        yeni = CommandList()
        yeni.t_konusma_bitti, yeni.t_stt_bitti = eski.t_konusma_bitti, eski.t_stt_bitti
        yeni.t_metin_geldi, yeni.t_komut_hazir = eski.t_metin_geldi, eski.t_komut_hazir
        yeni.kuyruga_ekle, yeni.metin = eski.kuyruga_ekle, eski.metin
        yeni.kaynak, yeni.ses_kaynagi = eski.kaynak, eski.ses_kaynagi
        yeni.adimlar = [adim_to_msg(a) for a in adimlar]
        return yeni

    # akış
    def _komut_cb(self, msg: CommandList):
        if dur_mu(msg):
            with self._kilit:
                self._nesil += 1
                iptal = self._bekleyen
                while not self._is_kuyrugu.empty():
                    try:
                        self._is_kuyrugu.get_nowait()
                    except queue.Empty:
                        break
            self.pub_cikis.publish(msg)  # önce dur, sonra açıklama
            if iptal:
                self._feedback("REDDEDILDI", f"dur geldi: bekleyen {iptal} harita komutu iptal edildi")
            return

        adimlar = [msg_to_adim(a) for a in msg.adimlar]
        with self._kilit:
            if self._bekleyen == 0 and not self.cozucu.gerekli_mi(adimlar):
                self.pub_cikis.publish(msg)  # harita işi yok: gecikmesiz geçiş
                return
            self._bekleyen += 1
            self._is_kuyrugu.put((self._nesil, msg, adimlar))

    def _isci(self):
        while True:
            nesil, msg, adimlar = self._is_kuyrugu.get()
            try:
                self.isle(nesil, msg, adimlar)
            except Exception as e:  # noqa: BLE001 - düğüm asla ölmemeli
                self.get_logger().error(f"harita komutu işlenemedi: {e}")
                self._feedback("HATA", f"harita komutu işlenemedi: {e}")
            finally:
                with self._kilit:
                    self._bekleyen = max(0, self._bekleyen - 1)

    def isle(self, nesil: int, msg: CommandList, adimlar: List[Dict[str, Any]]):
        if not self.cozucu.gerekli_mi(adimlar):
            sonuc_adimlari, mesajlar = adimlar, []
        else:
            cozum = self.cozucu.coz(adimlar, self.konum())
            if not cozum.basarili:
                with self._kilit:
                    if nesil != self._nesil:
                        return
                self.get_logger().warning(f"❌ '{msg.metin}': {cozum.hata}")
                self._feedback("REDDEDILDI", cozum.hata)
                return
            sonuc_adimlari, mesajlar = cozum.adimlar, cozum.mesajlar

        with self._kilit:
            if nesil != self._nesil:
                self._feedback("REDDEDILDI", f"'{msg.metin}' dur geldiği için iptal edildi")
                return
            for m in mesajlar:
                self.get_logger().info(f"📍 {m}")
                self._feedback("BILGI", m)
            self.pub_cikis.publish(self.yeni_liste(msg, sonuc_adimlari))


def main(args=None):
    rclpy.init(args=args)
    node = HaritaNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except Exception:
        if rclpy.ok():  # ctrl+c sonrası bağlam kapanınca gelen hata normaldir
            raise
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
