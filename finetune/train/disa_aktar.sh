#!/usr/bin/env bash
# birlestirilmis modeli gguf'a cevirir ve quantize eder (gorev 4.5 son adim, 4.6 Q4/Q8 kiyasi)
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/ortam.sh
AD="${1:-drone-0.6b}"
KLASOR="finetune/models/$AD"
[ -d "$KLASOR/hf" ] || python3 -m finetune.train.birlestir --ad "$AD"
PYTHONPATH="$LLAMA_CPP_DIR/gguf-py" python3 "$LLAMA_CPP_DIR/convert_hf_to_gguf.py" "$KLASOR/hf" \
  --outtype f16 --outfile "$KLASOR/$AD-f16.gguf"
for Q in Q4_K_M Q8_0; do
  "$LLAMA_CPP_DIR/build/bin/llama-quantize" "$KLASOR/$AD-f16.gguf" \
    "$KLASOR/$AD-$(echo "$Q" | tr 'A-Z' 'a-z').gguf" "$Q"
done
ls -lh "$KLASOR"/*.gguf
