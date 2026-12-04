#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DEBUG_LLM: llm sunucusunun ham cevabını ve raporunu inceleme betiği"""

import json
import urllib.request
import sys

# test edilecek cümle (argüman olarak verilebilir veya varsayılan)
cumle = sys.argv[1] if len(sys.argv) > 1 else "önce 20 m yüksel sonra kuzey 50 m git"

sunucu_url = "http://127.0.0.1:8080"
istek = {
    "model": "yerel",
    "messages": [
        {"role": "system", "content": "Sen bir drone komut çeviricisisin."},
        {"role": "user", "content": cumle}
    ],
    "temperature": 0.0,
    "max_tokens": 128
}

try:
    req = urllib.request.Request(
        f"{sunucu_url}/v1/chat/completions",
        data=json.dumps(istek).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        cevap = json.loads(resp.read().decode("utf-8"))

        choice = cevap["choices"][0]
        content = choice["message"].get("content", "")
        finish_reason = choice.get("finish_reason")
        usage = cevap.get("usage", {})

        print("=" * 60)
        print(f"🔍 CÜMLE: '{cumle}'")
        print("=" * 60)
        print("📝 HAM METİN:")
        print(repr(content))
        print("-" * 60)
        print(f"🛑 KESİLME SEBEBİ (finish_reason): {finish_reason}")
        if finish_reason == "length":
            print("   ⚠️ UYARI: Model kelime/token kotası bittiği için yarım kaldı!")
        elif finish_reason == "stop":
            print("   ✅ BİLGİ: Model normal bir şekilde bitirdi.")
        print("-" * 60)
        print("📊 TOKEN KULLANIM RAPORU (usage):")
        print(f"   - Girdi (Prompt) Token Sayısı:   {usage.get('prompt_tokens')}")
        print(f"   - Üretilen (Cevap) Token Sayısı: {usage.get('completion_tokens')}")
        print(f"   - Toplam Harcanan Token:         {usage.get('total_tokens')}")
        print("=" * 60)

except Exception as e:
    print(f"❌ Hata: {e}")

