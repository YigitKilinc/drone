import time
import sounddevice as sd
from scipy.io.wavfile import write
from faster_whisper import WhisperModel

# ayarlar
MODEL_BOYUTU = "base"  # "tiny", "base", "small" (base hız/doğruluk dengesi için en iyisidir)
CIHAZ = "cpu"  # gpu varsa "cuda" yapabilirsin
HESAPLAMA_TIPI = "int8"  # cpu için en hafif ve hızlı mod
KAYIT_SURESI = 4  # kaç saniye ses kaydedilsin?
ORNEKLEME_HIZI = 16000  # whisper 16kHz ses bekler
GECICI_SES_DOSYASI = "test_ses.wav"

print("1. faster-whisper modeli yükleniyor...")
baslangic = time.time()
# ilk çalıştırmada model internetten otomatik indirilir (~140 mb)
model = WhisperModel(MODEL_BOYUTU, device=CIHAZ, compute_type=HESAPLAMA_TIPI)
print(f"-> Model yüklendi! (Geçen süre: {time.time() - baslangic:.2f} saniye)\n")

while True:
    input("🎤 Konuşmaya başlamak için [ENTER]'a bas (Çıkmak için Ctrl+C)...")
    
    print(f">> Dinleniyor... ({KAYIT_SURESI} saniye konuşun)")
    ses_verisi = sd.rec(int(KAYIT_SURESI * ORNEKLEME_HIZI), samplerate=ORNEKLEME_HIZI, channels=1, dtype='int16')
    sd.wait()
    print(">> Kayıt bitti, metne dönüştürülüyor...")
    
    write(GECICI_SES_DOSYASI, ORNEKLEME_HIZI, ses_verisi)
    
    islem_baslangic = time.time()
    
    # language="tr" belirterek türkçe'ye zorlayabilir veya None bırakarak otomatik algılatabilirsin
    segments, info = model.transcribe(GECICI_SES_DOSYASI, language="tr", beam_size=5)
    
    metin = " ".join([segment.text for segment in segments]).strip()
    islem_suresi = time.time() - islem_baslangic
    
    print("\n" + "="*40)
    print(f"🗣️ Algılanan Metin : '{metin}'")
    print(f"⚡ İşlem Süresi     : {islem_suresi:.2f} saniye")
    print(f"🌐 Algılanan Dil    : {info.language} (%{info.language_probability * 100:.1f})")
    print("="*40 + "\n")