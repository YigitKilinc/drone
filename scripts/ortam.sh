# ortak ayarlar

export LLM_DRONE_DIR="${LLM_DRONE_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
# makineye ozel yollar (PX4_DIR, LLAMA_CPP_DIR, MODEL...): scripts/yerel_ayarlar.sh (git'e girmez)
# shellcheck disable=SC1091
[ -f "$LLM_DRONE_DIR/scripts/yerel_ayarlar.sh" ] && source "$LLM_DRONE_DIR/scripts/yerel_ayarlar.sh"
export ROS_DISTRO="${ROS_DISTRO:-lyrical}"
export PX4_DIR="${PX4_DIR:-$HOME/PX4-Autopilot}"
export XRCE_AGENT_DIR="${XRCE_AGENT_DIR:-$HOME/Micro-XRCE-DDS-Agent}"
export LLAMA_CPP_DIR="${LLAMA_CPP_DIR:-$HOME/llama.cpp}"
export MODEL_DIR="${MODEL_DIR:-$LLM_DRONE_DIR/models}"
# faz 4: kendi fine-tune'lu modelin (finetune/README.md)
export FT_MODEL="${FT_MODEL:-$LLM_DRONE_DIR/finetune/models/drone-0.6b/drone-0.6b-q8_0.gguf}"

# simulasyonun gercek koordinatta baslamasi (gorev 0.6): ankara, kizilay
export PX4_HOME_LAT="${PX4_HOME_LAT:-39.9208}"
export PX4_HOME_LON="${PX4_HOME_LON:-32.8541}"
export PX4_HOME_ALT="${PX4_HOME_ALT:-850}"

# PX4 surumu: projenin test edildigi surum v1.15.0. ros2_ws/src/px4_msgs depoda hazir gelir
# (executor'in kullandigi mesajlar v1.15.0 ile birebir ayni). "main" yazmayin: en yeni PX4 gelir.
export PX4_VERSION="${PX4_VERSION:-v1.15.0}"
export PX4_MSGS_BRANCH="${PX4_MSGS_BRANCH:-$PX4_VERSION}"
# PX4 v1.15 ile kullanilan Micro XRCE-DDS Agent surumu
export XRCE_AGENT_VERSION="${XRCE_AGENT_VERSION:-v2.4.2}"
# llama.cpp: bos = en guncel surum; sorun cikarsa bir etiket verin (ornek: LLAMA_CPP_VERSION=b6500)
export LLAMA_CPP_VERSION="${LLAMA_CPP_VERSION:-}"

ros_kaynakla() {
  # shellcheck disable=SC1090
  source "/opt/ros/$ROS_DISTRO/setup.bash"
  if [ -f "$LLM_DRONE_DIR/ros2_ws/install/setup.bash" ]; then
    # shellcheck disable=SC1091
    source "$LLM_DRONE_DIR/ros2_ws/install/setup.bash"
  fi
}

# ~/.local'a kurulan MicroXRCEAgent kendi .so'sunu ~/.local/lib'de arar
if [ -d "$HOME/.local/lib" ]; then
  export LD_LIBRARY_PATH="$HOME/.local/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
