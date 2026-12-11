mod electronic;
mod identifiers;
mod lexical;
mod numeric;
mod products;
mod pronunciation;
mod quantities;

use super::{
    boundaries::{Boundaries, Claim, quantity_tail},
    context,
    scan::{self, Token, whitespace_between},
    temporal,
};
use crate::{
    FallbackClass, HintKind, IssueCategory, NormalizeError, SegmentKind, SourceRange, WorkControl,
    domain::{
        composite::{Component, ComponentValue, Composite},
        electronic::Electronic,
        identifiers::Telephone,
        lexicon,
        numeric::Numeric,
        quantities::NumericRange,
    },
    interpretation::UnresolvedFinding,
    interpretation::Value,
    notation as numbers,
};

pub(super) type Attempt = (Result<Value, IssueCategory>, usize);

pub(super) struct BlockedDivision<'a> {
    text: &'a str,
    range: SourceRange,
    continuation: SourceRange,
}

impl BlockedDivision<'_> {
    pub(super) fn resolve(self, accepted: SourceRange) -> Option<super::Reading> {
        (accepted.start >= self.range.end
            && accepted.start <= self.continuation.start
            && accepted.end >= self.continuation.end)
            .then(|| division_value(self.text, self.range))
            .flatten()
    }
}

pub(super) struct Context<'a> {
    pub(super) text: &'a str,
    pub(super) tokens: &'a [Token<'a>],
    /// Source end of the last settled claim. A token inside a settled claim is
    /// not unresolved slash context: the address `No: 12/4` must not veto the
    /// independent `3/4` that follows it.
    pub(super) settled_end: usize,
}

impl Context<'_> {
    pub(super) fn number_end(&self, index: usize) -> usize {
        self.tokens[index].number_run_end.min(self.tokens.len() - 1)
    }

    pub(super) fn money_end(&self, index: usize) -> Option<usize> {
        let token = self.tokens[index];
        if !scan::number_fragment(token.text) {
            return None;
        }
        scan::money_tail(self.text, self.tokens, index, self.number_end(index))
    }

    pub(super) fn cue(&self, index: usize, allowed: &[&str]) -> bool {
        index.checked_sub(1).is_some_and(|i| {
            scan::cue_whitespace(
                self.text,
                self.tokens[i].range.end,
                self.tokens[index].range.start,
            ) && allowed.contains(&context::cue_key(self.tokens[i].text).as_str())
        })
    }
}

pub(super) fn hint(text: &str, kind: HintKind, following_ile: bool) -> Option<Value> {
    match kind {
        HintKind::Cardinal => Some(Value::Numeric(Numeric::cardinal_hint(text)?)),
        HintKind::Digits => Some(Value::Digits(numbers::digits_hint(text)?)),
        HintKind::Date => temporal::date(text, true).ok(),
        HintKind::Time => temporal::time(text, true).ok(),
        HintKind::Ordinal => Some(Value::Numeric(Numeric::parse(text, true)?)),
        HintKind::Roman => Some(Value::Roman(Numeric::roman(text)?)),
        HintKind::Telephone => Some(Value::Telephone(Telephone::parse(text, true)?)),
        HintKind::Electronic => Some(Value::Electronic(Electronic::parse(text, true)?)),
        HintKind::Range => {
            if let Some(range) = temporal::range_hint(text, following_ile) {
                return Some(range);
            }
            let (body, noun) = text
                .rsplit_once(' ')
                .map_or((text, None), |(body, noun)| (body, Some(noun)));
            Some(Value::Range(NumericRange::parse(body, noun)?))
        }
    }
}

/// Fixed precedence. Some(Err) seals a matched invalid span; only None continues.
pub(super) fn read<'a>(
    ctx: &Context<'a>,
    index: usize,
    bounds: &Boundaries<'_>,
    control: &WorkControl,
    blocked_division: Option<&mut Option<BlockedDivision<'a>>>,
) -> Result<Option<(super::Reading, Claim)>, NormalizeError> {
    let reading = existing(ctx, index, bounds, control, blocked_division)?;
    let eligible = match &reading {
        None => true,
        Some((super::Reading::Unresolved(finding), claim)) => {
            claim.next == index + 1
                && finding.class() == FallbackClass::Roman
                && finding.category() == Some(IssueCategory::Ambiguous)
                && finding.reason() == crate::FallbackReason::MissingIntent
        }
        _ => false,
    };
    if eligible
        && ctx.tokens[index].standalone
        && let Some(letter) = numbers::LetterName::parse(ctx.tokens[index].text)
    {
        let claim = match reading {
            Some((_, claim)) => claim,
            None => bounds.claim(index, index)?,
        };
        return Ok(Some((
            super::Reading::Resolved(Value::Letter(letter)),
            claim,
        )));
    }
    Ok(reading)
}

fn existing<'a>(
    ctx: &Context<'a>,
    index: usize,
    bounds: &Boundaries<'_>,
    control: &WorkControl,
    blocked_division: Option<&mut Option<BlockedDivision<'a>>>,
) -> Result<Option<(super::Reading, Claim)>, NormalizeError> {
    let claim = |(reading, end): (super::Reading, usize)| {
        bounds.claim(index, end).map(|claim| (reading, claim))
    };
    if let Some(attempt) = products::read(ctx, index, control)? {
        return claim(attempt).map(Some);
    }
    let interpret = |reading: Result<Value, IssueCategory>, source: &str, class| match reading {
        Ok(value) => super::Reading::Resolved(value),
        Err(category) => {
            super::Reading::Unresolved(UnresolvedFinding::unresolved(source, class, category))
        }
    };
    let annotate = |attempt: Attempt, class| {
        let (reading, end) = attempt;
        let source = &ctx.text[ctx.tokens[index].range.start..ctx.tokens[end].range.end];
        (interpret(reading, source, class), end)
    };
    let admit_catalog = |attempt: Attempt| {
        let (value, end) = &attempt;
        if bounds.catalog_allowed(index, *end) {
            return Some(attempt);
        }
        if value.is_err() {
            let source = &ctx.text[ctx.tokens[index].range.start..ctx.tokens[*end].range.end];
            let valid_prefix = source.split_once(',').is_some_and(|(prefix, _)| {
                scan::trimmed_range(prefix, 0, &[]).is_some_and(|range| {
                    crate::domain::lexicon::catalog_form_valid(&prefix[range.start..range.end])
                })
            });
            if !valid_prefix {
                return Some(attempt);
            }
        }
        None
    };
    let priority = electronic::whole(ctx, index)
        .map(|attempt| annotate(attempt, FallbackClass::Electronic))
        .or_else(|| {
            pronunciation::read(ctx, index)
                .and_then(admit_catalog)
                .map(|attempt| annotate(attempt, FallbackClass::Pronunciation))
        })
        .or_else(|| {
            lexical::read(ctx, index)
                .and_then(admit_catalog)
                .map(|attempt| annotate(attempt, FallbackClass::Abbreviation))
        })
        .or_else(|| {
            electronic::contextual(ctx, index)
                .map(|attempt| annotate(attempt, FallbackClass::Electronic))
        });
    if priority.is_some() {
        return priority.map(claim).transpose();
    }
    if let Some(range) = temporal::range(ctx.text, ctx.tokens, index) {
        return claim(range).map(Some);
    }
    let date_shaped = numbers::split_suffix(ctx.tokens[index].text)
        .is_some_and(|(base, _)| crate::domain::temporal::Date::parse(base).is_some());
    if !date_shaped && let Some(found) = identifiers::read(ctx, index, control)? {
        let (reading, end) = found.attempt;
        let claim = bounds.claim_through(index, end, found.source_end)?;
        let source = &ctx.text[claim.range.start..claim.range.end];
        return Ok(Some((
            interpret(reading, source, FallbackClass::Identifier),
            claim,
        )));
    }
    numeric::read(ctx, index)
        .map(|(attempt, class)| annotate(attempt, class))
        .or_else(|| {
            quantities::read(ctx, index).map(|attempt| annotate(attempt, FallbackClass::Quantity))
        })
        .or_else(|| {
            bounds.phone_at(ctx.tokens[index].range.start).map(|phone| {
                annotate(
                    (
                        Err(IssueCategory::Unsupported),
                        bounds.next_at(phone.end).min(ctx.tokens.len()) - 1,
                    ),
                    FallbackClass::Identifier,
                )
            })
        })
        .or_else(|| {
            scan::spaced_compound(ctx.text, ctx.tokens, index).map(|end| {
                annotate(
                    (Err(IssueCategory::Unsupported), end),
                    FallbackClass::Expression,
                )
            })
        })
        .or_else(|| {
            unsupported_quantity(ctx, index)
                .map(|attempt| annotate(attempt, FallbackClass::Quantity))
        })
        .or_else(|| token(ctx, index, blocked_division).map(|reading| (reading, index)))
        .map(claim)
        .transpose()
}

fn unsupported_quantity(ctx: &Context<'_>, index: usize) -> Option<Attempt> {
    let token = ctx.tokens[index];
    let text = ctx.text;
    let tokens = ctx.tokens;
    let next = tokens.get(index + 1);
    if matches!(token.text, "%" | "+" | "-" | "√" | "∛")
        && next.is_some_and(|t| {
            t.text.chars().any(char::is_numeric)
                && whitespace_between(text, token.range.end, t.range.start)
        })
    {
        return Some((Err(IssueCategory::Unsupported), index + 1));
    }
    if numbers::unsupported_label(token.text)
        && next.is_some_and(|t| {
            t.text.chars().any(|c| c.is_ascii_digit())
                && whitespace_between(text, token.range.end, t.range.start)
        })
    {
        return Some((Err(IssueCategory::Unsupported), index + 1));
    }
    // A unit symbol reads only after its number; the prefix form `A 5` stays
    // unresolved instead of falling through to the bare-letter reading.
    if lexicon::unit(token.text).is_some()
        && !numbers::prefix_label(token.text)
        && next.is_some_and(|t| {
            t.text.chars().any(|c| c.is_ascii_digit())
                && whitespace_between(text, token.range.end, t.range.start)
        })
    {
        return Some((Err(IssueCategory::Unsupported), index + 1));
    }
    if token.text.starts_with('¥') || token.text.ends_with('¥') {
        return Some((Err(IssueCategory::Unsupported), index));
    }
    if token.text.chars().any(|c| c.is_ascii_digit())
        && next.is_some_and(|t| {
            quantity_tail(t.text) && whitespace_between(text, token.range.end, t.range.start)
        })
    {
        return Some((Err(IssueCategory::Unsupported), index + 1));
    }
    None
}

fn token<'a>(
    ctx: &Context<'a>,
    index: usize,
    blocked_division: Option<&mut Option<BlockedDivision<'a>>>,
) -> Option<super::Reading> {
    let token = ctx.tokens[index];
    let unresolved = |class, category| {
        super::Reading::Unresolved(UnresolvedFinding::unresolved(token.text, class, category))
    };
    if scan::identifier(token.text) {
        return Some(unresolved(
            FallbackClass::Identifier,
            IssueCategory::ProtectedIdentifier,
        ));
    }
    if token.text.contains([':', '.', '-', '/']) && token.text.chars().any(char::is_numeric) {
        return temporal::recognize(ctx.text, ctx.tokens, index)
            .map(|(reading, class)| match reading {
                Ok(value) => super::Reading::Resolved(value),
                Err(failure) => super::Reading::Unresolved(UnresolvedFinding::temporal(
                    token.text, class, failure,
                )),
            })
            .or_else(|| division(ctx, index, blocked_division))
            .or_else(|| Some(automatic_number(token.text)));
    }
    if token.text.starts_with('%') || token.text.chars().any(char::is_numeric) {
        return Some(automatic_number(token.text));
    }
    None
}

/// Reads one compact `N/D` as written, like the address reading: it is not evaluated,
/// reduced or reordered into a fraction. Leading zeroes stay with date-shaped notation.
/// A slash next to the pair in the same source expression belongs to a longer malformed
/// chain, so it stays unresolved; punctuation starts an independent expression.
fn division<'a>(
    ctx: &Context<'a>,
    index: usize,
    blocked: Option<&mut Option<BlockedDivision<'a>>>,
) -> Option<super::Reading> {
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
        return None;
    }
    if let Some(next) = continuation {
        // The original left boundary is clear. Only a subsequently admitted
        // owner of this exact right neighbour may remove its slash veto.
        if let Some(blocked) = blocked {
            *blocked = Some(BlockedDivision {
                text: token.text,
                range: token.range,
                continuation: next.range,
            });
        }
        return None;
    }
    division_value(token.text, token.range)
}

fn division_value(text: &str, range: SourceRange) -> Option<super::Reading> {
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
    Some(super::Reading::Resolved(Value::Composite(Composite {
        components: vec![
            component(
                start,
                slash,
                ComponentValue::Numeric(Numeric::parse(dividend, false)?),
            ),
            component(
                slash,
                slash + 1,
                ComponentValue::Text {
                    kind: SegmentKind::Symbol,
                    rule_id: "expression.division",
                    text: " bölü ".to_owned(),
                },
            ),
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

fn automatic_number(source: &str) -> super::Reading {
    match Numeric::automatic(source) {
        Ok(value) => super::Reading::Resolved(Value::Numeric(value)),
        Err(failure) => super::Reading::Unresolved(UnresolvedFinding::numeric(source, failure)),
    }
}
