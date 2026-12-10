# SI birim okumaları — tasarım

Issue [#69](https://github.com/erdemtuna/normalizer-tr/issues/69): `W`, `Hz`,
`J`, `N`, `K`, `A`, `Pa`, `s`, `h`, `m2` okunmuyor. Komşu kayıtlar:
[#84](https://github.com/erdemtuna/normalizer-tr/issues/84) (veri boyutu).
Ölçüm tabanı: `main` @ `8aef4da`, sürüm 0.9.0.

Bu belge davranış sözleşmesini ve ölçümleri verir. İş listesi
[uygulama planında](../plans/2026-12-10-si-units-plan.md). Sözleşmenin kalıcı
adresi `docs/normalization.md`; bu belge onun gerekçesidir.

## 1. Bugün (ölçüldü)

### 1.1 Issue tablosu

| Girdi | Bugün | Arıza |
|---|---|---|
| `Güç 60 W` | `Güç altmış W` | simge ham |
| `Frekans 50 Hz` | `Frekans elli Hz` | simge ham |
| `Akım 5 A` | `Akım beş A` | simge ham (Preserve: `Unsupported`) |
| `Basınç 5 Pa` | `Basınç beş Pa` | simge ham |
| `Enerji 5 J` | `Enerji beş je` | harf adı |
| `Kuvvet 10 N` | `Kuvvet on ne` | harf adı |
| `Sıcaklık 300 K` | `Sıcaklık üç yüz ke` | harf adı |
| `Süre 2 s` | `Süre iki s` | ham |
| `Süre 1 h` | `Süre bir h` | ham |
| `Alan 3 m2` | `Alan üç me iki` | harf harf |

Üç arıza biçimi var. Çünkü karar üç ayrı yerde veriliyor:

1. `UNITS` tablosunda yok → `label()` false. Kalan parça `literal` yoluna düşer.
   Tek büyük harf `letter_name` ile hecelenir (`je`, `ne`, `ke`). Çok harfli
   sembol ham kalır (`W`, `Hz`, `Pa`, `MB`).
2. `unsupported_label()` kapalı listesinde → token `Unsupported` ilan edilir.
   Liste: `Hz`, `kHz`, `MHz`, `GHz`, `mph`, `MB`, `A`, `W`.
3. Rakam içeren kuyruk (`m2`, `cm3`) tanımlayıcı sayılır → `ProtectedIdentifier`.

### 1.2 Tek harf matrisi (sayıdan sonra, A–Z)

| Okunan | Sonuç |
|---|---|
| `5 L`, `5 V` | birim: `beş litre`, `beş volt` |
| `5 A`, `5 G`, `5 M`, `5 W` | ham |
| kalan 19 harf | harf adı: `be be ce çe de e fe he ı je ke le me ne o ö pe kü re se şe te u ü ve çift ve iks ye ze` |

Tek harf için "birim mi, harf mi" kararı bugün **üç yerde** veriliyor:
`UNITS`, `unsupported_label`, `letter_name`. Tasarımın ilk işi bu üçlüyü tek
otoriteye indirmek.

### 1.3 Önek, üs, Yunan, veri boyutu

| Girdi | Bugün | Not |
|---|---|---|
| `3 kW` | `üç kilovat` | tabloda |
| `3 MW`, `3 GW`, `2 mV`, `2 kV`, `3 kPa` | ham | önek çarpımı yok |
| `3 kHz`, `3 MHz`, `3 GHz` | ham | kapalı listede |
| `3 mA`, `3 µF`, `3 nF`, `3 mH`, `3 µs`, `3 ns`, `3 µm`, `3 nm` | ham | çift harfli, harf okumasına da düşmüyor |
| `5 Ω`, `α` | ham | `symbol_name`'de yok |
| `3 m²`, `3 m³`, `3 cm²`, `3 km²` | `üç metrekare` vb. | tabloda |
| `3 mm²`, `3 dm³`, `3 km³` | `üç mm unikod u artı sıfır sıfır be iki` | **kod noktası okuması** |
| `3 m2`, `3 cm3`, `3 m2'lik` | `üç me iki`, `üç ce me üç`, `üç me iki kesme le i ke` | harf harf |
| `45 ms`, `45 ms'lik` | `kırk beş milisaniye`, `kırk beş milisaniyelik` | #65'ten |
| `2,4 MB.`, `3 KB`, `2 TB` | ham (#84) | `512 GB` → `beş yüz on iki gigabayt` |
| `3 m/s` | `üç metre saniye` | 0.7.0 sözleşmesi: yazı düzeni |
| `3 m/s²`, `5 N·m` | `üç metre eğik çizgi s unikod u artı …` | bileşik sahibi yok |

Ölçümden çıkan iki ek bulgu:

- **Bilinmeyen üs kod noktası olarak okunuyor.** `km³`, `mm²`, `m/s²`
  "unikod u artı sıfır sıfır be üç" diyor. Bu kapsam eksiği değil, ayrı hata.
  Tanınmayan üslü yüzey ham ya da `Unsupported` kalmalı.
- **`unit_prefix()` sıralamaya duyarlı.** `m` satırı `m²`'den önce geldiği
  için `m²` önek eşleşmesinde `m` + `²` diye ayrılabiliyor. Birincil yol bunu
  maskeliyor. Üs ailesi büyüyünce hata görünür olur.

## 2. Kaynaklar ve ad seçimi

### 2.1 TDK kuralı

[Kısaltmalar](https://tdk.gov.tr/icerik/yazim-kurallari/kisaltmalar/) sayfası,
birebir:

> "Küçük harflerle yapılan kısaltmalara getirilen eklerde kelimenin okunuşu
> esas alınır: *cm'yi, kg'dan, mm'den, kr.un*. Büyük harflerle yapılan
> kısaltmalara getirilen eklerde ise kısaltmanın son harfinin okunuşu esas
> alınır: *BDT'ye, TDK'den, THY'de, TRT'den, TL'nin*."

> "Sonunda nokta bulunan kısaltmalarla üs işaretli kısaltmalara gelen ekler
> kesmeyle ayrılmaz… *cm³e* (santimetreküpe), *m²ye* (metrekareye)."

Üç rejim:

| Kısaltma | Ek neye göre yazılır | Örnek |
|---|---|---|
| küçük harfli | konuşulan sözcük | `kg'dan`, `cm'yi` |
| büyük harfli | son harfin okunuşu | `A'lık`, `V'lik`, `TL'den` |
| üs işaretli | konuşulan birim, **kesmesiz** | `m²ye`, `cm³e` |

Depo bugün birinci rejimi uyguluyor. İkinci ve üçüncü rejimde TDK'nın istediği
yazımı **reddediyor** (bölüm 3.5).

### 2.2 TDK sözlük maddeleri

[Güncel Türkçe Sözlük](https://sozluk.gov.tr/) kaydı olan birimler:
`vat` · `jul` · **`nevton`** · `amper` · `volt` · `ohm` · `hertz` · `lüks` ·
`kandela` · `lümen` · `radyan` · `steradyan` · `metre` · `kilogram` · `saniye`.
Her biri `https://sozluk.gov.tr/gts?ara=<madde>` adresinde; örnek:
[nevton](https://sozluk.gov.tr/gts?ara=nevton), [vat](https://sozluk.gov.tr/gts?ara=vat).

Sözlükte **olmayan** adlar: `kelvin`, `coulomb`, `weber`, `henry`, `siemens`,
`mol`, `bekerel`, `gray`, `sievert`, `katal`, `paskal`
(`paskal` yalnız "güldürücü, soytarı" anlamlarıyla var).

### 2.3 Ad sırası

**TDK GTS → Unicode CLDR `tr`.**

- TDK Türkçe yazım otoritesi. Maddesi olan adda TDK kazanır.
- Maddesi olmayan adda CLDR kullanılır.

CLDR verisi: [tr.xml](https://github.com/unicode-org/cldr/blob/main/common/main/tr.xml)
ve [çözümlenmiş JSON](https://github.com/unicode-org/cldr-json/blob/main/cldr-json/cldr-units-full/main/tr/units.json).
`tr` için 234 uzun kayıt, 22 kategori, hepsi Türkçe `displayName`.
Anahtar şeması: [UTS #35 §Unit Identifiers](https://unicode.org/reports/tr35/tr35-info.html#Unit_Identifiers).

Bilinen tek çelişki: TDK `nevton`, CLDR `newton`. TDK kazanır.

### 2.4 Neden düz tablo

| Kaynak | Model | Neden uymuyor / uyuyor |
|---|---|---|
| [NeMo `unit.tsv`](https://github.com/NVIDIA/NeMo-text-processing/blob/main/nemo_text_processing/text_normalization/en/data/measure/unit.tsv) (134 satır) | düz sembol → okunuş | **Uyuyor.** Aynı yaklaşım |
| [NeMo `unit_alternatives.tsv`](https://github.com/NVIDIA/NeMo-text-processing/blob/main/nemo_text_processing/text_normalization/en/data/measure/unit_alternatives.tsv) (43 satır) | belirsiz sembol listesi | Tek deterministik okuma + alternatif fikri |
| [Sparrowhawk `measure.tsv`](https://github.com/google/sparrowhawk/blob/master/documentation/grammars/en_toy/classify/measure.tsv) (3 satır) | kapalı katalog | Google'ın açık örneği de listeyi üretmiyor |
| [pint `default_en.txt`](https://github.com/hgrecco/pint/blob/master/pint/default_en.txt) (275 tanım) | önek × gövde | `Lexeme` `&'static str`; çarpım `Cow` refaktörü demek |
| CLDR `tr` | 32 önek deseni | Yeni satır **yazma kuralı**; üretim motoru değil |

NeMo'nun iki davranışını almıyoruz: serbest küçük harfe indirme (`KM`) ve
sessiz yanlış okuma (`mA` → megaampere). Depo yanlış okumak yerine
`Unsupported` ilan ediyor.

## 3. Tasarım

### 3.1 Katman

Katman merdiveninin 2. basamağı: **sayısal malzeme** (`UNITS` + `Quantity`).
Birim her zaman bir sayıya bağlanıyor. Ek ve çekim hazır geliyor
(`60 W` → `altmış vat`, `60 W'lık` → `altmış vatlık`).
Yeni reader gerekmiyor; yapısal olarak yeni bir şey yok.

Prototipte doğrulandı (sonra geri alındı): `60 W` → `altmış vat`,
`60W` → `altmış vat`, `60w` → `Unsupported`, `3 m2` → `üç metrekare`,
`3 m2'lik` → `üç metrekarelik`, `5 Ω` → `beş ohm`.

### 3.2 Tek otorite

`UNITS` aile bloklarına ayrılır. Her satır `(sembol, Lexeme)`.

```
// SI base
// SI derived with special names
// SI prefixed forms written in practice
// area/volume exponents (superscript and ASCII twins)
// data size          <- #84
// common non-SI
```

- Ad TDK GTS → CLDR sırasından yazılır.
- Satır statik yazılır. `Lexeme` `&'static str` tutuyor.
- `unsupported_label()` içindeki birim literalleri bu bloklara taşınır.
  Listede yalnız döviz kodları ve `mph` kalır.
- `letter_name` değişmez. Sayı yoksa harf adı okunur
  (`K vitamini` → `ke vitamini`). Birim okumasının tetikleyicisi sayı
  bitişikliğidir.

Sonuç: tek harf için karar tek yerde verilir.

### 3.3 Üç karar sınıfı

| Sınıf | Kural | Örnek |
|---|---|---|
| Birim | sayıdan sonra, tam kasa eşleşmesi | `60 W` → `altmış vat` |
| Reddedilen | `unit_marker()` kasasız eşleşir → `Unsupported` | `60w`, `KW`, `60w'lık` |
| Harf | sayı yok ya da tabloda yok | `B planı` → `be planı` |

`unit_marker()` kasasız çalıştığı için yanlış kasa sessiz harf okumasına değil,
açık `Unsupported`'a düşer. Bu asimetri korunur ve `docs`'a yazılır.

### 3.4 Önek formu ayrı kapı ister

`quantities::read` bugün "sembol + boşluk + sayı" formunu da kabul ediyor
(`° 25` → `yirmi beş derece`). `A` tabloya girerse `A 5` de bu yola düşer ve
`beş amper` olur. Bugün `A 5` `Unsupported`. Aynı risk `W 5`, `K 5`, `N 5`.

Çözüm: `notation::prefix_label()`. Yalnız döviz ve `°`, `°C`, `°F` için true
döner. Tek harfli birimler yalnız sayı-sonra formunda okunur.

### 3.5 Yazılı ek: iki yazım da kabul

İki yazım alışkanlığı var:

- TDK'nın büyük harf kuralı: `5 A'lık`.
- Konuşma dilindeki refleks: `5 A'lik`.

Tek biçimi kabul etmek veri kaybı üretir. İkisi de kabul edilir. Okuma her
zaman birim adından üretilir: `beş amperlik`.

Mekanik: birim sembolünde yazılı ek dört uyum sınıfının herhangi biriyle
eşleşirse kabul edilir. Tanıma genişler, **çıktı değişmez**. Kapsam yalnız
birim (`lexicon::unit(base)`). Para, oran ve tarih sıkı kalır
(`25 TL'dan` `InvalidExpression`).

Üs işaretli sembolde ek kesmesiz de yazılır (`m²ye`, `cm³e`, `m²lik`). Bu
TDK'nın buyurduğu biçim. `label_with_suffix(text)` bu yüzeyi miktara katar.
Taban **tam eşleşmeli birim sembolü** olmalı. `metreye`, `soluk`, `sahne`
etkilenmez.

Ölçüm (prototip, `Preserve`):

| Yüzey | TDK | Bugün | Tasarım sonrası |
|---|---|---|---|
| `5 kg'dan` | uygun | `beş kilogramdan` | aynı |
| `5 kg'den` | aykırı | `InvalidExpression` | `beş kilogramdan` |
| `5 A'lık` | uygun | `InvalidExpression` | `beş amperlik` |
| `5 A'lik` | aykırı | `beş amperlik` | `beş amperlik` |
| `5 V'lik` | uygun | `InvalidExpression` | `beş voltluk` |
| `5 V'luk` | aykırı | `beş voltluk` | `beş voltluk` |
| `5 m²ye` | uygun | `Unsupported` | `beş metrekareye` |
| `5 m²lik` | uygun | `Unsupported` | `beş metrekarelik` |
| `5 cm³e` | uygun | `Unsupported` | `beş santimetreküpe` |
| `5 kg'likler` | — | `InvalidExpression` | aynı (ek zinciri) |
| `25 TL'dan` | — | `InvalidExpression` | aynı (para sıkı) |

Boşluklu yazım da var: `5 A lik bir akım` (Wikipedia "Elektrik akımı").
Etiketten sonraki belirteç tam olarak `lık/lik/luk/lük` ise miktara katılır
`beş amperlik bir akım`.

### 3.6 Üs ailesi

| Yazım | Okunuş |
|---|---|
| `mm²` `cm²` `dm²` `m²` `km²` | `milimetrekare` … `kilometrekare` |
| `mm³` `cm³` `dm³` `m³` `km³` | `milimetreküp` … `kilometreküp` |
| `m2` `cm2` `mm2` `dm2` `km2` | kare okunuşları |
| `m3` `cm3` `mm3` `dm3` `km3` | küp okunuşları |

Düz satırlar; sembol çarpımı yok. ASCII biçimi Türkçe metinde yaygın
(`120 m2 daire`). Tanınmayan üs (`m4`, `km⁴`) `Unsupported` kalır; kod noktası
hecelemesi kapanır.

`m2` yan etkisi ölçüldü: `Kod 1234 m2` bugün `bin iki yüz otuz dört
metrekare` oluyor; kimlik ipucu miktara yeniliyor. `Kod`/`numara` ipuçlu
yüzeyde ASCII üs kabul edilmez.

### 3.7 Yunan harfleri

- Birim olan: `Ω` (U+03A9) ve `Ω` (U+2126) → `ohm`. `UNITS`'e girer
  (sayıdan sonra) ve `symbol_name`'e girer (tek başına).
- Harf olan: `α β γ δ Δ ε θ λ μ π σ τ φ ω` → `alfa beta gama …`.
  Birim değil; katman 1 (`symbol_name`), ayrı issue.

`µ` (U+00B5) ve `μ` (U+03BC) ayrı satır yazılır.

### 3.8 Kollizyon

| Yüzey | Bugün | Tasarım sonrası | Not |
|---|---|---|---|
| `5 A sınıfı` | `Unsupported` | `beş amper sınıfı` | Kabul; sınır `docs`'a yazılır |
| `A 5` | `Unsupported` | `Unsupported` | 3.4 kapısı korur |
| `A vitamini`, `K vitamini` | harf adı | harf adı | sayı yok |
| `5 s`, `1 h` | ham | `beş saniye`, `bir saat` | küçük harf birim |
| `5 K kutusu` | `beş ke kutusu` | `beş kelvin kutusu` | — |
| `120 m2 daire` | harf harf | `yüz yirmi metrekare daire` | istenen |
| `Kod 1234 m2` | kimlik | kimlik | 3.6 koruması |

Kural: sayıdan sonra gelen tablo sembolü birim okunur. Sayı yoksa harf adı
okunur. Tek istisna 3.4.

## 4. Okuma tablosu

Ad sütunu TDK GTS → CLDR sırasından. TTS yanlış seslendirirse okunuş sütunu
ayrıca değişir; ad standardı bozulmaz.

### 4.1 SI base

`s` saniye · `m` metre · `kg` kilogram · `A` amper · `K` kelvin · `mol` mol ·
`cd` kandela

### 4.2 Türetilmiş (özel adlı)

`Hz` hertz · `N` nevton · `Pa` paskal · `J` jul · `W` vat · `C` coulomb ·
`V` volt · `Ω` ohm · `S` siemens · `F` farad · `H` henry · `T` tesla ·
`Wb` weber · `lm` lümen · `lx` lüks · `Bq` bekerel · `Gy` gray ·
`Sv` sievert · `kat` katal · `rad` radyan · `sr` steradyan

`°` derece · `°C` santigrat derece · `°F` fahrenhayt derece
(bugünkü `derece Santigrat` sırası değişir).

### 4.3 Önekli (yazıda geçen)

`kHz MHz GHz` kilo/mega/gigahertz · `kW MW GW mW` kilovat…milivat ·
`Wh kWh MWh` vat saat…megavat saat · `mV kV` · `mA µA` · `mF µF nF pF` ·
`mH µH` · `kΩ MΩ` · `hPa kPa MPa` · `kJ MJ kcal` · `nm µm mm cm dm km` ·
`ns µs ms` · `mg µg g` · `µL mL cl dl L hl`

Önek deseni CLDR'den: `kilo{0}`, `mega{0}`, `mikro{0}`.

### 4.4 Üs

Bölüm 3.6.

### 4.5 Veri boyutu (PR B, #84)

`B` bayt · `kB KB` kilobayt · `MB` megabayt · `GB` gigabayt · `TB PB EB` ·
`KiB MiB GiB TiB` kibi…tebibayt · `Kb Mb Gb Tb` kilobit…

`KB`/`Kb` tam kasa eşleşmesiyle ayrılır. `kb` `Unsupported` kalır.

### 4.6 Uyum sınıfları (ölçüldü)

| Sembol | Okunuş | Harmony | WordEnd |
|---|---|---|---|
| `W` | vat | BackFlat | Voiceless |
| `Hz` | hertz | FrontFlat | Voiced |
| `J` | jul | BackRound | Voiced |
| `N` | nevton | BackRound | Voiced |
| `K` | kelvin | FrontFlat | Voiced |
| `A` | amper | FrontFlat | Voiced |
| `Pa` | paskal | BackFlat | Voiced |
| `C` | coulomb | BackRound | Voiced |
| `Ω` | ohm | BackRound | Voiced |
| `S` | siemens | FrontFlat | Voiceless |
| `F` | farad | BackFlat | Voiced |
| `H` | henry | FrontFlat | Voiced |
| `T` | tesla | BackFlat | Vowel |
| `Wb` | weber | FrontFlat | Voiced |
| `lm` | lümen | FrontFlat | Voiced |
| `lx` | lüks | FrontRound | Voiceless |
| `Bq` | bekerel | FrontFlat | Voiced |
| `Gy` | gray | BackFlat | Voiced |
| `Sv` | sievert | FrontFlat | Voiceless |
| `kat` | katal | BackFlat | Voiced |
| `rad` | radyan | BackFlat | Voiced |
| `sr` | steradyan | BackFlat | Voiced |
| `mol` | mol | BackRound | Voiced |
| `cd` | kandela | BackFlat | Vowel |
| `s` | saniye | FrontFlat | Vowel |
| `h` | saat | FrontFlat | Voiceless |

Sınıf **kelimeden hesaplanır**, elle atanmaz:

- Son sesli `a/ı` → BackFlat, `e/i` → FrontFlat, `o/u` → BackRound,
  `ö/ü` → FrontRound.
- Son harf sesli → `Vowel`, sesli konson → `Voiced`, sessiz konson → `Voiceless`.

Hesap 55 satırda motora karşı doğrulandı. Elle atamada iki hata çıktı:
`amper` (BackFlat → FrontFlat) ve `lümen` (FrontRound → FrontFlat). Plan,
bu hatayı yakalayan kalıcı testi de içeriyor.

Çok sözcüklü okunuşta (`kWh` → `kilovat saat`) ek yalnız son sözcüğe yazılır;
`5 kWh'lik` desteklenmez.

## 5. Issue cevapları ve kapsam

### 5.1 #69'un beş sorusu

1. **Hangi harfler birim?** Bölüm 4.1–4.2. `s` ve `h` küçük harf birim
   (büyük `S` siemens, `H` henry).
2. **Hangi okunuş?** TDK GTS → CLDR. `vat`, `jul`, `nevton`, `ohm`, `hertz`,
   `paskal`, `kelvin`, `amper`, `coulomb`, `siemens`, `farad`, `henry`,
   `tesla`, `weber`, `lümen`, `lüks`, `bekerel`, `gray`, `sievert`, `katal`,
   `radyan`, `steradyan`, `mol`, `kandela`, `saniye`, `metre`, `kilogram`.
3. **Eke izin var mı?** Evet. Tek `-lık` türetmesi ve ad çekimi. İki yazım
   kabul edilir (3.5).
4. **`m2` birim mi?** Evet: `metrekare`. `m3` → `metreküp`. `m²`/`m³` ile aynı
   okunuş.
5. **Yunan harfleri?** `Ω` evet. Diğerleri ayrı issue (`symbol_name`).

### 5.2 Kapsam: Wikipedia SI sayfası

| Sayfadaki içerik | CLDR `tr` | Kapsam |
|---|---|---|
| [7 base birimi](https://en.wikipedia.org/wiki/International_System_of_Units#SI_base_units) | 7/7 | PR A |
| [22 türetilmiş](https://en.wikipedia.org/wiki/International_System_of_Units#Derived_units) | 22/22 | PR A |
| [24+8 önek](https://en.wikipedia.org/wiki/International_System_of_Units#Prefixes) | 32/32 desen | PR A (yazıda geçen ~40 biçim) |
| [Kabul edilen SI-dışı](https://en.wikipedia.org/wiki/International_System_of_Units#Non-SI_units_accepted_for_use_with_the_SI) | 22/22 | PR E (opsiyonel) |
| `neper`, `bel`, `desibel` | yok | kapsam dışı |
| [Keyfî bileşikler](https://en.wikipedia.org/wiki/International_System_of_Units#Coherent_derived_units) | örnek + `perUnitPattern` | PR D |
| [Tanımlayıcı sabitler](https://en.wikipedia.org/wiki/International_System_of_Units#SI_defining_constants) | yok | kapsam dışı (birim değil) |

Birim envanteri tam kapsanıyor. Kapsanmayan kısım sayfanın fizik bölümü.

## 6. Kapsam dışı ve koruma

Kapsam dışı: bilimsel gösterim, birim üsleri (`m⁴`, `s⁻¹`), keyfî bileşikler
(PR D), serbest kasa katlama, NFKC, SI-dışı birimler (PR E), Yunan harf adları
(PR C), tanımlayıcı sabitler, `Amper'lik` gibi ortak ada kesme işareti.

Koruma kuralları (fikstürle sabitlenir):

- `A 5` önek formu okunmaz.
- `60w`, `KW`, `Mhz` `Unsupported` kalır.
- Tanınmayan üs kod noktası olarak okunmaz.
- `Kod 1234 m2` kimlik sahipliğini korur.
- `K vitamini`, `B planı` harf adı kalır.
- `25 TL'dan` sıkı kalır.
