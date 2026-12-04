#!/usr/bin/env python3
"""faz 3 - adım 3.3 (modül 1/2): mikrofon donanımı ve wav ses kaynağı yöneticisi"""

from __future__ import annotations

import math
import queue
import sys
from pathlib import Path

import numpy as np

# sanal ortam (venv) paketlerini (sounddevice, scipy) bulabilmek için yol ekle
_BU_DIZIN = Path(__file__).resolve().parent
_VENV_SITE = _BU_DIZIN.parent / "venv" / "lib" / "python3.14" / "site-packages"
if _VENV_SITE.is_dir() and str(_VENV_SITE) not in sys.path:
    sys.path.insert(0, str(_VENV_SITE))

# standart ses sabitleri
ORNEKLEME_HIZI: int = 16000  # 16 kHz (saniyede 16.000 örnek)
BLOK_ORNEK: int = 512  # 32 ms'lik tek bir vad çerçevesi (16000 * 0.032 = 512)


# 1. mikrofon cihazlarını listeleme
def mikrofonlari_listele() -> str:
    """sistemdeki tüm ses giriş (mikrofon) cihazlarını numaralarıyla döndürür"""
    import sounddevice as sd

    cihazlar = sd.query_devices()
    varsayilan_giris = sd.default.device[0]

    satirlar = [
        "=== Kullanılabilir Mikrofon (Giriş) Cihazları ===",
        "  (* işareti sistemin şu anki varsayılan mikrofonunu gösterir)",
    ]

    bulundu = False
    for indeks, cihaz in enumerate(cihazlar):
        giris_kanali = int(cihaz.get("max_input_channels", 0))
        if giris_kanali > 0:
            bulundu = True
            isaret = "*" if indeks == varsayilan_giris else " "
            ad = cihaz.get("name", "Bilinmeyen Cihaz")
            varsayilan_hz = int(cihaz.get("default_samplerate", 0))
            satirlar.append(
                f"  {isaret} [{indeks:2d}] {ad} "
                f"(Kanal: {giris_kanali}, Varsayılan Hız: {varsayilan_hz} Hz)"
            )

    if not bulundu:
        satirlar.append("  [UYARI] Sistemde aktif mikrofon girişi bulunamadı!")

    return "\n".join(satirlar)


# 2. wav dosyası okuma ve 16 kHz'e dönüştürme
def wav_oku_16k(dosya_yolu: str | Path) -> np.ndarray:
    """bir wav dosyasını okur ve 16 kHz, mono, float32 (-1.0..+1.0) diziye çevirir"""
    from scipy.io import wavfile
    from scipy.signal import resample_poly

    kaynak_hz, veri = wavfile.read(str(dosya_yolu))

    # adım 1: çok kanallıysa (stereo) mono'ya indir
    if veri.ndim > 1:
        veri = veri.mean(axis=1)

    # adım 2: veri tipini float32 (-1.0 .. +1.0) aralığına çevir
    if np.issubdtype(veri.dtype, np.integer):
        tavan_deger = float(np.iinfo(veri.dtype).max)
        ornekler = veri.astype(np.float32) / tavan_deger
    else:
        ornekler = veri.astype(np.float32)

    # adım 3: 16 kHz değilse yeniden örnekle (resample)
    kaynak_hz = int(kaynak_hz)
    if kaynak_hz != ORNEKLEME_HIZI:
        ebob = math.gcd(ORNEKLEME_HIZI, kaynak_hz)
        yukari = ORNEKLEME_HIZI // ebob
        asagi = kaynak_hz // ebob
        ornekler = resample_poly(ornekler, yukari, asagi).astype(np.float32)

    return ornekler


def wav_yaz(dosya_yolu: str | Path, ornekler: np.ndarray, hz: int = ORNEKLEME_HIZI) -> None:
    """float32 [-1, 1] ya da int16 ses dizisini 16-bit mono wav olarak diske yazar"""
    import wave

    x = np.asarray(ornekler)
    if x.dtype != np.int16:
        x = (np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(dosya_yolu), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(hz)
        w.writeframes(x.tobytes())


# 3. canlı mikrofon akışı (thread 1 - ses yakalayıcı)
class MikrofonAkisi:
    """mikrofondan 32 ms'lik (512 örnek) paketler okuyup ses kuyruğuna atan sınıf"""

    def __init__(
        self,
        ses_kuyrugu: queue.Queue,
        cihaz: int | str | None = None,
        ornekleme_hizi: int = ORNEKLEME_HIZI,
        blok_ornek: int = BLOK_ORNEK,
    ):
        self.ses_kuyrugu = ses_kuyrugu
        self.cihaz = cihaz
        self.ornekleme_hizi = ornekleme_hizi
        self.blok_ornek = blok_ornek

        self._stream = None
        self.atilan_cerceve_sayisi: int = 0
        self.toplam_cerceve_sayisi: int = 0

    def _ses_callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        """ses kartı her 512 örnek topladığında (32 ms'de bir) otomatik çağrılır"""
        # indata boyutu: (512, 1) -> tek boyutlu (512,) float32 kopyasına çevir
        cerceve = indata[:, 0].copy()
        self.toplam_cerceve_sayisi += 1

        try:
            self.ses_kuyrugu.put_nowait(cerceve)
        except queue.Full:
            # kuyruk tamamen dolduysa ses kartını bloke etmemek için çerçeveyi atla
            self.atilan_cerceve_sayisi += 1

    def baslat(self) -> None:
        """mikrofon dinleme akışını başlatır"""
        import sounddevice as sd

        if self._stream is not None:
            return

        self._stream = sd.InputStream(
            samplerate=self.ornekleme_hizi,
            blocksize=self.blok_ornek,
            device=self.cihaz,
            channels=1,
            dtype="float32",
            callback=self._ses_callback,
        )
        self._stream.start()

    def durdur(self) -> None:
        """mikrofon dinleme akışını güvenli şekilde kapatır"""
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

    @property
    def aktif_cihaz_bilgisi(self) -> str:
        """şu an kullanılan mikrofonun adını döndürür"""
        import sounddevice as sd

        secili = self.cihaz if self.cihaz is not None else sd.default.device[0]
        try:
            bilgi = sd.query_devices(secili, "input")
            return f"[{secili}] {bilgi.get('name', 'Bilinmeyen')}"
        except Exception as exc:
            return f"[{secili}] (Cihaz bilgisi okunamadı: {exc})"


# doğrudan çalıştırma testi
if __name__ == "__main__":
    print(mikrofonlari_listele())
