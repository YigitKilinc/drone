#!/usr/bin/env bash
# ros2_ws'i derler
set -eo pipefail
source "$(dirname "$0")/ortam.sh"
source "/opt/ros/$ROS_DISTRO/setup.bash"
cd "$LLM_DRONE_DIR/ros2_ws"
# cmake PATH'teki ilk python'u (orn. ~/.local/bin/python3.12, uv) secip ROS'un python'uyla
# uyumsuz mesaj kodu uretmesin: ROS'un kullandigi sistem python'una sabitle
PY="${ROS_PYTHON:-/usr/bin/python3}"
if [ $# -gt 0 ]; then
  colcon build --symlink-install --packages-up-to "$@" --cmake-args -DPython3_EXECUTABLE="$PY"
else
  colcon build --symlink-install --cmake-args -DPython3_EXECUTABLE="$PY"
fi
echo "Simdi: source $LLM_DRONE_DIR/ros2_ws/install/setup.bash"
