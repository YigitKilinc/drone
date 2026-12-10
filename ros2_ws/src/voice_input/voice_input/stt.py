"""stt motoru: faster-whisper sarmalayici (gorev 3.2 / 3.3, mimari 3.6)"""
from dataclasses import dataclass
import difflib
import re
import time

import numpy as np

from .stt_sozlugu import DRONE_SOZLUGU, siniri_kontrol_et  # noqa: F401 (DRONE_SOZLUGU disari)

# whisper sessizlikte / gurultude bunlari uydurur (turkce altyazi verisinden)
HALUSINASYONLAR = ('altyazı', 'abone ol', 'izlediğiniz için', 'www.', 'm.k.')


# whisper'in kendi esigi: metin zlib ile bu orandan fazla sikisiyorsa tekrar dongusudur
TEKRAR_ORANI = 2.4
# sozlukten kopya icin no_speech_prob esigi
KOPYA_SESSIZLIK_ESIGI = 0.5
# durdurma iceren metin hicbir filtreyle atilmaz: yanlislikla durmak her zaman guvenli
DURDURMA = frozenset({'dur', 'durdur', 'stop', 'acil', 'iptal', 'vazgeç', 'fren'})


def halusinasyon_mu(metin):
    m = metin.lower()
    return any(h in m for h in HALUSINASYONLAR)


def _sade(metin):
    # turkce kucuk harf: 'İ'.lower() python'da 'i' + birlesik nokta verir
    metin = metin.replace('İ', 'i').replace('I', 'ı').lower()
    return ' '.join(re.sub(r'[^\w\s]', ' ', metin).split())


def durdurma_mi(metin):
    return not DURDURMA.isdisjoint(_sade(metin).split())


def sozlukten_kopya_mi(metin, sozluk):
    """ses yokken whisper initial_prompt'tan kelime kopyalar"""
    kelimeler = set(_sade(metin).split())
    return bool(kelimeler and sozluk) and kelimeler <= set(_sade(sozluk).split())


def aday_ayristir(tanim):
    """'small:int8', 'large-v3-turbo:float16@cuda', 'kisi/model-ct2' -> (model, hesaplama, cihaz)"""
    tanim, _, cihaz = tanim.partition('@')
    model, ayrac, hesaplama = tanim.rpartition(':')
    if not ayrac:
        model, hesaplama = tanim, 'int8'
    return model, hesaplama, cihaz or 'auto'


def segmentleri_suz(segmentler, sozluk=None, sessizlik_esigi=0.6):
    """whisper segmentleri -> (metin, atilanlar)"""
    metinler, atilan = [], []
    for s in segmentler:
        metin = s.text.strip()
        if s.compression_ratio > TEKRAR_ORANI:
            atilan.append(f'tekrar: {metin[:40]}')
            if durdurma_mi(metin):  # "Dur. Dur. Dur. ..." -> bir kez "Dur."
                metinler.append(re.split(r'(?<=[.!?,])\s', metin)[0])
        elif s.no_speech_prob > sessizlik_esigi and s.avg_logprob < -1.0:
            atilan.append(metin)
        elif (s.no_speech_prob > KOPYA_SESSIZLIK_ESIGI and not durdurma_mi(metin)
              and sozlukten_kopya_mi(metin, sozluk)):
            # ses yokken sozlukten kopyalanan cumle modele "kolay" gelir (logprob yuksek)
            atilan.append(f'sözlükten kopya: {metin}')
        else:
            metinler.append(metin)
    metin = ' '.join(m for m in metinler if m)
    if halusinasyon_mu(metin):
        atilan.append(metin)
        metin = ''
    return metin, atilan


@dataclass
class STTSonucu:
    metin: str
    sure_ms: float
    atilan: str = ''  # sessizlik / uydurma diye atilan parcalar (log icin)


class FasterWhisperSTT:

    def __init__(self, model='small', cihaz='auto', hesaplama='int8', beam_size=1,
                 ilk_prompt=DRONE_SOZLUGU, dil='tr', thread=0, sessizlik_esigi=0.6):
        from faster_whisper import WhisperModel
        self.ad = f'{model}:{hesaplama}@{cihaz}'
        self.model = WhisperModel(model, device=cihaz, compute_type=hesaplama, cpu_threads=thread)
        self.beam_size = beam_size
        self.ilk_prompt = ilk_prompt or None
        self.prompt_token = siniri_kontrol_et(self.model.hf_tokenizer, ilk_prompt or '')
        self.dil = dil
        self.sessizlik_esigi = sessizlik_esigi

    def cevir(self, ornekler):
        """float32 16 kHz ses -> metin"""
        t0 = time.perf_counter()
        segmentler, _ = self.model.transcribe(
            np.asarray(ornekler, np.float32), language=self.dil, beam_size=self.beam_size,
            initial_prompt=self.ilk_prompt, temperature=0.0, vad_filter=False,
            condition_on_previous_text=False, without_timestamps=True)
        # segmentler bir uretec: cozme suz() icinde, ilk segment istenince calisir
        metin, atilan = segmentleri_suz(segmentler, self.ilk_prompt, self.sessizlik_esigi)
        return STTSonucu(metin, (time.perf_counter() - t0) * 1000, ' | '.join(atilan))

    def isit(self):
        """ilk cagri yavastir (bellek ayirma, cekirdek derleme); acilista bir kez calistir"""
        return self.cevir(np.zeros(16000, np.float32)).sure_ms


def kelime_farklari(beklenen, duyulan):
    """normalize iki cumle arasindaki kelime farklari: [(beklenen, duyulan), ...]"""
    b, d = beklenen.split(), duyulan.split()
    farklar = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=b, b=d, autojunk=False).get_opcodes():
        if op != 'equal':
            farklar.append((' '.join(b[i1:i2]), ' '.join(d[j1:j2])))
    return farklar
