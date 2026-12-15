use crate::verbalize::Rendered;
use std::mem::size_of;
use unicode_segmentation::UnicodeSegmentation;

use crate::{
    AmbiguityPolicy, FallbackDiagnostic, Issue, IssueCategory, LimitKind, MAX_CANDIDATES,
    MAX_HINTS, MAX_INPUT_BYTES, MAX_RESULT_BYTES, NormalizeError, NormalizeOptions,
    NormalizeResult, Segment, SegmentKind, SourceRange, WorkControl, classify, resolution,
    resources::Resources, source_map::SourceMap, verbalize,
};
use crate::{
    domain::composite::{ComponentValue, Composite},
    interpretation::{Reading, Value},
};

#[derive(Default)]
struct ResultBudget {
    used: usize,
}

impl ResultBudget {
    fn charge(&mut self, bytes: usize) -> Result<(), NormalizeError> {
        self.used = self
            .used
            .checked_add(bytes)
            .filter(|used| *used <= MAX_RESULT_BYTES)
            .ok_or(NormalizeError::LimitExceeded(LimitKind::Result))?;
        Ok(())
    }
    fn segment(&mut self, text_bytes: usize) -> Result<(), NormalizeError> {
        // Text is owned once per segment and once again by normalized_text.
        self.charge(
            text_bytes
                .checked_mul(2)
                .and_then(|bytes| bytes.checked_add(size_of::<Segment>()))
                .ok_or(NormalizeError::LimitExceeded(LimitKind::Result))?,
        )
    }
    fn issue(&mut self) -> Result<(), NormalizeError> {
        self.charge(size_of::<Issue>())
    }
    fn text_allowance(&self) -> Result<usize, NormalizeError> {
        MAX_RESULT_BYTES
            .checked_sub(self.used)
            .and_then(|bytes| bytes.checked_sub(size_of::<Segment>()))
            .map(|bytes| bytes / 2)
            .ok_or(NormalizeError::LimitExceeded(LimitKind::Result))
    }
}

fn explanation(category: IssueCategory) -> &'static str {
    match category {
        IssueCategory::Ambiguous => "expression requires an explicit supported cue or hint",
        IssueCategory::InvalidExpression => "expression has an invalid value, grammar, or suffix",
        IssueCategory::ProtectedIdentifier => "structured identifier is preserved in full",
        IssueCategory::Unsupported => "expression is outside the bounded profile",
        IssueCategory::UnknownAbbreviation => "uppercase abbreviation is not approved",
    }
}

struct ResultBuilder<'a> {
    input: &'a str,
    budget: ResultBudget,
    segments: Vec<Segment>,
    issues: Vec<Issue>,
    fallbacks: Vec<FallbackDiagnostic>,
}

impl<'a> ResultBuilder<'a> {
    fn new(input: &'a str) -> Result<Self, NormalizeError> {
        let mut budget = ResultBudget::default();
        budget.charge(size_of::<NormalizeResult>())?;
        Ok(Self {
            input,
            budget,
            segments: Vec::new(),
            issues: Vec::new(),
            fallbacks: Vec::new(),
        })
    }

    fn push(&mut self, range: SourceRange, rendered: Rendered) -> Result<(), NormalizeError> {
        self.budget.segment(rendered.text.len())?;
        self.segments.push(Segment {
            range,
            kind: rendered.kind,
            text: rendered.text,
            rule_id: rendered.rule_id,
        });
        Ok(())
    }

    fn verbatim(&mut self, start: usize, end: usize) -> Result<(), NormalizeError> {
        if start == end {
            return Ok(());
        }
        if end - start > self.budget.text_allowance()? {
            return Err(NormalizeError::LimitExceeded(LimitKind::Result));
        }
        self.push(
            SourceRange::new(start, end),
            verbalize::render_component(&ComponentValue::Verbatim, &self.input[start..end]),
        )
    }

    fn fallback_reading(
        &mut self,
        request: &crate::interpretation::UnresolvedFinding,
        range: SourceRange,
        recognition: &str,
        control: &WorkControl,
    ) -> Result<Rendered, NormalizeError> {
        let input = self.input;
        self.budget.charge(size_of::<FallbackDiagnostic>())?;
        let leading_space = input[..range.start]
            .graphemes(true)
            .next_back()
            .is_some_and(|grapheme| grapheme.chars().any(char::is_alphanumeric));
        let trailing_space = input[range.end..]
            .graphemes(true)
            .next()
            .is_some_and(|grapheme| grapheme.chars().any(char::is_alphanumeric));
        let padding = usize::from(leading_space) + usize::from(trailing_space);
        let maximum = self
            .budget
            .text_allowance()?
            .checked_sub(padding)
            .ok_or(NormalizeError::LimitExceeded(LimitKind::Result))?;
        let (mut text, strategy) =
            resolution::render_fallback(request, recognition, maximum, control)?;
        if leading_space {
            text.insert(0, ' ');
        }
        if trailing_space {
            text.push(' ');
        }
        self.fallbacks.push(FallbackDiagnostic {
            range,
            attempted_class: request.class(),
            reason: request.reason(),
            original_category: request.category(),
            strategy,
        });
        Ok(Rendered::new(
            SegmentKind::Fallback,
            "source.fallback",
            text,
        ))
    }

    fn preserve(
        &mut self,
        range: SourceRange,
        category: IssueCategory,
    ) -> Result<Rendered, NormalizeError> {
        self.budget.issue()?;
        self.issues.push(Issue {
            range,
            category,
            explanation: explanation(category),
        });
        Ok(Rendered::new(
            SegmentKind::Unresolved,
            "source.unresolved",
            self.input[range.start..range.end].to_owned(),
        ))
    }

    fn composite(
        &mut self,
        value: &Composite,
        owner: SourceRange,
        source: &SourceMap<'_>,
        control: &WorkControl,
    ) -> Result<(), NormalizeError> {
        let mut cursor = owner.start;
        for component in &value.components {
            control.check()?;
            if component.range.start != cursor
                || component.range.start >= component.range.end
                || component.range.end > owner.end
            {
                return Err(NormalizeError::Internal);
            }
            let range = source
                .original(component.range)
                .map_err(|_| NormalizeError::Internal)?;
            if matches!(component.value, ComponentValue::Verbatim) {
                self.verbatim(range.start, range.end)?;
            } else {
                let rendered = verbalize::render_component(
                    &component.value,
                    &self.input[range.start..range.end],
                );
                self.push(range, rendered)?;
            }
            cursor = component.range.end;
        }
        if cursor != owner.end {
            return Err(NormalizeError::Internal);
        }
        Ok(())
    }

    fn finish(
        self,
        policy: AmbiguityPolicy,
        control: &WorkControl,
    ) -> Result<NormalizeResult, NormalizeError> {
        control.check()?;
        let Self {
            segments,
            issues,
            fallbacks,
            ..
        } = self;
        if policy == AmbiguityPolicy::Reject && !issues.is_empty() {
            return Err(NormalizeError::Unresolved(issues));
        }
        let length = segments.iter().map(|segment| segment.text.len()).sum();
        let mut normalized_text = String::with_capacity(length);
        for segment in &segments {
            control.check()?;
            normalized_text.push_str(&segment.text);
        }
        Ok(NormalizeResult {
            normalized_text,
            locale: "tr-TR",
            normalizer_id: crate::NORMALIZER_ID,
            complete: issues.is_empty(),
            segments,
            issues,
            fallbacks,
        })
    }
}

fn validate_input(input: &str, options: &NormalizeOptions) -> Result<(), NormalizeError> {
    if input.len() > MAX_INPUT_BYTES {
        return Err(NormalizeError::LimitExceeded(LimitKind::Input));
    }
    if options.hints.len() > MAX_HINTS {
        return Err(NormalizeError::LimitExceeded(LimitKind::Hints));
    }
    if input.trim().is_empty()
        || input.chars().any(|c| {
            (c.is_control() && !matches!(c, '\n' | '\r' | '\t'))
                || matches!(c, '\u{061c}' | '\u{200e}' | '\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
    {
        return Err(NormalizeError::InvalidInput);
    }
    Ok(())
}

fn check_work(candidates: &[classify::Candidate]) -> Result<(), NormalizeError> {
    let mut work_records = 0_usize;
    for candidate in candidates {
        let records = match &candidate.reading {
            Reading::Resolved(Value::Composite(value)) => value
                .components
                .iter()
                .filter(|part| !matches!(part.value, ComponentValue::Verbatim))
                .count()
                .max(1),
            _ => 1,
        };
        work_records = work_records
            .checked_add(records)
            .filter(|count| *count <= MAX_CANDIDATES)
            .ok_or(NormalizeError::LimitExceeded(LimitKind::Candidates))?;
    }
    Ok(())
}

pub(crate) fn run(
    input: &str,
    options: &NormalizeOptions,
    control: &WorkControl,
    rules: &Resources,
) -> Result<NormalizeResult, NormalizeError> {
    control.check()?;
    validate_input(input, options)?;
    let source = SourceMap::new(input, control)?;
    let hints = source.hints(&options.hints)?;
    let mut candidates = classify::collect(&source, &hints, rules, control)?;
    if options.ambiguity_policy == AmbiguityPolicy::Fallback {
        classify::supplement(&source, &mut candidates, control)?;
    }
    check_work(&candidates)?;
    let mut result = ResultBuilder::new(input)?;
    let mut cursor = 0;
    for candidate in candidates {
        control.check()?;
        let range = source
            .original(candidate.range)
            .map_err(|_| NormalizeError::Internal)?;
        if range.start < cursor || range.start >= range.end || range.end > input.len() {
            return Err(NormalizeError::Internal);
        }
        result.verbatim(cursor, range.start)?;
        cursor = range.end;
        let rendered = match resolution::select(&candidate.reading, options.ambiguity_policy) {
            resolution::Selected::Primary(Value::Composite(value)) => {
                result.composite(value, candidate.range, &source, control)?;
                continue;
            }
            resolution::Selected::Primary(value) => verbalize::render(value)?,
            resolution::Selected::Fallback(request) => result.fallback_reading(
                request,
                range,
                &source.text()[candidate.range.start..candidate.range.end],
                control,
            )?,
            resolution::Selected::Preserved(request) => {
                let category = request.category().ok_or(NormalizeError::Internal)?;
                result.preserve(range, category)?
            }
        };
        result.push(range, rendered)?;
    }
    result.verbatim(cursor, input.len())?;
    result.finish(options.ambiguity_policy, control)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn result_budget_exact_boundary_and_overflow() {
        let mut budget = ResultBudget::default();
        assert_eq!(budget.charge(MAX_RESULT_BYTES), Ok(()));
        assert_eq!(
            budget.charge(1),
            Err(NormalizeError::LimitExceeded(LimitKind::Result))
        );
        let mut budget = ResultBudget::default();
        assert_eq!(
            budget.charge(usize::MAX),
            Err(NormalizeError::LimitExceeded(LimitKind::Result))
        );
    }
}
