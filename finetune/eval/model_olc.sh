#!/usr/bin/env bash
# bir gguf modelini llama-server'da acar, finetune.eval.olc ile olcer, sunucuyu kapatir
set -euo pipefail
cd "$(dirname "$0")/../.."
MODEL_YOLU="$1"; ETIKET="$2"; FT="$3"; QUANT="$4"; shift 4
PORT="${PORT:-8091}"
# onceki olcumun sunucusu hala kapaniyorsa port dolu olur ve yenisi acilmaz: bosalmasini bekle
for _ in $(seq 30); do curl -s "http://127.0.0.1:$PORT/health" >/dev/null || break; sleep 1; done
MODEL="$MODEL_YOLU" PORT="$PORT" CTX="${CTX:-2048}" ./scripts/llama_server.sh >/tmp/llama_olc.log 2>&1 &
SUNUCU=$!
trap 'kill $SUNUCU 2>/dev/null; wait $SUNUCU 2>/dev/null || true' EXIT
for _ in $(seq 120); do
  curl -sf "http://127.0.0.1:$PORT/health" >/dev/null && break
  kill -0 $SUNUCU 2>/dev/null || { echo "llama-server açılamadı (/tmp/llama_olc.log)"; exit 1; }
  sleep 1
done
python3 -m finetune.eval.olc --url "http://127.0.0.1:$PORT" --etiket "$ETIKET" --ft "$FT" --quant "$QUANT" "$@"
