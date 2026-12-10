#!/usr/bin/env bash
# gazebo_ankara.sh - PX4 sitl + gazebo'yu ankara konumlu dünya ile başlatır
set -euo pipefail

KOK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck disable=SC1091
source "$KOK/simulasyon/temiz_ortam.sh"   # snap bulaşmasını temizle, ROS'un gz kütüphanelerini yükle
# PX4_DIR verilmişse onu, yoksa proje içini, yoksa ~/PX4-Autopilot'u kullan (baslat.sh ile aynı sıra)
if [ -n "${PX4_DIR:-}" ]; then
    PX4_DIZIN="$PX4_DIR"
elif [ -d "$KOK/PX4-Autopilot" ]; then
    PX4_DIZIN="$KOK/PX4-Autopilot"
else
    PX4_DIZIN="$HOME/PX4-Autopilot"
fi
KAYNAK="$KOK/simulasyon/worlds/ankara.sdf"
HEDEF="$PX4_DIZIN/Tools/simulation/gz/worlds/ankara.sdf"

if [ ! -d "$PX4_DIZIN" ]; then
    echo "❌ PX4-Autopilot bulunamadı: $PX4_DIZIN"; exit 1
fi

# bağ yoksa ya da başka yeri gösteriyorsa yeniden kur (gerçek bir dosyanın üstüne yazma)
if [ -e "$HEDEF" ] && [ ! -L "$HEDEF" ]; then
    echo "❌ $HEDEF bir sembolik bağ değil, gerçek dosya. Elle kontrol edip silin."; exit 1
fi
ln -sfn "$KAYNAK" "$HEDEF"
echo "✅ Dünya: $HEDEF -> $KAYNAK"

cd "$PX4_DIZIN"
PX4_GZ_WORLD=ankara exec make px4_sitl gz_x500
