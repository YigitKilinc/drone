#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adım 5: ros 2 komut ayrıştırıcı düğümü (command_parser)"""

import importlib.util
import os
import queue
import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional

import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import Empty, String

# mesaj tipleri yoksa düğüm açılmamalı (sahte dataclass yedeği kaldırıldı)
from drone_interfaces.msg import CommandList, DroneCommand, Feedback, VoiceText

# önceki adımların modüllerini yükleme
modul_dizini = os.path.dirname(os.path.abspath(__file__))


def _modul_yukle(ad: str, dosya: str):
    yol = os.path.join(modul_dizini, dosya)
    spec = importlib.util.spec_from_file_location(ad, yol)
    if spec is None or spec.loader is None:
        raise ImportError(f"{dosya} bulunamadı: {yol}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


normalize_et = _modul_yukle("normalizer", "02_turkce_normalizasyon.py").normalize_et
acil_mi = _modul_yukle("fast_path", "03_fast_path.py").acil_mi
_mod_cozucu = _modul_yukle("komut_cozucu", "04_komut_cozucu.py")
KomutCozucu = _mod_cozucu.KomutCozucu
Cozum = _mod_cozucu.Cozum
msg_alanlarina = _modul_yukle("llm_mod", "01_llm_prompt_ve_parametreler.py").msg_alanlarina


# yardımcı dönüştürücü: json adımından ros 2 DroneCommand mesajına
def adim_to_msg(adim: Dict[str, Any]) -> DroneCommand:
    """sözlük formatındaki ayrıştırılmış adımı DroneCommand mesaj nesnesine dönüştürür"""
    msg = DroneCommand()
    temiz_alanlar = msg_alanlarina(adim)
    for alan, deger in temiz_alanlar.items():
        if hasattr(msg, alan):
            # sayısal alanları float/int tipine güvenle dök
            if isinstance(deger, (int, float)):
                setattr(msg, alan, float(deger))
            else:
                setattr(msg, alan, str(deger))
    return msg


@dataclass
class _Is:
    """llm işçi thread'ine giden iş"""
    ham: str
    norm: str
    ses: Optional[Any]  # VoiceText ya da None (yazılı metin)
    t_metin_geldi: Time
    nesil: int  # kuyruğa girdiği andaki iptal nesli


# ros 2 parser düğümü
class ParserNode(Node):
    """türkçe konuşma/metin girdilerini ayrıştırıp /drone/command üzerinden yürütücü düğüme"""

    def __init__(self):
        super().__init__('command_parser')

        # 1. parametre tanımlamaları
        p = self.declare_parameter
        self.llm_aktif = p('llm_acik', True).value
        self.hizli_yol_aktif = p('hizli_yol_acik', True).value
        self.onbellek_boyutu = int(p('onbellek_boyutu', 256).value)
        self.llm_url = p('llm_url', 'http://127.0.0.1:8080').value
        is_kuyrugu_boyutu = int(p('is_kuyrugu_boyutu', 4).value)
        # boş -> ros2_ws/src/mission_executor/config/yerler.json (executor ile aynı dosya olmalı)
        yer_dosyasi = str(p('yer_dosyasi', '').value) or None

        # 2. komut çözücü motorunu başlat
        self.cozucu = KomutCozucu(
            llm_aktif=self.llm_aktif,
            hizli_yol_aktif=self.hizli_yol_aktif,
            onbellek_boyutu=self.onbellek_boyutu,
            yer_dosyasi=yer_dosyasi
        )

        # 3. yayıncılar (publishers)
        self.komut_pub = self.create_publisher(CommandList, '/drone/command', 10)
        self.feedback_pub = self.create_publisher(Feedback, '/drone/feedback', 10)

        # 4. iş parçacığı yönetimi
        self._llm_kilit = threading.Lock()
        # acil olmayan cümleler bu kuyruktan tek işçi thread'ine gider; callback beklemez
        self._is_kuyrugu: "queue.Queue[Optional[_Is]]" = queue.Queue(maxsize=is_kuyrugu_boyutu)
        # "dur" her geldiğinde artar; eski nesilden kalan llm sonuçları yayınlanmaz
        self._iptal_nesli = 0
        self._nesil_kilit = threading.Lock()

        cb_group = ReentrantCallbackGroup()
        self.sub_text = self.create_subscription(
            String, '/voice/text', self._metin_cb, 10, callback_group=cb_group)
        self.sub_stt = self.create_subscription(
            VoiceText, '/voice/stt', self._ses_cb, 10, callback_group=cb_group)
        # başka kaynaktan gelen 'dur' ya da iptal de bekleyen llm işlerini geçersiz kılar
        self.sub_komut = self.create_subscription(
            CommandList, '/drone/command', self._komut_cb, 10, callback_group=cb_group)
        self.sub_iptal = self.create_subscription(
            Empty, '/voice/iptal', self._iptal_cb, 10, callback_group=cb_group)

        self._calisiyor = True
        self._isci = threading.Thread(target=self._isci_dongusu, name='llm_isci', daemon=True)
        self._isci.start()

        # 5. asenkron llm ısıtma Timer'ı (başlangıçta düğümü dondurmamak için)
        if self.llm_aktif:
            self._isinma_timer = self.create_timer(
                0.1,
                self._isit_timer_cb,
                callback_group=MutuallyExclusiveCallbackGroup()
            )

        self.get_logger().info(
            f"Parser Düğümü Başlatıldı. LLM: {'Aktif (' + self.llm_url + ')' if self.llm_aktif else 'Kapalı'}, "
            f"Hızlı Yol: {'Açık' if self.hizli_yol_aktif else 'Kapalı'}"
        )

    # ısınma
    def _isit_timer_cb(self):
        """düğüm ayağa kalktıktan hemen sonra tek sefer çalışan ısınma fonksiyonu"""
        self._isinma_timer.cancel()
        self.get_logger().info("LLM ısınma (warm-up) isteği gönderiliyor...")

        with self._llm_kilit:
            if not self.cozucu.saglikli(sunucu_url=self.llm_url):
                self.get_logger().warning(
                    f"⚠️ llama-server'a ulaşılamadı ({self.llm_url}); yalnızca Hızlı Yol (Fast-Path) ve Acil Durdurma devrede."
                )
                return
            basarili = self.cozucu.isit(sunucu_url=self.llm_url)

        if basarili:
            self.get_logger().info("✅ LLM başarıyla ısıtıldı. KV-Cache hazır.")
        else:
            self.get_logger().warning(
                f"⚠️ llama-server'a ulaşılamadı ({self.llm_url}). "
                "Düğüm çalışmaya devam ediyor; yalnızca Hızlı Yol (Fast-Path) ve Acil Durdurma devrede."
            )

    # girişler
    def _metin_cb(self, msg: String):
        """/voice/text konusundan gelen metin callback'i"""
        ham_metin = msg.data.strip()
        if ham_metin:
            self._al(ham_metin, ses_msg=None)

    def _ses_cb(self, msg: VoiceText):
        """/voice/stt konusundan gelen ses metni callback'i"""
        ham_metin = msg.metin.strip()
        if ham_metin:
            self._al(ham_metin, ses_msg=msg)

    def _al(self, ham_metin: str, ses_msg=None):
        """callback'ten çağrılır ve hiçbir zaman llm'i beklemez"""
        t_metin_geldi = self.get_clock().now()
        norm_metin = normalize_et(ham_metin)

        if acil_mi(norm_metin):
            # 1) bundan önce söylenmiş ve henüz yayınlanmamış her şeyi geçersiz kıl
            self._bekleyenleri_iptal_et("Acil komut")
            # 2) kilitsiz çöz (acil yol llm'e hiç gitmez) ve hemen yayınla
            cozum = self.cozucu.coz(norm_metin, onceden_normalize=True)
            self._sonucu_yayinla(cozum, ham_metin, ses_msg, t_metin_geldi)
            return

        with self._nesil_kilit:
            nesil = self._iptal_nesli
        try:
            self._is_kuyrugu.put_nowait(_Is(ham_metin, norm_metin, ses_msg, t_metin_geldi, nesil))
        except queue.Full:
            self.get_logger().warning(f"❌ Parser meşgul, cümle atlandı: '{ham_metin}'")
            self._feedback("REDDEDILDI", f"Meşgulüm, tekrar söyleyin: '{ham_metin}'")

    def _bekleyenleri_iptal_et(self, sebep: str):
        """iptal neslini artırır ve kuyruğu boşaltır: o an llm'de olan iş bitse bile yayınlanmaz"""
        with self._nesil_kilit:
            self._iptal_nesli += 1
        atilan = self._kuyrugu_bosalt()
        if atilan:
            self.get_logger().warning(f"🛑 {sebep}: bekleyen {atilan} cümle iptal edildi.")

    def _komut_cb(self, msg: CommandList):
        """/drone/command: başka kaynaktan 'dur' geldiyse bekleyen işler geçersiz"""
        if any(a.komut.lower().strip() == 'dur' for a in msg.adimlar):
            self._bekleyenleri_iptal_et(f"Dışarıdan 'dur' ({msg.kaynak or '?'})")

    def _iptal_cb(self, _msg: Empty):
        """/voice/iptal: telefon/köprü bekleyen komuttan vazgeçti"""
        self._bekleyenleri_iptal_et("İptal isteği")

    def _kuyrugu_bosalt(self) -> int:
        sayi = 0
        while True:
            try:
                is_ = self._is_kuyrugu.get_nowait()
            except queue.Empty:
                return sayi
            if is_ is not None:
                sayi += 1

    # llm işçisi
    def _isci_dongusu(self):
        while self._calisiyor:
            is_ = self._is_kuyrugu.get()
            if is_ is None:  # kapanış işareti
                return
            try:
                with self._llm_kilit:
                    cozum = self.cozucu.coz(is_.norm, onceden_normalize=True)
            except Exception as e:  # işçi thread'i asla ölmemeli
                self.get_logger().error(f"Çözücü hatası '{is_.ham}': {e}")
                self._feedback("REDDEDILDI", f"İç hata: '{is_.ham}'")
                continue

            with self._nesil_kilit:
                gecersiz = is_.nesil != self._iptal_nesli
            if gecersiz:
                self.get_logger().warning(
                    f"⏭️ '{is_.ham}' çözüldü ama arada acil durdurma geldi; YAYINLANMADI.")
                continue
            self._sonucu_yayinla(cozum, is_.ham, is_.ses, is_.t_metin_geldi)

    # çıktı
    def _feedback(self, durum: str, mesaj: str):
        fb = Feedback()
        fb.durum = durum
        fb.mesaj = mesaj
        self.feedback_pub.publish(fb)

    def _sonucu_yayinla(self, cozum, ham_metin: str, ses_msg, t_metin_geldi: Time):
        t_komut_hazir = self.get_clock().now()

        # 1. komut anlaşılamadıysa veya boşsa
        if not cozum.komut_var:
            self.get_logger().warning(
                f"❌ Reddedildi: '{ham_metin}' -> [{cozum.kaynak}] {cozum.hata} ({cozum.sure_ms:.1f} ms)"
            )
            self._feedback("REDDEDILDI", f"Anlaşılamadı: '{cozum.metin}' ({cozum.hata})")
            return

        # 2. başarılı komut listesini oluştur
        cikti = CommandList()
        cikti.adimlar = [adim_to_msg(adim) for adim in cozum.adimlar]
        cikti.kuyruga_ekle = cozum.kuyruga_ekle
        cikti.metin = cozum.metin
        cikti.kaynak = cozum.kaynak
        cikti.t_metin_geldi = t_metin_geldi.to_msg()
        cikti.t_komut_hazir = t_komut_hazir.to_msg()

        if ses_msg is not None:
            cikti.t_konusma_bitti = ses_msg.t_konusma_bitti
            cikti.t_stt_bitti = ses_msg.t_stt_bitti
            cikti.ses_kaynagi = ses_msg.kaynak
            t0 = ses_msg.t_konusma_bitti.sec + ses_msg.t_konusma_bitti.nanosec / 1e9
            t1 = ses_msg.t_stt_bitti.sec + ses_msg.t_stt_bitti.nanosec / 1e9
            self.get_logger().info(
                f"🎤 Ses [{ses_msg.kaynak}]: {ses_msg.konusma_s:.1f} sn konuşma, STT {(t1 - t0) * 1000:.0f} ms"
            )
        else:
            # yazılı metinde konuşma yok; başlangıç = metnin geldiği an
            cikti.t_konusma_bitti = t_metin_geldi.to_msg()
            cikti.ses_kaynagi = ""

        # 3. /drone/command konusuna yayınla
        self.komut_pub.publish(cikti)

        # 4. geri bildirim yayınla
        self._feedback(
            "ACIL_DURDURULDU" if cozum.kaynak == "acil" else "YURUTULUYOR",
            f"Komut işlendi ({cozum.kaynak}): {len(cozum.adimlar)} adım.",
        )

        # 5. terminale anlaşılır bilgi bas
        llm_bilgi = f", LLM süresi: {cozum.llm_ms:.1f} ms" if cozum.kaynak == "llm" else ""
        kuyruk_bilgi = " [Kuyruğa Eklenecek]" if cozum.kuyruga_ekle else " [Mevcut Görevi İptal Et]"
        bekleme_ms = (t_komut_hazir - t_metin_geldi).nanoseconds / 1e6
        self.get_logger().info(
            f"⚡ Çözüldü: '{ham_metin}' -> {len(cozum.adimlar)} adım [{cozum.kaynak}]{kuyruk_bilgi} "
            f"Çözüm: {cozum.sure_ms:.2f} ms, metin->komut: {bekleme_ms:.1f} ms{llm_bilgi}"
        )

    def kapat(self):
        self._calisiyor = False
        self._kuyrugu_bosalt()
        try:
            self._is_kuyrugu.put_nowait(None)
        except queue.Full:
            pass


# main fonksiyonu
def main(args=None):
    rclpy.init(args=args)
    node = ParserNode()

    # callback'ler artık bloklanmadığı için 2 thread yeter: biri abonelikler, biri ısınma timer'ı
    executor = MultiThreadedExecutor(num_threads=2)
    executor.add_node(node)

    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.kapat()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
