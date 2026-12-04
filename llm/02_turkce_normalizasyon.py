#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adım 2: gelişmiş türkçe metin normalizasyonu (text cleaning & standardization)"""

import re
import time
from typing import Dict, List, Tuple, Optional


# 1. sözlükler ve haritalar

BIRLER: Dict[str, int] = {
    'sıfır': 0, 'sifir': 0,
    'bir': 1,
    'iki': 2,
    'üç': 3, 'uc': 3,
    'dört': 4, 'dort': 4,
    'beş': 5, 'bes': 5,
    'altı': 6, 'alti': 6,
    'yedi': 7,
    'sekiz': 8,
    'dokuz': 9,
}

ONLAR: Dict[str, int] = {
    'on': 10,
    'yirmi': 20,
    'otuz': 30,
    'kırk': 40, 'kirk': 40,
    'elli': 50,
    'altmış': 60, 'altmis': 60,
    'yetmiş': 70, 'yetmis': 70,
    'seksen': 80,
    'doksan': 90,
}

CARPANLAR: Dict[str, int] = {
    'yüz': 100, 'yuz': 100,
    'bin': 1000,
    'milyon': 1000000
}

SAYI_KELIMELERI: Dict[str, int] = {**BIRLER, **ONLAR, **CARPANLAR}

# yumuşama ve hal ekleri
YUMUSAMA: Dict[str, str] = {'dörd': 'dört', 'dord': 'dört', 'buçuğ': 'buçuk', 'bucug': 'buçuk'}
EKLER: Tuple[str, ...] = ('den', 'dan', 'ten', 'tan', 'ye', 'ya', 'de', 'da', 'te', 'ta', 'e', 'a')

# birim desenleri
BIRIM_DESENI = re.compile(r"^(metre|metro?|mt|m|meter)('?)(.*)$")
KM_DESENI = re.compile(r"^(kilometre|km)('?)(.*)$")
DERECE_DESENI = re.compile(r"^(derece|°)('?)(.*)$")
BIRIM_EKLERI = {'', 'ye', 'ya', 'e', 'a', 'de', 'da', 'den', 'dan', 'lik', 'lık', 'yi', 'yı', 'si', 'sı'}
ZAMAN_DESENI = re.compile(r'^(saniye|sn|dakika|dk)\w*$')

# eş anlamlı eylemler
EYLEM_ESANLAMLILARI: Dict[str, str] = {
    # kalkış
    "havalan": "kalk",
    "kalkış yap": "kalk",
    "kalkis yap": "kalk",
    "uçuşa geç": "kalk",
    "ucusa gec": "kalk",
    "uçuşa başla": "kalk",
    # iniş
    "yere in": "in",
    "iniş yap": "in",
    "inis yap": "in",
    "yeniş yap": "in",
    "yenis yap": "in",
    "inişe geç": "in",
    "alçal ve in": "in",
    # yöne gitme
    "uç": "git",
    "uc": "git",
    "sola gir": "sola git",
    "sağa gir": "sağa git",
    # yükselme
    "yukarı çık": "yüksel",
    "yukari cik": "yüksel",
    "irtifa al": "yüksel",
    "tırman": "yüksel",
    "tirman": "yüksel",
    # alçalma
    "aşağı in": "alçal",
    "asagi in": "alçal",
    "irtifa kaybet": "alçal",
    # durma
    "fren yap": "dur",
    "hemen dur": "dur",
    "acil dur": "dur",
    "motorları durdur": "dur",
    "stop": "dur",
    # bekleme
    "havada kal": "bekle",
    "havada bekle": "bekle",
    "asılı kal": "bekle",
    "asili kal": "bekle",
    "sabit dur": "bekle",
    "hover yap": "bekle",
    # eve dönüş
    "kalkış noktasına dön": "eve dön",
    "başlangıç noktasına dön": "eve dön",
    "kalkis noktasina don": "eve dön",
    "üsse dön": "eve dön",
    "usse don": "eve dön",
    "eve git": "eve dön",
    "eve geri dön": "eve dön",
    # dönüş
    "burnunu çevir": "dön",
    "burnunu cevir": "dön",
    "dönüş yap": "dön",
    "donus yap": "dön",
    "soladın": "sola dön",
    "sağadın": "sağa dön",
    "derece sağ olun": "derece sağa dön",
    "° sağ olun": "° sağa dön",
}

# yön yönelme ekleri
YON_HARITASI: Dict[str, str] = {
    "ona doğru": "ona", "ona dogru": "ona",
    "kuzeye doğru": "kuzey", "kuzeye": "kuzey", "kuzey yönüne": "kuzey",
    "güneye doğru": "güney", "güneye": "güney", "guneye": "güney",
    "doğuya doğru": "doğu", "doğuya": "doğu", "doguya": "doğu",
    "batıya doğru": "batı", "batıya": "batı", "batiya": "batı",
    "sağa doğru": "sağa", "sağ tarafa": "sağa",
    "sola doğru": "sola", "sol tarafa": "sola",
    "ileriye doğru": "ileri", "ileri doğru": "ileri", "öne doğru": "ileri", "ileriye": "ileri",
    "geriye doğru": "geri", "geri doğru": "geri", "arkaya doğru": "geri", "arkana doğru": "geri",
    "arkana dogru": "geri", "arkaya dogru": "geri", "arkana": "geri", "geriye": "geri",
    "yukarıya doğru": "yukarı", "yukarıya": "yukarı",
    "aşağıya doğru": "aşağı", "aşağıya": "aşağı"
}

# nezaket ve dolgu sözcükleri
DOLGU_KELIMELERI: List[str] = [
    r"\blütfen\b", r"\blutfen\b",
    r"\brica etsem\b",
    r"\bzahmet olmazsa\b",
    r"\bşey\b", r"\bsey\b",
    r"\bııı+\b", r"\beee+\b",
    r"\byani\b"
]


# 2. yardımcı fonksiyonlar

def tr_kucuk(metin: str) -> str:
    """türkçe küçük harf (İ->i, I->ı)"""
    return metin.replace('I', 'ı').replace('İ', 'i').lower()


def _sayi_yaz(deger: float) -> str:
    """tam sayıları tamsayı (500), ondalıkları en sade biçimde (1.5) yazar"""
    if abs(deger - round(deger)) < 1e-9:
        return str(int(round(deger)))
    return f'{deger:g}'


def _ekli_sayi(token: str) -> Optional[Tuple[str, str]]:
    """'elliye' -> ('elli', 'ye'); ek yoksa veya sayı değilse None"""
    for ek in EKLER:
        if token.endswith(ek) and len(token) > len(ek):
            kok = token[:-len(ek)].rstrip("'")
            kok = YUMUSAMA.get(kok, kok)
            if kok in SAYI_KELIMELERI or kok == 'buçuk':
                return kok, ek
    return None


def _birim_mi(token: str) -> bool:
    for desen in (BIRIM_DESENI, KM_DESENI, DERECE_DESENI):
        m = desen.match(token)
        if m and m.group(3) in BIRIM_EKLERI:
            return True
    return ZAMAN_DESENI.match(token) is not None


def _sayi_mi(token: str) -> bool:
    return token in SAYI_KELIMELERI


def _rakam_mi(token: str) -> bool:
    return re.fullmatch(r'\d+(\.\d+)?', token) is not None


class _Toplayici:
    """türkçe sayı kelimelerini soldan sağa toplar: 'bin iki yüz elli' -> 1250"""
    def __init__(self):
        self.toplam = 0.0
        self.grup = 0.0
        self.bucuk = False

    def ekle(self, token: str):
        if _rakam_mi(token):
            self.grup += float(token)
        elif token in BIRLER or token in ONLAR:
            self.grup += SAYI_KELIMELERI[token]
        elif token in ('yüz', 'yuz'):
            self.grup = (self.grup or 1) * 100
        elif token in ('bin', 'milyon'):
            self.toplam += (self.grup or 1) * CARPANLAR[token]
            self.grup = 0
        elif token in ('buçuk', 'bucuk'):
            self.bucuk = True

    def deger(self) -> float:
        return self.toplam + self.grup + (0.5 if self.bucuk else 0.0)


def _sayilari_cevir(tokenler: List[str]) -> List[str]:
    """yazıyla olan tüm sayıları toplayarak rakama çevirir ve ekleri korur"""
    cikti = []
    i = 0
    n = len(tokenler)
    while i < n:
        tok = tokenler[i]
        sonraki = tokenler[i + 1] if i + 1 < n else ''

        baslar = _sayi_mi(tok) or (_rakam_mi(tok) and sonraki in CARPANLAR)
        ekli = None if baslar else _ekli_sayi(tok)
        if not baslar and not ekli:
            cikti.append(tok)
            i += 1
            continue

        # 'bir' kelimesi tek başına zamir olabilir ("bir şey")
        if tok == 'bir' and not (_sayi_mi(sonraki) or sonraki in ('buçuk', 'bucuk') or _ekli_sayi(sonraki) or _birim_mi(sonraki)):
            cikti.append(tok)
            i += 1
            continue

        # 'ona' zamirdir ("ona doğru git") -> 10'a çevrilmez!
        if ekli and tok == 'ona':
            cikti.append(tok)
            i += 1
            continue

        top = _Toplayici()
        ek = ''
        while i < n:
            tok = tokenler[i]
            if _sayi_mi(tok) or (tok in ('buçuk', 'bucuk') and not top.bucuk) or \
                    (_rakam_mi(tok) and top.deger() == 0 and i + 1 < n and tokenler[i + 1] in CARPANLAR):
                top.ekle(tok)
                i += 1
                continue
            parca = _ekli_sayi(tok)
            if parca:
                top.ekle(parca[0])
                ek = parca[1]
                i += 1
            break
        cikti.append(_sayi_yaz(top.deger()) + (f"'{ek}" if ek else ''))
    return cikti


def _yarim(tokenler: List[str]) -> List[str]:
    """'yarım metre' -> '0.5 m'"""
    cikti = []
    for i, tok in enumerate(tokenler):
        sonraki = tokenler[i + 1] if i + 1 < len(tokenler) else ''
        if tok in ('yarım', 'yarim') and _birim_mi(sonraki):
            cikti.append('0.5')
        else:
            cikti.append(tok)
    return cikti


def _birimleri_cevir(tokenler: List[str]) -> List[str]:
    """birimleri standartlaştırır ve ekleri korur"""
    cikti = []
    i = 0
    n = len(tokenler)
    while i < n:
        tok = tokenler[i]
        sonraki = tokenler[i + 1] if i + 1 < n else ''
        onceki = cikti[-1] if cikti else ''
        sayi_once = _rakam_mi(onceki)

        # 0. hız birimi: km/saat, km/sa, km/h, kilometre bölü saat -> m s (3.6'ya bölünür)
        if tok in ('km', 'kilometre') and sayi_once:
            if sonraki in ('bölü', 'bolu', '/') and i + 2 < n and tokenler[i + 2] in ('sa', 'saat', 'saatte', 'h'):
                mps_deger = round(float(onceki) / 3.6, 2)
                cikti[-1] = _sayi_yaz(mps_deger)
                cikti.extend(['m', 's'])
                i += 3
                continue
            elif sonraki in ('sa', 'saat', 'saatte', 'h'):
                mps_deger = round(float(onceki) / 3.6, 2)
                cikti[-1] = _sayi_yaz(mps_deger)
                cikti.extend(['m', 's'])
                i += 2
                continue

        # hız birimi: m/s, m/sn, metre/saniye, metre bölü saniye -> m s
        if tok in ('m', 'mt', 'metre') and sayi_once:
            if sonraki in ('bölü', 'bolu', '/') and i + 2 < n and tokenler[i + 2] in ('s', 'sn', 'saniye'):
                cikti.extend(['m', 's'])
                i += 3
                continue
            elif sonraki in ('s', 'sn', 'saniye'):
                cikti.extend(['m', 's'])
                i += 2
                continue

        # 1. kilometre -> metre (2 km -> 2000 m)
        m = KM_DESENI.match(tok)
        if m and m.group(3) in BIRIM_EKLERI:
            ek = m.group(3)
            if sayi_once:
                cikti[-1] = _sayi_yaz(float(onceki) * 1000)
                cikti.append("m'" + ek if ek else 'm')
            else:
                cikti.append('km')
            i += 1
            continue

        # 2. metre / mt / m (100 metreye -> 100 m'ye)
        m = BIRIM_DESENI.match(tok)
        if m and m.group(3) in BIRIM_EKLERI and (sayi_once or m.group(1) in ('metre', 'meter')):
            ek = m.group(3)
            cikti.append("m'" + ek if ek else 'm')
            i += 1
            continue

        # 3. derece -> °
        m = DERECE_DESENI.match(tok)
        if m and m.group(3) in BIRIM_EKLERI:
            cikti.append('°')
            i += 1
            continue

        # 4. saniye
        if tok in ('sn', 'san', 'sny'):
            cikti.append('saniye')
            i += 1
            continue

        # 5. dakika -> saniye çevrimi (1 dk -> 60 saniye)
        if tok in ('dk', 'dakika'):
            if sayi_once:
                cikti[-1] = _sayi_yaz(float(onceki) * 60)
                cikti.append('saniye')
            else:
                cikti.append('dakika')
            i += 1
            continue

        cikti.append(tok)
        i += 1
    return cikti


# 3. ana normalizasyon fonksiyonu

def normalize_et(ham_metin: str) -> str:
    """kullanıcıdan gelen ham türkçe metni temizler ve tek biçime sokar"""
    if not ham_metin or not ham_metin.strip():
        return ""

    # 1. türkçe kurallı küçük harf
    s = tr_kucuk(ham_metin)

    # 2. apostrof ve ondalık virgül temizliği
    s = re.sub(r"[’‘`´]", "'", s)
    s = re.sub(r'(?<=\d),(?=\d)', '.', s)

    # 3. hız birimlerini standartlaştır (m/s -> m s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*(?:mps|m/sn|m/s)\b', r'\1 m s', s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*(?:km/h|kmh|km/sa)\b', r'\1 km/sa', s)

    # 4. derece sembolünü boşluklandır
    s = s.replace('°', ' ° ')

    # 5. zararlı noktalama işaretlerini ayıkla (sayı ondalığı . ve apostrof ' hariç)
    s = re.sub(r"[^\w\s'°.-]", " ", s)
    s = re.sub(r'(?<!\d)\.|\.(?!\d)', ' ', s)
    s = re.sub(r'[,/-]', ' ', s)

    # 6. rakam bitişiğindeki birimi ayır ("50m" -> "50 m")
    s = re.sub(r"(?<=\d)((?:kilometre|metre|derece)\w*|mt|km|m|°)(?=\s|'|$)", r' \1', s)

    # 7. dolgu ve nezaket sözcüklerini kaldır
    for kalip in DOLGU_KELIMELERI:
        s = re.sub(kalip, '', s)

    # 8. eş anlamlı eylemleri ve yön eklerini düzenle
    for eski, yeni in sorted(EYLEM_ESANLAMLILARI.items(), key=lambda x: -len(x[0])):
        s = re.sub(r'\b' + re.escape(eski) + r'\b', yeni, s)

    for eski, yeni in sorted(YON_HARITASI.items(), key=lambda x: -len(x[0])):
        s = re.sub(r'\b' + re.escape(eski) + r'\b', yeni, s)

    # 9. adım bağlaçlarını düzenle
    s = re.sub(r'\b(?:ardından|akabinde|daha sonra|sonrasında)\b', 'sonra', s)

    # 9b. 'ilerle': aynı adımda yön varsa 'git', yoksa 'ileri git'
    if 'ilerle' in s:
        _yon_var = re.compile(r'\b(?:ileri|geri|sağ|sağa|sol|sola|kuzey|güney|doğu|batı)\b')
        parcalar = re.split(r'(\bsonra\b|\bönce\b|\bve\b)', s)
        s = ''.join(
            re.sub(r'\bilerle\b', 'git' if _yon_var.search(p) else 'ileri git', p)
            for p in parcalar
        )

    # 10. kelimeleri tokenleştir ve sayı/birim dönüşümlerini yap
    tokenler = [t.strip("'") if not t.endswith("'ye") and not t.endswith("'ya") else t for t in s.split()]
    tokenler = [t for t in tokenler if t]

    tokenler = _yarim(tokenler)
    tokenler = _sayilari_cevir(tokenler)
    tokenler = _birimleri_cevir(tokenler)

    # 11. fazla boşlukları temizle
    sonuc = ' '.join(tokenler)
    sonuc = re.sub(r'\s+', ' ', sonuc).strip()
    return sonuc


# geriye dönük uyumluluk takma adı
normalize = normalize_et


# 4. kapsamli test senaryolari

if __name__ == "__main__":
    test_vakaları = [
        ("Beş Yüz Metre Yüksel!", "500 m yüksel"),
        ("100 metreye çık", "100 m'ye çık"),
        ("yirmi metre yukarı çık", "20 m yüksel"),
        ("yüz elli metre uç", "150 m git"),
        ("iki buçuk metre alçal", "2.5 m alçal"),
        ("sağa 90 derece dön", "sağa 90 ° dön"),
        ("kuzeye doğru 50 mt git", "kuzey 50 m git"),
        ("kuzeye 50 saniye git", "kuzey 50 saniye git"),
        ("ona doğru git", "ona git"),
        ("2 km ileri git", "2000 m ileri git"),
        ("5 sn asılı kal", "5 saniye bekle"),
        ("1 dk havada bekle", "60 saniye bekle"),
        ("lütfen kalkış yap ve üsse dön", "kalk ve eve dön"),
        ("36 km/saat hızla kuzeye 40 metre git", "10 m s hızla kuzey 40 m git"),
        ("20 metre ileri 25 km/sa ile git", "20 m ileri 6.94 m s ile git"),
        ("8 m/sn hızla 20 metre yüksel", "8 m s hızla 20 m yüksel"),
        ("DUR!", "dur")
    ]

    print("=" * 65)
    print(" 🚀 TÜRKÇE NORMALİZASYON TESTİ (Gelişmiş Versiyon)")
    print("=" * 65)

    basarili = 0
    t0 = time.perf_counter()
    for ham, beklenen in test_vakaları:
        cikti = normalize_et(ham)
        uyusuyor = (cikti == beklenen)
        durum = "✅" if uyusuyor else "❌"
        if uyusuyor:
            basarili += 1
        print(f"{durum} Ham: '{ham}'")
        print(f"   -> Çıktı:    '{cikti}'")
        if not uyusuyor:
            print(f"   -> Beklenen: '{beklenen}'")
    dt_ms = (time.perf_counter() - t0) * 1000

    print("=" * 65)
    print(f"Sonuç: {basarili}/{len(test_vakaları)} test geçti ({dt_ms:.2f} ms)")
