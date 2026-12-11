mod abbreviations;
mod pronunciations;
mod static_index;

use crate::morphology::{Harmony, Word, WordEnd};
use crate::{
    IssueCategory,
    morphology::{Inflection, NominalInflection, case_inflection},
    notation::split_suffix,
};

use Harmony::{BackFlat, BackRound, FrontFlat, FrontRound};
use WordEnd::{Possessive, SoftensP, Voiced, Voiceless, Vowel};

pub(crate) const MONTHS: [&str; 12] = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
    "Kasım", "Aralık",
];

pub(crate) fn month_name(month: u8) -> Option<&'static str> {
    month
        .checked_sub(1)
        .and_then(|index| MONTHS.get(usize::from(index)))
        .copied()
}

/// Turkish casing is confined to explicit contextual lookup keys, never source rewriting.
pub(crate) fn lookup_key(text: &str) -> String {
    text.chars()
        .flat_map(|ch| match ch {
            'I' => 'ı'.to_lowercase(),
            'İ' => 'i'.to_lowercase(),
            _ => ch.to_lowercase(),
        })
        .collect()
}

#[derive(Clone, Copy, Debug)]
pub(crate) struct Lexeme {
    pub(crate) output: &'static str,
    pub(crate) source: Word,
    pub(crate) target: Word,
}

impl Lexeme {
    const fn same(output: &'static str, harmony: Harmony, end: WordEnd) -> Self {
        let word = Word::new(output, harmony, end);
        Self {
            output,
            source: word,
            target: word,
        }
    }
    const fn distinct(output: &'static str, source: Word, target: Word) -> Self {
        Self {
            output,
            source,
            target,
        }
    }
}

const UNITS: &[(&str, Lexeme)] = &[
    // SI base units
    ("s", Lexeme::same("saniye", FrontFlat, Vowel)),
    ("m", Lexeme::same("metre", FrontFlat, Vowel)),
    ("kg", Lexeme::same("kilogram", BackFlat, Voiced)),
    ("A", Lexeme::same("amper", FrontFlat, Voiced)),
    ("K", Lexeme::same("kelvin", FrontFlat, Voiced)),
    ("mol", Lexeme::same("mol", BackRound, Voiced)),
    ("cd", Lexeme::same("kandela", BackFlat, Vowel)),
    // SI derived units with special names
    ("Hz", Lexeme::same("hertz", FrontFlat, Voiced)),
    ("N", Lexeme::same("nevton", BackRound, Voiced)),
    ("Pa", Lexeme::same("paskal", BackFlat, Voiced)),
    ("J", Lexeme::same("jul", BackRound, Voiced)),
    ("W", Lexeme::same("vat", BackFlat, Voiceless)),
    ("C", Lexeme::same("coulomb", BackRound, Voiced)),
    ("V", Lexeme::same("volt", BackRound, Voiceless)),
    ("Ω", Lexeme::same("ohm", BackRound, Voiced)),
    ("\u{2126}", Lexeme::same("ohm", BackRound, Voiced)),
    ("S", Lexeme::same("siemens", FrontFlat, Voiceless)),
    ("F", Lexeme::same("farad", BackFlat, Voiced)),
    ("H", Lexeme::same("henry", FrontFlat, Voiced)),
    ("T", Lexeme::same("tesla", BackFlat, Vowel)),
    ("Wb", Lexeme::same("weber", FrontFlat, Voiced)),
    ("lm", Lexeme::same("lümen", FrontFlat, Voiced)),
    ("lx", Lexeme::same("lüks", FrontRound, Voiceless)),
    ("Bq", Lexeme::same("bekerel", FrontFlat, Voiced)),
    ("Gy", Lexeme::same("gray", BackFlat, Voiced)),
    ("Sv", Lexeme::same("sievert", FrontFlat, Voiceless)),
    ("rad", Lexeme::same("radyan", BackFlat, Voiced)),
    ("sr", Lexeme::same("steradyan", BackFlat, Voiced)),
    // Prefixed mass and length
    ("g", Lexeme::same("gram", BackFlat, Voiced)),
    ("gr", Lexeme::same("gram", BackFlat, Voiced)),
    ("mg", Lexeme::same("miligram", BackFlat, Voiced)),
    ("µg", Lexeme::same("mikrogram", BackFlat, Voiced)),
    ("μg", Lexeme::same("mikrogram", BackFlat, Voiced)),
    ("km", Lexeme::same("kilometre", FrontFlat, Vowel)),
    ("cm", Lexeme::same("santimetre", FrontFlat, Vowel)),
    ("mm", Lexeme::same("milimetre", FrontFlat, Vowel)),
    ("dm", Lexeme::same("desimetre", FrontFlat, Vowel)),
    ("nm", Lexeme::same("nanometre", FrontFlat, Vowel)),
    ("µm", Lexeme::same("mikrometre", FrontFlat, Vowel)),
    ("μm", Lexeme::same("mikrometre", FrontFlat, Vowel)),
    // Prefixed volume
    ("L", Lexeme::same("litre", FrontFlat, Vowel)),
    ("lt", Lexeme::same("litre", FrontFlat, Vowel)),
    ("mL", Lexeme::same("mililitre", FrontFlat, Vowel)),
    ("ml", Lexeme::same("mililitre", FrontFlat, Vowel)),
    ("cl", Lexeme::same("santilitre", FrontFlat, Vowel)),
    ("dl", Lexeme::same("desilitre", FrontFlat, Vowel)),
    ("hl", Lexeme::same("hektolitre", FrontFlat, Vowel)),
    ("µL", Lexeme::same("mikrolitre", FrontFlat, Vowel)),
    ("μL", Lexeme::same("mikrolitre", FrontFlat, Vowel)),
    // Time
    ("dk", Lexeme::same("dakika", BackFlat, Vowel)),
    ("sn", Lexeme::same("saniye", FrontFlat, Vowel)),
    ("ms", Lexeme::same("milisaniye", FrontFlat, Vowel)),
    ("sa", Lexeme::same("saat", FrontFlat, Voiceless)),
    ("h", Lexeme::same("saat", FrontFlat, Voiceless)),
    ("ns", Lexeme::same("nanosaniye", FrontFlat, Vowel)),
    ("µs", Lexeme::same("mikrosaniye", FrontFlat, Vowel)),
    ("μs", Lexeme::same("mikrosaniye", FrontFlat, Vowel)),
    // Prefixed electrical and magnetic units
    ("kW", Lexeme::same("kilovat", BackFlat, Voiceless)),
    ("MW", Lexeme::same("megavat", BackFlat, Voiceless)),
    ("GW", Lexeme::same("gigavat", BackFlat, Voiceless)),
    ("mW", Lexeme::same("milivat", BackFlat, Voiceless)),
    ("mV", Lexeme::same("milivolt", BackRound, Voiceless)),
    ("kV", Lexeme::same("kilovolt", BackRound, Voiceless)),
    ("mA", Lexeme::same("miliamper", FrontFlat, Voiced)),
    ("µA", Lexeme::same("mikroamper", FrontFlat, Voiced)),
    ("μA", Lexeme::same("mikroamper", FrontFlat, Voiced)),
    ("mF", Lexeme::same("milifarad", BackFlat, Voiced)),
    ("µF", Lexeme::same("mikrofarad", BackFlat, Voiced)),
    ("μF", Lexeme::same("mikrofarad", BackFlat, Voiced)),
    ("nF", Lexeme::same("nanofarad", BackFlat, Voiced)),
    ("pF", Lexeme::same("pikofarad", BackFlat, Voiced)),
    ("mH", Lexeme::same("milihenry", FrontFlat, Voiced)),
    ("µH", Lexeme::same("mikrohenry", FrontFlat, Voiced)),
    ("μH", Lexeme::same("mikrohenry", FrontFlat, Voiced)),
    ("kΩ", Lexeme::same("kiloohm", BackRound, Voiced)),
    ("k\u{2126}", Lexeme::same("kiloohm", BackRound, Voiced)),
    ("MΩ", Lexeme::same("megaohm", BackRound, Voiced)),
    ("M\u{2126}", Lexeme::same("megaohm", BackRound, Voiced)),
    // Prefixed pressure and energy
    ("hPa", Lexeme::same("hektopaskal", BackFlat, Voiced)),
    ("kPa", Lexeme::same("kilopaskal", BackFlat, Voiced)),
    ("MPa", Lexeme::same("megapaskal", BackFlat, Voiced)),
    ("kJ", Lexeme::same("kilojul", BackRound, Voiced)),
    ("MJ", Lexeme::same("megajul", BackRound, Voiced)),
    ("kcal", Lexeme::same("kilokalori", FrontFlat, Vowel)),
    // Prefixed frequency and power over time
    ("kHz", Lexeme::same("kilohertz", FrontFlat, Voiced)),
    ("MHz", Lexeme::same("megahertz", FrontFlat, Voiced)),
    ("GHz", Lexeme::same("gigahertz", FrontFlat, Voiced)),
    (
        "Wh",
        Lexeme::distinct(
            "vat saat",
            Word::new("saat", FrontFlat, Voiceless),
            Word::new("saat", FrontFlat, Voiceless),
        ),
    ),
    (
        "kWh",
        Lexeme::distinct(
            "kilovat saat",
            Word::new("saat", FrontFlat, Voiceless),
            Word::new("saat", FrontFlat, Voiceless),
        ),
    ),
    (
        "MWh",
        Lexeme::distinct(
            "megavat saat",
            Word::new("saat", FrontFlat, Voiceless),
            Word::new("saat", FrontFlat, Voiceless),
        ),
    ),
    // Area and volume exponents, superscript and ASCII twins
    ("mm²", Lexeme::same("milimetrekare", FrontFlat, Vowel)),
    ("cm²", Lexeme::same("santimetrekare", FrontFlat, Vowel)),
    ("dm²", Lexeme::same("desimetrekare", FrontFlat, Vowel)),
    ("m²", Lexeme::same("metrekare", FrontFlat, Vowel)),
    ("km²", Lexeme::same("kilometrekare", FrontFlat, Vowel)),
    ("mm³", Lexeme::same("milimetreküp", FrontRound, SoftensP)),
    ("cm³", Lexeme::same("santimetreküp", FrontRound, SoftensP)),
    ("dm³", Lexeme::same("desimetreküp", FrontRound, SoftensP)),
    ("m³", Lexeme::same("metreküp", FrontRound, SoftensP)),
    ("km³", Lexeme::same("kilometreküp", FrontRound, SoftensP)),
    ("mm2", Lexeme::same("milimetrekare", FrontFlat, Vowel)),
    ("cm2", Lexeme::same("santimetrekare", FrontFlat, Vowel)),
    ("dm2", Lexeme::same("desimetrekare", FrontFlat, Vowel)),
    ("m2", Lexeme::same("metrekare", FrontFlat, Vowel)),
    ("km2", Lexeme::same("kilometrekare", FrontFlat, Vowel)),
    ("mm3", Lexeme::same("milimetreküp", FrontRound, SoftensP)),
    ("cm3", Lexeme::same("santimetreküp", FrontRound, SoftensP)),
    ("dm3", Lexeme::same("desimetreküp", FrontRound, SoftensP)),
    ("m3", Lexeme::same("metreküp", FrontRound, SoftensP)),
    ("km3", Lexeme::same("kilometreküp", FrontRound, SoftensP)),
    // Temperature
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
    ("°", Lexeme::same("derece", FrontFlat, Vowel)),
    // Data size
    ("GB", Lexeme::same("gigabayt", BackFlat, Voiceless)),
];

/// Reviewed nouns that take an ordinal in front of them, written with the
/// endings they carry there (`3. taksiti`, `12. katında`, `2. kez`, `1. sırada`).
///
/// The list is closed on purpose: a lowercase word after a dotted number is not
/// enough evidence, so `Toplam 25. ifadesi` and `2026. yıl` keep their sentence
/// reading. Forms that name a quantity, a year or a plain phrase stay out.
pub(crate) const ORDINAL_NOUNS: &[&str] = &[
    // floor, installment, time, order of service
    "kat",
    "katı",
    "kata",
    "katta",
    "kattan",
    "katında",
    "katından",
    "katındaki",
    "kattaki",
    "taksit",
    "taksiti",
    "taksitte",
    "taksitten",
    "taksitler",
    "kez",
    "kezde",
    "kezden",
    "sıra",
    "sırası",
    "sırada",
    "sıradan",
    "sıraya",
    "sırayı",
    "sıradaki",
    // numbered sessions, lessons, articles, classes, pages, parts, levels
    "seans",
    "seansı",
    "seansta",
    "seanstan",
    "seansa",
    "seansın",
    "ders",
    "dersi",
    "derste",
    "dersten",
    "derse",
    "dersin",
    "dersteki",
    "madde",
    "maddesi",
    "maddede",
    "maddeden",
    "maddeye",
    "maddenin",
    "maddeyi",
    "maddedeki",
    "sınıf",
    "sınıfı",
    "sınıfta",
    "sınıftan",
    "sınıfa",
    "sınıfın",
    "sınıftaki",
    "sayfa",
    "sayfası",
    "sayfada",
    "sayfadan",
    "sayfaya",
    "sayfanın",
    "sayfayı",
    "sayfadaki",
    "bölüm",
    "bölümü",
    "bölümde",
    "bölümden",
    "bölüme",
    "bölümün",
    "bölümdeki",
    "kademe",
    "kademesi",
    "kademede",
    "kademeden",
    "kademeye",
    "kademenin",
    "kademeyi",
    "kademedeki",
];

/// Reviewed words that mark the number after them as an identifier, written with
/// the endings they carry there: `numaranız`, `hesap kodunuz`, `PIN`.
///
/// The list is closed, like the ordinal cue list: a digit string is a value
/// unless a reader wrote one of these words in front of it. Only an explicit
/// number, code or account field is a cue. A generic domain noun (`başvuru`,
/// `poliçe`, `abone`, `takip`, `posta`) supports such a field but does not
/// establish identifier intent on its own: `Başvuru numaranız 20261114` reads
/// digit by digit, while `Başvuru ücretiniz 250000` stays an amount.
pub(crate) const IDENTIFIER_CUES: &[&str] = &[
    "numara",
    "numaram",
    "numaramız",
    "numaran",
    "numaranız",
    "numarası",
    "numarasını",
    "numaraya",
    "numarayla",
    "no",
    "nolu",
    "no'lu",
    "kod",
    "kodu",
    "kodum",
    "kodumuz",
    "kodun",
    "kodunuz",
    "kodunu",
    "koda",
    "kimlik",
    "kimliği",
    "kimliğin",
    "kimliğiniz",
    "tc",
    "iban",
    "ıban",
    "referans",
    "referansı",
    "seri",
    "şifre",
    "şifrem",
    "şifremiz",
    "şifren",
    "şifreniz",
    "şifresi",
    "pin",
    "pın",
    "barkod",
    "sicil",
    "dosya",
    "plaka",
];

/// Words that name a quantity, so the number after them is a value even when an
/// identifier word is also nearby: `kart limiti 25000`, `toplam borç 25000`.
pub(crate) const QUANTITY_CUES: &[&str] = &[
    "sayı",
    "sayısı",
    "sayınız",
    "adet",
    "adedi",
    "tutar",
    "tutarı",
    "borç",
    "borcu",
    "borcunuz",
    "limit",
    "limiti",
    "miktar",
    "miktarı",
    "bedel",
    "bedeli",
    "bedeliniz",
    "ücret",
    "ücreti",
    "ücretiniz",
    "fiyat",
    "fiyatı",
    "bakiye",
    "bakiyesi",
    "toplam",
    "toplamı",
    "değer",
    "değeri",
    "prim",
    "primi",
    "faiz",
    "oran",
    "oranı",
    "taksit",
    "taksiti",
];

pub(crate) fn unit(symbol: &str) -> Option<Lexeme> {
    UNITS
        .iter()
        .find(|(key, _)| *key == symbol)
        .map(|(_, value)| *value)
}

/// Detection of an unsupported spelling is not acceptance or source case rewriting.
pub(crate) fn unit_marker(symbol: &str) -> bool {
    UNITS
        .iter()
        .any(|(key, _)| key.eq_ignore_ascii_case(symbol))
}

pub(crate) fn unit_prefix(text: &str) -> Option<(&str, Lexeme)> {
    // Longest match wins: `m` must not split `m²`, and `dm` must not split `dm²`.
    UNITS
        .iter()
        .filter(|(symbol, _)| {
            text.strip_prefix(symbol)
                .is_some_and(|rest| !rest.starts_with(|ch: char| ch.is_alphanumeric() || ch == '_'))
        })
        .max_by_key(|(symbol, _)| symbol.len())
        .map(|(symbol, entry)| (*symbol, *entry))
}

pub(crate) fn rate(symbol: &str) -> Option<(Lexeme, Lexeme)> {
    match symbol {
        "km/sa" | "km/h" => Some((unit("km")?, unit("sa")?)),
        "m/s" => Some((unit("m")?, unit("sn")?)),
        _ => None,
    }
}

pub(crate) fn abbreviation(symbol: &str) -> Option<Lexeme> {
    abbreviations::lookup(symbol).map(abbreviations::Definition::default)
}

pub(crate) fn plain_abbreviation(text: &str) -> bool {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    abbreviation(base).is_some() && base.chars().all(char::is_uppercase)
}

pub(crate) fn pronunciation_candidates(first: &str) -> &'static [(&'static str, &'static Lexeme)] {
    pronunciations::candidates(first)
}

pub(crate) fn pronunciation_word(text: &str) -> bool {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    pronunciations::lookup(base).is_some()
}

pub(crate) fn pronunciation_boundary(text: &str) -> bool {
    pronunciations::boundary_word(text)
}

pub(crate) fn pronunciation_reading(
    entry: Lexeme,
    text: &str,
) -> Result<(Lexeme, Option<NominalInflection>), IssueCategory> {
    let (_, suffix) = split_suffix(text).ok_or(IssueCategory::Unsupported)?;
    let inflection = suffix
        .map(|suffix| {
            NominalInflection::parse(entry.source, suffix).ok_or(IssueCategory::InvalidExpression)
        })
        .transpose()?;
    Ok((entry, inflection))
}

pub(crate) fn validate_pronunciations() -> Result<(), crate::NormalizeError> {
    pronunciations::validate()
}

pub(crate) fn catalog_form_valid(text: &str) -> bool {
    if let Some(reading) = lexical_reading(text) {
        return reading.is_ok();
    }
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    pronunciations::lookup(base).is_some_and(|entry| pronunciation_reading(entry, text).is_ok())
}

#[derive(Clone, Copy, Debug)]
pub(crate) enum Currency {
    Try,
    Usd,
    Eur,
    Gbp,
}

impl Currency {
    pub(crate) fn parse(label: &str) -> Option<Self> {
        match label {
            "TL" | "TRY" | "₺" => Some(Self::Try),
            "USD" | "$" => Some(Self::Usd),
            "EUR" | "€" => Some(Self::Eur),
            "GBP" | "£" => Some(Self::Gbp),
            _ => None,
        }
    }
    pub(crate) fn lexeme(self, label: &str) -> Lexeme {
        match self {
            Self::Try => Lexeme::distinct(
                "Türk lirası",
                if label == "TRY" {
                    Word::new("ye", FrontFlat, Vowel)
                } else if label == "₺" {
                    Word::new("lira", BackFlat, Vowel)
                } else {
                    Word::new("le", FrontFlat, Vowel)
                },
                Word::new("lirası", BackFlat, Possessive),
            ),
            Self::Usd => Lexeme::distinct(
                "dolar",
                if label == "USD" {
                    Word::new("de", FrontFlat, Vowel)
                } else {
                    Word::new("dolar", BackFlat, Voiced)
                },
                Word::new("dolar", BackFlat, Voiced),
            ),
            Self::Eur => Lexeme::distinct(
                "avro",
                if label == "EUR" {
                    Word::new("re", FrontFlat, Vowel)
                } else {
                    Word::new("avro", BackRound, Vowel)
                },
                Word::new("avro", BackRound, Vowel),
            ),
            Self::Gbp => Lexeme::distinct(
                "sterlin",
                if label == "GBP" {
                    Word::new("pe", FrontFlat, Vowel)
                } else {
                    Word::new("sterlin", FrontFlat, Voiced)
                },
                Word::new("sterlin", FrontFlat, Voiced),
            ),
        }
    }
    pub(crate) fn minor(self) -> Lexeme {
        match self {
            Self::Try => Lexeme::same("kuruş", BackRound, Voiceless),
            Self::Usd | Self::Eur => Lexeme::same("sent", FrontFlat, Voiceless),
            Self::Gbp => Lexeme::same("peni", FrontFlat, Vowel),
        }
    }
    pub(crate) fn compound_head(self) -> Option<Lexeme> {
        matches!(self, Self::Try).then_some(Lexeme::same("Türk lira", BackFlat, Vowel))
    }
}

pub(crate) fn lexical_reading(
    text: &str,
) -> Option<Result<(Lexeme, Option<Inflection>), IssueCategory>> {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    let definition = abbreviations::lookup(base);
    let entry = definition
        .map(abbreviations::Definition::default)
        .or_else(|| Currency::parse(base).map(|currency| currency.lexeme(base)))?;
    let Some((_, suffix)) = split_suffix(text) else {
        return Some(Err(IssueCategory::Unsupported));
    };
    let Some(suffix) = suffix else {
        return Some(Ok((entry, None)));
    };
    let selected = if let Some(definition) = definition {
        definition.inflected(suffix)
    } else {
        case_inflection(entry.source, suffix).map(|case| (entry, case))
    };
    Some(
        selected
            .map(|(entry, case)| (entry, Some(case)))
            .ok_or(IssueCategory::InvalidExpression),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Loanwords the vowel rule cannot see: `saat` keeps front suffixes
    /// (`saatlik`, `saatten`) against its written back vowel.
    const HARMONY_EXCEPTIONS: &[(&str, Harmony)] = &[("saat", FrontFlat)];

    fn expected_harmony(word: &str) -> Harmony {
        match word
            .chars()
            .rev()
            .find(|c| "aeıioöuü".contains(*c))
            .expect("a spoken word needs a vowel")
        {
            'a' | 'ı' => BackFlat,
            'e' | 'i' => FrontFlat,
            'o' | 'u' => BackRound,
            'ö' | 'ü' => FrontRound,
            _ => unreachable!("vowel set"),
        }
    }

    fn expected_end(word: &str) -> WordEnd {
        match word
            .chars()
            .next_back()
            .expect("a spoken word is not empty")
        {
            'a' | 'e' | 'ı' | 'i' | 'o' | 'ö' | 'u' | 'ü' => Vowel,
            'p' => SoftensP,
            'ç' | 'f' | 'h' | 'k' | 's' | 'ş' | 't' => Voiceless,
            _ => Voiced,
        }
    }

    #[test]
    fn every_unit_declares_harmony_from_its_spoken_word() {
        for (symbol, lexeme) in UNITS {
            let word = lexeme.source.text;
            assert_eq!(
                word,
                lexeme.output.split_whitespace().next_back().unwrap(),
                "last spoken word `{symbol}`"
            );
            assert_eq!(word, lexeme.target.text, "target word `{symbol}`");
            let harmony = HARMONY_EXCEPTIONS
                .iter()
                .find(|(exception, _)| *exception == word)
                .map_or_else(|| expected_harmony(word), |(_, harmony)| *harmony);
            assert_eq!(lexeme.source.harmony(), harmony, "harmony `{symbol}`");
            assert_eq!(lexeme.source.end(), expected_end(word), "end `{symbol}`");
        }
    }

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
