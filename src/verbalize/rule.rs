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

/// Declares each identifier once; tests also see the whole catalog.
macro_rules! catalog {
    ($($name:ident = $id:literal,)+) => {
        $(pub(crate) const $name: RuleId = RuleId::new($id);)+

        #[cfg(test)]
        const ALL: &[RuleId] = &[$($name),+];
    };
}

catalog! {
    NUMBER = "number",
    QUANTITY = "quantity",
    PERCENT = "percent",
    DIGITS_HINT = "digits.hint",
    DIGITS_IDENTIFIER = "digits.identifier",
    DATE = "date.gregorian",
    TIME = "time.digital",
    ABBREVIATION = "abbreviation",
    PRONUNCIATION = "pronunciation.name",
    RANGE = "range.context",
    CLOCK_RANGE = "range.clock",
    TELEPHONE = "telephone.tr",
    IBAN = "iban.tr.mod97",
    ROMAN = "roman.canonical",
    ELECTRONIC = "electronic.ascii",
    SYMBOL = "symbol.prose",
    LETTER = "letter.name",
    DIVISION = "expression.division",
    MULTIPLICATION = "expression.multiplication",
    ADDRESS = "address.field",
    VERBATIM = "source.verbatim",
    UNRESOLVED = "source.unresolved",
    FALLBACK = "source.fallback",
}

#[cfg(test)]
mod tests {
    use super::{ALL, is_documented};
    use std::collections::BTreeSet;

    #[test]
    fn catalog_identifiers_are_distinct() {
        let distinct: BTreeSet<_> = ALL.iter().map(|id| id.as_str()).collect();
        assert_eq!(distinct.len(), ALL.len(), "two rules share an identifier");
    }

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
