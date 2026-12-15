//! Validated numeric endpoints with optional approved unit or noun context.
use crate::{
    IssueCategory,
    domain::lexicon::{self, Lexeme},
    numerals::{self, Number},
};

#[derive(Clone, Debug)]
pub(crate) struct NumericRange {
    start: Number,
    end: Number,
    context: Option<RangeContext>,
}

#[derive(Clone, Debug)]
enum RangeContext {
    Unit(Lexeme),
    Noun(String),
}

impl RangeContext {
    fn parse(text: &str) -> Option<Self> {
        if let Some(unit) = lexicon::unit(text) {
            return Some(Self::Unit(unit));
        }
        lexicon::range_noun(text).then(|| Self::Noun(text.to_owned()))
    }

    fn output(&self) -> &str {
        match self {
            Self::Unit(unit) => unit.output,
            Self::Noun(noun) => noun,
        }
    }
}

impl NumericRange {
    /// An unknown label leaves the source unclaimed; a known one owns invalid endpoints.
    pub(crate) fn contextual(text: &str, label: &str) -> Option<Result<Self, IssueCategory>> {
        let context = RangeContext::parse(label)?;
        Some(
            Self::endpoints(text)
                .map(|(start, end)| Self {
                    start,
                    end,
                    context: Some(context),
                })
                .ok_or(IssueCategory::InvalidExpression),
        )
    }

    pub(crate) fn parse(text: &str, context: Option<&str>) -> Option<Self> {
        let (start, end) = Self::endpoints(text)?;
        let context = match context {
            Some(label) => Some(RangeContext::parse(label)?),
            None => None,
        };
        Some(Self {
            start,
            end,
            context,
        })
    }

    fn endpoints(text: &str) -> Option<(Number, Number)> {
        let mut found = None;
        for (offset, ch) in text.char_indices() {
            if !matches!(ch, '-' | '–') || offset == 0 {
                continue;
            }

            if let (Some(start), Some(end)) = (
                Number::parse(text[..offset].trim()),
                Number::parse(text[offset + ch.len_utf8()..].trim()),
            ) {
                if found.is_some() {
                    return None;
                }
                found = Some((start, end));
            }
        }
        found
    }

    pub(crate) fn render(&self) -> String {
        let mut result = format!(
            "{} ila {}",
            numerals::number(&self.start).into_text(),
            numerals::number(&self.end).into_text()
        );
        if let Some(context) = &self.context {
            result.push(' ');
            result.push_str(context.output());
        }
        result
    }
}
