#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qr_olustur.py: telsiz köprüsünün adresini QR görseline çevirip açar.

Kullanım:
  python3 scripts/qr_olustur.py              # köprünün yazdığı ~/.config/drone_telsiz/adres.txt (ortak token)
  python3 scripts/qr_olustur.py --liste      # kişisel kullanıcılar (ad, rol, id)
  python3 scripts/qr_olustur.py --kullanici Ali   # kişiye özel QR (ad ya da id; kendi token'ı ve rolü)
  python3 scripts/qr_olustur.py "wss://..."  # adresi elle ver
  python3 scripts/qr_olustur.py --terminal   # görsel yerine terminalde göster
  python3 scripts/qr_olustur.py --cikti x.png --ac-yok

QR token ve sertifika parmak izi taşır: görseli paylaşma. Görsel geçici dizine 0600 ile yazılır
ve görüntüleyici kapandıktan sonra silinir (--cikti verilirse silinmez).
Kurulum: pip install "qrcode[pil]"
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DIZIN = Path('~/.config/drone_telsiz').expanduser()
ADRES_DOSYASI = DIZIN / 'adres.txt'
KULLANICI_DOSYASI = DIZIN / 'kullanicilar.json'


def adresi_al(arguman: str) -> str:
    if arguman:
        return arguman.strip()
    if not ADRES_DOSYASI.is_file():
        sys.exit(f'Adres dosyası yok: {ADRES_DOSYASI}\nÖnce köprüyü başlatın ya da adresi argüman verin.')
    return ADRES_DOSYASI.read_text().strip()


def kullanicilari_oku() -> list:
    if not KULLANICI_DOSYASI.is_file():
        sys.exit(f'Kullanıcı dosyası yok: {KULLANICI_DOSYASI}\nÖnce uygulamada Yönetici → Kullanıcılar ile kullanıcı ekleyin.')
    return json.loads(KULLANICI_DOSYASI.read_text())


def kullanici_bul(anahtar: str) -> dict:
    """ad (büyük/küçük harf fark etmez) ya da id ile; belirsizse hata"""
    uygun = [k for k in kullanicilari_oku() if k['id'] == anahtar or k['ad'].casefold() == anahtar.casefold()]
    if not uygun:
        sys.exit(f'Kullanıcı yok: {anahtar!r} (liste için --liste)')
    if len(uygun) > 1:
        sys.exit('Aynı ada sahip birden çok kullanıcı var, id ile seçin: '
                 + ', '.join(f"{k['ad']}={k['id']}" for k in uygun))
    return uygun[0]


def kisisel_adres(taban: str, token: str) -> str:
    """ortak adresteki token'ı kullanıcınınkiyle değiştirir (IP, port, parmak izi aynı kalır)"""
    parca = urlsplit(taban)
    sorgu = [(k, v) for k, v in parse_qsl(parca.query) if k != 'token'] + [('token', token)]
    return urlunsplit(parca._replace(query=urlencode(sorgu)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('adres', nargs='?', default='', help='wss://... (boşsa adres.txt okunur)')
    ap.add_argument('--kullanici', default='', metavar='AD|ID', help='o kullanıcıya özel QR (kişisel token)')
    ap.add_argument('--liste', action='store_true', help='kişisel kullanıcıları listele ve çık')
    ap.add_argument('--terminal', action='store_true', help='görsel açmak yerine terminale çiz')
    ap.add_argument('--cikti', default='', help='PNG yolu (verilirse kalıcıdır)')
    ap.add_argument('--ac-yok', action='store_true', help='görseli açma, yalnızca kaydet')
    a = ap.parse_args()

    if a.liste:
        for k in kullanicilari_oku():
            print(f"{k['id']}  {k['ad']:<24} {k['rol']:<10}{'  (iptal edildi)' if k.get('iptal') else ''}")
        return 0

    try:
        import qrcode
    except ImportError:
        sys.exit('qrcode yok: pip install "qrcode[pil]"')

    adres = adresi_al(a.adres)
    if a.kullanici:
        k = kullanici_bul(a.kullanici)
        if k.get('iptal'):
            sys.exit(f"{k['ad']} iptal edilmiş; önce uygulamadan token'ı yenileyin.")
        adres = kisisel_adres(adres, k['token'])
        print(f"Kişisel QR: {k['ad']} ({k['rol']}) — yalnızca bu kişiye gösterin")
    if not adres.startswith(('ws://', 'wss://')):
        sys.exit(f'Geçersiz adres (ws:// ya da wss:// olmalı): {adres[:40]}')

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(adres)
    qr.make(fit=True)

    if a.terminal:
        qr.print_ascii(invert=True)
        return 0

    gecici = not a.cikti
    if gecici:
        fd, yol = tempfile.mkstemp(prefix='telsiz_qr_', suffix='.png')  # mkstemp: 0600
        os.close(fd)
    else:
        yol = a.cikti
    qr.make_image(fill_color='black', back_color='white').save(yol)
    os.chmod(yol, 0o600)
    print(f'QR görseli: {yol}')
    if a.ac_yok:
        return 0
    try:
        # xdg-open hemen dönebilir; kullanıcı Enter'a basana kadar dosyayı silme
        subprocess.Popen(['xdg-open', yol], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if gecici:
            input('Telefonla okutun, sonra Enter\'a basın (görsel silinecek)... ')
    except (FileNotFoundError, KeyboardInterrupt, EOFError):
        pass
    finally:
        if gecici:
            Path(yol).unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
