//! Validated money, measurements, percentages and contextual ranges.
mod percentage;
mod range;

pub(crate) use percentage::{PercentTail, percent, percent_body};
pub(crate) use range::NumericRange;

use super::lexicon::{self, Currency, Lexeme};
use crate::{
    IssueCategory,
    morphology::{Harmony, Inflection, Realization, Spoken, TailInflection, Word, case_inflection},
    notation::split_suffix,
    numerals::{self, Amount, Number},
};

#[derive(Clone, Debug)]
enum QuantityValue {
    Number(Number),
    Money(Amount, Currency),
}

/// A validated quantity tail: a derived `-lik` word or a nominal suffix family.
#[derive(Clone, Copy, Debug)]
enum QuantityTail {
    Derivation,
    Nominal(TailInflection),
}

#[derive(Clone, Debug)]
pub(crate) struct Quantity {
    value: QuantityValue,
    lexeme: Lexeme,
    prefix: Option<Lexeme>,
    tail: Option<QuantityTail>,
    /// A unit symbol accepts the written suffix in any harmony class; money,
    /// rates and spelled labels keep the strict allomorph check.
    tolerant_harmony: bool,
}

impl Quantity {
    pub(crate) fn parse(number: &str, label: &str) -> Result<Self, IssueCategory> {
        let (base, suffix) = split_suffix(label).ok_or(IssueCategory::InvalidExpression)?;
        Self::parse_with_suffix(number, base, suffix)
    }
    pub(crate) fn parse_with_suffix(
        number: &str,
        base: &str,
        suffix: Option<&str>,
    ) -> Result<Self, IssueCategory> {
        let invalid = IssueCategory::InvalidExpression;
        let tolerant_harmony = lexicon::unit(base).is_some() && Currency::parse(base).is_none();
        let (value, lexeme, prefix) = if let Some(currency) = Currency::parse(base) {
            (
                QuantityValue::Money(Amount::parse(number).ok_or(invalid)?, currency),
                currency.lexeme(base),
                None,
            )
        } else if let Some((prefix, lexeme)) = lexicon::rate(base) {
            (
                QuantityValue::Number(Number::parse(number).ok_or(invalid)?),
                lexeme,
                Some(prefix),
            )
        } else {
            (
                QuantityValue::Number(Number::parse(number).ok_or(invalid)?),
                lexicon::unit(base).ok_or(IssueCategory::Unsupported)?,
                None,
            )
        };
        let mut quantity = Self {
            value,
            lexeme,
            prefix,
            tail: None,
            tolerant_harmony,
        };
        quantity.tail = suffix
            .map(|suffix| quantity.select_tail(suffix))
            .transpose()?;
        Ok(quantity)
    }

    /// Validates the complete isolated leaf, without claiming arithmetic continuations.
    pub(crate) fn parse_operand(source: &str) -> Result<Self, IssueCategory> {
        let invalid = IssueCategory::InvalidExpression;
        if source.trim() != source {
            return Err(invalid);
        }
        if let Some(offset) = source.find(char::is_whitespace) {
            let label = &source[..offset];
            if crate::notation::label(label) {
                let number = source[offset..].trim();
                if matches!(label, "₺" | "$" | "€" | "£") {
                    let (body, suffix) = split_suffix(number).ok_or(invalid)?;
                    return Self::parse_with_suffix(body, label, suffix);
                }
                return Self::parse(number, label);
            }
        }
        let (body, suffix) = split_suffix(source).ok_or(invalid)?;
        if let Some((number, label)) = crate::notation::attached_quantity(body)
            && crate::notation::label(label)
        {
            return Self::parse_with_suffix(number.trim(), label, suffix);
        }
        if let Some(offset) = body.rfind(char::is_whitespace) {
            let label = &body[offset..].trim();
            if crate::notation::label(label) {
                return Self::parse_with_suffix(body[..offset].trim(), label, suffix);
            }
        }
        Err(invalid)
    }

    fn target_tail(&self, form: TailInflection) -> (&'static str, Word, TailInflection) {
        if let QuantityValue::Money(amount, currency) = &self.value {
            if amount.minor() != 0 {
                let minor = currency.minor();
                return (minor.output, minor.target, form);
            }
            if let Some(head) = currency.compound_head()
                && (form.has_possession() || form.has_plural())
            {
                let form = if form.has_possession() {
                    form
                } else {
                    form.with_compound_possession()
                };
                return (head.output, head.target, form);
            }
        }
        (self.lexeme.output, self.lexeme.target, form)
    }

    /// `-lik` names a new word, so a multi-word reading (a rate prefix or a
    /// compound label such as `°C`) cannot own one.
    fn admit_derived_tail(&self) -> Result<(), IssueCategory> {
        if self.is_money() || (self.prefix.is_none() && !self.lexeme.output.contains(' ')) {
            Ok(())
        } else {
            Err(IssueCategory::Unsupported)
        }
    }

    /// The word a `-lik` derivation attaches to, distinct from the money tail.
    fn derivation_lexeme(&self) -> Lexeme {
        if let QuantityValue::Money(_, currency) = &self.value
            && let Some(head) = currency.compound_head()
        {
            return head;
        }
        self.lexeme
    }

    fn select_tail(&self, suffix: &str) -> Result<QuantityTail, IssueCategory> {
        if !self.tolerant_harmony {
            return self.tail_for(self.lexeme.source, suffix);
        }
        for source in harmony_variants(self.lexeme.source) {
            match self.tail_for(source, suffix) {
                Ok(tail) => return Ok(tail),
                // The declared class found two analyses that speak differently.
                // That is a real ambiguity, not a class mismatch: a wrong class
                // must not replace it with a different reading.
                Err(IssueCategory::Ambiguous) => return Err(IssueCategory::Ambiguous),
                Err(IssueCategory::InvalidExpression) => {}
                Err(error) => return Err(error),
            }
        }
        Err(IssueCategory::InvalidExpression)
    }

    fn tail_for(&self, source: Word, suffix: &str) -> Result<QuantityTail, IssueCategory> {
        if source.strip_suffix_prefix(Inflection::Derivation, suffix) == Some("") {
            return self.admit_derived_tail().map(|()| QuantityTail::Derivation);
        }
        if let Some(case) = case_inflection(source, suffix) {
            return Ok(QuantityTail::Nominal(TailInflection::case(case)));
        }
        let mut selected = None;
        let mut realization: Option<(&str, Realization)> = None;
        let mut ambiguous = false;
        TailInflection::analyses(source, suffix, |form| {
            let (head, target, target_form) = self.target_tail(form);
            let candidate = target_form.realization(target);
            if realization
                .is_some_and(|(old_head, old)| old_head != head || !old.same_speech(candidate))
            {
                ambiguous = true;
            } else {
                selected.get_or_insert(form);
                realization = Some((head, candidate));
            }
        });
        if ambiguous {
            Err(IssueCategory::Ambiguous)
        } else {
            selected
                .map(QuantityTail::Nominal)
                .ok_or(IssueCategory::InvalidExpression)
        }
    }
    pub(crate) fn render(&self) -> Spoken {
        // A derived amount starts from the derivation head, so the text is built once
        // and the suffix is applied to the rendered head afterwards.
        let derived_head = match (self.tail, &self.value) {
            (Some(QuantityTail::Derivation), QuantityValue::Money(amount, _))
                if amount.minor() == 0 =>
            {
                Some(self.derivation_lexeme())
            }
            _ => None,
        };
        let mut spoken = match &self.value {
            QuantityValue::Number(number) => {
                let number = numerals::number(number).into_text();
                let text = if let Some(numerator) = self.prefix {
                    format!("{number} {} {}", numerator.output, self.lexeme.output)
                } else {
                    format!("{number} {}", self.lexeme.output)
                };
                Spoken::lexical(&text, self.lexeme.target)
            }
            QuantityValue::Money(amount, currency) => {
                let (major, major_tail) = match derived_head {
                    Some(lexeme) => (lexeme.output, lexeme.target),
                    None => {
                        let tail = match self.tail {
                            Some(QuantityTail::Nominal(tail)) => tail,
                            _ => TailInflection::default(),
                        };
                        let (output, target, _) = self.target_tail(tail);
                        if amount.minor() == 0 {
                            (output, target)
                        } else {
                            (self.lexeme.output, self.lexeme.target)
                        }
                    }
                };
                numerals::amount(amount, major, major_tail, currency.minor().target)
            }
        };
        if let Some(tail) = self.tail {
            match tail {
                QuantityTail::Derivation => spoken.inflect(Inflection::Derivation),
                QuantityTail::Nominal(tail) => self.target_tail(tail).2.apply(&mut spoken),
            }
        }
        spoken
    }
    pub(crate) fn is_money(&self) -> bool {
        matches!(self.value, QuantityValue::Money(..))
    }
}

/// The declared class first, then the other three. A surface that resolves under
/// the declared class keeps its reading; the rest only widen what the written
/// suffix admits.
fn harmony_variants(word: Word) -> [Word; 4] {
    let end = word.end();
    let mut classes = [
        Harmony::BackFlat,
        Harmony::FrontFlat,
        Harmony::BackRound,
        Harmony::FrontRound,
    ];
    if let Some(index) = classes.iter().position(|class| *class == word.harmony()) {
        classes.swap(0, index);
    }
    classes.map(|harmony| Word::new(word.text, harmony, end))
}

#[cfg(test)]
mod tests;
