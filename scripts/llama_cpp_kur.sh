#!/usr/bin/env bash
# gorev 2.3: llama.cpp'yi derle (gpu varsa cuda ile)
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
sudo apt install -y build-essential cmake git libcurl4-openssl-dev
[ -d "$LLAMA_CPP_DIR" ] || git clone https://github.com/ggml-org/llama.cpp.git "$LLAMA_CPP_DIR"
cd "$LLAMA_CPP_DIR"
[ -n "$LLAMA_CPP_VERSION" ] && git fetch --tags && git checkout "$LLAMA_CPP_VERSION"
if command -v nvidia-smi >/dev/null 2>&1; then
  echo ">>> GPU bulundu, CUDA ile derleniyor"
  cmake -B build -DGGML_CUDA=ON -DBUILD_SHARED_LIBS=OFF
else
  echo ">>> GPU yok, CPU icin derleniyor"
  cmake -B build -DBUILD_SHARED_LIBS=OFF   # statik: llama-server baska klasore bagimli kalmaz
fi
cmake --build build --config Release -j"$(nproc)" --target llama-server llama-cli
echo ">>> $LLAMA_CPP_DIR/build/bin/llama-server hazir"
