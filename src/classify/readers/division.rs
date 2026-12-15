use super::{Context, automatic_number, temporal};
use crate::{
    SegmentKind, SourceRange,
    domain::{
        composite::{Component, ComponentValue, Composite},
        numeric::Numeric,
    },
    interpretation::{Reading, Value},
    notation as numbers,
};

pub(in crate::classify) struct BlockedDivision<'a> {
    text: &'a str,
    range: SourceRange,
    continuation: SourceRange,
}

impl BlockedDivision<'_> {
    pub(in crate::classify) fn resolve(self, accepted: SourceRange) -> Option<Reading> {
        (accepted.start >= self.range.end
            && accepted.start <= self.continuation.start
            && accepted.end >= self.continuation.end)
            .then(|| division_value(self.text, self.range))
            .flatten()
    }
}

/// Reads one compact `N/D` as written, like the address reading: it is not evaluated,
/// reduced or reordered into a fraction. Leading zeroes stay with date-shaped notation.
/// A slash next to the pair in the same source expression belongs to a longer malformed
/// chain, so it stays unresolved; punctuation starts an independent expression.
pub(super) fn read<'a>(
    ctx: &Context<'a>,
    index: usize,
    capture: bool,
) -> (Reading, Option<BlockedDivision<'a>>) {
    let token = ctx.tokens[index];
    let same_expression =
        |from: usize, to: usize| ctx.text[from..to].chars().all(char::is_whitespace);
    let continuation = ctx.tokens.get(index + 1).filter(|next| {
        slash_fragment(next.text) && same_expression(token.range.end, next.range.start)
    });
    let leading = index
        .checked_sub(1)
        .and_then(|previous| ctx.tokens.get(previous))
        .filter(|previous| previous.range.start >= ctx.settled_end)
        .is_some_and(|previous| {
            slash_fragment(previous.text) && same_expression(previous.range.end, token.range.start)
        });
    if leading {
        return (automatic_number(token.text), None);
    }
    if let Some(next) = continuation {
        // The original left boundary is clear. Only a subsequently admitted
        // owner of this exact right neighbour may remove its slash veto.
        let blocked = capture.then_some(BlockedDivision {
            text: token.text,
            range: token.range,
            continuation: next.range,
        });
        return (automatic_number(token.text), blocked);
    }
    (
        division_value(token.text, token.range).unwrap_or_else(|| automatic_number(token.text)),
        None,
    )
}

fn division_value(text: &str, range: SourceRange) -> Option<Reading> {
    let (dividend, divisor) = text.split_once('/')?;
    let plain = |digits: &str| {
        !digits.is_empty()
            && digits.len() <= 15
            && digits.bytes().all(|byte| byte.is_ascii_digit())
            && (digits == "0" || !digits.starts_with('0'))
    };
    let (base, _) = numbers::split_suffix(divisor)?;
    if !plain(dividend) || !plain(base) {
        return None;
    }
    let divisor = Numeric::parse(divisor, false).filter(|number| number.is_count())?;
    if divisor.kind() != SegmentKind::Cardinal {
        return None;
    }
    let start = range.start;
    let slash = start + dividend.len();
    let component = |from, to, value| Component {
        range: SourceRange::new(from, to),
        value,
    };
    Some(Reading::Resolved(Value::Composite(Composite {
        components: vec![
            component(
                start,
                slash,
                ComponentValue::Numeric(Numeric::parse(dividend, false)?),
            ),
            component(slash, slash + 1, ComponentValue::Divide),
            component(slash + 1, range.end, ComponentValue::Numeric(divisor)),
        ],
    })))
}

/// A numeric slash fragment, not a protected identifier that happens to start
/// with `/`: `1/`, `/5`, `3/4` and a lone `/` join a slash chain; `/AB12` does not.
fn slash_fragment(text: &str) -> bool {
    if text == "/" {
        return true;
    }
    let (body, _) = numbers::split_suffix(text).unwrap_or((text, None));
    if temporal::date(body, true).is_ok() {
        return false;
    }
    if !body.contains('/') {
        return false;
    }
    let body = body
        .strip_prefix('/')
        .or_else(|| body.strip_suffix('/'))
        .unwrap_or(body);
    !body.is_empty()
        && body.bytes().any(|byte| byte.is_ascii_digit())
        && body
            .chars()
            .all(|ch| ch.is_ascii_digit() || matches!(ch, '+' | '-' | ',' | '.' | '–' | '/'))
}
