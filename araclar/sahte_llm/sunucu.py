#!/usr/bin/env python3
"""sohbet arayüzünü denemek için sahte sunucu (gerçek LLM/drone yok)"""
import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def adimlar(mesaj: str):
    m = re.search(r"(\d+)\s*(m|metre|mt)", mesaj.lower())
    if "yüksel" in mesaj.lower() or "kalk" in mesaj.lower():
        h = m.group(1) if m else "10"
        return ["Komut anlaşıldı: yüksel", "Motorlar çalıştırılıyor (arm)", f"{h} metreye yükseliyorum…",
                f"{h} metreye ulaşıldı. Havada bekliyorum."]
    if "in" == mesaj.lower().strip() or "iniş" in mesaj.lower():
        return ["Komut anlaşıldı: iniş", "Alçalıyorum…", "Yere indim, motorlar kapatıldı."]
    return [f"“{mesaj}” komutunu anlayamadım. Örnek: “100 metre yüksel”."]


class Isleyici(BaseHTTPRequestHandler):
    def oku(self) -> bytes:
        """content-length'li ya da chunked gövdeyi oku"""
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            veri = b""
            while True:
                n = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if n == 0:
                    self.rfile.readline()
                    return veri
                veri += self.rfile.read(n)
                self.rfile.readline()
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def do_POST(self):
        if self.path != "/chat":
            self.send_error(404)
            return
        govde = json.loads(self.oku() or b"{}")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        def yolla(**o):
            self.wfile.write(f"data: {json.dumps(o, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

        try:
            for satir in adimlar(govde.get("mesaj", "")):
                yolla(tip="adim", metin="")  # yeni satır aç
                for kelime in satir.split(" "):  # token akışı gibi
                    yolla(tip="parca", metin=kelime + " ")
                    time.sleep(0.08)
                time.sleep(0.7)
            yolla(tip="bitti")
        except (BrokenPipeError, ConnectionResetError):
            pass  # istemci "durdur"a bastı

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("Sahte LLM sunucusu :8000")
    ThreadingHTTPServer(("0.0.0.0", 8000), Isleyici).serve_forever()
