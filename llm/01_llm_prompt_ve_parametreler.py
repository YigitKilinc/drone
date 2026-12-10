#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adım 1 & 2 entegrasyonu: llm istemcisi ve şema güdümlü komut ayrıştırma"""

import json
import time
import os
import sys
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional, Tuple


# 1. adım 2'deki gelişmiş normalizasyon modülünü bağlama
import importlib.util
norm_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "02_turkce_normalizasyon.py")
spec = importlib.util.spec_from_file_location("normalizer", norm_path)
norm_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(norm_mod)
normalize_et = norm_mod.normalize_et


# 2. sistem promptu (görev tanımı + komut listesi + few-shot örnekler)
KISA_SISTEM_PROMPT = "Drone komutunu JSON'a çevir."

SISTEM_PROMPT = """Sen bir drone komut çeviricisisin. Kullanıcının Türkçe cümlesini JSON komut listesine çevirirsin. Sadece JSON yaz, açıklama yazma.

Çıktı biçimi: {"adimlar":[{"komut":...}, ...]}

Komutlar:
- kalk {irtifa_m?}: kalkış yap (irtifa verilmezse yazma)
- in {}: iniş yap
- yuksel {metre, hiz?}: mevcut irtifaya göre yukarı çık ("50 m yüksel")
- alcal {metre, hiz?}: mevcut irtifaya göre aşağı in ("20 m alçal")
- irtifaya_cik {metre, hiz?}: yerden mutlak irtifaya git ("100 m'ye çık", "irtifayı 80 m yap")
- git_yon {yon, metre?, saniye?, hiz?}: yon = ileri|geri|sag|sol|kuzey|guney|dogu|bati (mesafe ise 'metre', süre ise 'saniye', o adıma özel hız verilmişse 'hiz' alanına m/s yaz)
- don {yon, derece}: yon = sag|sol; derece verilmezse 90
- git_koordinat {enlem, boylam, irtifa_m?}
- yakin_yere_git {tur}: tur = hastane|eczane|benzinlik|polis|itfaiye|okul|park|market
- yere_git {ad}: adı söylenen yere git; ad = cümledeki yer adı, eksiz ve küçük harf ("anıtkabir'e uç" -> "anıtkabir")
- bekle {saniye}
- hiz_ayarla {mps}: hızı m/s olarak ayarla
- eve_don {}: kalkış noktasına dön
- dur {}: hemen dur, olduğun yerde kal
- bilinmiyor {}: cümle drone komutu değilse ya da anlaşılmıyorsa

Kurallar:
- "X m yüksel" göreli (yuksel), "X m'ye çık" mutlak (irtifaya_cik).
- "X saniye git" süreli uçuştur (git_yon: saniye). "X m git" mesafeli uçuştur (git_yon: metre).
- "önce ... sonra ...", "... ve ...", "... ardından ..." birden çok adımdır; sırayı koru.
- Sayıları cümlede yazdığı gibi kullan, uydurma. Komut değilse bilinmiyor yaz.

Örnekler:
"500 m yüksel" -> {"adimlar":[{"komut":"yuksel","metre":500}]}
"300 m'ye çık" -> {"adimlar":[{"komut":"irtifaya_cik","metre":300}]}
"biraz kuzeye doğru 40 m kadar gider misin" -> {"adimlar":[{"komut":"git_yon","yon":"kuzey","metre":40}]}
"kuzey 50 saniye git" -> {"adimlar":[{"komut":"git_yon","yon":"kuzey","saniye":50}]}
"önce 50 m yüksel sonra kuzeye 200 m git" -> {"adimlar":[{"komut":"yuksel","metre":50},{"komut":"git_yon","yon":"kuzey","metre":200}]}
"sağa doğru 45 ° dön" -> {"adimlar":[{"komut":"don","yon":"sag","derece":45}]}
"havalan ve 30 m ileri git" -> {"adimlar":[{"komut":"kalk"},{"komut":"git_yon","yon":"ileri","metre":30}]}
"5 saniye bekle ardından eve dön" -> {"adimlar":[{"komut":"bekle","saniye":5},{"komut":"eve_don"}]}
"en yakın hastaneye git" -> {"adimlar":[{"komut":"yakin_yere_git","tur":"hastane"}]}
"anıtkabir'e uç" -> {"adimlar":[{"komut":"yere_git","ad":"anıtkabir"}]}
"10 m yüksel sonra kızılay meydanına git" -> {"adimlar":[{"komut":"yuksel","metre":10},{"komut":"yere_git","ad":"kızılay meydanı"}]}
"hızını 8 m s yap sonra batıya 100 m uç" -> {"adimlar":[{"komut":"hiz_ayarla","mps":8},{"komut":"git_yon","yon":"bati","metre":100}]}
"20 m ileri 6.94 m s ile git sonra 5 m yüksel" -> {"adimlar":[{"komut":"git_yon","yon":"ileri","metre":20,"hiz":6.94},{"komut":"yuksel","metre":5}]}
"bugün hava nasıl" -> {"adimlar":[{"komut":"bilinmiyor"}]}
/no_think"""


# 3. katı json şeması (anyOf & additionalProperties: False)
YONLER = ['ileri', 'geri', 'sag', 'sol', 'kuzey', 'guney', 'dogu', 'bati']
DON_YONLERI = ['sag', 'sol']
YER_TURLERI = ['hastane', 'eczane', 'benzinlik', 'polis', 'itfaiye', 'okul', 'park', 'market']
AD_MIN, AD_MAX = 2, 60  # yere_git 'ad' uzunluğu (GitHub faz5 eğitim verisiyle aynı sınır)

SAYI = {'type': 'number'}
ALANLAR = {
    'metre': SAYI,
    'irtifa_m': SAYI,
    'derece': SAYI,
    'enlem': SAYI,
    'boylam': SAYI,
    'saniye': SAYI,
    'mps': SAYI,
    'hiz': SAYI,
    'yon': {'type': 'string', 'enum': YONLER},
    'tur': {'type': 'string', 'enum': YER_TURLERI},
    # serbest metin: yere_git'in yer adı
    'ad': {'type': 'string', 'minLength': AD_MIN, 'maxLength': AD_MAX},
}

# komut -> (zorunlu_alanlar, istege_bagli_alanlar)
KOMUTLAR: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...]]] = {
    'kalk': ((), ('irtifa_m', 'metre', 'hiz', 'mps')),
    'in': ((), ()),
    'yuksel': (('metre',), ('hiz', 'mps')),
    'alcal': (('metre',), ('hiz', 'mps')),
    'irtifaya_cik': (('metre',), ('hiz', 'mps')),
    'git_yon': (('yon',), ('metre', 'saniye', 'hiz', 'mps')),
    'don': (('yon', 'derece'), ()),
    'git_koordinat': (('enlem', 'boylam'), ('irtifa_m', 'hiz', 'mps')),
    'yakin_yere_git': (('tur',), ('hiz', 'mps')),
    'yere_git': (('ad',), ()),
    'bekle': (('saniye',), ()),
    'hiz_ayarla': ((), ('mps', 'hiz')),
    'eve_don': ((), ()),
    'dur': ((), ()),
    'bilinmiyor': ((), ()),
}
MAX_ADIM = 5


def _komut_semasi(ad: str, zorunlu: Tuple[str, ...], istege_bagli: Tuple[str, ...]) -> Dict[str, Any]:
    ozellikler: Dict[str, Any] = {'komut': {'const': ad}}
    for alan in zorunlu + istege_bagli:
        ozellikler[alan] = dict(ALANLAR[alan])
    if ad == 'don':
        ozellikler['yon'] = {'type': 'string', 'enum': DON_YONLERI}
    return {
        'type': 'object',
        'properties': ozellikler,
        'required': ['komut', *zorunlu],
        'additionalProperties': False,
    }


KOMUT_SEMASI = {
    'type': 'object',
    'properties': {
        'adimlar': {
            'type': 'array',
            'items': {'anyOf': [_komut_semasi(ad, *a) for ad, a in KOMUTLAR.items()]},
            'minItems': 1,
            'maxItems': MAX_ADIM,
        },
    },
    'required': ['adimlar'],
    'additionalProperties': False,
}


class SemaHatasi(ValueError):
    """json çıktısının beklenen drone sözleşmesine uymaması durumu"""
    pass


def dogrula(veri: Any) -> List[Dict[str, Any]]:
    """gelen json verisini doğrular ve sayıları float'a çevirir"""
    if not isinstance(veri, dict) or not isinstance(veri.get('adimlar'), list):
        raise SemaHatasi('"adimlar" listesi yok')
    adimlar = veri['adimlar']
    if not 1 <= len(adimlar) <= MAX_ADIM:
        raise SemaHatasi(f'Adım sayısı 1-{MAX_ADIM} aralığında olmalı')

    temiz = []
    for adim in adimlar:
        if not isinstance(adim, dict) or adim.get('komut') not in KOMUTLAR:
            raise SemaHatasi(f'Bilinmeyen komut: {adim!r}')
        ad = adim['komut']
        zorunlu, istege_bagli = KOMUTLAR[ad]
        izinli = {'komut', *zorunlu, *istege_bagli}
        fazla = set(adim) - izinli
        if fazla:
            raise SemaHatasi(f'{ad}: Beklenmeyen alan {sorted(fazla)}')

        yeni: Dict[str, Any] = {'komut': ad}
        for alan in zorunlu + istege_bagli:
            if alan not in adim:
                if alan in zorunlu:
                    raise SemaHatasi(f'{ad}: "{alan}" eksik')
                continue
            deger = adim[alan]
            if ALANLAR[alan]['type'] == 'number':
                if isinstance(deger, bool) or not isinstance(deger, (int, float)):
                    raise SemaHatasi(f'{ad}.{alan} sayı değil')
                deger = float(deger)
            elif 'enum' in ALANLAR[alan]:
                gecerli = DON_YONLERI if (ad == 'don' and alan == 'yon') else ALANLAR[alan]['enum']
                if deger not in gecerli:
                    raise SemaHatasi(f'{ad}.{alan} geçersiz: {deger!r}')
            else:
                # serbest metin (yere_git.ad): tip + uzunluk; baştaki/sondaki boşluk ve kesme atılır
                if not isinstance(deger, str):
                    raise SemaHatasi(f'{ad}.{alan} metin değil')
                deger = deger.strip().strip("'’").strip()
                sema = ALANLAR[alan]
                if not sema.get('minLength', 0) <= len(deger) <= sema.get('maxLength', 10 ** 6):
                    raise SemaHatasi(f'{ad}.{alan} uzunluğu geçersiz: {deger!r}')
            yeni[alan] = deger
        temiz.append(yeni)
    return temiz


def msg_alanlarina(adim: Dict[str, Any], varsayilan_kalkis_m: float = 3.0, varsayilan_hiz_mps: float = 5.0) -> Dict[str, Any]:
    """şema biçimindeki adımı ros 2 DroneCommand.msg alanlarına tam uyumlu hale getirir"""
    alanlar = dict(adim)
    if 'irtifa_m' in alanlar:
        alanlar['metre'] = float(alanlar.pop('irtifa_m'))
    if 'mps' in alanlar:
        alanlar['hiz'] = float(alanlar.pop('mps'))

    komut = alanlar.get('komut', '')

    # 1. kalkışta 0.0m reddedilmesini önlemek için varsayılan irtifa
    if komut == 'kalk' and float(alanlar.get('metre', 0.0)) <= 0.0:
        alanlar['metre'] = float(varsayilan_kalkis_m)

    # 2. süreli yön uçuşunda ("kuzeye 10 saniye git") saniye -> metre dönüşümü
    if komut == 'git_yon' and float(alanlar.get('metre', 0.0)) <= 0.0 and float(alanlar.get('saniye', 0.0)) > 0.0:
        etkin_hiz = float(alanlar.get('hiz', 0.0)) or float(varsayilan_hiz_mps)
        alanlar['metre'] = round(float(alanlar['saniye']) * etkin_hiz, 2)

    # 3. dönüş komutunda sağ/sol yönünü derece işaretine yansıtma
    if komut == 'don':
        yon = str(alanlar.get('yon', '')).lower().strip()
        derece = abs(float(alanlar.get('derece', 90.0)))
        alanlar['derece'] = -derece if yon in ('sol', 'sola') else derece

    return alanlar


# kalıcı http oturumu (keep-alive bağlantı havuzu ile her istekte tcp el sıkışmasını önler)
try:
    import requests as _requests
    _HTTP_OTURUM = _requests.Session()
except ImportError:
    _requests = None
    _HTTP_OTURUM = None


def llm_saglikli(sunucu_url: str = "http://127.0.0.1:8080", timeout_s: float = 2.0) -> bool:
    """llama-server /health uç noktasını hızlıca (2 sn) yoklar"""
    hedef = f"{sunucu_url.rstrip('/')}/health"
    try:
        if _HTTP_OTURUM is not None:
            r = _HTTP_OTURUM.get(hedef, timeout=timeout_s)
            return r.status_code == 200
        req = urllib.request.Request(hedef, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.status == 200
    except Exception:
        return False


# 4. llm istemcisi (yüksek performanslı & kv-cache destekli)

def _json_ayikla(metin: str) -> Dict[str, Any]:
    """olası <think></think> artıklarını atlayıp ilk geçerli json nesnesini ayıklar"""
    bas = metin.find('{')
    son = metin.rfind('}')
    if bas < 0 or son < bas:
        raise ValueError('Cevapta geçerli JSON nesnesi bulunamadı')
    return json.loads(metin[bas:son + 1])


def llm_komut_ayristir(
    ham_metin: str,
    normalize_aktif: bool = True,
    sunucu_url: str = "http://127.0.0.1:8080",
    timeout_s: float = 15.0
) -> Optional[Dict[str, Any]]:
    """kullanıcıdan gelen metni alır, normalize eder"""
    t_baslangic = time.perf_counter()

    # 1. aşama: türkçe normalizasyon (adım 2)
    if normalize_aktif:
        islenen_metin = normalize_et(ham_metin)
        print(f"🧹 [Normalize] \"{ham_metin}\" -> \"{islenen_metin}\"")
    else:
        islenen_metin = ham_metin

    if not islenen_metin.strip():
        print("⚠️ Boş metin iletildi.")
        return None

    # 2. aşama: mesaj paketi (kv-cache için sabit KISA_SISTEM_PROMPT)
    messages = [
        {"role": "system", "content": KISA_SISTEM_PROMPT},
        {"role": "user", "content": islenen_metin}
    ]

    istek_paketi = {
        "model": "yerel",
        "messages": messages,
        "temperature": 0.0,
        "max_tokens": 128,
        "cache_prompt": True,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "drone_komut",
                "strict": True,
                "schema": KOMUT_SEMASI
            }
        }
    }

    # 3. aşama: http post isteği (keep-alive oturumu ile)
    try:
        hedef_url = f"{sunucu_url.rstrip('/')}/v1/chat/completions"
        if _HTTP_OTURUM is not None:
            yanit = _HTTP_OTURUM.post(hedef_url, json=istek_paketi, timeout=timeout_s)
            yanit.raise_for_status()
            cevap_json = yanit.json()
        else:
            veri = json.dumps(istek_paketi).encode("utf-8")
            req = urllib.request.Request(
                hedef_url,
                data=veri,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                cevap_json = json.loads(resp.read().decode("utf-8"))

        if cevap_json:
            dt_ms = (time.perf_counter() - t_baslangic) * 1000

            choice = cevap_json["choices"][0]
            raw_content = choice["message"].get("content", "").strip()
            finish_reason = choice.get("finish_reason")
            usage = cevap_json.get("usage", {})

            # eğer model hafıza sınırına çarparsa kullanıcıyı hemen uyar
            if finish_reason == "length":
                print("⚠️ [UYARI] Model context (hafıza) sınırına ulaştığı için cevap kesildi! (-c parametresini artırın)")
                print(f"📊 Token Kullanımı: {usage}")
                print(f"📝 Yarım Kalan Ham Metin: {repr(raw_content)}")

            try:
                parsed_json = _json_ayikla(raw_content)
                dogrulanmis_adimlar = dogrula(parsed_json)
                sonuc = {"adimlar": dogrulanmis_adimlar}
                print(f"⚡ [LLM Yanıtı] ({dt_ms:.1f} ms): {len(dogrulanmis_adimlar)} adım üretildi.")
                return sonuc
            except Exception as json_hata:
                print(f"❌ [Hata] JSON ayrıştırma hatası: {json_hata}")
                print(f"📝 Ham Metin: {repr(raw_content)}")
                print(f"🛑 Kesilme Sebebi (finish_reason): {finish_reason}")
                print(f"📊 Kullanım Raporu: {usage}")
                return None

    except urllib.error.URLError:
        print(f"❌ [Hata] llama-server'a ({sunucu_url}) ulaşılamadı. Sunucu açık mı?")
        return None
    except Exception as e:
        print(f"❌ [Hata] Beklenmeyen hata oluştu: {e}")
        return None


def llm_isit(sunucu_url: str = "http://127.0.0.1:8080", timeout_s: float = 25.0) -> bool:
    """açılışta llm'e küçük bir istek atıp kv-cache'i ısıtır"""
    print("🔥 [Isıtma] LLM motoru ısıtılıyor (KV-Cache RAM'e yükleniyor)...")
    if not llm_saglikli(sunucu_url=sunucu_url, timeout_s=2.0):
        print(f"❌ [Isıtma Başarısız] llama-server ({sunucu_url}) açık değil veya yanıt vermiyor!")
        return False

    t0 = time.perf_counter()

    # doğrudan llama-server'a basit bir 'kalk' isteği gönderiyoruz (fast-path'e hiç uğramaz!)
    sonuc = llm_komut_ayristir("kalk", normalize_aktif=False, sunucu_url=sunucu_url, timeout_s=timeout_s)

    gecen_sure_ms = (time.perf_counter() - t0) * 1000

    if sonuc is not None and "adimlar" in sonuc:
        print(f"✅ [Isıtma Başarılı] LLM uyandı ve KV-Cache hazır! ({gecen_sure_ms:.1f} ms)")
        return True
    else:
        print("❌ [Isıtma Başarısız] llama-server'a ulaşılamadı veya hata oluştu!")
        return False


# 5. test senaryolari
def main():
    print("=" * 70)
    print(" 🚀 YENİ NESİL LLM KOMUT AYRIŞTIRICI TESTİ (KV-Cache & anyOf Şema)")
    print("=" * 70)

    # 1. açılışta önce motoru ısıtıyoruz
    llm_isit()
    print("-" * 70)

    test_cumleleri = [
        "kuzeye 50 saniye git",
        "önce 20 metre yüksel sonra kuzeye 50 metre git",
        "100 metreye çık",
        "sağa 45 derece dön ve 5 saniye bekle",
        "kalkış noktasına dön",
        "bugün hava nasıl"
    ]

    for i, cumle in enumerate(test_cumleleri, 1):
        print(f"\n--- Test {i} ---")
        sonuc = llm_komut_ayristir(cumle)
        if sonuc:
            print("📦 Üretilen JSON Verisi:")
            print(json.dumps(sonuc, indent=2, ensure_ascii=False))
        print("-" * 40)

    print("\n" + "=" * 70)


if __name__ == "__main__":
    main()
