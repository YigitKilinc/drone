#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2. aşama: acil kelime varsa hiçbir şeye bakmadan dur"""

import time
import os
import re
import sys
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List, Tuple

# 1. önceki adımların modüllerini dinamik bağlama
modul_dizini = os.path.dirname(os.path.abspath(__file__))

# önemli: burada try/except ile "sessiz yedek" yok
import importlib.util


def _modul_yukle(ad: str, dosya: str):
    yol = os.path.join(modul_dizini, dosya)
    spec = importlib.util.spec_from_file_location(ad, yol)
    if spec is None or spec.loader is None:
        raise ImportError(f"{dosya} bulunamadı: {yol}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# adım 2: normalizasyon
normalize_et = _modul_yukle("normalizer", "02_turkce_normalizasyon.py").normalize_et

# adım 3: fast-path (acil_mi -> acil_kelimeler.py)
_mod_fp = _modul_yukle("fast_path", "03_fast_path.py")
fast_path_coz = _mod_fp.coz
acil_mi = _mod_fp.acil_mi

# adım 1: llm motoru
_mod_llm = _modul_yukle("llm_motor", "01_llm_prompt_ve_parametreler.py")
llm_ayristir = _mod_llm.llm_komut_ayristir
llm_isit = getattr(_mod_llm, "llm_isit", None)
llm_saglikli = getattr(_mod_llm, "llm_saglikli", lambda *a, **kw: False)

# adım 4b: çevrimdışı yer rehberi (mission_executor paketiyle aynı kod ve aynı yerler.json)
_YER_REHBERI_YOLU = os.path.join(
    modul_dizini, "..", "ros2_ws", "src", "mission_executor", "mission_executor", "yer_rehberi.py")
_mod_yer = _modul_yukle("yer_rehberi", os.path.relpath(_YER_REHBERI_YOLU, modul_dizini))
yerleri_yukle = _mod_yer.yerleri_yukle
yer_komutu_coz = _mod_yer.yer_komutu_coz
yakin_yer_komutu_coz = _mod_yer.yakin_yer_komutu_coz


# 2. sabitler ve veri yapıları

# cümle bu bağlaçlarla başlarsa yeni komut mevcut uçuşu iptal etmez
KUYRUK_BAGLACLARI = (
    "sonra",
    "ardından",
    "daha sonra",
    "ondan sonra",
    "arkasından"
)


@dataclass
class Cozum:
    """boru hattının ürettiği zengin sonuç nesnesi"""
    metin: str
    adimlar: List[Dict[str, Any]] = field(default_factory=list)
    kaynak: str = ""  # 'acil' | 'hizli_yol' | 'yer_rehberi' | 'onbellek' | 'llm' | 'yok'
    kuyruga_ekle: bool = False  # mevcut görevin arkasına mı eklensin?
    sure_ms: float = 0.0
    llm_ms: float = 0.0  # llm'de geçen süre (varsa)
    hata: str = ""

    @property
    def komut_var(self) -> bool:
        """geçerli bir komut üretildi mi?"""
        return len(self.adimlar) > 0


# 3. yardımcı fonksiyonlar

def baglac_ayikla(metin: str) -> Tuple[str, bool]:
    """cümlenin başındaki 'sonra', 'ardından' gibi kuyruk bağlaçlarını ayıklar"""
    # en uzun bağlaçtan başlayarak kontrol et
    sirali_baglaclar = sorted(KUYRUK_BAGLACLARI, key=len, reverse=True)

    for baglac in sirali_baglaclar:
        # cümle tek başına sadece bağlaçtan ibaretse
        if metin == baglac:
            return "", True

        # cümle "bağlaç + boşluk" ile başlıyorsa
        on_ek = baglac + " "
        if metin.startswith(on_ek):
            kalan_govde = metin[len(on_ek):].strip()
            return kalan_govde, True

    # başında kuyruk bağlacı yoksa
    return metin, False


def bilinmiyor_komutu_var_mi(adimlar: List[Dict[str, Any]]) -> bool:
    """eğer adımlardan herhangi biri 'bilinmiyor' ise cümle anlaşılmamış sayılır"""
    for adim in adimlar:
        if adim.get("komut") == "bilinmiyor":
            return True
    return False


_SAYI_RE = re.compile(r'-?\d+(?:\.\d+)?')


def uydurma_koordinat(metin: str, adimlar: List[Dict[str, Any]]) -> Optional[str]:
    """llm'in ürettiği git_koordinat adımlarının enlem/boylamı cümlede yazıyor mu?"""
    sayilar = [float(s) for s in _SAYI_RE.findall(metin)]
    for adim in adimlar:
        if adim.get("komut") != "git_koordinat":
            continue
        for alan in ("enlem", "boylam"):
            deger = float(adim.get(alan, 0.0))
            if not any(abs(deger - s) < 1e-6 for s in sayilar):
                return f"LLM cümlede olmayan bir koordinat üretti ({alan}={deger}); reddedildi"
    return None


# 4. komut çözücü sınıfı (orkestratör)

class KomutCozucu:
    """tüm komut ayrıştırma boru hattını yöneten ana sınıf"""

    def __init__(self, llm_aktif: bool = True, hizli_yol_aktif: bool = True, onbellek_boyutu: int = 256,
                 yer_dosyasi: Optional[str] = None):
        self.llm_aktif = llm_aktif
        self.hizli_yol_aktif = hizli_yol_aktif
        self.onbellek_boyutu = onbellek_boyutu
        # çevrimdışı yer rehberi (varsayılan: ros2_ws/src/mission_executor/config/yerler.json)
        self.yerler = yerleri_yukle(yer_dosyasi)
        # lru önbellek: en son kullanılanlar sonda, eskiler başta tutulur
        self._onbellek: OrderedDict[str, List[Dict[str, Any]]] = OrderedDict()

    def saglikli(self, sunucu_url: str = "http://127.0.0.1:8080") -> bool:
        """llm sunucusunun (/health) ayakta olup olmadığını kontrol eder"""
        if not self.llm_aktif:
            return False
        return llm_saglikli(sunucu_url=sunucu_url)

    def isit(self, sunucu_url: str = "http://127.0.0.1:8080") -> bool:
        """açılışta llm'e küçük bir istek atıp kv-cache'i ısıtır"""
        if not self.llm_aktif or llm_isit is None:
            return False
        return llm_isit(sunucu_url=sunucu_url)

    def coz(self, ham_metin: str, onceden_normalize: bool = False) -> Cozum:
        """ham metni alır ve sırasıyla tüm aşamalardan geçirerek cozum nesnesi döner"""
        t_baslangic = time.perf_counter()

        # 1. aşama: türkçe normalizasyon
        metin = ham_metin if onceden_normalize else normalize_et(ham_metin)

        if not metin or not metin.strip():
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(metin=metin, kaynak="yok", sure_ms=toplam_ms, hata="Boş metin iletildi")

        # 2. aşama: acil kelime kontrolü (hayati emniyet - öncelik 1)
        if acil_mi(metin):
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(
                metin=metin,
                adimlar=[{"komut": "dur"}],
                kaynak="acil",
                sure_ms=toplam_ms
            )

        # 3. aşama: kuyruk bağlacı ayıklama ("sonra", "ardından")
        govde, kuyruga_ekle_bayragi = baglac_ayikla(metin)

        if not govde:
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(metin=metin, kaynak="yok", sure_ms=toplam_ms, hata="Bağlaç sonrası metin boş")

        # 4. aşama: fast-path (hızlı yol regex bypass)
        if self.hizli_yol_aktif:
            hizli_sonuc = fast_path_coz(govde)
            if hizli_sonuc is not None:
                toplam_ms = (time.perf_counter() - t_baslangic) * 1000
                return Cozum(
                    metin=metin,
                    adimlar=hizli_sonuc.get("adimlar", []),
                    kaynak="hizli_yol",
                    kuyruga_ekle=kuyruga_ekle_bayragi,
                    sure_ms=toplam_ms
                )

        # 4b. aşama: yer rehberi ("armadaya git", "en yakın hastaneye git")
        yer_adimi = self._yer_coz(govde)
        if yer_adimi is not None:
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(
                metin=metin,
                adimlar=[yer_adimi],
                kaynak="yer_rehberi",
                kuyruga_ekle=kuyruga_ekle_bayragi,
                sure_ms=toplam_ms
            )

        # 5. aşama: lru önbellek (cache) kontrolü
        if govde in self._onbellek:
            # en son kullanılan anahtarı sona taşı (lru mantığı)
            self._onbellek.move_to_end(govde)
            kayitli_adimlar = self._onbellek[govde]
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(
                metin=metin,
                adimlar=list(kayitli_adimlar),
                kaynak="onbellek",
                kuyruga_ekle=kuyruga_ekle_bayragi,
                sure_ms=toplam_ms
            )

        # 6. aşama: llm istemcisi (en son çare - zeka katmanı)
        if not self.llm_aktif:
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(
                metin=metin,
                kaynak="yok",
                kuyruga_ekle=kuyruga_ekle_bayragi,
                sure_ms=toplam_ms,
                hata="LLM devre dışı ve hızlı yol eşleşmedi"
            )

        t_llm_baslangic = time.perf_counter()
        llm_sonuc = llm_ayristir(govde, normalize_aktif=False)
        dt_llm_ms = (time.perf_counter() - t_llm_baslangic) * 1000

        if llm_sonuc is None or "adimlar" not in llm_sonuc:
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(
                metin=metin,
                kaynak="llm",
                kuyruga_ekle=kuyruga_ekle_bayragi,
                sure_ms=toplam_ms,
                llm_ms=dt_llm_ms,
                hata="LLM sunucusuna ulaşılamadı veya geçersiz JSON döndü"
            )

        ham_adimlar = llm_sonuc.get("adimlar", [])

        # eğer model 'bilinmiyor' ürettiyse (örn: "bugün hava nasıl")
        if bilinmiyor_komutu_var_mi(ham_adimlar):
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(
                metin=metin,
                adimlar=[],
                kaynak="llm",
                kuyruga_ekle=kuyruga_ekle_bayragi,
                sure_ms=toplam_ms,
                llm_ms=dt_llm_ms,
                hata="Anlaşılmadı (bilinmiyor)"
            )

        # model koordinat uydurduysa reddet
        uydurma = uydurma_koordinat(govde, ham_adimlar)
        if uydurma:
            toplam_ms = (time.perf_counter() - t_baslangic) * 1000
            return Cozum(
                metin=metin,
                adimlar=[],
                kaynak="llm",
                kuyruga_ekle=kuyruga_ekle_bayragi,
                sure_ms=toplam_ms,
                llm_ms=dt_llm_ms,
                hata=uydurma
            )

        # başarılı adımları önbelleğe yaz
        self._onbellege_ekle(govde, ham_adimlar)

        toplam_ms = (time.perf_counter() - t_baslangic) * 1000
        return Cozum(
            metin=metin,
            adimlar=ham_adimlar,
            kaynak="llm",
            kuyruga_ekle=kuyruga_ekle_bayragi,
            sure_ms=toplam_ms,
            llm_ms=dt_llm_ms
        )

    def _yer_coz(self, govde: str) -> Optional[Dict[str, Any]]:
        """kayıtlı yer adı / 'en yakın <tür>' cümlesini tek adıma çevirir; değilse None"""
        bulunan = yer_komutu_coz(govde, self.yerler)
        if bulunan is not None:
            yer, irtifa = bulunan
            adim: Dict[str, Any] = {"komut": "git_koordinat", "enlem": yer.enlem, "boylam": yer.boylam}
            if irtifa > 0.0:
                adim["irtifa_m"] = irtifa
            return adim
        tur = yakin_yer_komutu_coz(govde)
        if tur is not None:
            return {"komut": "yakin_yere_git", "tur": tur}
        return None

    def _onbellege_ekle(self, anahtar: str, adimlar: List[Dict[str, Any]]):
        """önbelleğe yeni komut ekler, limit aşılırsa en eskiyi siler"""
        if self.onbellek_boyutu <= 0:
            return
        self._onbellek[anahtar] = list(adimlar)
        if len(self._onbellek) > self.onbellek_boyutu:
            # en eski (en baştaki) elemanı çıkar
            self._onbellek.popitem(last=False)


# 5. kapsamli test senaryolari

if __name__ == "__main__":
    import json

    print("=" * 70)
    print(" 🚀 ADIM 4: KOMUT ÇÖZÜCÜ ORKESTRATÖRÜ TESTİ")
    print("=" * 70)

    cozucu = KomutCozucu(llm_aktif=True, hizli_yol_aktif=True)

    # 1. açılışta motoru ısıt (kv-cache'i ram'e yükle)
    cozucu.isit()
    print("-" * 70)

    test_cumleleri = [
        # 1. acil durum (0.01 ms)
        "DUR!",

        # 2. fast-path (hızlı yol <0.2 ms)
        "kuzeye doğru 50 mt git",
        "kuzeye 50 saniye git",

        # 3. kuyruk bağlacı testi (kuyruga_ekle=True bayrağı)
        "sonra sağa 90 derece dön",
        "ardından eve dön",

        # 4. fast-path testi (tek adımlı net komut)
        "100 metreye çık",

        # 5. llm testi (2 adımlı karmaşık komut -> fast-path eşleşmez, doğrudan llm'e gider!)
        "önce 20 metre yüksel sonra kuzeye 50 metre git",

        # 6. önbellek (cache) testi: az önceki llm cümlesini tekrar çağırıyoruz!
        "önce 20 metre yüksel sonra kuzeye 50 metre git",

        # 7. negatif test (drone dışı serbest konuşma -> llm 'bilinmiyor' üretir)
        "bugün hava nasıl",

        # 8. boş metin testi
        "   "
    ]

    for i, cumle in enumerate(test_cumleleri, 1):
        print(f"\n--- Test {i}: '{cumle}' ---")
        cozum = cozucu.coz(cumle)

        print(f"📍 Kaynak:        [{cozum.kaynak.upper()}]")
        print(f"⏱️ Toplam Süre:   {cozum.sure_ms:.3f} ms")
        if cozum.llm_ms > 0:
            print(f"⚡ LLM Süresi:    {cozum.llm_ms:.1f} ms")
        print(f"🔗 Kuyruğa Ekle:  {cozum.kuyruga_ekle}")
        if cozum.hata:
            print(f"⚠️ Bilgi/Hata:    {cozum.hata}")

        print("📦 Adımlar:")
        print(json.dumps(cozum.adimlar, indent=2, ensure_ascii=False))


    print("\n" + "=" * 70)
    print("✅ Tüm boru hattı testleri tamamlandı!")
    print("=" * 70)

