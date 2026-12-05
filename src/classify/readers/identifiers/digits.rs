//! Identifier digits: a long number that a reader says one digit at a time.
use super::super::scan::{Token, whitespace_between};
use super::{Context, IdentifierMatch};
use crate::{domain::lexicon, interpretation::Value, notation::split_suffix};

/// Fewer digits than this is a value, not an identifier.
const MIN_DIGITS: usize = 6;
/// A cue may sit this many tokens in front of the number.
const CUE_WINDOW: usize = 3;
/// A group inside a space-separated run is at most this wide.
const MAX_GROUP: usize = 4;
/// A run needs this many groups.
const MIN_GROUPS: usize = 3;
/// A run is bounded, so a long stretch of spaced digits is not one identifier.
const MAX_GROUPS: usize = 8;
/// ...and it holds at most this many digits.
const MAX_RUN_DIGITS: usize = 32;

pub(super) fn read(ctx: &Context<'_>, index: usize) -> Option<IdentifierMatch> {
    let text = ctx.text;
    let tokens = ctx.tokens;
    let token = tokens[index];
    let source = token.text;
    if split_suffix(source).is_some_and(|(_, ending)| ending.is_some()) {
        return None;
    }
    let (digits_only, period) = numbers(source)?;
    if digits_only.len() >= MIN_DIGITS && cue_precedes(ctx, index) {
        return Some(IdentifierMatch {
            attempt: (
                Ok(Value::IdentifierDigits(digits_only.to_owned(), period)),
                index,
            ),
            source_end: token.range.end,
        });
    }
    let (start, end, joined, period) = run(text, tokens, index)?;
    if start != index {
        return None;
    }
    Some(IdentifierMatch {
        attempt: (Ok(Value::IdentifierDigits(joined, period)), end),
        source_end: tokens[end].range.end,
    })
}

/// A reviewed identifier word in front of the number. A quantity word in front
/// of it wins, because `Toplam 25000` is an amount. Punctuation between the word
/// and the number does not close the window (`2024-118734`).
fn cue_precedes(ctx: &Context<'_>, index: usize) -> bool {
    let text = ctx.text;
    let tokens = ctx.tokens;
    let mut seen = 0;
    let mut cursor = index;
    while cursor > 0 && seen < CUE_WINDOW {
        cursor -= 1;
        let previous = tokens[cursor];
        if !previous.text.chars().any(char::is_alphabetic) {
            continue;
        }
        if !whitespace_between(text, previous.range.end, tokens[cursor + 1].range.start) {
            break;
        }
        seen += 1;
        let key = lexicon::lookup_key(previous.text);
        if lexicon::QUANTITY_CUES.contains(&key.as_str()) {
            return false;
        }
        if lexicon::IDENTIFIER_CUES.contains(&key.as_str()) {
            return true;
        }
    }
    false
}

/// All digits, after a sentence period, at any length.
fn numbers(text: &str) -> Option<(&str, bool)> {
    let (body, period) = match text.strip_suffix('.') {
        Some(body) => (body, true),
        None => (text, false),
    };
    (!body.is_empty() && body.bytes().all(|byte| byte.is_ascii_digit())).then_some((body, period))
}

/// A short all-digit group. A trailing sentence period is not part of it.
fn group(text: &str) -> Option<(&str, bool)> {
    let (body, period) = match text.strip_suffix('.') {
        Some(body) => (body, true),
        None => (text, false),
    };
    (!body.is_empty() && body.len() <= MAX_GROUP && body.bytes().all(|byte| byte.is_ascii_digit()))
        .then_some((body, period))
}

/// The widest run of short digit groups around `index`, when it is long enough
/// to be an identifier and is not the space grouping of one amount. A period on
/// the last group stays out of the identifier, so the sentence keeps it.
fn run(text: &str, tokens: &[Token<'_>], index: usize) -> Option<(usize, usize, String, bool)> {
    group(tokens[index].text)?;
    let mut start = index;
    while start > 0
        && group(tokens[start - 1].text).is_some()
        && whitespace_between(text, tokens[start - 1].range.end, tokens[start].range.start)
    {
        start -= 1;
    }
    let mut end = index;
    while let Some(next) = tokens.get(end + 1) {
        if group(next.text).is_none()
            || !whitespace_between(text, tokens[end].range.end, next.range.start)
        {
            break;
        }
        end += 1;
    }
    let groups = &tokens[start..=end];
    if !(MIN_GROUPS..=MAX_GROUPS).contains(&groups.len()) {
        return None;
    }
    let bodies: Vec<(&str, bool)> = groups
        .iter()
        .filter_map(|token| group(token.text))
        .collect();
    // A period inside the run ends the run: `0042. 123 456 TL` is not one run.
    if bodies[..bodies.len() - 1].iter().any(|(_, period)| *period) {
        return None;
    }
    let digits: usize = bodies.iter().map(|(body, _)| body.len()).sum();
    if !(MIN_DIGITS..=MAX_RUN_DIGITS).contains(&digits) || !grouped_shape(&bodies) {
        return None;
    }
    let joined = bodies.iter().map(|(body, _)| *body).collect::<String>();
    let period = bodies.last().is_some_and(|(_, period)| *period);
    Some((start, end, joined, period))
}

/// Written groups of four, as identifiers are printed. This keeps `1 234 567`
/// (one amount) and `532 123 45 67` (an uncued telephone shape) out.
fn grouped_shape(bodies: &[(&str, bool)]) -> bool {
    bodies[..bodies.len() - 1]
        .iter()
        .all(|(body, _)| body.len() == 4)
        && (1..=4).contains(&bodies[bodies.len() - 1].0.len())
}
