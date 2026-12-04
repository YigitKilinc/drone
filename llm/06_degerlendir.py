#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adım 6: uçtan uca değerlendirme ve performans ölçüm aracı (benchmark)"""

import os
import sys
import json
import statistics
import importlib.util
from collections import Counter
from typing import List, Dict, Any, Tuple

modul_dizini = os.path.dirname(os.path.abspath(__file__))

def _modul_yukle(ad: str, dosya: str):
    yol = os.path.join(modul_dizini, dosya)
    spec = importlib.util.spec_from_file_location(ad, yol)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

mod_llm = _modul_yukle("llm_mod", "01_llm_prompt_ve_parametreler.py")
mod_cozucu = _modul_yukle("komut_cozucu", "04_komut_cozucu.py")
mod_parser = _modul_yukle("parser_node", "05_parser_node.py")

KomutCozucu = mod_cozucu.KomutCozucu
msg_alanlarina = mod_llm.msg_alanlarina
adim_to_msg = mod_parser.adim_to_msg

# faz 1 güvenlik doğrulayıcısını yükle
try:
    safety_yol = "/home/lenovo/Desktop/deneme/ros2_ws/src/mission_executor/mission_executor/safety.py"
    spec_s = importlib.util.spec_from_file_location("safety", safety_yol)
    mod_safety = importlib.util.module_from_spec(spec_s)
    spec_s.loader.exec_module(mod_safety)
    DroneSafetyValidator = mod_safety.DroneSafetyValidator
except Exception:
    DroneSafetyValidator = None


def kanonik(adimlar: List[Dict[str, Any]]) -> List[Tuple[Tuple[str, Any], ...]]:
    """adım sözlüklerini anahtar sırasından bağımsız ve yuvarlanmış olarak karşılaştırır"""
    sonuc = []
    for adim in adimlar:
        temiz = msg_alanlarina(adim)
        sirali = tuple(
            sorted(
                (k, round(v, 2) if isinstance(v, (int, float)) else v)
                for k, v in temiz.items()
            )
        )
        sonuc.append(sirali)
    return sonuc


def yuzdelik(degerler: List[float], p: float) -> float:
    if not degerler:
        return 0.0
    sirali = sorted(degerler)
    indeks = min(len(sirali) - 1, max(0, int(round((p / 100.0) * (len(sirali) - 1)))))
    return sirali[indeks]


# standart test veri seti (basit, değişken hızlı, süreli, kuyruklu, acil)
VARSAYILAN_TEST_SETI = [
    # 1. kalkış & iniş (varsayılan 3.0m irtifa dahil)
    {"metin": "kalk", "beklenen": [{"komut": "kalk", "metre": 3.0}], "kuyruk": False},
    {"metin": "on metreye kalk", "beklenen": [{"komut": "kalk", "metre": 10.0}], "kuyruk": False},
    {"metin": "lütfen yere in", "beklenen": [{"komut": "in"}], "kuyruk": False},
    # 2. göreli vs mutlak irtifa
    {"metin": "yirmi metre yüksel", "beklenen": [{"komut": "yuksel", "metre": 20.0}], "kuyruk": False},
    {"metin": "10 metre aşağı in", "beklenen": [{"komut": "alcal", "metre": 10.0}], "kuyruk": False},
    {"metin": "otuz metreye çık", "beklenen": [{"komut": "irtifaya_cik", "metre": 30.0}], "kuyruk": False},
    # 3. yönlü uçuş (mesafe ve süre bazlı)
    {"metin": "kuzeye 40 metre git", "beklenen": [{"komut": "git_yon", "yon": "kuzey", "metre": 40.0}], "kuyruk": False},
    {"metin": "doğuya 5 saniye git", "beklenen": [{"komut": "git_yon", "yon": "dogu", "saniye": 5.0, "metre": 25.0}], "kuyruk": False},
    # 4. değişken hız (m/s ve km/saat dönüşümlü)
    {"metin": "36 km/saat hızla kuzeye 40 metre git", "beklenen": [{"komut": "git_yon", "yon": "kuzey", "metre": 40.0, "hiz": 10.0}], "kuyruk": False},
    {"metin": "20 metre ileri 25 km/sa ile git", "beklenen": [{"komut": "git_yon", "yon": "ileri", "metre": 20.0, "hiz": 6.94}], "kuyruk": False},
    {"metin": "8 m/sn hızla 15 metre yüksel", "beklenen": [{"komut": "yuksel", "metre": 15.0, "hiz": 8.0}], "kuyruk": False},
    {"metin": "hızı 10 m/s yap", "beklenen": [{"komut": "hiz_ayarla", "hiz": 10.0}], "kuyruk": False},
    # 5. dönüş (sağ = +, sol = -)
    {"metin": "sağa doksan derece dön", "beklenen": [{"komut": "don", "yon": "sag", "derece": 90.0}], "kuyruk": False},
    {"metin": "45 derece sola dön", "beklenen": [{"komut": "don", "yon": "sol", "derece": -45.0}], "kuyruk": False},
    # 6. kuyruk bağlacı ("sonra", "ardından")
    {"metin": "sonra batıya 25 metre uç", "beklenen": [{"komut": "git_yon", "yon": "bati", "metre": 25.0}], "kuyruk": True},
    {"metin": "ardından 5 saniye bekle", "beklenen": [{"komut": "bekle", "saniye": 5.0}], "kuyruk": True},
    # 7. acil durdurma
    {"metin": "acil dur!", "beklenen": [{"komut": "dur"}], "kuyruk": False},
]


def degerlendir():
    print("=" * 75)
    print(" 📊 FAZ 1 + FAZ 2 UÇTAN UCA DOĞRULUK VE GECİKME DEĞERLENDİRMESİ")
    print("=" * 75)

    llm_acik = mod_llm.llm_saglikli()
    cozucu = KomutCozucu(llm_aktif=llm_acik, hizli_yol_aktif=True, onbellek_boyutu=256)

    sureler = []
    kaynaklar = Counter()
    tam_eslesen = 0
    guvenlikten_gecen = 0
    simule_irtifa = 15.0  # havada 15m irtifada test simülasyonu

    for i, ornek in enumerate(VARSAYILAN_TEST_SETI, 1):
        cozum = cozucu.coz(ornek["metin"])
        sureler.append(cozum.sure_ms)
        kaynaklar[cozum.kaynak] += 1

        beklenen_k = kanonik(ornek["beklenen"])
        uretilen_k = kanonik(cozum.adimlar)
        kuyruk_dogru = (cozum.kuyruga_ekle == ornek["kuyruk"])
        eslesti = (beklenen_k == uretilen_k) and kuyruk_dogru

        if eslesti:
            tam_eslesen += 1

        # faz 1 ros 2 mesaj ve güvenlik filtresi kontrolü
        ros_gecerli = True
        guvenlik_mesaj = "OK"
        for adim in cozum.adimlar:
            ros_msg = adim_to_msg(adim)
            if DroneSafetyValidator is not None:
                gecerli, sebep = DroneSafetyValidator.dogrula(ros_msg, mevcut_irtifa=simule_irtifa)
                if not gecerli:
                    ros_gecerli = False
                    guvenlik_mesaj = sebep

        if ros_gecerli:
            guvenlikten_gecen += 1

        ikon = "✅" if (eslesti and ros_gecerli) else "❌"
        print(f"{ikon} [{cozum.kaynak:9}] {cozum.sure_ms:6.2f} ms | '{ornek['metin']}'")
        if not eslesti:
            print(f"   Beklenen: {beklenen_k} (kuyruk={ornek['kuyruk']})")
            print(f"   Üretilen: {uretilen_k} (kuyruk={cozum.kuyruga_ekle})")
        if not ros_gecerli:
            print(f"   ⚠️ Faz 1 Güvenlik Uyarısı: {guvenlik_mesaj}")

    n = len(VARSAYILAN_TEST_SETI)
    print("-" * 75)
    print(f"📌 Toplam Senaryo           : {n}")
    print(f"🎯 Tam Eşleşme Başarısı     : %{tam_eslesen / n * 100:.1f} ({tam_eslesen}/{n})")
    print(f"🛡️ Faz 1 Güvenlik Uyumu     : %{guvenlikten_gecen / n * 100:.1f} ({guvenlikten_gecen}/{n})")
    print(f"⏱️ Ortalama Çözüm Süresi    : {statistics.mean(sureler):.2f} ms (P95: {yuzdelik(sureler, 95):.2f} ms)")
    print(f"📦 Kaynak Dağılımı          : {dict(kaynaklar)}")
    print("=" * 75)


if __name__ == "__main__":
    degerlendir()
