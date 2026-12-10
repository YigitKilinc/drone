#!/usr/bin/env bash
# her seyi baslat: tmux icinde her surec ayri pencerede
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
MOD="${1:-hepsi}"
OTURUM=drone

command -v tmux >/dev/null || { echo "tmux gerekli: sudo apt install tmux"; exit 1; }
tmux has-session -t $OTURUM 2>/dev/null && { echo "zaten calisiyor: tmux attach -t $OTURUM"; exit 0; }

ROS_SRC="source /opt/ros/$ROS_DISTRO/setup.bash && source $LLM_DRONE_DIR/ros2_ws/install/setup.bash"

tmux new-session -d -s $OTURUM -n px4 \
  "cd $PX4_DIR && PX4_HOME_LAT=$PX4_HOME_LAT PX4_HOME_LON=$PX4_HOME_LON PX4_HOME_ALT=$PX4_HOME_ALT HEADLESS=${HEADLESS:-} make px4_sitl gz_x500; bash"
tmux new-window -t $OTURUM -n agent "LD_LIBRARY_PATH=$LD_LIBRARY_PATH MicroXRCEAgent udp4 -p 8888; bash"

if [ "$MOD" = "faz1" ]; then
  tmux new-window -t $OTURUM -n ros "$ROS_SRC && sleep 8 && ros2 launch drone_bringup executor.launch.py; bash"
else
  if [ -n "${FT:-}" ]; then
    # kisa prompt ~30 token: 1024'luk baglam yeter, bellek ve ilk yukleme kisalir
    LLM_KOMUT="MODEL=$FT_MODEL CTX=1024 $LLM_DRONE_DIR/scripts/llama_server.sh"
    FT_ARG="ft:=true"
  else
    LLM_KOMUT="$LLM_DRONE_DIR/scripts/llama_server.sh"
    FT_ARG=""
  fi
  tmux new-window -t $OTURUM -n llm "$LLM_KOMUT; bash"
  tmux new-window -t $OTURUM -n ros "$ROS_SRC && sleep 8 && ros2 launch drone_bringup all.launch.py $FT_ARG; bash"
fi
tmux new-window -t $OTURUM -n terminal "$ROS_SRC && bash"
tmux attach -t $OTURUM
