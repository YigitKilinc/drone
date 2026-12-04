#!/usr/bin/env bash
# gorev 2.3: llama-server'i baslat
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
MODEL="${MODEL:-qwen3-0.6b-q4_k_m.gguf}"
[ -f "$MODEL" ] || MODEL="$MODEL_DIR/$MODEL"
if [ -z "${NGL:-}" ]; then
  if command -v nvidia-smi >/dev/null 2>&1; then NGL=99; else NGL=0; fi
fi
# cpu'da stt ile cekirdek kavgasi olmasin diye thread sayisini elle ver (mimari 9.2/17)
THREADS="${THREADS:-$(( $(nproc) / 2 > 0 ? $(nproc) / 2 : 1 ))}"

exec "$LLAMA_CPP_DIR/build/bin/llama-server" \
  -m "$MODEL" --host 127.0.0.1 --port "${PORT:-8080}" \
  -c "${CTX:-2048}" -ngl "$NGL" -t "$THREADS" -np 1 --jinja
