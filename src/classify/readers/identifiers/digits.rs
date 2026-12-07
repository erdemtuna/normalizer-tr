//! Identifier digits: a cued number that a reader says one digit at a time.
use super::super::scan::whitespace_between;
use super::{Context, IdentifierMatch};
use crate::{
    NormalizeError, WorkControl, classify::boundaries::quantity_tail, domain::lexicon,
    interpretation::Value, notation::split_suffix,
};

/// A cued identifier code can be this short (`PIN 1234`, `Kod 12345`).
const MIN_DIGITS: usize = 4;
/// A cue may sit this many tokens in front of the number.
const CUE_WINDOW: usize = 3;
/// A group inside a space-separated run is at most this wide.
const MAX_GROUP: usize = 4;
/// A run needs this many groups.
const MIN_GROUPS: usize = 3;
/// A run is bounded; an overlong run is rejected, not truncated.
const MAX_GROUPS: usize = 8;
/// ...and it holds at most this many digits.
const MAX_DIGITS: usize = 32;

pub(super) fn read(
    ctx: &Context<'_>,
    index: usize,
    control: &WorkControl,
) -> Result<Option<IdentifierMatch>, NormalizeError> {
    let text = ctx.text;
    let tokens = ctx.tokens;
    let token = tokens[index];
    let source = token.text;
    if split_suffix(source).is_some_and(|(_, ending)| ending.is_some()) {
        return Ok(None);
    }
    let Some((digits_only, period)) = numbers(source) else {
        return Ok(None);
    };
    if !cue_precedes(ctx, index) {
        return Ok(None);
    }
    let grouped = tokens.get(index + 1).is_some_and(|next| {
        group(next.text).is_some() && whitespace_between(text, token.range.end, next.range.start)
    });
    if grouped {
        let Some((end, joined, period)) = run(ctx, index, control)? else {
            return Ok(None);
        };
        if quantity_follows(ctx, end) {
            return Ok(None);
        }
        return Ok(Some(IdentifierMatch {
            attempt: (Ok(Value::IdentifierDigits(joined, period)), end),
            source_end: tokens[end].range.end,
        }));
    }
    if (MIN_DIGITS..=MAX_DIGITS).contains(&digits_only.len()) && !quantity_follows(ctx, index) {
        return Ok(Some(IdentifierMatch {
            attempt: (
                Ok(Value::IdentifierDigits(digits_only.to_owned(), period)),
                index,
            ),
            source_end: token.range.end,
        }));
    }
    Ok(None)
}

/// A reviewed identifier word in front of the number. A quantity word in front
/// of it wins, because `Toplam 25000` is an amount. The window visits at most
/// `CUE_WINDOW` tokens, so a long numeric prefix cannot be rescanned.
fn cue_precedes(ctx: &Context<'_>, index: usize) -> bool {
    let text = ctx.text;
    let tokens = ctx.tokens;
    let mut visited = 0;
    let mut cursor = index;
    while cursor > 0 && visited < CUE_WINDOW {
        cursor -= 1;
        visited += 1;
        let previous = tokens[cursor];
        if !whitespace_between(text, previous.range.end, tokens[cursor + 1].range.start) {
            break;
        }
        if !previous.text.chars().any(char::is_alphabetic) {
            continue;
        }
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

/// The run that starts at `index`, when it is long enough to be an identifier
/// and is not the space grouping of one amount. The traversal stops after
/// `MAX_GROUPS` groups, so an overlong run is rejected instead of truncated.
/// A period on a group ends the run, so the next sentence stays independent.
fn run(
    ctx: &Context<'_>,
    index: usize,
    control: &WorkControl,
) -> Result<Option<(usize, String, bool)>, NormalizeError> {
    let text = ctx.text;
    let tokens = ctx.tokens;
    if group(tokens[index].text).is_none() {
        return Ok(None);
    }
    if index > 0
        && group(tokens[index - 1].text).is_some()
        && whitespace_between(text, tokens[index - 1].range.end, tokens[index].range.start)
    {
        return Ok(None);
    }
    let mut cursor = index;
    let mut last = index;
    let mut bodies = Vec::new();
    let mut digits = 0;
    let mut period = false;
    loop {
        control.check()?;
        let Some(token) = tokens.get(cursor) else {
            break;
        };
        if cursor > index
            && !whitespace_between(text, tokens[cursor - 1].range.end, token.range.start)
        {
            break;
        }
        let Some((body, has_period)) = group(token.text) else {
            break;
        };
        if bodies.len() == MAX_GROUPS {
            return Ok(None);
        }
        bodies.push((body, has_period));
        digits += body.len();
        last = cursor;
        if digits > MAX_DIGITS {
            return Ok(None);
        }
        if has_period {
            period = true;
            break;
        }
        cursor += 1;
    }
    if !(MIN_GROUPS..=MAX_GROUPS).contains(&bodies.len()) || !grouped_shape(&bodies) {
        return Ok(None);
    }
    let joined = bodies.iter().map(|(body, _)| *body).collect::<String>();
    Ok(Some((last, joined, period)))
}

/// The next token is a quantity owner, so the number is a value even when a cue
/// is nearby: `Kart 250000 TL`, `Ürün 123456 kg'ye`, `7340 1129 58 TL`.
fn quantity_follows(ctx: &Context<'_>, end: usize) -> bool {
    ctx.tokens.get(end + 1).is_some_and(|next| {
        whitespace_between(ctx.text, ctx.tokens[end].range.end, next.range.start)
            && quantity_tail(next.text)
    })
}

/// Written groups of four, as identifiers are printed. This keeps `1 234 567`
/// (one amount) and `532 123 45 67` (an uncued telephone shape) out.
fn grouped_shape(bodies: &[(&str, bool)]) -> bool {
    bodies[..bodies.len() - 1]
        .iter()
        .all(|(body, _)| body.len() == 4)
        && (1..=4).contains(&bodies[bodies.len() - 1].0.len())
}
