mod division;
mod electronic;
mod hints;
mod identifiers;
mod lexical;
mod numeric;
mod products;
mod pronunciation;
mod quantities;

use super::{
    boundaries::{Boundaries, Claim},
    context,
    scan::{self, Token},
    temporal,
};
use crate::{
    FallbackClass, IssueCategory, NormalizeError, WorkControl,
    domain::numeric::Numeric,
    interpretation::{UnresolvedFinding, Value},
    notation as numbers,
};
pub(super) use division::BlockedDivision;
pub(super) use hints::hint;

struct Attempt {
    outcome: Result<Value, IssueCategory>,
    /// Inclusive token index, unlike Claim::next.
    end: usize,
}

impl Attempt {
    fn new(outcome: Result<Value, IssueCategory>, end: usize) -> Self {
        Self { outcome, end }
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

fn admit_catalog(
    ctx: &Context<'_>,
    index: usize,
    bounds: &Boundaries<'_>,
    attempt: Attempt,
) -> Option<Attempt> {
    let end = attempt.end;
    if bounds.catalog_allowed(index, end) {
        return Some(attempt);
    }
    if attempt.outcome.is_err() {
        let source = &ctx.text[ctx.tokens[index].range.start..ctx.tokens[end].range.end];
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
}

pub(super) struct ReaderMatch<'a> {
    pub(super) reading: super::Reading,
    pub(super) claim: Claim,
    pub(super) blocked_division: Option<BlockedDivision<'a>>,
}

impl ReaderMatch<'_> {
    pub(super) fn new(reading: super::Reading, claim: Claim) -> Self {
        Self {
            reading,
            claim,
            blocked_division: None,
        }
    }
}

/// A matched invalid span seals its source. Only an ambiguous Roman letter
/// with no cue can yield to a certified standalone letter.
pub(super) fn read<'a>(
    ctx: &Context<'a>,
    index: usize,
    bounds: &Boundaries<'_>,
    control: &WorkControl,
    capture_division: bool,
) -> Result<Option<ReaderMatch<'a>>, NormalizeError> {
    let reading = read_by_priority(ctx, index, bounds, control)?;
    if reading.is_none()
        && let Some((reading, blocked_division)) = token(ctx, index, capture_division)
    {
        return Ok(Some(ReaderMatch {
            reading,
            claim: bounds.claim(index, index)?,
            blocked_division,
        }));
    }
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
        return Ok(Some(ReaderMatch::new(
            super::Reading::Resolved(Value::Letter(letter)),
            claim,
        )));
    }
    Ok(reading.map(|(reading, claim)| ReaderMatch::new(reading, claim)))
}

fn read_by_priority(
    ctx: &Context<'_>,
    index: usize,
    bounds: &Boundaries<'_>,
    control: &WorkControl,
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
        let Attempt {
            outcome: reading,
            end,
        } = attempt;
        let source = &ctx.text[ctx.tokens[index].range.start..ctx.tokens[end].range.end];
        (interpret(reading, source, class), end)
    };
    let priority = electronic::whole(ctx, index)
        .map(|attempt| annotate(attempt, FallbackClass::Electronic))
        .or_else(|| {
            pronunciation::read(ctx, index)
                .and_then(|attempt| admit_catalog(ctx, index, bounds, attempt))
                .map(|attempt| annotate(attempt, FallbackClass::Pronunciation))
        })
        .or_else(|| {
            lexical::read(ctx, index)
                .and_then(|attempt| admit_catalog(ctx, index, bounds, attempt))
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
        let Attempt {
            outcome: reading,
            end,
        } = found.attempt;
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
                    Attempt::new(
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
                    Attempt::new(Err(IssueCategory::Unsupported), end),
                    FallbackClass::Expression,
                )
            })
        })
        .or_else(|| {
            quantities::unsupported(ctx, index)
                .map(|attempt| annotate(attempt, FallbackClass::Quantity))
        })
        .map(claim)
        .transpose()
}

fn token<'a>(
    ctx: &Context<'a>,
    index: usize,
    capture_division: bool,
) -> Option<(super::Reading, Option<BlockedDivision<'a>>)> {
    let token = ctx.tokens[index];
    let unresolved = |class, category| {
        super::Reading::Unresolved(UnresolvedFinding::unresolved(token.text, class, category))
    };
    if scan::identifier(token.text) {
        return Some((
            unresolved(
                FallbackClass::Identifier,
                IssueCategory::ProtectedIdentifier,
            ),
            None,
        ));
    }
    if token.text.contains([':', '.', '-', '/']) && token.text.chars().any(char::is_numeric) {
        if let Some((reading, class)) = temporal::recognize(ctx.text, ctx.tokens, index) {
            let reading = match reading {
                Ok(value) => super::Reading::Resolved(value),
                Err(failure) => super::Reading::Unresolved(UnresolvedFinding::temporal(
                    token.text, class, failure,
                )),
            };
            return Some((reading, None));
        }
        return Some(division::read(ctx, index, capture_division));
    }
    if token.text.starts_with('%') || token.text.chars().any(char::is_numeric) {
        return Some((automatic_number(token.text), None));
    }
    None
}

fn automatic_number(source: &str) -> super::Reading {
    match Numeric::automatic(source) {
        Ok(value) => super::Reading::Resolved(Value::Numeric(value)),
        Err(failure) => super::Reading::Unresolved(UnresolvedFinding::numeric(source, failure)),
    }
}
