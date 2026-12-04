#!/usr/bin/env bash
# faz 1: terminalden /drone/command'a komut gonderir (llm yok)
set -euo pipefail
[ $# -ge 1 ] || { sed -n '2,7p' "$0"; exit 1; }
adimlar=$(IFS=,; echo "$*")
ros2 topic pub --once /drone/command drone_interfaces/msg/CommandList \
  "{adimlar: [$adimlar], kuyruga_ekle: ${EKLE:-false}, kaynak: 'terminal'}"
