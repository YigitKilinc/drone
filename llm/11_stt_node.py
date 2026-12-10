#!/usr/bin/env python3
"""faz 3 - adım 3.3 (modül 2/2): ros 2 stt düğümü (3 iş parçacıklı boru hattı)"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import importlib.util
from pathlib import Path
import queue
import sys
import threading
import time

from builtin_interfaces.msg import Time
import rclpy
from rclpy.node import Node
from std_msgs.msg import String

# sanal ortam (venv) ve ros 2 çalışma alanı (ros2_ws) yollarını otomatik ekle
_BU_DIZIN = Path(__file__).resolve().parent
_VENV_SITE = _BU_DIZIN.parent / "venv" / "lib" / "python3.14" / "site-packages"
_ROS_WS_SITE = (
    _BU_DIZIN.parent
    / "ros2_ws"
    / "install"
    / "drone_interfaces"
    / "lib"
    / "python3.14"
    / "site-packages"
)

for _ek_yol in (_VENV_SITE, _ROS_WS_SITE):
    if _ek_yol.is_dir() and str(_ek_yol) not in sys.path:
        sys.path.insert(0, str(_ek_yol))

from drone_interfaces.msg import VoiceText  # noqa: E402


def _yukle(modul_adi: str, dosya_adi: str):
    """aynı klasördeki numaralı modülleri dinamik olarak yükler"""
    yol = _BU_DIZIN / dosya_adi
    spec = importlib.util.spec_from_file_location(modul_adi, yol)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[modul_adi] = modul
    spec.loader.exec_module(modul)
    return modul


_vad_mod = _yukle("vad_modulu", "07_vad_modulu.py")
_stt_mod = _yukle("stt_motoru", "09_stt_motoru.py")
_ses_mod = _yukle("ses_kaynagi", "10_ses_kaynagi.py")

SileroVAD = _vad_mod.SileroVAD
KonusmaAyirici = _vad_mod.KonusmaAyirici
Konusma = _vad_mod.Konusma

FasterWhisperSTT = _stt_mod.FasterWhisperSTT
VARSAYILAN_MODEL_YOLU = _stt_mod.VARSAYILAN_MODEL_YOLU
DRONE_SOZLUGU = _stt_mod.DRONE_SOZLUGU
PROMPT_SINIRI = _stt_mod.PROMPT_SINIRI
sozluk_sec = _stt_mod.sozluk_sec

MikrofonAkisi = _ses_mod.MikrofonAkisi
wav_oku_16k = _ses_mod.wav_oku_16k
wav_yaz = _ses_mod.wav_yaz
mikrofonlari_listele = _ses_mod.mikrofonlari_listele
ORNEKLEME_HIZI = _ses_mod.ORNEKLEME_HIZI
BLOK_ORNEK = _ses_mod.BLOK_ORNEK


# 1. vad -> stt arası kuyruk veri paketi
@dataclass
class ZamanliKonusma:
    """vad'dan çıkan tek parça konuşmayı ve bittiği anın ros zamanını tutar"""

    konusma: Konusma
    t_konusma_bitti: Time
    kaynak: str = "mikrofon"  # 'mikrofon' | 'dosya'
    dosya: str = ""


# 2. ros 2 stt düğümü (STTNode)
class STTNode(Node):
    """mikrofon -> vad -> whisper stt -> /voice/stt boru hattını yöneten düğüm"""

    def __init__(
        self,
        model_yolu: str = VARSAYILAN_MODEL_YOLU,
        cihaz: str = "cpu",
        hesap_tipi: str = "int8",
        ilk_prompt: str = DRONE_SOZLUGU,
        vad_esik: float = 0.5,
        bitis_sessizlik_ms: int = 400,
        mikrofon_ac: bool = True,
        mikrofon_cihazi: int | str | None = None,
        kayit_klasoru: str = "",
    ):
        super().__init__("stt_node")
        self.kayit_klasoru = str(Path(kayit_klasoru).expanduser()) if kayit_klasoru else ""

        # adım 1: ros 2 yayıncı ve abone kurulumu
        self.yayinci = self.create_publisher(VoiceText, "/voice/stt", 10)
        self.wav_abone = self.create_subscription(
            String, "/voice/wav_tetik", self._wav_tetik_cb, 10
        )
        self.dosya_abone = self.create_subscription(
            String, "/voice/dosya", self._wav_tetik_cb, 10
        )

        # adım 2: vad ve konuşma ayırıcı kurulumu
        self.get_logger().info("1/3 Silero VAD yükleniyor...")
        self._vad = SileroVAD()
        self._ayirici = KonusmaAyirici(
            olasilik_fn=self._vad,
            esik=vad_esik,
            bitis_sessizlik_ms=bitis_sessizlik_ms,
        )

        # adım 3: faster-whisper stt motoru kurulumu ve ısıtma
        self.get_logger().info(f"2/3 Faster-Whisper yükleniyor ({model_yolu})...")
        t0 = time.perf_counter()
        self._stt = FasterWhisperSTT(
            model_yolu=model_yolu,
            cihaz=cihaz,
            hesap_tipi=hesap_tipi,
            ilk_prompt=ilk_prompt,
        )
        yukleme_ms = (time.perf_counter() - t0) * 1000.0
        isitma_ms = self._stt.isit()
        self.get_logger().info(
            f"    -> Whisper hazır (yükleme={yukleme_ms:.0f} ms, ısıtma={isitma_ms:.0f} ms, "
            f"sözlük={self._stt.prompt_token}/{PROMPT_SINIRI} token)"
        )

        # adım 4: iş parçacıkları arası fifo kuyruklar _ses_kuyrugu: mikrofon -> vad arası
        self._ses_kuyrugu: queue.Queue = queue.Queue(maxsize=320)
        # _stt_kuyrugu: vad -> stt arası (tamamlanmış konuşma paketleri)
        self._stt_kuyrugu: queue.Queue = queue.Queue(maxsize=16)

        self._calisiyor = True

        # adım 5: thread 2 (vad) ve thread 3 (stt) başlat
        self._vad_thread = threading.Thread(
            target=self._vad_dongusu, name="vad_thread", daemon=True
        )
        self._stt_thread = threading.Thread(
            target=self._stt_dongusu, name="stt_thread", daemon=True
        )
        self._vad_thread.start()
        self._stt_thread.start()

        # adım 6: thread 1 (mikrofon donanımı) başlat
        self._mikrofon: MikrofonAkisi | None = None
        if mikrofon_ac:
            self.get_logger().info("3/3 Mikrofon akışı başlatılıyor...")
            self._mikrofon = MikrofonAkisi(
                ses_kuyrugu=self._ses_kuyrugu,
                cihaz=mikrofon_cihazi,
            )
            self._mikrofon.baslat()
            self.get_logger().info(
                f"Mikrofon DİNLİYOR: {self._mikrofon.aktif_cihaz_bilgisi} "
                f"(16 kHz, 32 ms çerçeve, VAD eşik={vad_esik})"
            )
        else:
            self.get_logger().info(
                "3/3 Mikrofon kapalı (--no-mic). Sadece WAV dosyası / tetik modu aktif."
            )

    # thread 2: vad döngüsü (512 örnek alır -> cümle bitince tek parça yapar)
    def _vad_dongusu(self) -> None:
        """_ses_kuyrugu'ndan sırayla 32 ms'lik çerçeveleri çekip vad'a verir"""
        while self._calisiyor:
            try:
                cerceve = self._ses_kuyrugu.get(timeout=0.1)
            except queue.Empty:
                continue

            # KonusmaAyirici çerçeveleri besle() ile biriktirir
            konusmalar = self._ayirici.besle(cerceve)
            for konusma in konusmalar:
                # konuşma tam şu an bitti!
                t_bitti = self.get_clock().now().to_msg()
                paket = ZamanliKonusma(
                    konusma=konusma,
                    t_konusma_bitti=t_bitti,
                    kaynak="mikrofon",
                )

                try:
                    self._stt_kuyrugu.put_nowait(paket)
                    self.get_logger().info(
                        f"[VAD] Konuşma yakalandı ({konusma.sure_s:.2f} sn) -> STT kuyruğuna eklendi."
                    )
                except queue.Full:
                    self.get_logger().warning("[VAD] STT kuyruğu dolu, konuşma atlandı!")

    # thread 3: stt döngüsü (konusma alır -> metne çevirir -> ros'a yayınlar)
    def _stt_dongusu(self) -> None:
        """_stt_kuyrugu'ndan sırayla konuşmaları çekip whisper ile metne çevirir"""
        while self._calisiyor:
            try:
                zk: ZamanliKonusma = self._stt_kuyrugu.get(timeout=0.1)
            except queue.Empty:
                continue

            # whisper modeliyle sesi türkçe metne çevir
            sonuc = self._stt.cevir(zk.konusma.ornekler)
            t_stt_bitti = self.get_clock().now().to_msg()

            # eğer metin boşsa (gürültü veya halüsinasyon filtresine takıldıysa)
            if not sonuc.metin:
                if sonuc.atilan:
                    self.get_logger().info(
                        f"[STT] Filtrelendi ({sonuc.sure_ms:.0f} ms): {sonuc.atilan}"
                    )
                continue

            # geçerli komut metni çıktı -> /voice/stt topiğine yayınla!
            self._yayinla(
                metin=sonuc.metin,
                kaynak=zk.kaynak,
                dosya=zk.dosya,
                t_konusma_bitti=zk.t_konusma_bitti,
                t_stt_bitti=t_stt_bitti,
                konusma_s=zk.konusma.sure_s,
                stt_ms=sonuc.sure_ms,
                atilan=sonuc.atilan,
            )
            if zk.kaynak == "mikrofon" and self.kayit_klasoru:
                self._kaydet(zk.konusma.ornekler, sonuc.metin)

    def _kaydet(self, ornekler, metin: str) -> None:
        """her mikrofon konuşmasını wav + duyulanlar.tsv olarak saklar (veri toplama için)"""
        import datetime

        klasor = Path(self.kayit_klasoru)
        klasor.mkdir(parents=True, exist_ok=True)
        ad = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        wav_yaz(klasor / f"{ad}.wav", ornekler)
        with open(klasor / "duyulanlar.tsv", "a", encoding="utf-8") as f:
            f.write(f"{ad}.wav\t{metin}\n")

    # ros 2 mesaj yayınlama yardımcıları
    def _yayinla(
        self,
        metin: str,
        kaynak: str,
        dosya: str,
        t_konusma_bitti: Time,
        t_stt_bitti: Time,
        konusma_s: float,
        stt_ms: float,
        atilan: str = "",
    ) -> None:
        """VoiceText mesajını oluşturup /voice/stt topiğine basar"""
        msg = VoiceText()
        msg.metin = metin
        msg.kaynak = kaynak
        msg.dosya = dosya
        msg.t_konusma_bitti = t_konusma_bitti
        msg.t_stt_bitti = t_stt_bitti
        msg.konusma_s = float(konusma_s)

        self.yayinci.publish(msg)
        ek = f" [atılan: {atilan}]" if atilan else ""
        self.get_logger().info(
            f"[STT -> /voice/stt] ({kaynak}, ses={konusma_s:.2f}s, stt={stt_ms:.0f}ms): "
            f"{metin!r}{ek}"
        )

    # wav dosyası işleme (test ve otomasyon için)
    def _wav_tetik_cb(self, msg: String) -> None:
        """/voice/wav_tetik veya /voice/dosya topiğinden dosya yolu gelirse o wav dosyasını işler"""
        yol = msg.data.strip()
        if yol:
            self.wav_isle(yol)

    def wav_isle(self, dosya_yolu: str) -> None:
        """bir wav dosyasını okuyup vad + stt boru hattından geçirir"""
        yol = Path(dosya_yolu).expanduser()
        if not yol.is_file():
            self.get_logger().error(f"WAV dosyası bulunamadı: {dosya_yolu}")
            return

        ornekler = wav_oku_16k(yol)
        yerel_vad = SileroVAD()
        yerel_ayirici = KonusmaAyirici(olasilik_fn=yerel_vad)
        konusmalar = yerel_ayirici.besle(ornekler)
        k_son = yerel_ayirici.bosalt()
        if k_son is not None:
            konusmalar.append(k_son)

        # eğer wav dosyası çok kısa veya vad eşiğinin altında kaldıysa tüm dosyayı tek parça al
        if not konusmalar:
            konusmalar = [
                Konusma(
                    ornekler=ornekler,
                    bitis_ornek=len(ornekler),
                )
            ]

        Simdi = self.get_clock().now().to_msg()
        for kon in konusmalar:
            self._stt_kuyrugu.put(
                ZamanliKonusma(
                    konusma=kon,
                    t_konusma_bitti=Simdi,
                    kaynak="dosya",
                    dosya=yol.name,
                )
            )

    def kapat(self) -> None:
        """düğüm kapanırken mikrofonu ve iş parçacıklarını temiz şekilde durdurur"""
        self._calisiyor = False
        if self._mikrofon is not None:
            self._mikrofon.durdur()


# ana giriş noktası (cli)
def _cihaz_argumanini_coz(deger: str | None) -> int | str | None:
    """'--device 1' verildiyse int(1), '--device pulse' verildiyse 'pulse' döndürür"""
    if deger is None:
        return None
    deger = deger.strip()
    if deger.isdigit():
        return int(deger)
    return deger


def main() -> None:
    parser = argparse.ArgumentParser(description="Faz 3 — ROS 2 STT Düğümü")
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="Sistemdeki mikrofonları listele ve çık",
    )
    parser.add_argument(
        "--device",
        default=None,
        help="Mikrofon cihaz numarası (örn. 0, 1) veya adı (varsayılan: sistem default)",
    )
    parser.add_argument(
        "--no-mic",
        action="store_true",
        help="Mikrofonu açma (sadece --wav veya /voice/dosya ile çalış)",
    )
    parser.add_argument(
        "--wav",
        default=None,
        help="Başlangıçta işlenecek test WAV dosyası yolu",
    )
    parser.add_argument(
        "--model",
        default=VARSAYILAN_MODEL_YOLU,
        help="Faster-Whisper yerel model dizini",
    )
    parser.add_argument(
        "--sozluk",
        default="yeni",
        help="STT sözlüğü: 'yeni' (varsayılan) | 'eski' | 'yok' veya .txt dosya yolu",
    )
    parser.add_argument(
        "--kayit-klasoru",
        default="",
        help="Mikrofon konuşmalarını WAV + TSV olarak kaydedecek klasör (isteğe bağlı)",
    )
    parser.add_argument(
        "--vad-esik",
        type=float,
        default=0.65,
        help="Silero VAD konuşma olasılık eşiği (0.0 .. 1.0)",
    )
    parser.add_argument(
        "--sessizlik-ms",
        type=int,
        default=600,
        help="Cümle sonu kabul edilecek sessizlik süresi (ms)",
    )
    args, ros_args = parser.parse_known_args()

    # sadece mikrofon listesi istendiyse ros başlatmadan listele ve çık
    if args.list_devices:
        print(mikrofonlari_listele())
        return

    rclpy.init(args=ros_args)
    dugum = STTNode(
        model_yolu=args.model,
        ilk_prompt=sozluk_sec(args.sozluk),
        vad_esik=args.vad_esik,
        bitis_sessizlik_ms=args.sessizlik_ms,
        mikrofon_ac=not args.no_mic,
        mikrofon_cihazi=_cihaz_argumanini_coz(args.device),
        kayit_klasoru=args.kayit_klasoru,
    )

    try:
        # eğer --wav verilmişse hemen kuyruğa ekle
        if args.wav:
            dugum.wav_isle(args.wav)
            # mikrofon kapalıysa (--no-mic), wav işlenip yayınlanana kadar bekle ve çık
            if args.no_mic:
                while not dugum._stt_kuyrugu.empty():
                    rclpy.spin_once(dugum, timeout_sec=0.1)
                time.sleep(1.5)
                return

        rclpy.spin(dugum)
    except KeyboardInterrupt:
        pass
    finally:
        dugum.kapat()
        dugum.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
