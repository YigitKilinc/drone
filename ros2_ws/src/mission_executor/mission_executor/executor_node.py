#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""görev yürütücü düğüm"""

import math
import os
from collections import deque
from typing import Optional, Tuple

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node

from drone_interfaces.msg import CommandList, DroneCommand, Feedback

from mission_executor.px4_interface import (
    NAV_AUTO_LAND, NAV_AUTO_PRECLAND, NAV_AUTO_RTL, NAV_DESCEND, PX4Interface,
)
from mission_executor.safety import (
    AracDurumu, DroneSafetyValidator, Hedef, Poz, Reddedildi, en_yakin_yer,
)
from mission_executor.yer_rehberi import yerleri_yukle


def _varsayilan_yer_dosyasi() -> str:
    """kurulu paketteki config/yerler.json (colcon install/share/mission_executor/config)"""
    try:
        from ament_index_python.packages import get_package_share_directory
        return os.path.join(get_package_share_directory('mission_executor'), 'config', 'yerler.json')
    except Exception:
        return ''

BEKLEMEDE = "BEKLEMEDE"
KALKIYOR = "KALKIYOR"
HAVADA = "HAVADA"
YURUTULUYOR = "YURUTULUYOR"
INIYOR = "INIYOR"
EVE_DONUYOR = "EVE_DONUYOR"

# in / eve_don sırasında PX4'ün olması beklenen navigasyon durumları
BEKLENEN_MODLAR = {
    INIYOR: {NAV_AUTO_LAND, NAV_AUTO_PRECLAND, NAV_DESCEND},
    EVE_DONUYOR: {NAV_AUTO_RTL, NAV_AUTO_LAND},  # rtl sonunda land'e geçebilir
}


class MissionExecutorNode(Node):
    def __init__(self):
        super().__init__('mission_executor')

        p = self.declare_parameter
        self.dt = 1.0 / float(p('frekans_hz', 20.0).value)
        self.VARIS_MESAFE_ESIGI = float(p('varis_esigi_m', 0.5).value)
        self.VARIS_HIZ_ESIGI = float(p('varis_hiz_esigi_mps', 0.3).value)
        self.YAW_ESIGI = float(p('yaw_esigi_rad', 0.17).value)  # ~10°
        self.BEKLEME_HOLD_SURESI = float(p('varis_bekleme_s', 0.3).value)
        self.MOD_ISTEK_ARALIGI = 1.0  # arm / mod komutu yeniden deneme aralığı (sn)
        self.MOD_MAX_DENEME = int(p('mod_max_deneme', 5).value)
        self.OFFBOARD_TOLERANS_S = 2.0  # offboard istendikten sonra geçiş için süre

        # güvenlik limitleri: drone_bringup/config/guvenlik.yaml (verilmezse safety.py varsayılanları)
        V = DroneSafetyValidator
        for param, alan in (('max_irtifa', 'MAX_IRTIFA'), ('min_irtifa', 'MIN_UCUS_IRTIFA'),
                            ('max_adim_mesafe', 'MAX_TEKIL_MESAFE'), ('geofence_yaricap', 'GEOFENCE_YARICAP'),
                            ('min_batarya', 'MIN_BATARYA'), ('max_bekle_saniye', 'MAX_BEKLEME_SURESI'),
                            ('min_hiz', 'MIN_HIZ'), ('max_hiz', 'MAX_HIZ'),
                            ('varsayilan_kalkis_irtifa', 'VARSAYILAN_KALKIS')):
            setattr(V, alan, float(p(param, float(getattr(V, alan))).value))
        self.get_logger().info(
            f"Güvenlik: tavan {V.MAX_IRTIFA:g} m, adım {V.MAX_TEKIL_MESAFE:g} m, "
            f"geofence {V.GEOFENCE_YARICAP:g} m, hız {V.MIN_HIZ:g}-{V.MAX_HIZ:g} m/s")

        # 0. çevrimdışı yer rehberi (yakin_yere_git adayları)
        yer_dosyasi = str(p('yer_dosyasi', _varsayilan_yer_dosyasi()).value)
        if yer_dosyasi and os.path.isfile(yer_dosyasi):
            self.yerler = tuple(yerleri_yukle(yer_dosyasi))
            self.get_logger().info(f"Yer rehberi: {len(self.yerler)} kayıt ({yer_dosyasi})")
        else:
            self.yerler = ()
            self.get_logger().warning(
                f"Yer rehberi bulunamadı ('{yer_dosyasi}'); 'yakin_yere_git' komutları reddedilecek.")

        # 1. PX4 arayüzü
        self.px4 = PX4Interface(
            self, telemetri_zaman_asimi_s=float(p('telemetri_zaman_asimi_s', 0.5).value))

        # 2. kuyruk ve durum
        self.komut_kuyrugu: deque = deque()
        self.aktif: Optional[Tuple[DroneCommand, Hedef]] = None
        self.durum = BEKLEMEDE
        self.son_hedef: Optional[Poz] = None  # havada asılıyken göreli komutların bazı
        self.bekle_bitis: Optional[float] = None
        self.hedefe_varis_ani: Optional[float] = None
        self._son_istek = 0.0  # son arm / mod komutunun zamanı
        self._mod_deneme = 0  # in / eve_don yeniden deneme sayısı
        self._mod_onaylandi = False  # PX4 beklenen moda geçti mi?
        self._offboard_istek_ani: Optional[float] = None
        self._setpoint_hazir = False  # ilk geçerli konum alınıp hedef kuruldu mu?
        self._telemetri_kayip = False

        # 3. dinamik hız yönetimi
        self.varsayilan_hiz: float = 5.0
        self.gecici_hiz_aktif: bool = False

        # 4. ros arayüzleri
        self.sub_command = self.create_subscription(
            CommandList, '/drone/command', self._komut_listesi_cb, 10)
        self.pub_feedback = self.create_publisher(Feedback, '/drone/feedback', 10)
        self.timer = self.create_timer(self.dt, self._dongu)

        self.get_logger().info(
            f"MissionExecutorNode {1.0 / self.dt:g} Hz döngü ile başlatıldı. Komutlar bekleniyor...")
        self._feedback_yayinla(BEKLEMEDE, "Dron hazır, görev komutları bekleniyor.")

    # yardimcilar
    def _simdi(self) -> float:
        return self.get_clock().now().nanoseconds / 1e9

    def _feedback_yayinla(self, durum: str, mesaj: str):
        fb = Feedback()
        fb.durum = durum
        fb.mesaj = mesaj
        self.pub_feedback.publish(fb)

    def _hedefe_git(self, poz: Poz):
        self.px4.hedef_yayinla(x=poz.x, y=poz.y, z=poz.z, yaw=poz.yaw)
        self.son_hedef = poz

    def _baz_poz(self) -> Poz:
        """yeni komutun göreli hesaplanacağı poz: havada asılıyken son hedef, değilse anlık konum"""
        if (self.son_hedef is not None and self.durum in (HAVADA, YURUTULUYOR)
                and self.px4.offboardda and self.px4.havada):
            return self.son_hedef
        return self.px4.poz()

    def _arac_durumu(self, poz: Optional[Poz] = None) -> AracDurumu:
        return AracDurumu(
            poz=poz if poz is not None else self._baz_poz(),
            havada=self.px4.havada or self.durum == KALKIYOR,
            batarya=self.px4.batarya_orani,
            ref_latlon=self.px4.ref_latlon,
            hiz=self.varsayilan_hiz,
            yerler=self.yerler,
        )

    def _offboard_iste(self):
        self.px4.offboard_moduna_gec()
        self._offboard_istek_ani = self._simdi()

    def _yerinde_kal(self):
        """hedefi anlık konuma eşitle (fren) ve havadaysa offboard'da tut (LAND/RTL'i keser)"""
        self._hedefe_git(self.px4.poz())
        if self.px4.havada and not self.px4.offboardda:
            self._offboard_iste()

    def _hizi_sifirla(self):
        if self.gecici_hiz_aktif:
            self.px4.hiz_ayarla(self.varsayilan_hiz)
            self.gecici_hiz_aktif = False

    def _iptal(self):
        """kuyruğu ve aktif komutu bırak; havadaysa olduğun yerde asılı kal"""
        self.komut_kuyrugu.clear()
        self.aktif = None
        self.bekle_bitis = None
        self.hedefe_varis_ani = None
        self._hizi_sifirla()
        if self.px4.havada:
            self._yerinde_kal()
            self.durum = HAVADA
        else:
            # kalkış henüz yerden kesilmeden iptal edildiyse motorları durdur
            if self.px4.armed and self.px4.yerde:
                self.px4.disarm()
            self._hedefe_git(self.px4.poz())
            self.durum = BEKLEMEDE

    # komut alma
    def _komut_listesi_cb(self, msg: CommandList):
        """/drone/command konusundan gelen yeni komut listesi callback'i"""
        self.get_logger().info(
            f"Yeni komut listesi: {len(msg.adimlar)} adım, kuyruğa ekle: {msg.kuyruga_ekle} "
            f"| '{msg.metin}' [{msg.kaynak or '?'}{'/' + msg.ses_kaynagi if msg.ses_kaynagi else ''}]")
        if not msg.adimlar:
            return

        # 1. hızlı bypass: 'dur' her şeyin önüne geçer - telemetri bayat olsa bile
        if any(a.komut.lower().strip() == 'dur' for a in msg.adimlar):
            self.get_logger().warning("🛑 ACİL DURDURMA ALINDI! Kuyruk iptal ediliyor, havada asılı kalınıyor.")
            if self.px4.hazir:
                self._iptal()
                self._feedback_yayinla("ACIL_DURDURULDU", "Acil durdurma tetiklendi. Drone sabitlendi.")
            else:
                # konum bilinmiyor: hedefi bayat konuma çekme; yalnızca görevi bırak
                self.komut_kuyrugu.clear()
                self.aktif = None
                self.bekle_bitis = None
                self._hizi_sifirla()
                self._feedback_yayinla(
                    "ACIL_DURDURULDU", "Görev kuyruğu temizlendi (PX4 telemetrisi yok: son hedefte kalınıyor).")
            return

        # 2. PX4 verisi yoksa / bayatsa başka hiçbir komut kabul edilmez
        if not self.px4.hazir:
            sebep = ("PX4 konum verisi yok ya da bayat "
                     f"(son veri {self.px4.telemetri_yasi_s:.1f} sn önce); komut uygulanamaz")
            self.get_logger().error(f"❌ {sebep}")
            self._feedback_yayinla("REDDEDILDI", sebep)
            return

        # 3. güvenlik: listeyi baştan sona simüle ederek kontrol et
        ekle = msg.kuyruga_ekle or self.durum == KALKIYOR
        if ekle and (self.aktif or self.komut_kuyrugu):
            # kuyruğun bitiş durumundan başla: önce aktif komut, sonra bekleyenler
            durum = self._arac_durumu()
            if self.aktif is not None:
                durum = DroneSafetyValidator.sonraki_durum(durum, self.aktif[1])
            kontrol_listesi = list(self.komut_kuyrugu) + list(msg.adimlar)
            atla = len(self.komut_kuyrugu)
        else:
            # mevcut görev iptal edilecek: yeni liste anlık konumdan başlar
            durum = self._arac_durumu(self.px4.poz() if self.aktif else None)
            kontrol_listesi = list(msg.adimlar)
            atla = 0

        try:
            DroneSafetyValidator.liste_kontrol_et(kontrol_listesi, durum)
        except Reddedildi as e:
            if atla:
                sebep = f"Kuyruktaki görevlerin ardından: {e}"
            else:
                sebep = str(e)
            self.get_logger().error(f"❌ Güvenlik İhlali: {sebep}")
            self._feedback_yayinla("REDDEDILDI", sebep)
            return

        # 4. kuyruk yönetimi
        if not ekle:
            self._iptal()
        self.komut_kuyrugu.extend(kontrol_listesi[atla:])
        self._feedback_yayinla(
            "YURUTULUYOR", f"{len(msg.adimlar)} yeni görev adımı kuyruğa alındı.")
        if self.aktif is None and self._setpoint_hazir:
            self._siradaki()

    # komut yürütme
    def _siradaki(self):
        """kuyruktan sıradaki komutu başlatır; anında biten komutları atlar"""
        while self.komut_kuyrugu:
            cmd = self.komut_kuyrugu.popleft()
            if self._baslat(cmd):
                return
        self.aktif = None
        if self.durum == YURUTULUYOR:
            self.durum = HAVADA if self.px4.havada else BEKLEMEDE

    def _baslat(self, cmd: DroneCommand) -> bool:
        """komutu başlatır, hemen biten komutlarda (hız, dur) False döner"""
        komut_tipi = cmd.komut.lower().strip()
        self.hedefe_varis_ani = None

        # durum değişmiş olabilir (rüzgâr, pilot, önceki adım): güncel duruma göre yeniden kontrol
        baslangic_durumu = self._arac_durumu()
        try:
            hedef = DroneSafetyValidator.kontrol_et(cmd, baslangic_durumu)
        except Reddedildi as e:
            self.get_logger().error(f"❌ Adım başlatılamadı ('{komut_tipi}'): {e}")
            self._feedback_yayinla("REDDEDILDI", f"'{komut_tipi}' başlatılamadı: {e}")
            self.komut_kuyrugu.clear()
            return False

        self.get_logger().info(
            f"==> ADIM BAŞLATILIYOR: '{komut_tipi}' | metre={cmd.metre}, yon='{cmd.yon}', "
            f"derece={cmd.derece}, hedef={hedef.tip}")

        # komuta özel hız (yalnızca bu adım boyunca)
        if cmd.hiz > 0.0 and hedef.tip == 'konum':
            self.px4.hiz_ayarla(cmd.hiz)
            self.gecici_hiz_aktif = True

        simdi = self._simdi()

        if hedef.tip == 'hiz':
            self.varsayilan_hiz = hedef.hiz
            self.px4.hiz_ayarla(self.varsayilan_hiz)
            self.gecici_hiz_aktif = False
            self._feedback_yayinla(
                self.durum, f"Varsayılan uçuş hızı {self.varsayilan_hiz:.2f} m/s olarak ayarlandı.")
            return False

        if hedef.tip == 'dur':
            self._iptal()
            return False

        self.aktif = (cmd, hedef)

        if hedef.tip == 'konum':
            if komut_tipi == 'kalk':
                self.durum = KALKIYOR
                self._hedefe_git(hedef.poz)
                # arm yalnızca burada (kalkış) yapılır
                self.px4.offboard_moduna_gec()
                self.px4.arm()
                self._son_istek = simdi
                self._feedback_yayinla(KALKIYOR, f"{hedef.poz.irtifa:.1f} m irtifaya kalkış yapılıyor.")
            else:
                self.durum = YURUTULUYOR
                self._hedefe_git(hedef.poz)
                if not self.px4.offboardda:
                    self._offboard_iste()  # örn. RTL/LAND'den sonra yeniden kontrolü al
                self._feedback_yayinla(YURUTULUYOR, self._aciklama(cmd, hedef, baslangic_durumu))
            return True

        if hedef.tip == 'bekle':
            self.bekle_bitis = simdi + hedef.saniye
            if self.px4.havada:
                self.durum = YURUTULUYOR
            self._feedback_yayinla(self.durum, f"{hedef.saniye:g} saniye bekleniyor.")
            return True

        if hedef.tip in ('in', 'eve_don'):
            self.durum = INIYOR if hedef.tip == 'in' else EVE_DONUYOR
            self._mod_deneme = 0
            self._mod_onaylandi = False
            self._mod_komutu_gonder()
            self._feedback_yayinla(
                self.durum, "İniş yapılıyor..." if hedef.tip == 'in' else "Eve dönüş (RTL) başlatıldı.")
            return True

        return False

    def _aciklama(self, cmd: DroneCommand, hedef: Hedef, durum: AracDurumu) -> str:
        k = cmd.komut.lower().strip()
        if k == 'don':
            return f"{DroneSafetyValidator.don_acisi(cmd):+.0f} derece dönülüyor."
        if k == 'git_koordinat':
            return f"GPS ({cmd.enlem}, {cmd.boylam}) koordinatına gidiliyor."
        if k == 'yakin_yere_git':
            # hedef zaten doğrulandı, burada sadece adını söylemek için tekrar seçiliyor
            try:
                yer, _, _, d = en_yakin_yer(cmd.tur.lower().strip(), durum)
                return f"En yakın {cmd.tur}: {yer.ad} (~{d:.0f} m) — gidiliyor."
            except Reddedildi:
                return f"En yakın {cmd.tur} konumuna gidiliyor."
        if k == 'git_yon':
            return f"{cmd.yon} yönünde {DroneSafetyValidator.git_yon_mesafesi(cmd, durum):.1f} m ilerleniyor."
        return f"'{k}': hedef irtifa {hedef.poz.irtifa:.1f} m."

    def _mod_komutu_gonder(self):
        """in / eve_don komutunu PX4'e (yeniden) gönderir"""
        if self.durum == INIYOR:
            self.px4.inis_yap()
        else:
            self.px4.eve_don()
        self._mod_deneme += 1
        self._son_istek = self._simdi()

    def _adimi_bitir(self, durum: str, mesaj: str):
        """aktif adımı tamamlar ve sıradakine geçer"""
        self._hizi_sifirla()
        self.durum = durum
        self._feedback_yayinla(durum, mesaj)
        self.aktif = None
        self.bekle_bitis = None
        self.hedefe_varis_ani = None
        self._siradaki()

    # 20 hz ana döngü
    def _dongu(self):
        # a) telemetri kontrolü
        if not self.px4.hazir:
            if self._setpoint_hazir:
                # akışı kesme: bağlantı kısa süreli koptuysa PX4 offboard'dan düşmesin
                self.px4.setpoint_yayinla(dt=self.dt)
                if not self._telemetri_kayip:
                    self._telemetri_kayip = True
                    self.get_logger().error(
                        "⚠️ PX4 telemetrisi kesildi/bayatladı; aktif görev iptal edildi.")
                    self.komut_kuyrugu.clear()
                    self.aktif = None
                    self.bekle_bitis = None
                    self._feedback_yayinla(
                        "HATA", "PX4 telemetrisi kesildi; görev iptal edildi, yeni komut kabul edilmiyor.")
            return

        if self._telemetri_kayip:
            self._telemetri_kayip = False
            self.get_logger().info("✅ PX4 telemetrisi geri geldi.")
            if self.px4.havada:
                self._yerinde_kal()
            else:
                self._hedefe_git(self.px4.poz())
            self.durum = HAVADA if self.px4.havada else BEKLEMEDE
            self._feedback_yayinla(self.durum, "PX4 telemetrisi geri geldi; komut bekleniyor.")

        if not self._setpoint_hazir:
            # ilk geçerli konum: hedefi buraya kur (0,0,0 gibi rastgele bir hedefle akış başlamasın)
            self._hedefe_git(self.px4.poz())
            self._setpoint_hazir = True

        # b) PX4 setpoint yayını (offboard failsafe kuralı)
        self.px4.setpoint_yayinla(dt=self.dt)

        simdi = self._simdi()

        # c) pilot/failsafe motorları durdurduysa
        if self.durum in (HAVADA, YURUTULUYOR) and not self.px4.armed:
            self.get_logger().warning("Drone artık arm değil; kuyruk temizlendi.")
            self.komut_kuyrugu.clear()
            self.aktif = None
            self.durum = BEKLEMEDE
            self._feedback_yayinla(BEKLEMEDE, "Drone artık arm değil; kuyruk temizlendi.")

        # d) aktif komut yoksa kuyruktan al
        if self.aktif is None and self.komut_kuyrugu:
            self._siradaki()

        # e) duruma göre ilerleme
        if self.durum == KALKIYOR:
            self._kalkis_denetle(simdi)
        elif self.durum in (INIYOR, EVE_DONUYOR):
            self._mod_denetle(simdi)
        elif self.aktif is not None:
            self._aktif_komut_denetle(simdi)

    def _kalkis_denetle(self, simdi: float):
        # arm ve offboard yalnızca kalkışta, 1 sn arayla yeniden istenir
        if simdi - self._son_istek >= self.MOD_ISTEK_ARALIGI:
            if not self.px4.offboardda:
                self.px4.offboard_moduna_gec()
            if not self.px4.armed:
                self.px4.arm()
            self._son_istek = simdi
        if self.px4.armed and self.px4.offboardda and self._vardi_mi(simdi):
            self._adimi_bitir(HAVADA, "'kalk' adımı tamamlandı.")

    def _mod_denetle(self, simdi: float):
        """in / eve_don: PX4 moda geçene kadar yeniden gönder; motorlar durunca bitir"""
        if not self.px4.armed:
            mesaj = "İniş başarıyla tamamlandı." if self.durum == INIYOR else "Eve dönüş ve iniş tamamlandı."
            self._adimi_bitir(BEKLEMEDE, mesaj)
            return

        beklenen = BEKLENEN_MODLAR[self.durum]
        if self.px4.nav_state in beklenen:
            self._mod_onaylandi = True
            return

        if self._mod_onaylandi:
            # PX4 beklenen moddaydı ama çıktı (pilot ya da failsafe başka moda aldı)
            self.get_logger().warning(f"PX4 {self.durum} modundan çıktı (nav_state={self.px4.nav_state}).")
            self.aktif = None
            self.komut_kuyrugu.clear()
            self.durum = HAVADA
            self._feedback_yayinla(HAVADA, "İniş/RTL dışarıdan kesildi; komut bekleniyor.")
            return

        if simdi - self._son_istek < self.MOD_ISTEK_ARALIGI:
            return
        if self._mod_deneme < self.MOD_MAX_DENEME:
            self.get_logger().warning(
                f"PX4 {self.durum} moduna geçmedi; komut yeniden gönderiliyor "
                f"({self._mod_deneme + 1}/{self.MOD_MAX_DENEME}).")
            self._mod_komutu_gonder()
            return

        ad = "İniş" if self.durum == INIYOR else "Eve dönüş (RTL)"
        self.get_logger().error(f"❌ {ad} komutu PX4 tarafından kabul edilmedi.")
        self._iptal()
        self._feedback_yayinla("HATA", f"{ad} komutu PX4 tarafından kabul edilmedi; olduğum yerde bekliyorum.")

    def _aktif_komut_denetle(self, simdi: float):
        _, hedef = self.aktif

        # Konum/bekleme sırasında PX4 offboard'dan çıktıysa (pilot, failsafe) zorla geri alma
        if self.px4.havada and not self.px4.offboardda:
            istek = self._offboard_istek_ani
            if istek is None or simdi - istek > self.OFFBOARD_TOLERANS_S:
                self.get_logger().warning(
                    f"PX4 OFFBOARD dışında (nav_state={self.px4.nav_state}); görev iptal edildi.")
                self.komut_kuyrugu.clear()
                self.aktif = None
                self.durum = HAVADA
                self._feedback_yayinla(HAVADA, "PX4 başka moda geçti (pilot/failsafe); görev iptal edildi.")
                return
        elif self.px4.offboardda:
            self._offboard_istek_ani = None

        if hedef.tip == 'bekle':
            if self.bekle_bitis is not None and simdi >= self.bekle_bitis:
                self._adimi_bitir(HAVADA if self.px4.havada else BEKLEMEDE, "Bekleme tamamlandı.")
            return

        if self._vardi_mi(simdi):
            komut = self.aktif[0].komut
            self.get_logger().info(f"Adım tamamlandı: {komut}")
            self._adimi_bitir(HAVADA, f"'{komut}' adımı tamamlandı.")

    def _vardi_mi(self, simdi: float) -> bool:
        """hedefe mesafe, hız ve yaw eşiklerinin altında BEKLEME_HOLD_SURESI kadar kalındı mı?"""
        h = self.son_hedef
        p = self.px4.poz()
        kalan = math.dist((h.x, h.y, h.z), (p.x, p.y, p.z))
        yaw_farki = abs(math.atan2(math.sin(h.yaw - p.yaw), math.cos(h.yaw - p.yaw)))
        hiz = math.sqrt(self.px4.vx ** 2 + self.px4.vy ** 2 + self.px4.vz ** 2)

        if kalan < self.VARIS_MESAFE_ESIGI and hiz < self.VARIS_HIZ_ESIGI and yaw_farki < self.YAW_ESIGI:
            if self.hedefe_varis_ani is None:
                self.hedefe_varis_ani = simdi
            return simdi - self.hedefe_varis_ani >= self.BEKLEME_HOLD_SURESI
        self.hedefe_varis_ani = None
        return False


def main(args=None):
    rclpy.init(args=args)
    node = MissionExecutorNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        node.get_logger().info("MissionExecutor klavyeden durduruldu.")
    except Exception:
        if rclpy.ok():  # ctrl+c sonrası (launch) bağlam kapanınca gelen hata normaldir
            raise
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
