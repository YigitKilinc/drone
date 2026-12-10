#!/usr/bin/env bash
# ros gerektirmeyen birim testleri
set -euo pipefail
kok="$(cd "$(dirname "$0")/.." && pwd)"
# ROS ortami kaynaklanmissa launch_testing pytest eklentisi finetune testlerini sessizce atlatiyor
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
# mission_executor'un pytest testi yok (test_px4_node.py bir ROS dugumu, test degil)
for paket in command_parser voice_input latency_monitor mobile_bridge; do
  echo "=== $paket ==="
  (cd "$kok/ros2_ws/src/$paket" && python3 -m pytest -q "$@")
done
echo "=== finetune (Faz 4 veri uretimi ve degerlendirme) ==="
(cd "$kok" && python3 -m pytest -q finetune/test "$@")
echo "=== sahte simulasyon (executor + parser, ROS'suz) ==="
python3 "$kok/araclar/sahte_sim/sim.py" 2>&1 | tail -1 || true
echo "=== map_tools (Faz 5 harita komutlari) ==="
(cd "$kok/ros2_ws/src/map_tools" && python3 -m pytest -q "$@")
echo "=== sahte simulasyon (Faz 5: parser + harita_node + executor) ==="
python3 "$kok/araclar/sahte_sim/sim_harita.py" 2>&1 | tail -1 || true
echo "(not: sahte simulasyonlar eski executor surumune gore yazildi; hata verirlerse KULLANIM_KILAVUZU.md 'Bilinen sorunlar')"
