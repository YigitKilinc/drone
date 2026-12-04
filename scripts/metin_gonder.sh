#!/usr/bin/env bash
# faz 2: /voice/text'e turkce cumle gonderir (parser_node dinler)
set -euo pipefail
[ $# -ge 1 ] || { sed -n '2,3p' "$0"; exit 1; }
metin="${*//\'/\'\'}"
ros2 topic pub --once /voice/text std_msgs/msg/String "{data: '$metin'}"
