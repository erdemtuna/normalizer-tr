# Unicode kesir karakterleri — tasarım

Konu: issue #83. `¼ ½ ¾` ve arkadaşları bugün `unikod u artı ...` diye okunuyor
ve kesirden sonra gelen birim (`km`) okunmuyor.

## Neden

Bu çıktıyı TTS seslendiriyor; kod noktası okuması dinleyici için anlamsız. Kesir
karakterleri tarif, ölçü ve süre metinlerinde kopyala-yapıştır ile sık geliyor.

## Hedefler

- 19 precomposed kesir karakteri konuşma dilindeki değeriyle okunsun.
- Kesir bir birime, `%`'ye veya paraya bağlandığında miktar yolu çalışsın
  (`½ kilo` -> `yarım kilo`, `1½ saat` -> `bir buçuk saat`,
  `2 ¼ km` -> `iki tam çeyrek kilometre`).
- U+2044 tabanlı yazım biçimleri de okunsun: `¹⁄₂`, `3⁄7`, `⅟₇`.

## Kapsam dışı

- Kesir sözcüğünün ad çekimi: `¼'ü` -> `çeyreği`, `½'ü` -> `yarısı`. Bu iş
  sözcük morfolojisi (k -> ğ, yarım -> yarısı) gerektiriyor; onun yerine kesir
  ekiyle birlikte bölme biçiminde okunur (aşağıda "Kesir + ek").
- Para: `½ TL` bugünkü davranışında kalır (`Amount::parse` kesir kabul etmez,
  yoksa `sıfır kuruş` gibi yanlış çıktı riski var).
- Kesir bağlamı dışındaki üst/alt simge rakamlar (`x²`).
- Yüzde içinde kesir (`%½`).

## Yaklaşım

Katman: **numeric material** (skill merdiveninin 2. basamağı). Kesir karakteri
bir sembol değil bir *değer*dir; `Number`'a girdiği anda birim, ek, çeyreklik
ve miktar yolları bedava çalışır. Sembol tablosuna (`symbol_name`) eklemek
`1½ saat` -> `bir yarım saat` üretir ve `km` sorununu çözmez.

Değer okuması, `/` operatör okumasından ayrı tutulur:

| Yüzey | Okuma | Gerekçe |
|---|---|---|
| `½` | yarım | konuşmada tek baskın biçim |
| `1½`, `2½` | bir buçuk, iki buçuk | tam + yarım |
| `¼` | çeyrek | "çeyrek saat", "çeyrek kilo" baskın |
| `2 ¼` | iki tam çeyrek | tam sayı + kesir "tam" ile |
| `¾` | dörtte üç | düz yazıda baskın; "üç çeyrek" saat deyimi |
| `⅓ ⅔ ⅕ ⅖ ⅗ ⅘ ⅙ ⅚ ⅐ ⅑ ⅒ ⅛ ⅜ ⅝ ⅞` | payda locative + pay: `üçte iki`, `sekizde üç`, `onda bir` | tek genel kural |
| `↉` | üçte sıfır | kuralın doğal çıktısı |
| `3⁄7`, `¹⁄₂`, `⅟₇` | yedide üç, ikide bir, yedide bir | U+2044 kesir demek |
| `3/4` | üç bölü dört | mevcut sözleşme, değişmiyor |

Payda çekimi repoda var olan çekim altyapısıyla üretilir (`2026'da` ->
`altıda` ile aynı yol); yeni bir morfoloji tablosu yazılmaz.

## Kesir + ek

İki ayrı mekanizma, ikisi de mevcut sözleşmelerin devamı:

| Yüzey | Okuma | Dayandığı sözleşme |
|---|---|---|
| `¼'ü` | bir bölü dördü | kompakt bölme: ek böleni çeker (`3/4'ü` -> `üç bölü dördü`) |
| `½'si` | bir bölü ikisi | aynı yol; `iki` + iyelik `-si` geçerli (`%20'si` -> `yirmisi`) |
| `½'ü` | unresolved | `iki` + `-ü` geçerli bir ek değil (`ikiyi`/`ikisi` olur); bölme sözleşmesi de reddeder (`2/3'si`) |
| `nüfusun ¼'ü` | nüfusun bir bölü dördü | aynı |
| `1½'luk` | bir buçukluk | sayı + yapım eki, son sözcüğe eklenir (`%37,5'lik` -> `...beşlik`) |

Neden bölme biçimi: `¼'ü` -> `çeyreği` demek ad çekimi ister (k -> ğ), `½'ü` ->
`yarısı` düzensiz (m düşer). Harf çekimi öğretmek bu işin kapsamını ikiye
katlar. Bölme biçimi ise sayı çekim altyapısında zaten var.

Ödenen bedel, dokümana yazılacak bir istisna: aynı karakter eke göre farklı
okunur (`¼` -> `çeyrek`, `¼'ü` -> `bir bölü dördü`). Gerekçe: eki almış çıplak
kesir bir işlenen olarak davranıyor ve Türkçede o yüzeyin çekimlenebilir bir
sözcük karşılığı yok.

Sınır: `-luk/-lik` bugün yalnız yüzde yolunda var; `5'lik` -> `beş kesme lik`,
`1,5'luk` -> `bir virgül beş kesme luk`. Bu iş `1½'luk`'ı destekleyecekse
**sayı + `-luk` yüzeyi genel olarak açılmalı** (o zaman `5'lik` -> `beşlik`,
`1,5'luk` -> `bir virgül beşlik` de okunur). Sadece kesire özel açmak
`1,5'luk` ile tutarsız olur; kesire özel açmaktansa genel açmak daha az koddur.

## Bağımlılık: dallar ve PR'lar

Ölçüldü (fetch sonrası): `main` = `upstream/main` = `origin/main` = `55660d4`.
Kompakt bölme (`3/4` -> `üç bölü dört`, ek bölene aittir) **PR #70**'te
(`feat/compact-division`, açık, mergeable, taban `main`). PR #70'in bölen
okuması (`Numeric::parse("4'ü")` -> `dördü`) bu işin "kesir + ek" kısmının
tam olarak ihtiyaç duyduğu davranış.

Karar: bu iş `main`'den ayrı bir dalda yürür. Ek biçimi, #70'in kullandığı
`Composite`/`ComponentValue` ile ~25 satırda kendimiz kurarız; #70 önce
merge olursa aynı yardımcıya bağlanır. #70'e yığmak, merge olmamış iskelet
üstünde rebase maliyeti getirir.

#70 ile bilinçli fark: #70 karışık bölmeyi (`1 1/2`, `5 3/4`) okumaz; bu iş
karışık kesiri (`2 ¼`) okur, çünkü kesir karakteri değerdir.

PR #78 (`feat/identifier-digit-runs`) bu plana yaramaz: dokunduğu yerler
(`readers/identifiers/*`, `boundaries.rs`, `lexicon.rs`, `verbalize.rs`) bu
işin yüzeylerinden ayrı. Yalnız iki fixture indeks dosyası
(`tests/fixtures/policy-contract.json`, `tests/support/policy_contract.rs`)
üç işte de değişiyor; sıra ne olursa olsun tek satırlık append çakışması.


## Tutarlılık notları (dokümana yazılacak)

- `1,5` -> `bir virgül beş` **değişmiyor**; `1½` -> `bir buçuk`. Aynı büyüklüğün
  iki okuması bilinçli: yazılı ondalık rakam rakam, kesir karakteri değer olarak.
- `¾` -> `dörtte üç` ama `3/4` -> `üç bölü dört`: kesir karakteri değer, `/`
  operatör.
- `2 ¼ km` miktar olarak okunur, `3/4 kg` okunmaz (mevcut sözleşme). Çelişki
  değil, aynı ayrımın sonucu: operatör + etiket belirsizdir.

## Dokunulacak yerler

1. `src/notation/fractions.rs` (yeni, küçük): yüzey ayrıştırma. Precomposed
   tablo (19), `rakam U+2044 rakam`, `⅟ + alt simge rakam`; üst/alt simge rakam
   tabloları. Çıktı: kesir değeri + tüketilen uzunluk.
2. `src/numerals.rs`: `Number`'a `vulgar: Option<Fraction>`; `Number::parse`
   `[tam][boşluk]?<kesir yüzeyi>` kabul eder; `numerals::number` okumayı üretir
   (`tam` ve `buçuk`/`çeyrek` istisnaları burada).
3. `src/classify/scan`: tam sayı token'ı + boşluk + yalnız kesir token'ı tek
   ifadeye birleşir (`2 ¼`). `½` sınır karakteri olmadığı için `1½` zaten tek
   token geliyor; bu doğrulanacak.
4. Sayı kapıları: `readers/quantities.rs`, `readers/numeric.rs`,
   `scan/signals.rs` (`number_fragment`) içindeki `is_ascii_digit`
   kontrolleri ortak bir `has_number` yardımcısına taşınır; yoksa bir yol yeni
   biçimi reddetmeye devam eder.
5. Kesir + ek: kesir yüzeyi ek aldığında okuma bölme biçimine döner (`bir bölü
   dördü`), yani bölme dalındaki bölen-eki çekimi yeniden kullanılır.
6. Sayı + `-luk/-lik` yüzeyi: son sözcüğe yapım eki (yüzde yolundaki mekanizma
   genelleştirilir). Bu madde `1½'luk`, `5'lik`, `1,5'luk` yüzeylerini birlikte
   açar.
7. Koruma: `Amount::parse` kesiri reddeder; `¼'ü` bozuk okuma üretmez.

## Bitti sayılması

- `docs/normalization.md`: okuma tablosu + üç tutarlılık notu.
- `CHANGELOG.md`: yeni okuma, kapsam dışı maddeler.
- `tests/unicode_fractions.rs`: issue tablosundaki beş satır + 19 karakterin
  tamamı + U+2044 biçimleri + ek biçimleri (`¼'ü`, `½'ü`, `1½'luk`) + para
  koruması.
- `tests/fixtures/policy-contract/`: yeni yüzeyler için fixture (derece/Fahrenheit
  işinin bıraktığı desen).

## Riskler

- Tek karakterden çok kelimeye kaynak eşlemesi: repoda zaten var (sembol, tarih
  segmentleri), yeni mekanizma gerekmiyor.
- Yeni okuma her politikada çözülmüş sayılır (division gibi); yeni belirsizlik
  üretilmez, `preserve` davranışı değişir.
