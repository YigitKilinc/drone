#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""onbellek.py: sağlayıcı sonuçlarını kısa süre saklar (aynı sorgu + ~50 m'lik ızgara hücresi)"""

import math
import time

from map_tools.yer import Yer, YerSaglayici, haversine_m


class OnbellekliSaglayici(YerSaglayici):

    def __init__(self, ic: YerSaglayici, sure_s: float = 600.0, izgara_m: float = 50.0,
                 saat=time.monotonic):
        self.ic, self.sure_s, self.izgara_m, self._saat = ic, sure_s, izgara_m, saat
        self.ad = ic.ad
        self._kayit = {}

    def _hucre(self, enlem, boylam):
        kuzey = enlem * 111320.0
        dogu = boylam * 111320.0 * math.cos(math.radians(enlem))
        return round(kuzey / self.izgara_m), round(dogu / self.izgara_m)

    def _getir(self, anahtar, enlem, boylam, hesapla):
        anahtar = anahtar + self._hucre(enlem, boylam)
        simdi = self._saat()
        kayit = self._kayit.get(anahtar)
        if kayit is not None and simdi - kayit[0] <= self.sure_s:
            yer = kayit[1]
            if yer is None:
                return None
            return Yer(yer.ad, yer.enlem, yer.boylam,
                       haversine_m(enlem, boylam, yer.enlem, yer.boylam), yer.kaynak)
        yer = hesapla()  # hata fırlarsa saklanmaz
        self._kayit[anahtar] = (simdi, yer)
        return yer

    def en_yakin(self, tur, enlem, boylam, yaricap_m):
        return self._getir(('tur', tur, yaricap_m), enlem, boylam,
                           lambda: self.ic.en_yakin(tur, enlem, boylam, yaricap_m))

    def ara(self, ad, enlem, boylam, yaricap_m):
        return self._getir(('ad', ad.casefold(), yaricap_m), enlem, boylam,
                           lambda: self.ic.ara(ad, enlem, boylam, yaricap_m))
