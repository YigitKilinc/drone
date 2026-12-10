#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tls.py: telsiz köprüsü için TLS (wss://) sertifikası ve ssl bağlamı

Sertifika verilmezse ilk açılışta kendinden imzalı bir EC (P-256) sertifika üretilir ve
~/.config/drone_telsiz/ altında saklanır; böylece parmak izi açılıştan açılışa değişmez.
Telefon, sertifikayı bir CA'ya göre değil, adresteki 'parmakizi' (SHA-256) değerine göre doğrular
(sertifika sabitleme / pinning): aradaki biri kendi sertifikasını sunarsa bağlantı kurulmaz.
"""

import datetime
import hashlib
import ipaddress
import os
import socket
import ssl
from pathlib import Path
from typing import Iterable, Tuple

VARSAYILAN_DIZIN = Path('~/.config/drone_telsiz').expanduser()
KISA_PARMAK_IZI = 16  # adreste kullanılan önek uzunluğu (hex karakter = 64 bit)


def parmak_izi(sertifika_yolu) -> str:
    """sertifikanın (DER) SHA-256 özeti, büyük harf hex"""
    der = ssl.PEM_cert_to_DER_cert(Path(sertifika_yolu).read_text())
    return hashlib.sha256(der).hexdigest().upper()


def okunur_parmak_izi(izi: str) -> str:
    return ':'.join(izi[i:i + 2] for i in range(0, len(izi), 2))


def sertifika_uret(sertifika_yolu: Path, anahtar_yolu: Path, ipler: Iterable[str] = (),
                   gun: int = 3650) -> None:
    """kendinden imzalı sertifika + özel anahtar (anahtar dosyası yalnızca sahibine okunur)"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    anahtar = ec.generate_private_key(ec.SECP256R1())
    ad = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'drone-telsiz-koprusu')])
    san = [x509.DNSName('localhost'), x509.DNSName(socket.gethostname() or 'localhost')]
    for ip in {'127.0.0.1', *ipler}:
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            pass
    simdi = datetime.datetime.now(datetime.timezone.utc)
    sertifika = (
        x509.CertificateBuilder()
        .subject_name(ad).issuer_name(ad)
        .public_key(anahtar.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(simdi - datetime.timedelta(minutes=5))
        .not_valid_after(simdi + datetime.timedelta(days=gun))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(anahtar, hashes.SHA256())
    )
    sertifika_yolu.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(sertifika_yolu.parent, 0o700)
    fd = os.open(anahtar_yolu, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(anahtar.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    sertifika_yolu.write_bytes(sertifika.public_bytes(serialization.Encoding.PEM))


def sertifika_hazirla(sertifika: str = '', anahtar: str = '', ipler: Iterable[str] = ()
                      ) -> Tuple[Path, Path, bool]:
    """(sertifika, anahtar, yeni_uretildi): verilen dosyaları kullanır, yoksa varsayılanı üretir"""
    if sertifika or anahtar:
        if not (sertifika and anahtar):
            raise ValueError('tls_sertifika ve tls_anahtar birlikte verilmeli')
        s, a = Path(sertifika).expanduser(), Path(anahtar).expanduser()
        for yol in (s, a):
            if not yol.is_file():
                raise FileNotFoundError(f'TLS dosyası yok: {yol}')
        return s, a, False
    s, a = VARSAYILAN_DIZIN / 'sertifika.pem', VARSAYILAN_DIZIN / 'anahtar.pem'
    if s.is_file() and a.is_file():
        return s, a, False
    sertifika_uret(s, a, ipler)
    return s, a, True


def sunucu_baglami(sertifika_yolu, anahtar_yolu) -> ssl.SSLContext:
    """yalnızca TLS 1.2+ ve ileri gizlilikli (ECDHE) şifre takımları"""
    baglam = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    baglam.minimum_version = ssl.TLSVersion.TLSv1_2
    baglam.set_ciphers('ECDHE+AESGCM:ECDHE+CHACHA20')
    baglam.options |= ssl.OP_NO_COMPRESSION
    baglam.load_cert_chain(str(sertifika_yolu), str(anahtar_yolu))
    return baglam
