//! The single catalog of reading rule identifiers exposed as `Segment::rule_id`.
//!
//! The identifier format is a public contract (docs/compatibility.md): lowercase
//! ASCII alphanumeric words joined by dots, the first naming the reading family.
//! [`RuleId::new`] enforces it at compile time, so every emitted identifier is
//! checked, not only those the shared fixtures happen to produce.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct RuleId(&'static str);

impl RuleId {
    const fn new(id: &'static str) -> Self {
        assert!(is_documented(id), "rule_id breaks the documented format");
        Self(id)
    }

    pub(crate) const fn as_str(self) -> &'static str {
        self.0
    }
}

const fn is_documented(id: &str) -> bool {
    let bytes = id.as_bytes();
    let mut index = 0;
    let mut at_word_start = true;
    while index < bytes.len() {
        let byte = bytes[index];
        if byte == b'.' {
            if at_word_start {
                return false;
            }
            at_word_start = true;
        } else if byte.is_ascii_lowercase() || byte.is_ascii_digit() {
            at_word_start = false;
        } else {
            return false;
        }
        index += 1;
    }
    !at_word_start
}

pub(crate) const NUMBER: RuleId = RuleId::new("number");
pub(crate) const QUANTITY: RuleId = RuleId::new("quantity");
pub(crate) const PERCENT: RuleId = RuleId::new("percent");
pub(crate) const DIGITS_HINT: RuleId = RuleId::new("digits.hint");
pub(crate) const DIGITS_IDENTIFIER: RuleId = RuleId::new("digits.identifier");
pub(crate) const DATE: RuleId = RuleId::new("date.gregorian");
pub(crate) const TIME: RuleId = RuleId::new("time.digital");
pub(crate) const ABBREVIATION: RuleId = RuleId::new("abbreviation");
pub(crate) const PRONUNCIATION: RuleId = RuleId::new("pronunciation.name");
pub(crate) const RANGE: RuleId = RuleId::new("range.context");
pub(crate) const CLOCK_RANGE: RuleId = RuleId::new("range.clock");
pub(crate) const TELEPHONE: RuleId = RuleId::new("telephone.tr");
pub(crate) const IBAN: RuleId = RuleId::new("iban.tr.mod97");
pub(crate) const ROMAN: RuleId = RuleId::new("roman.canonical");
pub(crate) const ELECTRONIC: RuleId = RuleId::new("electronic.ascii");
pub(crate) const SYMBOL: RuleId = RuleId::new("symbol.prose");
pub(crate) const LETTER: RuleId = RuleId::new("letter.name");
pub(crate) const DIVISION: RuleId = RuleId::new("expression.division");
pub(crate) const MULTIPLICATION: RuleId = RuleId::new("expression.multiplication");
pub(crate) const ADDRESS: RuleId = RuleId::new("address.field");
pub(crate) const VERBATIM: RuleId = RuleId::new("source.verbatim");
pub(crate) const UNRESOLVED: RuleId = RuleId::new("source.unresolved");
pub(crate) const FALLBACK: RuleId = RuleId::new("source.fallback");

#[cfg(test)]
mod tests {
    use super::is_documented;

    #[test]
    fn format_accepts_dotted_lowercase_words_only() {
        for id in ["number", "iban.tr.mod97", "a1.b2"] {
            assert!(is_documented(id), "{id}");
        }
        for id in [
            "",
            ".",
            "number.",
            ".number",
            "a..b",
            "Number",
            "range-clock",
            "ı",
        ] {
            assert!(!is_documented(id), "{id:?}");
        }
    }
}
