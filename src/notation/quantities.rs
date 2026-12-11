//! Quantity-shaped source ownership, distinct from value validation.
use crate::domain::lexicon::{self, Currency};

pub(crate) fn label(text: &str) -> bool {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    Currency::parse(base).is_some()
        || lexicon::unit(base).is_some()
        || lexicon::rate(base).is_some()
}

/// Labels that may precede a spaced number (`° 25`, `$ 25`). A unit label reads
/// only after its number, so `A 5` stays unresolved.
pub(crate) fn prefix_label(text: &str) -> bool {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    Currency::parse(base).is_some() || matches!(base, "°" | "°C" | "°F")
}

/// Candidate splits of `m²ye` into an exact unit symbol and a written suffix.
/// The caller validates the suffix and keeps the longest base that parses, so an
/// ordinary word that starts with a symbol (`metreye`) falls through instead of
/// becoming a failed quantity.
pub(crate) fn unit_suffixes(text: &str) -> impl Iterator<Item = (&str, &str)> {
    text.char_indices().skip(1).filter_map(move |(offset, _)| {
        let (base, suffix) = text.split_at(offset);
        lexicon::unit(base).map(|_| (base, suffix))
    })
}

/// Surface ownership only; values and suffixes are validated by Quantity.
pub(crate) fn attached_quantity(text: &str) -> Option<(&str, &str)> {
    let base = text.split(['\'', '’']).next()?;
    if let Some(symbol) = base.chars().next().filter(|c| "₺$€£".contains(*c)) {
        return Some((&base[symbol.len_utf8()..], &base[..symbol.len_utf8()]));
    }
    if let Some(symbol) = base.chars().last().filter(|c| "₺$€£".contains(*c)) {
        let offset = base.len() - symbol.len_utf8();
        return Some((&base[..offset], &base[offset..]));
    }
    if !base.starts_with(|c: char| c.is_ascii_digit() || matches!(c, '+' | '-')) {
        return None;
    }
    let offset = base.find(|c: char| c.is_alphabetic() || matches!(c, '°' | 'µ' | 'μ'))?;
    let tail = &base[offset..];
    (label(tail) || lexicon::unit_marker(tail) || unsupported_label(tail))
        .then_some((&base[..offset], tail))
}

pub(crate) fn quantity_piece(text: &str) -> bool {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    label(text)
        || attached_quantity(text)
            .is_some_and(|(number, label)| !number.is_empty() && base.ends_with(label))
}

pub(crate) fn attached_money_tail(text: &str) -> Option<(&str, &str)> {
    let (number, label) = attached_quantity(text)?;
    (!number.is_empty() && text.starts_with(number) && currency_marker(label))
        .then_some((number, label))
}

pub(crate) fn currency_marker(text: &str) -> bool {
    let base = text.split(['\'', '’']).next().unwrap_or(text);
    Currency::parse(base).is_some()
        || (base.len() == 3
            && base.bytes().all(|byte| byte.is_ascii_uppercase())
            && lexicon::abbreviation(base).is_none()
            && !lexicon::unit_marker(base))
}

pub(crate) fn unsupported_label(text: &str) -> bool {
    matches!(
        text,
        "JPY" | "CHF" | "CAD" | "AUD" | "RUB" | "¥" | "mph" | "MB"
    )
}

fn exponent_digit(c: char) -> bool {
    c.is_ascii_digit()
        || matches!(c, '\u{00B2}' | '\u{00B3}' | '\u{00B9}')
        || ('\u{2070}'..='\u{2079}').contains(&c)
}

/// `m2`, `km⁴`: an exact unit stem followed only by exponent characters. The
/// stem must already be a unit, so `AB12` is an identifier, not an exponent.
pub(crate) fn exponent_tail(text: &str) -> bool {
    let body = text.split(['\'', '’']).next().unwrap_or(text);
    let stem_end = body
        .find(|c: char| !c.is_alphabetic())
        .unwrap_or(body.len());
    let (stem, tail) = body.split_at(stem_end);
    !tail.is_empty() && tail.chars().all(exponent_digit) && lexicon::unit_marker(stem)
}

pub(crate) fn unsupported_unit_surface(text: &str) -> bool {
    lexicon::unit_marker(text) && !exponent_tail(text)
        || (text.starts_with(char::is_alphabetic)
            && (text.contains(['/', '^'])
                || (exponent_tail(text) && !lexicon::unit_marker(text))
                || ["Μg", "μG", "µG", "ug", "oz", "cl", "dl"].contains(&text)))
}
