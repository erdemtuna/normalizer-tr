use super::super::scan::whitespace_between;
use super::{Attempt, Context};
use crate::{
    FallbackClass, IssueCategory,
    domain::{lexicon, numeric::Numeric, quantities},
    interpretation::Value,
    notation::split_suffix,
};
/// Reviewed ordinal cues; an inflected cue keeps the intent its base form sets.
/// An unfinished apostrophe is not a suffix, so `yüzyıl'` is not a cue.
fn century_cue(text: &str) -> bool {
    let Some((base, ending)) = split_suffix(text) else {
        return false;
    };
    ending.is_none()
        && matches!(
            lexicon::lookup_key(base).as_str(),
            "yüzyıl" | "yüzyılda" | "yüzyıldan" | "yüzyıla" | "yüzyılı" | "yüzyılın"
        )
}

/// `Dünya Savaşı` accepts the case endings written on its last word, and the
/// suffix follows the same Turkish casing rules as the base word.
fn war_cue(text: &str) -> bool {
    let Some((base, ending)) = split_suffix(text) else {
        return false;
    };
    lexicon::lookup_key(base) == "savaşı"
        && ending.is_none_or(|ending| {
            matches!(
                lexicon::lookup_key(ending).as_str(),
                "nda" | "ndan" | "na" | "nı" | "nın"
            )
        })
}

/// A reviewed noun after the number licenses the ordinal reading for the names a
/// reader writes in front of an ordinal: `3. taksiti`, `12. katında`, `2. kez`.
/// The list is closed and holds complete reviewed spellings, so an unlisted
/// apostrophe tail such as `kat'xyz` is not a cue.
fn ordinal_noun_cue(text: &str) -> bool {
    let Some((_base, ending)) = split_suffix(text) else {
        return false;
    };
    ending.is_none() && lexicon::ORDINAL_NOUNS.contains(&lexicon::lookup_key(text).as_str())
}

/// Only a reviewed cue licenses ordinal intent; no general proper-name detector.
fn ordinal_cue_follows(ctx: &Context<'_>, index: usize) -> bool {
    let text = ctx.text;
    let tokens = ctx.tokens;
    let token = tokens[index];
    tokens.get(index + 1).is_some_and(|next| {
        whitespace_between(text, token.range.end, next.range.start)
            && (century_cue(next.text)
                || ordinal_noun_cue(next.text)
                || (lexicon::lookup_key(next.text) == "dünya"
                    && tokens.get(index + 2).is_some_and(|last| {
                        war_cue(last.text)
                            && whitespace_between(text, next.range.end, last.range.start)
                    })))
    })
}

pub(super) fn read(ctx: &Context<'_>, index: usize) -> Option<(Attempt, FallbackClass)> {
    let text = ctx.text;
    let tokens = ctx.tokens;
    let token = tokens[index];
    let source = token.text;
    let ordinal_cue = source.ends_with('.') && ordinal_cue_follows(ctx, index);
    if source == "%"
        && let Some(next) = tokens.get(index + 1).filter(|next| {
            whitespace_between(text, token.range.end, next.range.start)
                && next.text.chars().any(|ch| ch.is_ascii_digit())
        })
    {
        return Some((
            Attempt::new(
                quantities::percent_body(next.text)
                    .map(|(number, case)| Value::Percent(number, case)),
                index + 1,
            ),
            FallbackClass::Percent,
        ));
    }
    if let Some(percent) = quantities::percent(source) {
        return Some((
            Attempt::new(
                percent.map(|(number, case)| Value::Percent(number, case)),
                index,
            ),
            FallbackClass::Percent,
        ));
    }
    {
        let base = source.split(['\'', '’']).next().unwrap_or(source);
        if (base.ends_with('.') || source.contains(['\'', '’']))
            && let Some(number) = Numeric::parse(source, false)
        {
            return Some((
                Attempt::new(Ok(Value::Numeric(number)), index),
                FallbackClass::Number,
            ));
        }
        if ordinal_cue && let Some(number) = Numeric::parse(source, true) {
            return Some((
                Attempt::new(Ok(Value::Numeric(number)), index),
                FallbackClass::Number,
            ));
        }
    }
    let roman_base = source
        .split(['\'', '’'])
        .next()
        .unwrap_or(source)
        .trim_end_matches('.');
    if !roman_base.is_empty() && roman_base.bytes().all(|b| b"IVXLCDM".contains(&b)) {
        let contextual = ordinal_cue;
        return Some((
            Attempt::new(
                if contextual {
                    Numeric::roman(source)
                        .map(Value::Roman)
                        .ok_or(IssueCategory::InvalidExpression)
                } else {
                    Err(IssueCategory::Ambiguous)
                },
                index,
            ),
            FallbackClass::Roman,
        ));
    }

    None
}
