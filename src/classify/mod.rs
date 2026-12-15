mod addresses;
mod boundaries;
mod context;
mod readers;
mod scan;
mod symbols;
mod temporal;

use crate::{
    Hint, HintKind, LimitKind, MAX_CANDIDATES, NormalizeError, SourceRange, WorkControl,
    resources::Resources, source_map::SourceMap,
};
use boundaries::{Boundaries, Claim, overlaps_hint};
use readers::{Context, ReaderMatch};
pub(crate) use symbols::supplement;

pub(crate) struct Candidate {
    pub(crate) range: SourceRange,
    pub(crate) reading: Reading,
}

pub(crate) use crate::interpretation::Reading;

fn push(
    candidates: &mut Vec<Candidate>,
    claim: Claim,
    reading: Reading,
) -> Result<(), NormalizeError> {
    push_candidate(
        candidates,
        Candidate {
            range: claim.range,
            reading,
        },
    )
}

fn push_candidate(
    candidates: &mut Vec<Candidate>,
    candidate: Candidate,
) -> Result<(), NormalizeError> {
    if candidates.len() == MAX_CANDIDATES {
        return Err(NormalizeError::LimitExceeded(LimitKind::Candidates));
    }
    candidates.push(candidate);
    Ok(())
}

pub(crate) fn collect(
    source: &SourceMap,
    hints: &[Hint],
    resources: &Resources,
    control: &WorkControl,
) -> Result<Vec<Candidate>, NormalizeError> {
    let text = source.text();
    let scanned = scan::tokens(source, resources, control)?;
    let tokens = scanned.tokens;
    let address_fields = addresses::collect(text, control)?;
    let phone_like = scan::phones(text, &tokens, resources, control)?;
    let bounds = Boundaries::new(&tokens, &phone_like, &scanned.catalog_groups);
    let mut address_fields = address_fields
        .into_iter()
        .map(|field| {
            let start = bounds.next_at(field.range.start);
            (field, start)
        })
        .peekable();
    let mut candidates: Vec<Candidate> = Vec::new();
    let mut index = 0;
    let mut hint_index = 0;
    let mut blocked_division: Option<readers::BlockedDivision<'_>> = None;
    // A settled owner (address field, accepted hint, resolved reading) ends the
    // slash chain when it is behind the division that follows it.
    let mut settled_end = 0;
    while index < tokens.len() {
        control.check()?;
        let previous_division = blocked_division.take();
        let address = if address_fields
            .peek()
            .is_some_and(|(field, _)| field.range.start == tokens[index].range.start)
        {
            address_fields.next().map(|(field, _)| field)
        } else {
            None
        };
        // Independent address owners bound lookahead before any reader is invoked.
        let end = address_fields
            .peek()
            .map_or(tokens.len(), |(_, start)| *start);
        if end <= index {
            return Err(NormalizeError::Internal);
        }
        let source_end = tokens
            .get(end)
            .map_or(text.len(), |token| token.range.start);
        let ctx = Context {
            text: &text[..source_end],
            tokens: &tokens[..end],
            settled_end,
        };
        let address = address.map(|field| {
            ReaderMatch::new(
                field.reading,
                Claim {
                    range: field.range,
                    next: bounds.next_at(field.range.end),
                },
            )
        });
        if let Some(hint) = hints
            .get(hint_index)
            .filter(|h| h.range.start <= tokens[index].range.start)
        {
            let detected = match address {
                Some(field) => Some(field.claim),
                None => {
                    readers::read(&ctx, index, &bounds, control, false)?.map(|found| found.claim)
                }
            };
            let claim = bounds.hint_claim(*hint, detected.as_ref())?;
            let text = &text[claim.range.start..claim.range.end];
            let following_ile = crate::classify::temporal::between_follows(
                source.text(),
                &tokens,
                claim.next.saturating_sub(1),
            );
            let value =
                readers::hint(text, hint.kind, following_ile).ok_or(NormalizeError::InvalidHint)?;
            if hint.kind == HintKind::Digits
                && let Some(blocked) = previous_division
                && let Some(reading) = blocked.resolve(claim.range)
            {
                candidates
                    .last_mut()
                    .ok_or(NormalizeError::Internal)?
                    .reading = reading;
            }
            index = claim.next;
            settled_end = claim.range.end;
            push(&mut candidates, claim, Reading::Resolved(value))?;
            hint_index += 1;
            continue;
        }
        if hints
            .get(hint_index)
            .is_some_and(|h| h.range.start < tokens[index].range.end)
        {
            return Err(NormalizeError::InvalidHint);
        }
        let is_address = address.is_some();
        let found = if is_address {
            address
        } else {
            let capture_division = hints
                .get(hint_index)
                .is_some_and(|hint| hint.kind == HintKind::Digits);
            readers::read(&ctx, index, &bounds, control, capture_division)?
        };
        let Some(found) = found else {
            index += 1;
            continue;
        };
        if overlaps_hint(hints, found.claim.range) {
            return Err(NormalizeError::InvalidHint);
        }
        index = found.claim.next;
        if is_address || matches!(&found.reading, Reading::Resolved(_)) {
            settled_end = found.claim.range.end;
        }
        // Only the immediately following token can release the last candidate.
        blocked_division = found.blocked_division;
        push(&mut candidates, found.claim, found.reading)?;
    }
    if hint_index != hints.len() {
        return Err(NormalizeError::InvalidHint);
    }
    if address_fields.next().is_some() {
        return Err(NormalizeError::Internal);
    }
    Ok(candidates)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::interpretation::UnresolvedFinding;
    #[test]
    fn candidate_limit_accepts_exact_boundary() {
        let mut candidates = Vec::new();
        for _ in 0..MAX_CANDIDATES {
            assert!(
                push(
                    &mut candidates,
                    Claim {
                        range: SourceRange::new(0, 1),
                        next: 1
                    },
                    Reading::Unresolved(UnresolvedFinding::unresolved(
                        "1.234",
                        crate::FallbackClass::Number,
                        crate::IssueCategory::Ambiguous
                    ))
                )
                .is_ok()
            );
        }
        assert!(matches!(
            push(
                &mut candidates,
                Claim {
                    range: SourceRange::new(0, 1),
                    next: 1
                },
                Reading::Unresolved(UnresolvedFinding::unresolved(
                    "1.234",
                    crate::FallbackClass::Number,
                    crate::IssueCategory::Ambiguous
                ))
            ),
            Err(NormalizeError::LimitExceeded(LimitKind::Candidates))
        ));
    }
}
