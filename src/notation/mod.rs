//! Shared written-form syntax and noncertifying source representations.
mod quantities;
mod suffix;
mod symbols;
mod temporal;

pub(crate) use quantities::{
    attached_money_tail, attached_quantity, currency_marker, exponent_tail, label, prefix_label,
    quantity_piece, unit_suffixes, unsupported_label, unsupported_unit_surface,
};
pub(crate) use suffix::{
    split_suffix, suffix_parts, telephone_suffix_surface, telephone_tail_surface,
};
pub(crate) use symbols::{LetterName, emoticon_length, letter_name, needs_reading, symbol_name};
pub(crate) use temporal::{DateSurface, TimeSurface};

pub(crate) fn digits_hint(text: &str) -> Option<String> {
    let body = text.strip_prefix('+').unwrap_or(text);
    (body.bytes().any(|b| b.is_ascii_digit())
        && body
            .chars()
            .all(|c| c.is_ascii_digit() || matches!(c, ' ' | '.' | '/' | '-' | '(' | ')')))
    .then(|| text.to_owned())
}
