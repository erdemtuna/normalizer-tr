# SI birimleri — uygulama planı

Tasarım ve ölçümler:
[2026-12-10-si-units-design.md](../specs/2026-12-10-si-units-design.md).
Taban: `main` @ `8aef4da`, sürüm 0.9.0. Satır numaraları bu tabana göre.

## 1. Kararlar

| # | Karar |
|---|---|
| C1 | Ad kaynağı: **TDK GTS → CLDR `tr` `displayName`**. Transkripsiyon, uydurma yok. |
| C2 | `N` → `nevton` ([TDK maddesi](https://sozluk.gov.tr/gts?ara=nevton)). CLDR `newton` diyor; TDK kazanır. |
| C3 | `°C`/`°F` → `santigrat derece` / `fahrenhayt derece`. Bugünkü sıra değişir. Ayrı PR (A0) + migration notu. |
| C4 | `W` `J` `Ω` `lx` `Gy` `Sv` `C` `H` `Wb` → `vat` `jul` `ohm` `lüks` `gray` `sievert` `coulomb` `henry` `weber`. |
| C5 | `s`/`h` küçük harf birim. `S` siemens, `H` henry. |
| C6 | `5 A sınıfı` → `beş amper sınıfı`. Sınır `docs`'a yazılır. |
| C7 | Üs kapsamı: `mm cm dm m km` × `²/³` ve ASCII `2/3`. |
| C8 | Veri boyutu ayrı PR (B, #84). |
| C9 | `Kod`/`numara` ipuçlu yüzeyde ASCII üs reddedilir. |
| C10 | Birim sembolünde dört uyum sınıfı da kabul. `5 A'lık` ve `5 A'lik` → `beş amperlik`. Para/oran sıkı. |
| C11 | Kesmesiz bitişik ek: `5 m²ye` → `beş metrekareye`. TDK'nın üs kuralı. |
| C12 | Boşluklu ek: `5 A lik` → `beş amperlik`. Yalnız `lık/lik/luk/lük` belirteci. |

Her karar kapalı. Açık soru yok.

## 2. Kaynaklar

| Kaynak | Bağlantı | Ne verdi |
|---|---|---|
| TDK Kısaltmalar | https://tdk.gov.tr/icerik/yazim-kurallari/kisaltmalar/ | Ek yazımı kuralı (C10, C11) |
| TDK Kesme İşareti | https://tdk.gov.tr/icerik/yazim-kurallari/kesme-isareti/ | Ekin ayrılması |
| TDK GTS | [nevton](https://sozluk.gov.tr/gts?ara=nevton) · [vat](https://sozluk.gov.tr/gts?ara=vat) · [jul](https://sozluk.gov.tr/gts?ara=jul) · [ohm](https://sozluk.gov.tr/gts?ara=ohm) · [hertz](https://sozluk.gov.tr/gts?ara=hertz) · [lüks](https://sozluk.gov.tr/gts?ara=l%C3%BCks) · [kandela](https://sozluk.gov.tr/gts?ara=kandela) | Türkçe ad yazımı (C1, C2) |
| CLDR `tr.xml` | https://github.com/unicode-org/cldr/blob/main/common/main/tr.xml | 234 Türkçe ad, 32 önek deseni |
| CLDR JSON | https://github.com/unicode-org/cldr-json/blob/main/cldr-json/cldr-units-full/main/tr/units.json | Miras alanların çözümü |
| UTS #35 Units | https://unicode.org/reports/tr35/tr35-numbers.html#Unit_Elements | `displayName`/`unitPrefixPattern` semantiği |
| Issue #69 / #84 | [#69](https://github.com/erdemtuna/normalizer-tr/issues/69) · [#84](https://github.com/erdemtuna/normalizer-tr/issues/84) | Kapsam |
| Wikipedia SI | https://en.wikipedia.org/wiki/International_System_of_Units | Birim envanteri |
| NeMo `unit.tsv` | https://github.com/NVIDIA/NeMo-text-processing/blob/main/nemo_text_processing/text_normalization/en/data/measure/unit.tsv | Düz tablo modeli |
| Sparrowhawk | https://github.com/google/sparrowhawk/blob/master/documentation/grammars/en_toy/classify/measure.tsv | Kapalı katalog modeli |
| pint | https://github.com/hgrecco/pint/blob/master/pint/default_en.txt | Önek çarpımını reddetme gerekçesi |
| BIPM SI Brochure | https://www.bipm.org/en/publications/si-brochure | Normatif referans; **doğrudan okunmadı** |

Ölçümler deponun kendi probuyla alındı (`Preserve`/`Fallback`), tahmin
edilmedi.

## 3. PR sırası

| PR | Kapsam | Kapatır | Boyut |
|---|---|---|---|
| A0 | `°C`/`°F` sırası + migration notu | — | 2 kod, 25 test/doc satırı |
| A | SI base + türetilmiş + önekli + üs + `Ω` + `prefix_label` + ek kuralları | #69 | ~80 tablo satırı, ~150 fikstür |
| B | Veri boyutu/bit ailesi | #84 | 10 satır, ~16 fikstür |
| C | Yunan harf adları (`symbol_name`) | yeni issue | tablo + fikstür |
| D | Bileşik birimler (`m/s²`, `kg/m³`, `N·m`) + "bölü" kararı | yeni issue | reader |
| E | SI-dışı yaygın birimler | yeni issue | tablo |

A0 önce gider. A ile aynı dosyalarda çalışıyor; sıra karışırsa testleri iki kez
düzeltiriz.

## 4. PR A0 — `°C`/`°F`

### T1. Tablo satırları

`src/domain/lexicon.rs`:

```rust
(
    "°C",
    Lexeme::distinct(
        "santigrat derece",
        Word::new("derece", FrontFlat, Vowel),
        Word::new("derece", FrontFlat, Vowel),
    ),
),
(
    "°F",
    Lexeme::distinct(
        "fahrenhayt derece",
        Word::new("derece", FrontFlat, Vowel),
        Word::new("derece", FrontFlat, Vowel),
    ),
),
```

Ek artık `derece`'ye biner: `98,6 °F'tır` → `doksan sekiz virgül altı
fahrenhayt derecedir` (bugün `Fahrenhayttır`).

### T2. Değişen okumalar (14 dosya, 27 geçiş)

| Dosya | Geçiş |
|---|---|
| `src/domain/lexicon.rs` | 2 |
| `tests/classes.rs` | 6 |
| `tests/fixtures/policy-contract/temperature-units.json` | 4 |
| `tests/fixtures/policy-contract/{compound-boundaries,unresolved-outcomes,quantity-derived-tails,quantity-notation,source-context}.json` | 5 |
| `tests/fixtures/notation-examples.json` | 1 |
| `docs/normalization.md` | 3 |
| `docs/fallback.md` | 1 |
| `scripts/verification.py` | 1 |
| `scripts/rust/core_consumer.rs` | 1 |
| `CHANGELOG.md` | 1 (yalnız Unreleased) |

Yeni değerler: `beş santigrat derece`, `altmış sekiz fahrenhayt derece`,
`yirmi beş fahrenhayt derece`.

### T3. Migration notu

`CHANGELOG.md` → `Unreleased` → `Behavior changes`:

> `°C` and `°F` now read in the CLDR `tr` order: `5 °C` -> `beş santigrat
> derece` (was `beş derece Santigrat`). The copula lands on `derece`:
> `98,6 °F'tır` -> `doksan sekiz virgül altı fahrenhayt derecedir`. Source
> ranges, complete flag and issue categories are unchanged.

### T4. Doğrulama

```bash
cargo test --locked --all-features
python3 -m scripts.verification
```

## 5. PR A — SI kapsamı

Her task test-önce: fikstür satırı önce yazılır, `cargo test` kırmızı görülür,
sonra kod.

### T5. `prefix_label` kapısı

`src/notation/quantities.rs`:

```rust
/// Labels that may precede a spaced number (`° 25`, `$ 25`).
/// A unit letter reads only after its number, so `A 5` stays unresolved.
pub(crate) fn prefix_label(text: &str) -> bool {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    Currency::parse(base).is_some() || matches!(base, "°" | "°C" | "°F")
}
```

`src/classify/readers/quantities.rs:27`: `notation::label(source)` →
`notation::prefix_label(source)`. Başka çağrı yeri değişmez.

Gerekçe (ölçüldü): `A` tabloya girerken `A 5` `beş amper` oluyordu.
`letter-prefix-quantity-priority` fikstürü bunu sabitliyor.

### T6. SI satırları

`src/domain/lexicon.rs` `UNITS`, aile yorumlarıyla. `m`, `kg`, `g`, `mg`,
`µg`, `L`, `mL`, `dk`, `sn`, `sa`, `kW`, `kWh`, `GB` tabloda var:

```
// SI base
("s",  Lexeme::same("saniye",  FrontFlat, Vowel)),
("A",  Lexeme::same("amper",   FrontFlat, Voiced)),
("K",  Lexeme::same("kelvin",  FrontFlat, Voiced)),
("mol",Lexeme::same("mol",     BackRound, Voiced)),
("cd", Lexeme::same("kandela", BackFlat,  Vowel)),
// SI derived with special names
("Hz", Lexeme::same("hertz",   FrontFlat, Voiced)),
("N",  Lexeme::same("nevton",  BackRound, Voiced)),
("Pa", Lexeme::same("paskal",  BackFlat,  Voiced)),
("J",  Lexeme::same("jul",     BackRound, Voiced)),
("W",  Lexeme::same("vat",     BackFlat,  Voiceless)),
("C",  Lexeme::same("coulomb", BackRound, Voiced)),
("Ω",  Lexeme::same("ohm",     BackRound, Voiced)),
("S",  Lexeme::same("siemens", FrontFlat, Voiceless)),
("F",  Lexeme::same("farad",   BackFlat,  Voiced)),
("H",  Lexeme::same("henry",   FrontFlat, Voiced)),
("T",  Lexeme::same("tesla",   BackFlat,  Vowel)),
("Wb", Lexeme::same("weber",   FrontFlat, Voiced)),
("lm", Lexeme::same("lümen",   FrontFlat, Voiced)),
("lx", Lexeme::same("lüks",    FrontRound, Voiceless)),
("Bq", Lexeme::same("bekerel", FrontFlat, Voiced)),
("Gy", Lexeme::same("gray",    BackFlat,  Voiced)),
("Sv", Lexeme::same("sievert", FrontFlat, Voiceless)),
("kat",Lexeme::same("katal",   BackFlat,  Voiced)),
("rad",Lexeme::same("radyan",  BackFlat,  Voiced)),
("sr", Lexeme::same("steradyan", BackFlat, Voiced)),
```

Sınıflar kelimeden hesaplandı (tasarım §4.6). Elle atamada iki hata çıktı:
`amper` ve `lümen`.

### T6b. Uyum invariant testi

```rust
// src/morphology.rs — test için erişim
#[cfg(test)]
impl Word {
    pub(crate) fn declared(self) -> (Harmony, WordEnd) { (self.harmony, self.end) }
}
```

```rust
// src/domain/lexicon.rs — #[cfg(test)]
#[test]
fn every_unit_declares_harmony_from_its_spoken_word() {
    for (symbol, lexeme) in UNITS {
        let (harmony, end) = lexeme.source.declared();
        assert_eq!(harmony, expected_harmony(lexeme.output), "harmony `{symbol}`");
        assert_eq!(end, expected_end(lexeme.output), "end `{symbol}`");
    }
}
```

`expected_harmony` son sesliyi sınıfa eşler. `expected_end` son harfi
`Vowel`/`Voiced`/`Voiceless` sınıfına. Çok sözcüklü okunuşta son sözcük esas.

### T6c. Ek uyum toleransı (C10)

```rust
// src/morphology.rs
pub(crate) const fn harmony(self) -> Harmony { self.harmony }
pub(crate) const fn end(self) -> WordEnd { self.end }

// src/domain/quantities.rs
fn harmony_variants(word: Word) -> [Word; 5] {
    [word,
     Word::new(word.text, Harmony::BackFlat, word.end()),
     Word::new(word.text, Harmony::FrontFlat, word.end()),
     Word::new(word.text, Harmony::BackRound, word.end()),
     Word::new(word.text, Harmony::FrontRound, word.end())]
}
```

`select_tail` → `tail_for(source, suffix)`. `tolerant_harmony` alanı
`parse_with_suffix` içinde doldurulur:
`lexicon::unit(base).is_some() && Currency::parse(base).is_none()`.
`Ambiguous` sonucu ilk uyumda kesilir.

Kabul: `5 A'lık` ve `5 A'lik` → `beş amperlik`. `5 kg'den` →
`beş kilogramdan`. `2 sa'ta` → `iki saatte`.
Reddedilen: `5 kg'likler`, `25 TL'dan` → `InvalidExpression`.

`tests/general_coverage.rs` "atomic" listesinden üç satır çıkar
(`5 kg'den`, `2 sa'tan`, `2 sa'ta`). Üçü de artık doğru okunuyor.

### T7. Önekli biçimler (~40 satır)

Semboller: `kHz MHz GHz MW GW mW Wh MWh mV kV mA µA μA mF µF μF nF pF mH µH
kΩ MΩ hPa kPa MPa kJ MJ kcal nm µm μm dm ns µs μs cl dl hl µL μL`.

Adlar CLDR deseninden: `kilovat`, `megavat`, `milivat`, `kilovat saat`,
`milivolt`, `miliamper`, `mikrofarad`, `kilokalori`,
`nanometre`, `mikrometre`, `desimetre`, `nanosaniye`, `desilitre`,
`hektolitre`, `mikrolitre`.

`µ` (U+00B5) ve `μ` (U+03BC) ayrı satır.

### T8. Üs ailesi

`mm² dm² mm³ cm³ dm³ km³` (`m² cm² km² m³` var) + ASCII `m2 cm2 mm2 dm2 km2
m3 cm3 mm3 dm3 km3`. ASCII satırı kendi sembolüyle yazılır:
`("m2", Lexeme::same("metrekare", FrontFlat, Vowel))`.

Korumalar:
- Tanınmayan üs (`m4`) `Unsupported`; kod noktası hecelemesi kapanır.
- `Kod`/`numara` ipuçlu yüzeyde ASCII üs miktara katılmaz.

### T8b. Kesmesiz bitişik ek (C11)

`src/notation/quantities.rs` → `label_with_suffix(text) -> Option<(&str, &str)>`.
Belirteç tam eşleşmeli birim sembolüyle başlar. Kalan parça geçerli ek ise
miktara katılır.

Fikstür: `5 m²ye` → `beş metrekareye`, `5 cm³e` → `beş santimetreküpe`,
`5 m²lik` → `beş metrekarelik`. Değişmeyen: `5 soluk`, `5 sahne`.

### T8c. Boşluklu ek (C12)

Etiketten sonraki belirteç tam olarak `lık|lik|luk|lük` ise ek olarak verilir.
`5 A lik bir akım` → `beş amperlik bir akım`. Sınır: yalnız bu dört biçim,
yalnız birim etiketinden sonra, ek zinciri yok.

### T9. `Ω` sembol okuması

`src/notation/symbols.rs` `symbol_name`: `'Ω' | 'Ω' => "ohm"`
(U+03A9, U+2126). Tek başına `Ω` → `ohm`. Sayıdan sonra okuma T6'dan gelir.

### T10. `unsupported_label` küçültme

`Hz kHz MHz GHz A W` çıkar (`MB` PR B'de). Kalan: döviz kodları, `mph`.
`unit_marker()` kasasız eşleşmeye devam eder.

### T11. `unit_prefix` en uzun eşleşme

`src/domain/lexicon.rs`: düz `find_map` yerine en uzun sembol. Sebep: `m`
satırı `m²`'den önce geldiği için `m²` yüzeyi `m` + `²` diye ayrılabiliyor.

### T12. Dokümantasyon

#### T12a. `docs/normalization.md`

Sözleşmenin kalıcı adresi burası. Birim bölümü (bugün 145–183) yeniden
yazılır. İçerik, bu sırayla:

1. **Onaylı semboller.** Aile tabloları: SI base, türetilmiş, önekli, üs,
   veri boyutu (PR B'de eklenir), SI-dışı (PR E). Her satır sembol + okunuş.
2. **Kapı kuralı.** Birim yalnız sayıya bağlıyken okunur. Çıplak sembol
   okunmaz. Sayı yoksa tek büyük harf harf adı kalır (`K vitamini`).
3. **Kasa kuralı.** Tam eşleşme okunur; `60w`, `KW`, `Mhz` `Unsupported`.
   Serbest küçük harfe indirme yok.
4. **Ek kuralı.** Üç TDK rejimi (küçük harf → sözcük, büyük harf → son harf,
   üs işaretli → kesmesiz) ve tek cümlelik karar: *iki yazım da kabul edilir,
   okuma birim adından üretilir*. Örnekler: `5 A'lık`, `5 A'lik`, `5 m²ye`,
   `5 A lik`. Tek `-lık` türetmesi; `5 kg'likler` reddedilir. Para, oran ve
   tarih sıkı kalır (`25 TL'dan`).
5. **Bilinen sınır.** `5 A sınıfı` → `beş amper sınıfı`. `A 5` okunmaz.
   `Kod 1234 m2` kimlik olarak kalır.
6. **Neden böyle.** Tek paragraf + bağlantılar:
   - TDK kuralı: https://tdk.gov.tr/icerik/yazim-kurallari/kisaltmalar/
   - TDK sözlük maddeleri: https://sozluk.gov.tr/ (örnek `nevton`, `vat`)
   - Birim adları ve önek desenleri: Unicode CLDR `tr`
     (https://github.com/unicode-org/cldr/blob/main/common/main/tr.xml,
     şema: https://unicode.org/reports/tr35/tr35-info.html#Unit_Identifiers)
   - Kapsam modeli: NeMo düz tablosu
     (https://github.com/NVIDIA/NeMo-text-processing/blob/main/nemo_text_processing/text_normalization/en/data/measure/unit.tsv);
     önek çarpımı bilinçli olarak alınmadı (pint modeli).
   - Kaynak issue: https://github.com/erdemtuna/normalizer-tr/issues/69

Adlar TDK → CLDR sırasından. Tek çelişki `N`: `nevton` (TDK) seçildi,
CLDR `newton` diyor. Bu da tek satır olarak yazılır.

#### T12b. `CHANGELOG.md`

`## Unreleased` altına `### Behavior changes`. 0.9.0 kesildi; yeni bölüm boş
duruyor. Metin, ölçülebilir değişiklikleri sayar:

- `60 W` → `altmış vat`, `50 Hz` → `elli hertz`, `5 A` → `beş amper`,
  `10 N` → `on nevton`.
- `3 m2` → `üç metrekare`; `3 km³` kod noktası okuması yerine
  `üç kilometreküp`.
- İki yazım da okunur: `5 A'lık` ve `5 A'lik` → `beş amperlik`;
  `5 m²ye` → `beş metrekareye`.
- Değişmeyenler: `A 5`, `60w`, `K vitamini`, `25 TL'dan`, `5 m/s`.
- `°C`/`°F` sırası A0'da ayrı giriş.

### T13. Fikstür + katalog testi

`tests/fixtures/policy-contract/si-units.json` + indeks kaydı (~150 vaka):

- Her sembol için 1 okuma (`"unit": "<sembol>"` alanı taşır).
- ~30 ek vakası: `60 W'lık` → `altmış vatlık`; `60 W'lik` → `beş amperlik`
  eşdeğeri; `5 kg'likler` → `InvalidExpression`.
- ~10 kasa: `60w`, `KW`, `60w'lık` → `Unsupported`.
- ~10 kollizyon: `A 5`, `5 A sınıfı`, `A vitamini`, `K vitamini`,
  `Kod 1234 m2`, `120 m2 daire`, `1 h`, `5 s`.
- ~10 gerileme: `16 km³`, `5 km/sa`, `5 m/s`, `45 ms'lik`, `3 GB`.
- Ek yüzeyleri: `5 A'lık`, `5 A'lik`, `5 m²ye`, `5 m²'ye`, `5 A lik`.

```rust
#[cfg(test)]
mod catalog {
    use super::UNITS;

    #[test]
    fn every_unit_has_a_policy_contract_case() {
        let raw = include_str!("../../tests/fixtures/policy-contract/si-units.json");
        let cases: Vec<serde_json::Value> = serde_json::from_str(raw).unwrap();
        let covered: std::collections::BTreeSet<&str> = cases
            .iter()
            .filter_map(|case| case["unit"].as_str())
            .collect();
        for (symbol, _) in UNITS {
            assert!(covered.contains(symbol), "no fixture case for `{symbol}`");
        }
    }
}
```

`serde_json` `[dev-dependencies]`'te. Yeni bağımlılık yok.
`bindings/python/tests/test_policy_contract.py` aynı indeksi okur; Rust ve
Python tarafı aynı vakaları koşar. Ek iş çıkmaz.

### T14. Doğrulama

```bash
cargo fmt --all --check
cargo clippy --locked --workspace --all-targets --all-features -- -D warnings
cargo test --locked --all-features
cargo doc --locked --no-deps --all-features
python3 -m scripts.verification
```

Sonra `ocr review --from upstream/main --to HEAD --audience agent --format json
--model deepseek-flash --output /tmp/ocr-si.json`. Bulgular dosyadan doğrulanır.

## 6. PR B — #84

Tablo bloğu: `B kB KB MB GB TB PB EB`, `KiB MiB GiB TiB`, `Kb Mb Gb Tb`.
`MB` `unsupported_label`'dan çıkar.

Nokta sahipliği fikstürle sabitlenir: `2,4 MB.` → `iki virgül dört megabayt.`.
`512 GB`, `1,5 GB` gerileme vakası olarak kalır.

## 7. Riskler

| Risk | Koruma |
|---|---|
| `A` eklenince `A 5` bozulması | T5 kapısı |
| Yanlış `Harmony` | T6b invariant testi |
| `m2` kimliği ezmesi | T8 koruması + `Kod 1234 m2` vakası |
| Tanınmayan üs kodu | `unsupported_unit_surface` + vaka |
| `unit_prefix` yanlış bölme | T11 + `km³` vakası |
| Toleransın paraya sızması | `tolerant_harmony` yalnız birim; `25 TL'dan` vakası |
| Katalog büyüklüğü | ~110 satır doğrusal tarama; `latency_inventory` kırmızıya dönerse `static_index::build` hazır |
| A0 fikstür çakışması | A0 önce merge, A sonra rebase |

## 8. Kapsam dışı

Bilimsel gösterim, birim üsleri (`m⁴`, `s⁻¹`), keyfî bileşikler (PR D),
serbest kasa katlama, NFKC, SI-dışı birimler (PR E), Yunan harf adları (PR C),
tanımlayıcı sabitler.
