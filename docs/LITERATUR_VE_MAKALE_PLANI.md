# LLM / NLP temelleri, benzer çalışmalar ve makale planı

Hazırlanma: 2026-12-07. Proje rakamları depodaki `NOTLAR.md`, `finetune/README.md` ve koddan alındı.

## İçindekiler
1. Bilmen gerekenler
2. Benzer çalışmalar
3. Projenin eksikleri
4. Yenilik ve eklenecekler
5. Makale planı

---

# 1. Bilmen gerekenler

## 1.1 NLP ve senin problemin
NLP (doğal dil işleme), bilgisayarın insan dilini işlemesidir. Senin problemin NLP'de **niyet tespiti + yuva doldurma** (intent detection + slot filling) diye geçer:

```
"kuzeye otuz metre git"
  niyet: git_yon
  yuvalar: yon=kuzey, metre=30
```

Birden çok adım ("önce kalk sonra ...") olunca buna **semantik ayrıştırma** (semantic parsing) denir. Makalede bu terimleri kullan; literatür böyle arıyor.

## 1.2 Derin öğrenme (en az bilgi)
- **Sinir ağı:** ağırlık matrisleri ve doğrusal olmayan fonksiyonlardan oluşan bir fonksiyon.
- **Kayıp (loss):** tahminin ne kadar yanlış olduğu. Dil modellerinde çapraz entropi: doğru sonraki parçaya düşük olasılık verilirse kayıp büyür.
- **Gradyan inişi:** ağırlıkları kaybı azaltacak yönde küçük adımlarla değiştirmek. Adım büyüklüğü *learning rate* (sende 2e-4).
- **Epoch:** eğitim verisinin bir kez baştan sona geçilmesi (sende 2).
- **Eğitim / doğrulama / test:** eğitimden öğrenilir, doğrulamayla karar verilir, test **en sonda bir kez** kullanılır. 3. bölümde bu konuda bir sorunun var.
- **Aşırı öğrenme / veri sızıntısı:** model ezberlerse ya da test örneği eğitime karışırsa skor sahte yükselir. Senin "şablon bazında bölme" yöntemin buna karşı doğru bir önlem.

## 1.3 Token ve gömme
Model harf ya da kelime değil **token** (kelime parçası) görür. Türkçe sondan eklemeli olduğu için ("hastane-ye", "irtifa-yı") kelime çok parçaya bölünür; İngilizce ağırlıklı tokenizer Türkçede daha verimsizdir. Her token bir sayı vektörüne (**embedding**) çevrilir.

Projende bunun izi var: `yere_git`'te model ekleri yanlış kesiyor ("kampüse" → "kampü", "armada'ya" → "arma").

## 1.4 Transformer
2017 tarihli "Attention Is All You Need" makalesindeki mimari. Çekirdeği **self-attention**: her token, diğer tokenlara ne kadar bakacağını hesaplar.

```
Attention(Q, K, V) = softmax(Q·Kᵀ / √d) · V
Q: "ne arıyorum", K: "bende ne var", V: "vereceğim bilgi"
```

"sağa dön sonra 20 metre git" cümlesinde "20"nin dönüşe mi gidişe mi ait olduğu bu bakış ağırlıklarıyla çözülür. Gördüğün "sayı bir sonraki adıma kayıyor" hatası bunun başarısız hâli.

Bir transformer katmanı = attention + ileri beslemeli ağ + normalizasyon; bunlar üst üste dizilir. Türleri:

| Tür | Örnek | İşi |
|---|---|---|
| Encoder | BERT, BERTurk | metni anlar, sınıflandırır |
| Decoder | Qwen, Llama, Gemma | sıradaki tokenı üretir (LLM) |
| Encoder-decoder | Whisper, T5 | bir diziyi başka diziye çevirir |

## 1.5 LLM
Çok büyük metinle "sıradaki token ne" görevinde eğitilmiş decoder transformer. Senin modelin Qwen3-0.6B (~600 milyon parametre; "küçük dil modeli", SLM).

- **Prompt / few-shot:** modeli eğitmeden, talimat ve örnek vererek yönlendirmek (Faz 2, ~800 token).
- **Fine-tuning:** modeli kendi örneklerinle eğitmek (Faz 4; prompt ~30 token'a indi).
- **Temperature:** rastgelelik. 0 = hep en olası token (sende 0).
- **Halüsinasyon:** uydurma. Sende "bes metre yuksel" → **100 m** (bu hafta emülatörde gözlendi).

## 1.6 LoRA
Tüm ağırlıkları eğitmek yerine yanlarına küçük iki matris eklenip yalnızca onlar eğitilir:

```
W' = W + (α/r) · B·A        sende r=16, α=16
```
Az bellek ister; bu yüzden CPU'da ~2 saatte eğitebildin.

## 1.7 Quantization ve GGUF
Ağırlıkları daha az bitle saklamak. Q8 = 8 bit, Q4 = 4 bit. Küçülür ve çoğu zaman hızlanır, doğruluk biraz düşebilir. GGUF, llama.cpp'nin dosya biçimi.

## 1.8 Kısıtlı çözümleme
Üretim sırasında şemaya uymayan tokenlar yasaklanır; çıktı her zaman geçerli JSON olur (`llm_client.py` içindeki `json_schema`). **Dikkat:** biçimi garanti eder, **içeriğin doğruluğunu etmez**. `{"komut":"yuksel","metre":100}` geçerli ama yanlıştır.

## 1.9 Konuşma tanıma (ASR)
- **VAD:** konuşma başladı mı, bitti mi (Silero).
- **Whisper:** sesi yazıya çeviren transformer.
- **WER:** kelime hata oranı = (silme + ekleme + değiştirme) / referans kelime sayısı.
- **Kademeli sistem:** ses → metin → anlam (seninki). **Uçtan uca:** ses → doğrudan anlam.

## 1.10 Ölçütler

| Ölçüt | Anlamı |
|---|---|
| Tam eşleşme | tüm komut ve parametreler doğru |
| Niyet doğruluğu | yalnız komut türü doğru |
| Yuva F1 | parametrelerin doğruluğu |
| Yanlış kabul | komut olmayan cümleye komut üretme |
| **Yanlış yürütme** | drone'un söylenenden farklı bir şey yapması (güvenlikte en önemlisi) |
| Gecikme p50 / p95 | tipik ve kötü durum süresi |
| Güven aralığı | skorun ne kadar kesin olduğu; makalede zorunlu say |

## 1.11 Öğrenme sırası (öneri)
1. Sinir ağı ve gradyan inişi (3Blue1Brown serisi)
2. Transformer ("The Illustrated Transformer", Jay Alammar; sonra asıl makale)
3. Tokenizer ve LLM (Andrej Karpathy, "Zero to Hero")
4. Hugging Face NLP Course
5. LoRA makalesi, sonra kendi `finetune/train/egit.py` dosyanı satır satır oku
6. Whisper makalesi

---

# 2. Benzer çalışmalar

**Güven düzeyi:** ✅ = PDF metninin ilgili bölümlerini okudum. ◐ = yalnız arama özeti; atıf vermeden önce kendin oku.

## 2.1 En yakın çalışmalar (mutlaka atıf ver)

| | Çalışma | Ne yapıyor | Sonuç | Seninle farkı |
|---|---|---|---|---|
| ✅ | [Ameri ve ark. 2026, çoklu İHA için SLM ile sesli komut](https://arxiv.org/abs/2611.18924) | Whisper + yerel SLM → JSON; güven eşiği ve onay politikası | Gürültüde niyet %76,0 → %84,6; temizde %84,8 → %91,5 (fonetik düzeltmeyle) | İngilizce, sentetik ses (TTS, 11 aksan); fine-tune belirtilmiyor; sürü gözetimi |
| ✅ | [Henry ve ark. 2026, uçtan uca sesli niyet tanıma](https://arxiv.org/abs/2606.24910) | Fransızca, sesten doğrudan niyet; VoiceStick derlemi | Basit komutta %93 / 7 ms (kademeli: %79 / 202 ms); 412 sözlük tam testte %82 | **Gerçek, doğal konuşma.** Hakemlerin bekleyeceği çıta |
| ✅ | [Simões ve ark. 2024, sesli drone hatlarının karşılaştırması](https://arxiv.org/abs/2407.08658) | Portekizce; STT+LLM, doğrudan sınıflandırma, Siamese ağ | STT+LLM %81, doğrudan model %99, Siamese %74 | Küçük komut kümesi, Tello |
| ✅ | [Lim ve ark. 2025, PX4 için doğal dil kontrolü](https://arxiv.org/abs/2506.07509) | PX4 + ROS 2 + yerel LLM/VLM; simülasyon ve gerçek drone | Üç model ailesi %100 geçerli komut; görev başarısı en çok %40 | Metin girişi; ses yok. Gerçek uçuş var |
| ✅ | [Uysal ve ark. 2026, PEACE](https://arxiv.org/abs/2606.00104) | LLM planlayıcı + irtifa/geofence kısıt katmanı, PX4 SITL | Daha az LLM çağrısı, kısıt uygulaması | Senin güvenlik katmanına çok benziyor |
| ◐ | [LMUCS (Aerospace Sci. & Tech.)](https://www.sciencedirect.com/science/article/abs/pii/S1270963826013271) | LoRA + Q4 küçük LLM, Jetson Xavier NX | %94,68'e kadar ayrıştırma doğruluğu | **LoRA + quantization + uç cihaz fikri burada var** |
| ◐ | [Küçük modellerle çok adımlı İHA komutu (ACM)](https://dl.acm.org/doi/10.1145/3829441.3829509) | Qwen2.5-0.5B + LoRA, UAV-Instruct-5k | okunamadı | **Senin yöntemine en yakın görünen** |

## 2.2 Türkçe çalışmalar (hepsi ◐)
- [Yapıcıoğlu, Dokur, Ölmez 2021 (İTÜ)](https://research.itu.edu.tr/en/publications/voice-command-recognition-for-drone-control-by-deep-neural-networ/): Türkçe yön komutları, spektrogram + derin ağ, gömülü sistem.
- [Sofuoğlu 2017 tezi (YÖK)](https://tez.yok.gov.tr/UlusalTezMerkezi/tezDetay.jsp?id=t5FGhl4l6azOqLnLi_kHPA): ayrık Türkçe komutlarla Bebop drone.
- [Bilkent 2025 "Talk2Fly" proje kitapçığı](http://ee.bilkent.edu.tr/fuar/2025/group_a5/a5_booklet.pdf): Türkçe ses, Whisper + Gemma 2 + MAVSDK. Hakemli değil ama **"ilk Türkçe LLM drone sistemi" diyemezsin.**
- [Büyük 2023, Türkçe niyet ve yuva doldurma](https://journals.tubitak.gov.tr/elektrik/vol31/iss5/7/): Türkçe ATIS, niyet %96,5, yuva F1 %91,6.

## 2.3 LLM ile drone / robot (arka plan)
- [TypeFly](https://arxiv.org/abs/2312.14950) ◐: LLM'in drone için kısa bir ara dil üretmesi; gecikme azaltımı.
- [MCP tabanlı drone komuta arayüzü](https://arxiv.org/abs/2601.15486) ◐: LLM "güvenilmez komutan" sayılır, sunucu her komutu doğrular.
- [SkySim](https://arxiv.org/abs/2602.01226) ◐: ROS 2 / Gazebo'da sürü için doğal dil kontrolü.

## 2.4 Güvenlik ve "anlamadım" diyebilme
- [RoboGuard](https://arxiv.org/abs/2503.07885) ◐: LLM planlarını zamansal mantık kurallarıyla denetler.
- [KnowNo](https://arxiv.org/abs/2307.01928) ◐: conformal prediction ile belirsizse insana sorma.
- [RoboAbstention](https://arxiv.org/abs/2605.20544) ◐: robot modellerinin yapılamayacak komutu reddetmekte zayıf olduğunu ölçüyor.

## 2.5 ASR hatasına dayanıklılık
- [Whisper çıktısıyla yuva doldurma fine-tune'u](https://arxiv.org/abs/2311.07418) ◐: gürültülü transkriptle eğitim fayda sağlıyor. Senin `stt_gurultusu.py` yaklaşımının akrabası.

## 2.6 Temel kaynaklar (bu taramada ayrıca açmadım)
Transformer `arXiv:1706.03762` · LoRA `2106.09685` · QLoRA `2305.14314` · Whisper `2212.04356` · Qwen3 `2505.09388` · SayCan `2204.01691` · Code as Policies `2209.07753` · CLINC150 kapsam dışı niyet `1909.02027` · MASSIVE (Türkçe dahil) `2204.08582`

## 2.7 Bunlardan çıkan sonuç
- "Ses → LLM → JSON → drone" mimarisi **yeni değil**.
- "Küçük model + LoRA ile İHA komutu" da **yeni değil** görünüyor.
- Taramamda **bulamadığım** şeyler: gerçek konuşmacılardan Türkçe doğal dil drone komut veri seti; küçük modelde yanlış yürütmeyi katman katman ölçen bir çalışma. Bu "yok" demek değildir; Google Scholar, IEEE Xplore ve DergiPark'ta ayrıca tara.

---

# 3. Projenin eksikleri

## 3.1 Güçlü yanlar (makaleye girecek)
- Fine-tune'lu 0.6B, hazır 1.7B'yi geçiyor ve ~3 kat hızlı (CPU).
- Sentetik testte yanlış kabul %60,4 → %0.
- Uçtan uca (sentetik ses) komut doğruluğu %78,5 → %86,6.
- Tamamen çevrimdışı çalışabiliyor; PX4 SITL'de uçtan uca çalışıyor.
- Şablon bazında bölme, acil durdurma yolu, güvenlik sınırları.

## 3.2 Kritik eksikler (bunlar olmadan makale reddedilir)

**E1. Gerçek ses yok.** Depoda hiç WAV yok; tüm ses ölçümleri TTS (Piper). En büyük eksik bu.

**E2. "Elle yazılmış" test seti artık bağımsız değil.** Hata analizine bakılıp ikinci tur şablon eklendi; model ve quantization seçimi de bu sonuçlara göre yapıldı. Test cümleleri eğitime girmese de set geliştirme için kullanılmış oldu. Çözüm: başka kişilerin yazdığı, hiç bakılmamış yeni bir test seti.

**E3. Örnek sayısı küçük.** %95 güven düzeyinde:

| Söylenen | Gerçekte söyleyebileceğin |
|---|---|
| 107 cümlede %99,1 | %94,9 – %99,8 arası |
| 791 sentetikte %94,3 | %92,5 – %95,7 arası |
| 12 negatifte yanlış kabul %0 | %22'ye kadar olabilir |
| 96 negatifte yanlış kabul %0 | %3'e kadar olabilir |

**E4. Çalışma anında değer doğrulaması yok.** `finetune/data_gen/kontrol.py` eğitim verisinde "sayı cümlede geçiyor mu" diye bakıyor, ama `komut_cozucu.py` bu kontrolü LLM çıktısına **uygulamıyor**. "bes m yuksel" → 100 m yalnızca 50 m tavanı sayesinde durdu; tavan içinde bir sayı uydursaydı drone uçardı.

**E5. Normalizasyon Türkçe karaktersiz yazıma dayanıksız.** "beş metre" → "5 m", ama "bes metre" → "bes m".

**E6. Karşılaştırma zayıf.** LLM olmayan bir temel yöntem (BERTurk niyet+yuva modeli) yok. Hakem "bu iş için neden LLM?" diye soracaktır. Tek eğitim tohumu var; ablasyon yok.

## 3.3 Mühendislik eksikleri
- **Gecikme ölçümü boş:** executor `/latency/olcum` yayınlamıyor. Uçtan uca gecikme tablosu bu yüzden çıkarılamaz.
- **Sahte simülasyonlar eski**, mevcut executor ile çalışmıyor; otomatik görev başarısı ölçülemiyor.
- **Fine-tune'lu GGUF depoda yok;** tekrar üretilebilirlik için Hugging Face'e yükle.
- **İki ayrı parser** (`command_parser` ve `llm/05_parser_node.py`): makalede hangisinin ölçüldüğü net olmalı.
- **Gerçek uçuş yok**, yalnız SITL.
- **Faz 5 ölçümü farklı arka uçla** (şema kısıtsız); Faz 4 ile yan yana konamaz.
- `yere_git` tam eşleşme %73,4.

---

# 4. Yenilik ve eklenecekler

## 4.1 Önerilen ana fikir
> **Çevrimdışı küçük dil modeliyle Türkçe sesli İHA komutlarında yanlış yürütmenin azaltılması: katmanlı doğrulama ve gerçek konuşma değerlendirmesi**

Araştırma soruları:
1. CPU'da çalışan 0.6B bir model Türkçe sesli komutları ne kadar doğru ve güvenli yürütür?
2. Her güvenlik katmanı yanlış yürütmeyi ne kadar azaltır, bedeli kaç yanlış ret?
3. Sentetik sesle ölçülen başarı gerçek konuşmacıda ne kadar düşer?

## 4.2 Katkı 1: Türkçe sesli drone komutu veri seti (en değerlisi)
- En az 15–20 konuşmacı (farklı cinsiyet, yaş, ağız), kişi başı ~100 sözlük.
- Üç koşul: sessiz, rüzgâr, pervane gürültüsü.
- İki tür söyleyiş: okunan cümle ve **doğaçlama** (kişiye haritada görev gösterip "drone'a söyle" de).
- Komut olmayan konuşmalar bol olsun (en az %25).
- Konuşmacı bazında böl: testteki kişi eğitimde olmasın.
- Etik: yazılı onam, anonimleştirme; üniversitenin etik kurul şartını **kayda başlamadan** sor.
- `kayit_al` ve `stt_karsilastir` hazır olduğu için altyapı büyük ölçüde var.

## 4.3 Katkı 2: Katmanlı doğrulama ve ablasyon (en hızlı yapılacak)

```
ASR → [K1 uydurma filtresi] → [K2 hızlı yol] → LLM → [K3 JSON şeması]
    → [K4 değer doğrulama: YENİ] → [K5 güven / "anlamadım": YENİ]
    → [K6 kritik komutta sesli onay: YENİ] → [K7 fiziksel sınırlar] → drone
```

- **K4:** LLM çıktısındaki her sayı, yön ve yer adı girdi cümlesinde karşılığını bulmalı; yoksa reddet. `kontrol.py`'deki mantık buraya taşınabilir. Küçük iş, etkisi büyük olabilir (ölçülmeli). Yazıyla sayı ve "derece söylenmezse 90" gibi varsayılanlar istisna olarak ele alınmalı.
- **K5:** LLM token olasılıklarından ve Whisper güveninden bir güven skoru; eşik altıysa sor. İleri hâli: conformal prediction (KnowNo benzeri), "yanlış yürütme < %X" şeklinde istatistiksel hedef.
- **K6:** "100 metre yükselmemi mi istiyorsun?" Büyük hareket ya da düşük güvende.

Ablasyon tablosu (her satırda bir katman kapalı): tam eşleşme, yanlış yürütme, yanlış ret, gecikme.

## 4.4 Katkı 3: Türkçeye özgü dayanıklılık
- Hata sınıflandırması: ek kesme, yazıyla sayı, I/İ, Türkçe karakter kaybı, Whisper'ın emri geçmiş zamana çevirmesi ("yüksel" → "yükseldi").
- Ablasyon: STT gürültülü eğitim var / yok; Whisper sözlük istemi var / yok (elinde sentetik sonuç hazır: %65,7 → %93,1); normalizasyon var / yok.

## 4.5 Gerekli karşılaştırmalar

| Yöntem | Neden |
|---|---|
| Yalnız kural (regex hızlı yol) | alt sınır (mevcut: %58) |
| BERTurk niyet+yuva | "LLM gerekli mi?" sorusu |
| Qwen3 0.6B / 1.7B few-shot | mevcut |
| Qwen3 0.6B LoRA | senin yöntemin |
| FunctionGemma 270M ya da başka küçük model LoRA | model seçimi gerekçesi |
| Büyük bulut LLM | üst sınır (isteğe bağlı) |
| Whisper base / small / small fine-tune | darboğazın nerede olduğu |

Her eğitimi 3 farklı tohumla yap; ortalama ± sapma ve güven aralığı ver.

## 4.6 Daha iddialı uzantılar (ikinci makaleye)
- Sesten doğrudan niyet (uçtan uca) ile kademeli sistemi Türkçede karşılaştırmak.
- Diyalog ve bağlam: "biraz daha git", "geri al".
- Kamera + VLM: "kırmızı arabaya yaklaş".
- Jetson / Raspberry Pi üzerinde güç ve gecikme ölçümü.
- Gerçek drone'la kontrollü uçuş (izin, SHGM kuralları, güvenlik pilotu şart).

---

# 5. Makale planı

## 5.1 İskelet
1. Giriş: sorun, neden çevrimdışı ve Türkçe, katkılar
2. İlgili çalışmalar (2. bölümdeki dört grup + fark tablosu)
3. Sistem: mimari ve güvenlik katmanları
4. Veri: sentetik üretim + gerçek kayıtlar
5. Deneyler: karşılaştırma, ablasyon, gürültü, gecikme, SITL görev başarısı
6. Tartışma: hata analizi, sınırlar
7. Sonuç

## 5.2 İş sırası (tahmini)

| Sıra | İş | Süre |
|---|---|---|
| 1 | K4 değer doğrulama + Türkçe karaktersiz normalizasyon + testler | 2–3 gün |
| 2 | Gecikme yayınını ve görev başarısı ölçen test düzeneğini onar | 1 hafta |
| 3 | Etik / onam, kayıt protokolü, pilot (3 kişi) | 1–3 hafta |
| 4 | Asıl kayıtlar ve etiketleme | 3–4 hafta |
| 5 | BERTurk ve diğer temel yöntemler, 3 tohum | 2 hafta |
| 6 | Ablasyon, K5/K6 | 2 hafta |
| 7 | Yazım | 3–4 hafta |

## 5.3 Nereye gönderilir
- **İlk adım için:** SİU, ASYU, UBMK (ulusal IEEE konferansları), TOK.
- **Veri seti ve ablasyon tamamsa:** ICUAS; *Drones* (MDPI), *Turkish Journal of Electrical Engineering and Computer Sciences*, *Journal of Intelligent & Robotic Systems*.
- Son tarihleri ve kapsamı kendin kontrol et; bu taramada bakmadım. Danışmanınla konuş.

## 5.4 Yazma
- "İlk" iddiasından kaçın; "bildiğimiz kadarıyla gerçek konuşmacılı Türkçe değerlendirme sunan" gibi sınırlı ve taramayla destekli yaz.
- Sentetik ve gerçek sonuçları ayrı tablolarda ver.
- Kod, veri ve modeli yayımla.
