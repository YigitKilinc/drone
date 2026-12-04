#!/usr/bin/env python3
"""tek noktadan canlı boru hattı izleyici ve loglayıcı (pipeline.log)"""

from datetime import datetime
from pathlib import Path
import sys

import rclpy
from rclpy.node import Node

_BU_DIZIN = Path(__file__).resolve().parent
_ROS_WS_SITE = (
    _BU_DIZIN.parent
    / "ros2_ws"
    / "install"
    / "drone_interfaces"
    / "lib"
    / "python3.14"
    / "site-packages"
)
if _ROS_WS_SITE.is_dir() and str(_ROS_WS_SITE) not in sys.path:
    sys.path.insert(0, str(_ROS_WS_SITE))

from drone_interfaces.msg import CommandList, Feedback, VoiceText  # noqa: E402

LOG_DOSYASI = _BU_DIZIN.parent / "pipeline.log"


def _fark_ms(t_bas, t_son) -> float:
    b = t_bas.sec * 1000.0 + t_bas.nanosec / 1e6
    s = t_son.sec * 1000.0 + t_son.nanosec / 1e6
    return max(0.0, s - b) if b > 0 and s > 0 else 0.0


class PipelineLogger(Node):
    def __init__(self):
        super().__init__("pipeline_logger")
        self._dosya = open(LOG_DOSYASI, "w", encoding="utf-8")
        self._yaz(
            f"=== DRONE BORU HATTI LOGU (Başlangıç: {datetime.now().strftime('%H:%M:%S')}) ===\n"
        )

        self.create_subscription(VoiceText, "/voice/stt", self._stt_cb, 10)
        self.create_subscription(CommandList, "/drone/command", self._cmd_cb, 10)
        self.create_subscription(Feedback, "/drone/feedback", self._fb_cb, 10)
        self.get_logger().info(f"Logger hazır -> {LOG_DOSYASI}")

    def _yaz(self, metin: str) -> None:
        self._dosya.write(metin + "\n")
        self._dosya.flush()
        print(metin, flush=True)

    def _zaman(self) -> str:
        return datetime.now().strftime("%H:%M:%S.%f")[:-3]

    def _stt_cb(self, msg: VoiceText) -> None:
        stt_ms = _fark_ms(msg.t_konusma_bitti, msg.t_stt_bitti)
        self._yaz(
            f"\n[{self._zaman()}] 🎤 SES ALGILANDI -> WHISPER (STT)\n"
            f"   ├─ Duyulan Metin  : {msg.metin!r} (kaynak: {msg.kaynak})\n"
            f"   └─ Ses: {msg.konusma_s:.2f} sn   | Whisper Süresi: {stt_ms:.0f} ms"
        )

    def _cmd_cb(self, msg: CommandList) -> None:
        kaynak_etiket = {
            "hizli_yol": "⚡ HIZLI YOL (LLM'e GİTMEDİ)",
            "acil": "🛑 ACİL DURDURMA (LLM'e GİTMEDİ)",
            "onbellek": "💾 ÖNBELLEK (LLM'e GİTMEDİ)",
            "yer_rehberi": "📍 YER REHBERİ (LLM'e GİTMEDİ)",
            "llm": "🧠 LLM DEVREDE",
        }.get(msg.kaynak, msg.kaynak)

        parser_ms = _fark_ms(msg.t_metin_geldi, msg.t_komut_hazir)
        toplam_ms = _fark_ms(msg.t_konusma_bitti, msg.t_komut_hazir)

        adimlar = []
        for a in msg.adimlar:
            parca = {"komut": a.komut}
            if a.metre:
                parca["metre"] = a.metre
            if a.yon:
                parca["yon"] = a.yon
            if a.derece:
                parca["derece"] = a.derece
            if a.saniye:
                parca["saniye"] = a.saniye
            if a.hiz:
                parca["hiz"] = a.hiz
            if a.enlem or a.boylam:
                parca["enlem"] = a.enlem
                parca["boylam"] = a.boylam
            if a.tur:
                parca["tur"] = a.tur
            if getattr(a, "ad", ""):
                parca["ad"] = a.ad
            adimlar.append(parca)

        self._yaz(
            f"[{self._zaman()}] {kaynak_etiket}\n"
            f"   ├─ Normalize Metin: {msg.metin!r}\n"
            f"   ├─ Üretilen Komut : {adimlar}\n"
            f"   └─ Parser: {parser_ms:.1f} ms | Toplam (Ses Sonu -> Komut): {toplam_ms:.0f} ms"
        )

    def _fb_cb(self, msg: Feedback) -> None:
        self._yaz(f"[{self._zaman()}] 🚁 EXECUTOR: [{msg.durum}] {msg.mesaj}")

    def kapat(self):
        self._dosya.close()


def main():
    rclpy.init()
    node = PipelineLogger()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.kapat()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
