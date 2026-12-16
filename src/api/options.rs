//! Caller intent and resolution options.
use super::SourceRange;

/// How unresolved linguistic expressions are handled.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
#[cfg_attr(feature = "serde", derive(serde::Serialize, serde::Deserialize))]
pub enum AmbiguityPolicy {
    /// Preserve source spans and return structured issues.
    #[default]
    Preserve,
    /// Return an error containing unresolved diagnostics, without partial output.
    Reject,
    /// Render unresolved source faithfully and report handled fallback diagnostics.
    Fallback,
}

/// Explicit interpretation of a whole original-source span.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "serde", derive(serde::Serialize, serde::Deserialize))]
pub enum HintKind {
    /// An exact integer, including valid grouping and explicit zero-padding intent.
    Cardinal,
    /// ASCII digits, optional initial plus, and space/dot/slash/hyphen/parentheses.
    Digits,
    /// A valid numeric Gregorian date.
    Date,
    /// A valid 24-hour clock.
    Time,
    /// Explicit ordinal intent on a numeric period or ordinal suffix expression.
    Ordinal,
    /// Canonical uppercase Roman numeral; period establishes ordinal intent.
    Roman,
    /// Exact bounded numeric endpoints with optional quantity context.
    Range,
    /// Turkish national or +90 telephone reading.
    Telephone,
    /// Supported whole ASCII address or cued/hinted bare domain.
    Electronic,
}

/// Caller intent at original grapheme-safe byte coordinates.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Hint {
    pub(crate) range: SourceRange,
    pub(crate) kind: HintKind,
}

impl Hint {
    /// Create a hint; normalization validates coordinates, overlap, and content.
    pub const fn new(range: SourceRange, kind: HintKind) -> Self {
        Self { range, kind }
    }
    /// Original-source range.
    pub const fn range(self) -> SourceRange {
        self.range
    }
    /// Requested interpretation.
    pub const fn kind(self) -> HintKind {
        self.kind
    }
}

/// Per-call options. Source-faithful fallback is opt-in.
///
/// Start from [`Default`] (Preserve, no hints) and chain `with_*` methods.
///
/// ```
/// use normalizer_tr::{AmbiguityPolicy, Hint, HintKind, NormalizeOptions, SourceRange};
///
/// let options = NormalizeOptions::default()
///     .with_ambiguity_policy(AmbiguityPolicy::Fallback)
///     .with_hints([Hint::new(SourceRange::new(0, 2), HintKind::Roman)]);
/// assert_eq!(options.ambiguity_policy(), AmbiguityPolicy::Fallback);
/// assert_eq!(options.hints().len(), 1);
/// ```
#[derive(Clone, Debug, Default)]
pub struct NormalizeOptions {
    /// Preserve by default; explicitly reject or apply source-faithful fallback.
    pub ambiguity_policy: AmbiguityPolicy,
    /// Non-overlapping, whole-expression hints in original-source coordinates.
    pub hints: Vec<Hint>,
}

impl NormalizeOptions {
    /// Replace the ambiguity policy.
    #[must_use]
    pub const fn with_ambiguity_policy(mut self, policy: AmbiguityPolicy) -> Self {
        self.ambiguity_policy = policy;
        self
    }
    /// Replace all hints. A `Vec` is moved without copying.
    ///
    /// Hints are not validated here; normalization validates their coordinates,
    /// overlap and content against the input.
    #[must_use]
    pub fn with_hints(mut self, hints: impl Into<Vec<Hint>>) -> Self {
        self.hints = hints.into();
        self
    }
    /// Selected ambiguity policy.
    pub const fn ambiguity_policy(&self) -> AmbiguityPolicy {
        self.ambiguity_policy
    }
    /// Hints in caller order.
    pub fn hints(&self) -> &[Hint] {
        &self.hints
    }
}

#[cfg(test)]
mod tests {
    use super::{AmbiguityPolicy, Hint, HintKind, NormalizeOptions};
    use crate::SourceRange;

    #[test]
    fn defaults_preserve_without_hints() {
        let options = NormalizeOptions::default();
        assert_eq!(options.ambiguity_policy(), AmbiguityPolicy::Preserve);
        assert!(options.hints().is_empty());
    }

    #[test]
    fn builders_replace_values_without_validating_hints() {
        let reversed = Hint::new(SourceRange::new(9, 2), HintKind::Cardinal);
        let roman = Hint::new(SourceRange::new(0, 2), HintKind::Roman);
        let options = NormalizeOptions::default()
            .with_ambiguity_policy(AmbiguityPolicy::Reject)
            .with_hints(vec![reversed, reversed])
            .with_ambiguity_policy(AmbiguityPolicy::Fallback)
            .with_hints([roman]);
        assert_eq!(options.ambiguity_policy(), AmbiguityPolicy::Fallback);
        assert_eq!(options.hints(), [roman]);
        let unchecked = NormalizeOptions::default().with_hints(vec![reversed]);
        assert_eq!(unchecked.hints(), [reversed]);
    }
}
