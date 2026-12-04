#!/usr/bin/env bash
# faz 3 ses bagimliliklari: PortAudio, faster-whisper, silero vad (torch cpu), sounddevice
set -euo pipefail
PIP="python3 -m pip install --user --break-system-packages"

if command -v apt >/dev/null; then
  sudo apt install -y libportaudio2 portaudio19-dev python3-numpy
fi
# torch'un cpu surumu (cuda'li varsayilan teker ~2 gb); vad icin yeterli
$PIP torch --index-url https://download.pytorch.org/whl/cpu
$PIP faster-whisper silero-vad sounddevice

for m in ${STT_MODELLER:-small}; do
  echo ">>> STT modeli indiriliyor: $m"
  python3 -c "from faster_whisper import WhisperModel; WhisperModel('$m', device='cpu', compute_type='int8')"
done
python3 -c "from silero_vad import load_silero_vad; load_silero_vad(); print('Silero VAD hazir')"
python3 -m sounddevice
