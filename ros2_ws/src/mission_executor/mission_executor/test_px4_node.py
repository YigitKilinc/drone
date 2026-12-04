#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""görev 1.3 test düğümü: konumu basar, dönüşümleri dener"""

import rclpy
from rclpy.node import Node
import math
from mission_executor.px4_interface import PX4Interface


class TestPX4Node(Node):
    def __init__(self):
        super().__init__("test_px4_node")
        self.get_logger().info("🚀 TestPX4Node başlatıldı. PX4Interface test ediliyor...")

        self.px4 = PX4Interface(self)

        # 1 hz timer ile durum raporu bas
        self.timer = self.create_timer(1.0, self._timer_callback)
        self.sayac = 0

        self._test_donusumler()

    def _test_donusumler(self):
        self.get_logger().info("--- [KOORDİNAT DÖNÜŞÜM TESTLERİ] ---")
        # 1. gövde -> ned testi (drone 90 derece doğuya bakarken 10m ileri gitme emri)
        dx, dy = PX4Interface.govde_to_ned(ileri=10.0, sag=0.0, yaw=math.radians(90))
        self.get_logger().info(f"Test 1 (Yaw: 90°, İleri: 10m) -> Hedef NED: dX={dx:.2f}m (Kuzey), dY={dy:.2f}m (Doğu)")

        # 2. gps -> ned testi (ankara örnek koordinat)
        ref_lat, ref_lon = 39.9334, 32.8597
        hedef_lat, hedef_lon = 39.9340, 32.8605
        gx, gy = PX4Interface.enlem_boylam_to_ned(hedef_lat, hedef_lon, ref_lat, ref_lon)
        self.get_logger().info(f"Test 2 (GPS -> Metre) -> Fark: dX={gx:.2f}m, dY={gy:.2f}m")
        self.get_logger().info("-------------------------------------")

    def _timer_callback(self):
        self.sayac += 1
        if self.px4.veri_aliyor_mu:
            self.get_logger().info(
                f"📡 PX4 CANLI VERİ -> X: {self.px4.x:.2f}m, Y: {self.px4.y:.2f}m, "
                f"Z: {self.px4.z:.2f}m (İrtifa: {-self.px4.z:.2f}m), "
                f"Yaw: {math.degrees(self.px4.yaw):.1f}°, Arm: {self.px4.arming_state}"
            )
        else:
            self.get_logger().info(
                f"[{self.sayac}s] ⏳ PX4 köprüsü (MicroXRCEAgent) bekleniyor... "
                f"Interface hazır, dinleniyor."
            )


def main(args=None):
    rclpy.init(args=args)
    node = TestPX4Node()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
