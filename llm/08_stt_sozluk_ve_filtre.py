#!/usr/bin/env python3
"""faz 3 - adım 3.2 (modül 1/2): stt drone sözlüğü ve halüsinasyon / kopya filtreleri"""

from __future__ import annotations

import difflib
import re
import warnings

# 1. drone sözlüğü ve token sınırı (stt_sozlugu.py)
PROMPT_SINIRI: int = 223

# sıralama bilerek böyle: en etkili ve uydurmada en çok kopyalanan kısım son kısımdır
DRONE_SOZLUGU: str = (
    # 1. kalkış / irtifa / iniş
    "Kalkış yap. Kalk. Havalan. Yüksel. Tırman. Yukarı çık. İrtifa al. 50 metreye çık. "
    "Alçal. Aşağı in. İrtifa kaybet. İniş yap. Yere in. İn. "
    # 2. yönlü uçuş (yönelme eki: "sağa", "kuzeye"; whisper "sağ", "kuzey" yazmasın)
    "İleri git. Geri git. Sağa git. Sola git. Kuzeye git. Güneye git. Doğuya git. Batıya git. "
    # 3. dönüş, hız, bekleme
    "Sağa dön. Sola dön. Saat yönünde 90 derece dön. "
    "Hızı 5 metre bölü saniye yap. 10 saniye bekle. Havada kal. "
    # 4. çok adımlı: önce / sonra / ve / ardından (kuyruk bağlaçları kaybolmasın)
    "Önce 20 metre yüksel, sonra kuzeye 50 metre git. "
    "Sağa dön ve 100 metre ileri git. 30 metre alçal, ardından in. "
    "200 metre ilerle. 150 metre sonra ikinci sola gir. "
    # 5. güvenlik (sonda: en güçlü etki + güvenli uydurma)
    "Fren yap. Motorları durdur. İptal. Vazgeç. Üsse dön. Eve dön. Acil dur. Dur."
)

# ilk sürüm (ölçümlerde karşılaştırma için)
ESKI_SOZLUK: str = (
    "Drone komutları: kalk, kalkış yap, in, iniş yap, yüksel, alçal, metre, "
    "metreye çık, irtifa, ileri, geri, sağa, sola, kuzeye, güneye, doğuya, batıya, "
    "git, dön, derece, bekle, saniye, hız, eve dön, dur, acil, en yakın hastane, "
    "eczane, benzinlik."
)

SOZLUKLER: dict[str, str] = {"yeni": DRONE_SOZLUGU, "eski": ESKI_SOZLUK, "yok": ""}


def sozluk_sec(ad_ya_da_dosya: str) -> str:
    """'yeni' | 'eski' | 'yok' ya da bir .txt dosyası (içindeki metin, satırlar birleştirilir)"""
    if ad_ya_da_dosya in SOZLUKLER:
        return SOZLUKLER[ad_ya_da_dosya]
    with open(ad_ya_da_dosya, encoding="utf-8") as f:
        return " ".join(s.strip() for s in f if s.strip() and not s.startswith("#"))


def token_sayisi(hf_tokenizer, metin: str) -> int:
    """faster-whisper'ın initial_prompt'u kodladığı gibi: ' ' + metin, özel token yok"""
    return len(hf_tokenizer.encode(" " + metin.strip(), add_special_tokens=False).ids)


def siniri_kontrol_et(hf_tokenizer, metin: str) -> int:
    """sınır aşılırsa uyar: whisper metnin başını sessizce atar"""
    n = token_sayisi(hf_tokenizer, metin) if metin else 0
    if n > PROMPT_SINIRI:
        warnings.warn(
            f"initial_prompt {n} token; Whisper yalnızca son {PROMPT_SINIRI} tokeni "
            f"kullanır, baştaki {n - PROMPT_SINIRI} token atılacak",
            stacklevel=2,
        )
    return n


# 2. halüsinasyon, tekrar döngüsü ve sözlükten kopya filtreleri (stt.py)
HALUSINASYONLAR: tuple[str, ...] = (
    "altyazı",
    "alt yazı",
    "abone ol",
    "izlediğiniz için",
    "teşekkürler",
    "teşekkür ederim",
    "beğenmeyi unutmayın",
    "www.",
    ".com",
    "m.k.",
    "devam edecek",
)

# whisper'ın kendi eşiği: metin zlib ile bu orandan fazla sıkışıyorsa tekrar döngüsüdür
TEKRAR_ORANI: float = 2.4

# sözlükten kopya için no_speech_prob eşiği
KOPYA_SESSIZLIK_ESIGI: float = 0.5

# durdurma içeren metin hiçbir filtreyle atılmaz: yanlışlıkla durmak her zaman güvenlidir
import os as _os
import sys as _sys

_LLM_DIZINI = _os.path.dirname(_os.path.abspath(__file__))
if _LLM_DIZINI not in _sys.path:
    _sys.path.insert(0, _LLM_DIZINI)
from acil_kelimeler import ACIL_KELIMELER, acil_mi  # noqa: E402

DURDURMA: frozenset[str] = ACIL_KELIMELER


def _sade(metin: str) -> str:
    """türkçe küçük harf ('İ'.lower() hatasını önler) ve noktalama temizliği"""
    metin = metin.replace("İ", "i").replace("I", "ı").lower()
    return " ".join(re.sub(r"[^\w\s]", " ", metin).split())


def durdurma_mi(metin: str) -> bool:
    """metinde acil/durdurma kelimesi geçiyor mu?"""
    return acil_mi(metin)


def sozlukten_kopya_mi(metin: str, sozluk: str | None) -> bool:
    """ses yokken whisper initial_prompt'tan kelime kopyalar ("Yüksel, irtifa kaybet.")"""
    kelimeler = set(_sade(metin).split())
    return bool(kelimeler and sozluk) and kelimeler <= set(_sade(sozluk).split())


def halusinasyon_mu(metin: str) -> tuple[bool, str]:
    """çıkan metnin bilinen bir YouTube altyazı halüsinasyonu olup olmadığını kontrol eder"""
    temiz = metin.replace("İ", "i").replace("I", "ı").strip().lower()
    if not temiz:
        return False, ""
    for kalip in HALUSINASYONLAR:
        if kalip in temiz:
            return True, kalip
    return False, ""


def segmentleri_suz(
    segmentler,
    sozluk: str | None = DRONE_SOZLUGU,
    sessizlik_esigi: float = 0.6,
) -> tuple[str, list[str]]:
    """whisper segmentlerini 4 aşamalı güvenlik süzgecinden geçirir -> (temiz_metin, atilanlar)"""
    metinler: list[str] = []
    atilan: list[str] = []

    for s in segmentler:
        metin = s.text.strip()
        if not metin:
            continue

        s_compression = getattr(s, "compression_ratio", 1.0)
        s_no_speech = getattr(s, "no_speech_prob", 0.0)
        s_logprob = getattr(s, "avg_logprob", 0.0)

        # kural 1: tekrar döngüsü ("in, in, in, in...")
        if s_compression > TEKRAR_ORANI:
            atilan.append(f"tekrar ({s_compression:.1f}): {metin[:40]}...")
            if durdurma_mi(metin):  # "Dur. Dur. Dur..." -> bir kez "Dur." koru
                metinler.append(re.split(r"(?<=[.!?,])\s", metin)[0])
        # kural 2: yüksek sessizlik olasılığı + düşük kelime güveni
        elif s_no_speech > sessizlik_esigi and s_logprob < -1.0:
            atilan.append(f"düşük_güven (ns={s_no_speech:.2f}, lp={s_logprob:.2f}): {metin}")
        # kural 3: gürültüden sözlük kopyalama (no_speech > 0.5 ve tüm kelimeler sözlükte)
        elif (
            s_no_speech > KOPYA_SESSIZLIK_ESIGI
            and not durdurma_mi(metin)
            and sozlukten_kopya_mi(metin, sozluk)
        ):
            atilan.append(f"sözlükten kopya (ns={s_no_speech:.2f}): {metin}")
        else:
            metinler.append(metin)

    birlesik_metin = " ".join(m for m in metinler if m).strip()
    hal_mi, kalip = halusinasyon_mu(birlesik_metin)
    if hal_mi:
        atilan.append(f"halüsinasyon ('{kalip}'): {birlesik_metin}")
        birlesik_metin = ""

    return birlesik_metin, atilan


# geriye dönük uyumluluk için tekil segment fonksiyonu
def segment_gecerli_mi(
    no_speech_prob: float,
    avg_logprob: float,
    sessizlik_esigi: float = 0.6,
    min_logprob: float = -1.0,
) -> tuple[bool, str]:
    if no_speech_prob > sessizlik_esigi and avg_logprob < min_logprob:
        return False, f"sessizlik_ve_dusuk_guven (ns={no_speech_prob:.2f}, lp={avg_logprob:.2f})"
    return True, ""


# 3. kelime farkları (difflib.SequenceMatcher ile hizalı karşılaştırma)
def kelime_farklari(beklenen: str, duyulan: str) -> list[tuple[str, str]]:
    """normalize iki cümle arasındaki kelime farkları: [(beklenen, duyulan), ...]"""
    b = _sade(beklenen).split()
    d = _sade(duyulan).split()
    farklar: list[tuple[str, str]] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=b, b=d, autojunk=False).get_opcodes():
        if op != "equal":
            farklar.append((" ".join(b[i1:i2]), " ".join(d[j1:j2])))
    return farklar


# doğrudan çalıştırma birim testi
if __name__ == "__main__":
    from dataclasses import dataclass

    @dataclass
    class _SahteSegment:
        text: str
        no_speech_prob: float = 0.05
        avg_logprob: float = -0.20
        compression_ratio: float = 1.2

    print("=== 08_stt_sozluk_ve_filtre.py (Repo Uyumlu) Birim Testi ===\n")
    print(f"DRONE_SOZLUGU Karakter Uzunluğu: {len(DRONE_SOZLUGU)} karakter")
    print(f"DRONE_SOZLUGU İçeriği:\n  {DRONE_SOZLUGU}\n")

    testler = [
        (
            "1. Normal geçerli komut",
            [_SahteSegment("200 metre ilerle.", no_speech_prob=0.05, avg_logprob=-0.15)],
            "200 metre ilerle.",
        ),
        (
            "2. 'in, in, in...' tekrar döngüsü (compression_ratio > 2.4)",
            [_SahteSegment("Ardından in, in, in, in, in, in, in, in", compression_ratio=4.8)],
            "",
        ),
        (
            "3. 'Dur. Dur. Dur...' tekrar döngüsü (durdurma korunmalı!)",
            [_SahteSegment("Dur. Dur. Dur. Dur. Dur.", compression_ratio=3.5)],
            "Dur.",
        ),
        (
            "4. Gürültüde sözlükten kopya (no_speech=0.72, ama logprob yüksek=-0.25)",
            [_SahteSegment("Yüksel, irtifa kaybet.", no_speech_prob=0.72, avg_logprob=-0.25)],
            "",
        ),
        (
            "5. Gürültüde 'Acil dur' (no_speech=0.75 olsa bile durdurma ASLA atılmaz!)",
            [_SahteSegment("Acil dur.", no_speech_prob=0.75, avg_logprob=-0.30)],
            "Acil dur.",
        ),
    ]

    for baslik, segs, beklenen in testler:
        cikti, atilan = segmentleri_suz(segs, DRONE_SOZLUGU)
        durum = "GEÇTİ" if cikti == beklenen else "HATA"
        print(f"  [{durum}] {baslik}")
        print(f"         -> Çıktı: {cikti!r} | Atılan: {atilan}")
