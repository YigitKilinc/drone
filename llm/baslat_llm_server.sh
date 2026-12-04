#!/usr/bin/env bash
# llama-server başlatma betiği

set -e

WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# öncelikle fine-tune edilmiş modeli seç
if [ -f "$WORKSPACE_DIR/../models/Qwen3-0.6B_FT.Q8_0.gguf" ]; then
    MODEL_DOSYASI="$WORKSPACE_DIR/../models/Qwen3-0.6B_FT.Q8_0.gguf"
else
    MODEL_DOSYASI="$(ls -1 "$WORKSPACE_DIR/models/"*.gguf 2>/dev/null | head -n 1)"
fi
if [ -z "$MODEL_DOSYASI" ]; then
    MODEL_DOSYASI="$WORKSPACE_DIR/models/Qwen3-0.6B-Q8_0.gguf"
fi
LLAMA_SERVER_BIN="$WORKSPACE_DIR/llama.cpp/build/bin/llama-server"
if [ ! -f "$LLAMA_SERVER_BIN" ]; then
    LLAMA_SERVER_BIN="$HOME/llama.cpp/build/bin/llama-server"
fi

echo "=================================================="
echo " 🚀 LLAMA-SERVER BAŞLATICI (Qwen3 0.6B)"
echo "=================================================="

# 1. model dosyası kontrolü
if [ ! -f "$MODEL_DOSYASI" ]; then
    echo "⚠️  Model dosyası bulunamadı:"
    echo "    $MODEL_DOSYASI"
    echo ""
    echo "📥 Modeli indirmek için şu komutu çalıştırabilirsin:"
    echo "   curl -L -o \"$MODEL_DOSYASI\" \"https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q4_K_M.gguf\""
    echo ""
    exit 1
fi

# 2. llama-server ikili dosyası kontrolü
if [ ! -f "$LLAMA_SERVER_BIN" ]; then
    echo "⚠️  llama-server programı henüz derlenmemiş:"
    echo "    $LLAMA_SERVER_BIN"
    echo ""
    echo "🛠️ Derlemek için sırasıyla:"
    echo "   git clone https://github.com/ggml-org/llama.cpp.git ~/llama.cpp"
    echo "   cd ~/llama.cpp && cmake -B build && cmake --build build --config Release -j\$(nproc) --target llama-server"
    echo ""
    exit 1
fi

echo "✅ Model bulundu: $MODEL_DOSYASI"
echo "✅ llama-server bulundu: $LLAMA_SERVER_BIN"
echo "🌐 Sunucu başlatılıyor (http://127.0.0.1:8080)..."
echo "Durdurmak için: CTRL + C"
echo "=================================================="

# llama-server'ı başlat
"$LLAMA_SERVER_BIN" \
    -m "$MODEL_DOSYASI" \
    --port 8080 \
    --host 127.0.0.1 \
    -c 2048 \
    --reasoning off \
    -ngl 99

