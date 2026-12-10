#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ros/px4 olmadan drone mantığını simüle eden test"""

import time
import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


# 1. bölüm: ros 2 mesajlarının python karşılıkları

@dataclass
class DroneCommand:
    """drone_interfaces/msg/DroneCommand.msg birebir karşılığı"""
    komut: str  # kalk, in, yuksel, alcal, irtifaya_cik, git_yon, don, git_koordinat, bekle, dur
    metre: float = 0.0
    derece: float = 0.0
    yon: str = ""  # ileri, geri, sag, sol, kuzey, guney, dogu, bati
    enlem: float = 0.0  # WGS84 gps enlem
    boylam: float = 0.0  # WGS84 gps boylam
    tur: str = ""
    saniye: float = 0.0
    hiz: float = 0.0


@dataclass
class CommandList:
    """drone_interfaces/msg/CommandList.msg birebir karşılığı"""
    adimlar: List[DroneCommand] = field(default_factory=list)
    kuyruga_ekle: bool = False
    t_konusma_bitti: float = field(default_factory=time.time)


@dataclass
class Feedback:
    """drone_interfaces/msg/Feedback.msg birebir karşılığı"""
    durum: str  # BEKLEMEDE, KALKIYOR, HAVADA, YURUTULUYOR, INIYOR, REDDEDILDI, ACIL_DURDURULDU
    mesaj: str
    t_olusturuldu: float = field(default_factory=time.time)


# 2. bölüm: güvenlik ve doğrulama filtresi (safety validator)

class DroneSafetyValidator:
    """komutları drona gitmeden önce limitlere göre denetler"""
    GECERLI_KOMUTLAR = {
        "kalk", "in", "yuksel", "alcal", "irtifaya_cik",
        "git_yon", "don", "git_koordinat", "bekle", "dur", "hiz_ayarla"
    }
    GECERLI_YONLER = {"ileri", "geri", "sag", "sol", "kuzey", "guney", "dogu", "bati"}

    MAX_IRTIFA = 50.0  # maksimum güvenli tavan (metre)
    MIN_IRTIFA = 0.5  # minimum kalkış irtifası (metre)
    MAX_TEKIL_MESAFE = 50.0  # tek adımda gidilebilecek maksimum mesafe
    MIN_HIZ = 0.5  # asgari hız (m/s) (~1.8 km/sa)
    MAX_HIZ = 12.0  # azami hız (m/s) (~43.2 km/sa)

    @classmethod
    def dogrula(cls, cmd: DroneCommand, mevcut_irtifa: float) -> Tuple[bool, str]:
        """komutun güvenli olup olmadığını kontrol eder"""
        if cmd.komut not in cls.GECERLI_KOMUTLAR:
            return False, f"Bilinmeyen komut türü: '{cmd.komut}'"

        # özel hız denetimi
        if cmd.hiz != 0.0:
            if cmd.hiz < 0.0:
                return False, f"Uçuş hızı negatif olamaz: {cmd.hiz} m/s"
            if cmd.hiz < cls.MIN_HIZ:
                return False, f"Uçuş hızı çok düşük ({cmd.hiz * 3.6:.1f} km/sa < {cls.MIN_HIZ * 3.6:.1f} km/sa)"
            if cmd.hiz > cls.MAX_HIZ:
                return False, f"Aşırı hız riski! Hedef hız ({cmd.hiz * 3.6:.1f} km/sa) azami limit olan {cls.MAX_HIZ * 3.6:.1f} km/sa sınırını aşıyor."

        if cmd.komut == "kalk":
            if cmd.metre < cls.MIN_IRTIFA:
                return False, f"Kalkış irtifası çok düşük ({cmd.metre:.1f}m < {cls.MIN_IRTIFA}m)"
            if cmd.metre > cls.MAX_IRTIFA:
                return False, f"Kalkış irtifası güvenli tavanı aşıyor ({cmd.metre:.1f}m > {cls.MAX_IRTIFA}m)"

        elif cmd.komut in ("yuksel", "alcal"):
            if cmd.metre <= 0:
                return False, f"Yükselme/Alçalma mesafesi pozitif olmalıdır (girilen: {cmd.metre})"
            yeni_irtifa = mevcut_irtifa + (cmd.metre if cmd.komut == "yuksel" else -cmd.metre)
            if yeni_irtifa > cls.MAX_IRTIFA:
                return False, f"İrtifa tavanı ({cls.MAX_IRTIFA}m) aşılacak! Hedef: {yeni_irtifa:.1f}m"
            if yeni_irtifa < 0:
                return False, f"Yere çarpma riski! Hedef irtifa eksiye düşemez: {yeni_irtifa:.1f}m"

        elif cmd.komut == "git_yon":
            if cmd.yon not in cls.GECERLI_YONLER:
                return False, f"Geçersiz yön: '{cmd.yon}'. Geçerli yönler: {cls.GECERLI_YONLER}"
            if cmd.metre <= 0:
                return False, f"Mesafe pozitif olmalıdır (girilen: {cmd.metre})"
            if cmd.metre > cls.MAX_TEKIL_MESAFE:
                return False, f"Tek adımda maksimum {cls.MAX_TEKIL_MESAFE}m gidilebilir (girilen: {cmd.metre}m)"

        elif cmd.komut == "don":
            if abs(cmd.derece) > 360:
                return False, f"Dönüş açısı [-360, 360] aralığında olmalıdır: {cmd.derece}"

        elif cmd.komut == "bekle":
            if cmd.saniye <= 0 or cmd.saniye > 60:
                return False, f"Bekleme süresi 0-60 saniye arasında olmalıdır (girilen: {cmd.saniye}s)"

        elif cmd.komut == "hiz_ayarla":
            hedef_hiz = cmd.hiz if cmd.hiz > 0.0 else cmd.metre
            if hedef_hiz < cls.MIN_HIZ or hedef_hiz > cls.MAX_HIZ:
                return False, f"Hız ayarı sınır dışı ({hedef_hiz * 3.6:.1f} km/sa)! İzin verilen: {cls.MIN_HIZ * 3.6:.1f}-{cls.MAX_HIZ * 3.6:.1f} km/sa"

        return True, "Geçerli"


# 3. bölüm: simüle edilmiş drone kontrolcüsü (mock PX4 controller)

class MockDroneController:
    """ros 2 kontrolcü düğümümüzü ve PX4 ned koordinat sistemini simüle eder"""

    def __init__(self):
        self.x = 0.0  # metre (kuzey)
        self.y = 0.0  # metre (doğu)
        self.z = 0.0  # metre (aşağı - yerdeyken 0.0)
        self.yaw = 0.0  # radyan (0 = kuzey)
        self.durum = "BEKLEMEDE"
        self.komut_kuyrugu: List[DroneCommand] = []
        self.varsayilan_hiz: float = 5.0  # m/s (~18 km/sa)
        self.mevcut_hiz: float = 5.0

    @property
    def irtifa(self) -> float:
        """ned koordinatında irtifa eksi z'dir"""
        return -self.z

    def feedback_yayinla(self, durum: str, mesaj: str) -> Feedback:
        self.durum = durum
        fb = Feedback(durum=durum, mesaj=mesaj)
        print(f"  📡 [FEEDBACK] Durum: {fb.durum:15} | Mesaj: {fb.mesaj}")
        return fb

    def acil_durdur(self):
        """acil durdurma bypass: kuyruğu temizler, olduğu yerde kalır"""
        self.komut_kuyrugu.clear()
        self.feedback_yayinla("ACIL_DURDURULDU", "🛑 ACİL DURDURMA TETİKLENDİ! Kuyruk temizlendi, drone sabitlendi.")

    def gorev_listesi_al(self, cmd_list: CommandList):
        """CommandList mesajını alır, doğrular ve sıraya koyar"""
        t_baslangic = time.time()
        gecikme_ms = (t_baslangic - cmd_list.t_konusma_bitti) * 1000

        print(f"\n📥 Yeni Komut Listesi Alındı! ({len(cmd_list.adimlar)} adım)")
        print(f"⏱️ Uçtan Uca Gecikme Ölçümü: {gecikme_ms:.2f} ms")

        # acil 'dur' komutu var mı kontrolü (fast-path bypass)
        for adim in cmd_list.adimlar:
            if adim.komut == "dur":
                self.acil_durdur()
                return

        if not cmd_list.kuyruga_ekle:
            self.komut_kuyrugu.clear()

        # adımları güvenlik filtresinden geçir
        for i, adim in enumerate(cmd_list.adimlar, 1):
            gecerli, sebep = DroneSafetyValidator.dogrula(adim, self.irtifa)
            if not gecerli:
                self.feedback_yayinla("REDDEDILDI", f"{i}. Adım Güvenlik İhlali: {sebep}")
                print(f"  ❌ Komut listesi güvenlik nedeniyle iptal edildi!")
                return
            self.komut_kuyrugu.append(adim)

        self.feedback_yayinla("YURUTULUYOR", f"{len(self.komut_kuyrugu)} adım başarıyla onaylandı ve sıraya alındı.")
        self._kuyrugu_yurut()

    def _kuyrugu_yurut(self):
        """kuyruktaki komutları adım adım PX4 setpoint mantığıyla yürütür"""
        adim_no = 1
        while self.komut_kuyrugu:
            cmd = self.komut_kuyrugu.pop(0)
            hiz_metin = f", hız={cmd.hiz*3.6:.1f} km/sa ({cmd.hiz} m/s)" if cmd.hiz > 0.0 else ""
            print(f"\n▶️ [Adım {adim_no}] İcra Ediliyor: {cmd.komut.upper()} "
                  f"(metre={cmd.metre}, yön='{cmd.yon}', derece={cmd.derece}{hiz_metin})")

            ozel_hiz_var = False
            if cmd.hiz > 0.0:
                self.mevcut_hiz = cmd.hiz
                ozel_hiz_var = True
                print(f"  ⚡ Özel Hız Devrede: {self.mevcut_hiz:.2f} m/s ({self.mevcut_hiz*3.6:.1f} km/sa)")

            if cmd.komut == "kalk":
                self.feedback_yayinla("KALKIYOR", f"{cmd.metre:.1f} metre irtifaya kalkılıyor...")
                # PX4 kuralı: kalkmak eksi z'dir
                self.z = -cmd.metre
                self.feedback_yayinla("HAVADA", f"Kalkış tamamlandı. İrtifa: {self.irtifa:.1f}m (PX4 NED z={self.z:.1f})")

            elif cmd.komut == "in":
                self.feedback_yayinla("INIYOR", "Bulunulan konuma dikey iniş yapılıyor...")
                self.z = 0.0
                self.feedback_yayinla("BEKLEMEDE", "İniş tamamlandı. Motorlar durduruldu (Disarmed).")

            elif cmd.komut == "yuksel":
                self.z -= cmd.metre
                self.feedback_yayinla("HAVADA", f"{cmd.metre:.1f}m yükselindi. Yeni irtifa: {self.irtifa:.1f}m")

            elif cmd.komut == "alcal":
                self.z += cmd.metre
                self.feedback_yayinla("HAVADA", f"{cmd.metre:.1f}m alçalındı. Yeni irtifa: {self.irtifa:.1f}m")

            elif cmd.komut == "git_yon":
                if cmd.yon == "ileri":
                    self.x += cmd.metre * math.cos(self.yaw)
                    self.y += cmd.metre * math.sin(self.yaw)
                elif cmd.yon == "geri":
                    self.x -= cmd.metre * math.cos(self.yaw)
                    self.y -= cmd.metre * math.sin(self.yaw)
                elif cmd.yon == "sag":
                    self.x += cmd.metre * math.sin(self.yaw)
                    self.y -= cmd.metre * math.cos(self.yaw)
                elif cmd.yon == "sol":
                    self.x -= cmd.metre * math.sin(self.yaw)
                    self.y += cmd.metre * math.cos(self.yaw)

                self.feedback_yayinla("HAVADA", f"{cmd.metre:.1f}m '{cmd.yon}' gidildi. Konum: (x={self.x:.1f}, y={self.y:.1f})")

            elif cmd.komut == "don":
                radyan = math.radians(cmd.derece)
                self.yaw += radyan
                derece_goster = math.degrees(self.yaw) % 360
                self.feedback_yayinla("HAVADA", f"{cmd.derece:.1f}° dönüldü. Yeni Baş Açısı (Yaw): {derece_goster:.1f}°")

            elif cmd.komut == "bekle":
                self.feedback_yayinla("HAVADA", f"{cmd.saniye:.1f} saniye havada asılı kalınıyor (Hover)...")

            elif cmd.komut == "hiz_ayarla":
                yeni = cmd.hiz if cmd.hiz > 0.0 else cmd.metre
                self.varsayilan_hiz = yeni
                self.mevcut_hiz = yeni
                self.feedback_yayinla("HAVADA", f"Varsayılan hız {yeni:.2f} m/s ({yeni*3.6:.1f} km/sa) olarak ayarlandı.")

            if ozel_hiz_var:
                self.mevcut_hiz = self.varsayilan_hiz
                print(f"  🔄 Adım tamamlandı. Uçuş hızı varsayılana sıfırlandı: {self.mevcut_hiz:.2f} m/s ({self.mevcut_hiz*3.6:.1f} km/sa)")

            adim_no += 1

        print(f"\n🎉 Tüm adımlar tamamlandı! Drone Son Durumu:")
        print(f"   📍 Koordinat (NED) : X={self.x:.2f}m, Y={self.y:.2f}m, Z={self.z:.2f}m")
        print(f"   📏 Gerçek İrtifa   : {self.irtifa:.2f}m")
        print(f"   🧭 Baş Açısı (Yaw) : {math.degrees(self.yaw) % 360:.1f}°")
        print(f"   🚀 Anlık Hız       : {self.mevcut_hiz:.2f} m/s ({self.mevcut_hiz*3.6:.1f} km/sa)")
        print(f"   🚦 Durum           : {self.durum}")


# 4. bölüm: test senaryoları (test suite)

def testleri_calistir():
    drone = MockDroneController()

    print("=" * 65)
    print(" SENARYO 1: STANDART ÇOK ADIMLI GÖREV TESTİ")
    print(" '5 metre kalk -> 10 metre ileri git -> 90 derece dön -> in'")
    print("=" * 65)

    gorev1 = CommandList(
        adimlar=[
            DroneCommand(komut="kalk", metre=5.0),
            DroneCommand(komut="git_yon", yon="ileri", metre=10.0),
            DroneCommand(komut="don", derece=90.0),
            DroneCommand(komut="bekle", saniye=2.0),
            DroneCommand(komut="in"),
        ],
        t_konusma_bitti=time.time() - 0.085  # 85 ms önce konuşma bitmiş gibi simüle et
    )
    drone.gorev_listesi_al(gorev1)

    print("\n" + "=" * 65)
    print(" SENARYO 2: GÜVENLİK FİLTRESİ TESTİ (Tehlikeli Komut Reddi)")
    print(" 'Kullanıcı 150 metreye kalk emri veriyor (Limit: 50m)'")
    print("=" * 65)

    tehlikeli_gorev = CommandList(
        adimlar=[
            DroneCommand(komut="kalk", metre=150.0)  # limit aşımı!
        ]
    )
    drone.gorev_listesi_al(tehlikeli_gorev)

    print("\n" + "=" * 65)
    print(" SENARYO 3: ACİL DURDURMA (<5ms Bypass) TESTİ")
    print(" 'Uçuş sırasında aniden DUR komutu verilmesi'")
    print("=" * 65)

    acil_gorev = CommandList(
        adimlar=[
            DroneCommand(komut="kalk", metre=10.0),
            DroneCommand(komut="dur")  # öncelikli kesme!
        ]
    )
    drone.gorev_listesi_al(acil_gorev)

    print("\n" + "=" * 65)
    print(" SENARYO 4: DİNAMİK HIZ KONTROLÜ VE VARSAYILANA DÖNÜŞ TESTİ")
    print(" '20m ileri 25 km/sa ile git -> sonra 5m yüksel (varsayılan 18 km/sa ile)'")
    print("=" * 65)

    hiz_gorevi = CommandList(
        adimlar=[
            DroneCommand(komut="kalk", metre=3.0),
            # 25 km/sa = 25 / 3.6 = 6.94 m/s
            DroneCommand(komut="git_yon", yon="ileri", metre=20.0, hiz=25.0 / 3.6),
            # sonraki adımda hız verilmedi (0.0), otomatik 5.0 m/s (18 km/sa)'e dönmeli
            DroneCommand(komut="yuksel", metre=5.0),
            DroneCommand(komut="in")
        ]
    )
    drone.gorev_listesi_al(hiz_gorevi)

    print("\n" + "=" * 65)
    print(" SENARYO 5: AŞIRI HIZ GÜVENLİK ENGELİ TESTİ")
    print(" 'Kullanıcı 60 km/sa hız istiyor (Güvenli Tavan Limit: 43.2 km/sa)'")
    print("=" * 65)

    asiri_hiz_gorevi = CommandList(
        adimlar=[
            DroneCommand(komut="git_yon", yon="ileri", metre=10.0, hiz=60.0 / 3.6)
        ]
    )
    drone.gorev_listesi_al(asiri_hiz_gorevi)


if __name__ == "__main__":
    testleri_calistir()

