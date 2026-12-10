# Sıfırdan Deep Learning ve NLP: kendi projen üzerinden

Bu ders klasik ML bildiğini varsayar (regresyon, sınıflandırma, kayıp, overfitting, train/test). Gerisini sıfırdan kurar. Her bölüm bir öncekine dayanır, sırayla oku.

> Takip edeceğimiz tek cümle: **"yirmi metre yüksel"**. Amaç bunun drone'u 20 metre yukarı çıkarması. Dersin sonunda yoldaki her adımı anlayacaksın.

# 1. Sinir ağı

## 1.1 Bildiğin yerden başla
Lojistik regresyon:

```
y = sigmoid(w1·x1 + w2·x2 + b)
```

Girdileri ağırlıkla çarpar, toplar, 0-1 arasına sıkıştırır. Buna **tek nöron** denir. Sınırı düz bir çizgidir; düz çizgiyle ayrılamayan veride (XOR gibi) başarısız olur.

## 1.2 Nöronları dizmek

```
girdi          gizli katman           çıktı
 x1  ──┐      ┌── h1 ──┐
       ├──────┼── h2 ──┼──────────── y
 x2  ──┘      └── h3 ──┘

h = f(W1·x + b1)
y = g(W2·h + b2)
```

`f` doğrusal olmayan bir fonksiyondur (ReLU: negatifse 0, değilse aynen). Bu olmasa üst üste iki doğrusal katman yine tek doğrusal model olurdu. **Derin** öğrenme = çok katman.

## 1.3 Fark nerede
- Klasik ML: özellikleri **sen** tasarlarsın ("cümlede 'metre' var mı?").
- Derin öğrenme: ilk katmanlar özellikleri **kendisi öğrenir**, son katman karar verir.

## 1.4 Eğitim
1. İleri geçiş: tahmin üret.
2. Kaybı hesapla.
3. **Backpropagation:** zincir kuralıyla her ağırlığın kayba etkisini (gradyan) sondan başa hesapla.
4. Güncelle: `w = w - öğrenme_hızı · gradyan`.

Veriyi küçük gruplar (**batch**) hâlinde verirsin. Tüm verinin bir turu bir **epoch**.

## 1.5 Softmax ve çapraz entropi
Çok sınıflı çıktıda ağ her sınıfa bir skor verir. **Softmax** skorları olasılığa çevirir.

| Sınıf | Skor | Olasılık |
|---|---|---|
| yüksel | 2.0 | 0.66 |
| alçal | 1.0 | 0.24 |
| dur | 0.1 | 0.10 |

Kayıp = `-ln(doğru sınıfın olasılığı)`. Doğrusu "yüksel" ise `-ln(0.66) = 0.42`. Doğrusu "dur" olsaydı `-ln(0.10) = 2.30`: model yanlış yerden emin, ceza büyük.

# 2. Metni sayıya çevirmek

## 2.1 İlk yöntem ve sorunu
**Bag of words:** her kelimeden kaç tane var diye say. Sıra kaybolur: "önce yüksel sonra dön" ile "önce dön sonra yüksel" aynı vektör olur. Drone için kabul edilemez.

## 2.2 Token
Metin parçalara bölünür. Her parçanın bir numarası vardır.

```
"yirmi metre yüksel"  →  ["yir", "mi", " metre", " yük", "sel"]   (temsili)
                      →  [ 812,   94,    3051,     677,    1203 ]
```

Neden kelime değil parça? Türkçede "hastaneye, hastaneden, hastanedeki..." sonsuz biçim var. Parçalarla hepsi kurulabilir.

## 2.3 Embedding
Numaralar anlam taşımaz (812 ile 813 benzer değildir). Her token için öğrenilen bir **vektör** tutulur. Senin modelinde 1024 sayılık. Bu bir tablo: 150 bin satır, 1024 sütun.

Eğitim sonunda benzer kullanılan tokenların vektörleri yakınlaşır. Yakınlık **kosinüs benzerliği** ile ölçülür.

```
"yüksel"  ● ● "tırman"          ● "eczane"
                                 ● "hastane"
```

# 3. Attention

## 3.1 Sorun
Embedding tablosu her tokena **tek** vektör verir. Ama anlam bağlama bağlıdır: "**20** derece dön" ve "**20** metre git". Aynı "20", farklı iş.

## 3.2 Fikir
Her token cümledeki diğerlerine bakar, ilgili olanlardan bilgi alır. Her tokenın üç vektörü vardır:

- **Query (Q):** ben ne arıyorum?
- **Key (K):** bende ne var, beni ne için bulursun?
- **Value (V):** bulursan sana ne vereceğim?

## 3.3 Elle hesap
"20" tokenı birim arıyor. Sorgusu `q = [0, 1]`.

| Token | Key | Skor = q·k | Softmax ağırlığı | Value [açı, mesafe] |
|---|---|---|---|---|
| dön | [1, 0] | 0 | 0.09 | [1, 0] |
| metre | [0, 2] | 2 | 0.67 | [0, 1] |
| git | [0, 1] | 1 | 0.24 | [0, 1] |

Çıktı = ağırlıklı ortalama:

```
0.09·[1,0] + 0.67·[0,1] + 0.24·[0,1] = [0.09, 0.91]
```

"20" artık "ben büyük olasılıkla bir **mesafeyim**" bilgisini taşıyor. Sayılar uydurma ama işlem gerçek. Gerçekte Q, K, V embedding'in öğrenilen matrislerle çarpımıdır ve skor `√d` ile bölünür:

```
Attention(Q, K, V) = softmax(Q·Kᵀ / √d) · V
```

**kNN benzetmesi:** benzerlik ölç, komşulardan ağırlıklı ortalama al. Farkı: neyin "benzer" sayılacağı öğrenilir.

## 3.4 Çok başlı attention
Aynı anda birçok bağımsız attention (senin modelinde 16 **baş**). Biri birimlere, biri yönlere, biri "sonra" gibi bağlaçlara bakmayı öğrenebilir.

# 4. Transformer
Bir blok:

```
girdi vektörleri
   │
   ├─► attention          (tokenlar birbirinden bilgi alır)
   │
   ├─► küçük sinir ağı    (her token bilgisini kendi içinde işler)
   │
çıktı vektörleri
```

Bloklar üst üste dizilir; senin modelinde 28 tane. Sıra bilgisi de ayrıca eklenir (**konum kodlaması**), yoksa "dön sonra git" ile "git sonra dön" karışır.

Eski yöntem **RNN** kelimeleri tek tek okur, uzun cümlede başı unuturdu. Transformer hepsine aynı anda bakar ve GPU'da paralel çalışır.

# 5. Dil modeli (LLM)

## 5.1 Tek görev
**Sıradaki tokenı tahmin et.** 150 bin sınıflı bir sınıflandırma (1.5'teki softmax). Üretirken model yalnızca soldaki tokenları görür (**causal mask**).

## 5.2 Üretim döngüsü

```
girdi: "20 m yüksel"
adım 1 → {
adım 2 → "adimlar"
adım 3 → :[{"komut":
adım 4 → "yuksel"
...     → ,"metre":20}]}
```

**Temperature** rastgelelik ayarı. Sende 0: her zaman en olası token. Drone'da yaratıcılık istemezsin.

## 5.3 Nasıl öğreniyor
1. **Ön eğitim:** devasa metin, görev "sıradaki token". Etiketlemeye gerek yok.
2. **Talimat eğitimi:** soru-cevap örnekleriyle yönerge izlemeyi öğrenir.
3. **Senin fine-tune'un:** drone cümlesi → JSON.

## 5.4 Halüsinasyon
Model "doğruyu" değil "olası olanı" üretir. "bes metre yuksel" (Türkçe karaktersiz) yazınca senin sistemin **100 metre** üretti. Makul görünen ama yanlış çıktı budur.

# 6. Modeli kendine uyarlamak

## 6.1 Prompt (eğitmeden)
Modele talimat ve örnekler yazarsın (**few-shot**). Ağırlıklar değişmez. Sende ~800 token'lık prompt vardı.

## 6.2 Fine-tuning
Eğitime kendi verinle devam edersin. Bir örnek:

```
girdi : 20 m yüksel
hedef : {"adimlar":[{"komut":"yuksel","metre":20}]}
```

Yaklaşık 4000 örnek, 2 epoch. Prompt ~30 token'a indi.

## 6.3 LoRA
Büyük ağırlık matrisi **dondurulur**, yanına iki küçük matris eklenir:

```
W' = W + (α/r) · B·A
```

1024×1024'lük bir matris 1.048.576 sayı. `r = 16` ile eklenen: 2 × 1024 × 16 = 32.768, yani yaklaşık %3. Bu yüzden CPU'da eğitebildin.

## 6.4 Quantization
600 milyon ağırlık × 4 bayt = 2,4 GB. 8 bitle (Q8) ≈ 0,6 GB. Biraz hassasiyet kaybı, daha az bellek.

## 6.5 Şema kısıtı
Üretim sırasında JSON şemasına uymayan tokenlar yasaklanır. Çıktı **biçim olarak** hep geçerlidir. **İçerik** yine yanlış olabilir: `"metre":100` geçerli JSON'dur.

# 7. Ses: Whisper

```
ses dalgası → spektrogram (zaman × frekans "resmi")
            → encoder (transformer: sesi anlar)
            → decoder (transformer: yazıyı token token üretir)
```

- **VAD:** konuşmanın başladığını ve bittiğini bulan küçük model.
- **WER:** kelime hata oranı.
- Whisper'ın hatası LLM'e taşınır: "sağa dön" → "Saadun" olursa LLM ne yapsın?

# 8. Senin sistemin, adım adım

| Adım | Ne olur | Öğrenen model mi? |
|---|---|---|
| 1. VAD | konuşma bitti | evet (Silero) |
| 2. Whisper | "yirmi metre yüksel" | evet |
| 3. normalize | "20 m yüksel" | hayır, kural |
| 4. acil kelime | "dur" var mı? | hayır, kural |
| 5. hızlı yol | basit kalıpsa komut burada çıkar | hayır, regex |
| 6. LLM | kalıba uymuyorsa JSON üretir | evet (Qwen3) |
| 7. güvenlik | tavan 50 m, geofence 300 m | hayır, kural |
| 8. PX4 | drone uçar | hayır, kontrolcü |

NLP dilinde 6. adımın adı: **niyet tespiti** (komut: yuksel) + **yuva doldurma** (metre: 20).

# 9. Sonucu ölçmek

| Ölçüt | Soru |
|---|---|
| Tam eşleşme | komut ve tüm parametreler doğru mu? |
| Yanlış kabul | komut olmayan cümleye komut üretti mi? |
| Yanlış yürütme | drone söylenenden farklı bir şey yaptı mı? |
| Gecikme | ne kadar sürdü? |

**Güven aralığı:** 12 negatif cümlede 0 hata, "hiç hata yapmaz" demek değildir. Yazı-tura 3 kez tura gelince "hep tura gelir" diyemeyeceğin gibi. 12 örnekle gerçek hata oranı %22'ye kadar olabilir.

# 10. Şimdi makaleye bağla
- **Mevcut mimari tek başına yeni değil**, benzeri yayımlanmış.
- **Eksik 1:** gerçek insan sesi yok.
- **Eksik 2:** test sonuçlarına bakılarak model geliştirildi; yeni bir test seti gerekiyor.
- **Eksik 3:** LLM'in ürettiği sayı cümlede var mı diye bakılmıyor.
- **Katkın:** gerçek Türkçe ses verisi + güvenlik katmanları + her katmanın etkisini ölçen deney (**ablasyon**: bir parçayı kapat, sonucun ne kadar bozulduğuna bak).

Ayrıntı: `Makale_Rehberi.pdf`, 3. ve 4. bölüm.

<div style="break-before:page"></div>

# 11. Kendini sına
Önce cevapla, sonra bir sonraki sayfaya bak.

1. Katmanlar arasında doğrusal olmayan fonksiyon olmasa ne olurdu?
2. Bag of words drone komutunda neden yetmez?
3. Attention'da Q, K, V ne işe yarar?
4. LLM'in her adımda çözdüğü problem hangi tür ML problemi?
5. LoRA'da ne donar, ne eğitilir?
6. Şema kısıtı varken sistem nasıl hâlâ yanlış komut verebilir?

<div style="break-before:page"></div>

## Cevaplar
1. Tüm ağ tek bir doğrusal modele denk olurdu.
2. Sıra kaybolur; adımların sırası karışır.
3. Q ne aradığını, K neyin eşleşeceğini, V aktarılacak bilgiyi taşır.
4. Çok sınıflı sınıflandırma (sınıflar: tokenlar).
5. Asıl ağırlıklar donar, küçük A ve B matrisleri eğitilir.
6. Biçim doğru ama değer uydurma olabilir. Çözüm: değeri girdi cümlesiyle karşılaştırmak.
