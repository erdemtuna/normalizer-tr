//! Reviewed address labels and aliases, admitted only within address context.
use crate::domain::address::{Alias, Label};

pub(super) fn alias(word: &str) -> Option<Alias> {
    match word {
        "mah." | "Mah." | "MAH." | "mh." | "Mh." | "MH." => Some(Alias::Neighborhood),
        "cad." | "Cad." | "CAD." | "cd." | "Cd." | "CD." => Some(Alias::Avenue),
        "sk." | "Sk." | "SK." | "sok." | "Sok." | "SOK." => Some(Alias::Street),
        _ => None,
    }
}

pub(super) fn cue(word: &str) -> bool {
    matches!(
        word.strip_suffix(':').unwrap_or(word),
        "adres"
            | "Adres"
            | "ADRES"
            | "adresi"
            | "Adresi"
            | "ADRESİ"
            | "adresiniz"
            | "Adresiniz"
            | "ADRESİNİZ"
    )
}

pub(super) fn label(word: &str) -> Option<Label> {
    match word {
        "no" | "No" | "NO" => Some(Label::Number),
        "kat" | "Kat" | "KAT" => Some(Label::Floor),
        "d" | "D" | "daire" | "Daire" | "DAİRE" => Some(Label::Apartment),
        _ => None,
    }
}
