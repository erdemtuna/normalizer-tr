//! Explicit normalization and resource failures.
use super::Issue;
use std::fmt;

/// Resource limit which was exceeded.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "serde", derive(serde::Serialize))]
#[non_exhaustive]
pub enum LimitKind {
    /// Original UTF-8 input length.
    Input,
    /// Hint count.
    Hints,
    /// Candidate work records.
    Candidates,
    /// Logical owned result allocation.
    Result,
}

labels!(LimitKind {
    Input => "input",
    Hints => "hints",
    Candidates => "candidates",
    Result => "result",
});

impl LimitKind {
    const fn resource(self) -> &'static str {
        match self {
            Self::Input => "input length",
            Self::Hints => "hint count",
            Self::Candidates => "candidate records",
            Self::Result => "result allocation",
        }
    }
}

/// Explicit input, policy, resource, control, or engine failure.
///
/// [`Display`](fmt::Display) messages are human-readable, not a stable contract,
/// and may change in any release. Match on the error variant and [`LimitKind`],
/// or use the stable [`code`](Self::code), instead of parsing the message.
#[derive(Clone, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum NormalizeError {
    /// Empty/all-whitespace input or unsupported control/Bidi_Control characters.
    InvalidInput,
    /// Invalid hint range, content, overlap, or protected-expression boundary.
    InvalidHint,
    /// Bundled assets or project-owned patterns are inconsistent.
    InvalidConfiguration,
    /// A documented resource limit was exceeded.
    LimitExceeded(LimitKind),
    /// Explicit cooperative cancellation through [`WorkControl::cancel`].
    ///
    /// [`WorkControl::cancel`]: crate::WorkControl::cancel
    Cancelled,
    /// The monotonic deadline expired before work finished.
    ///
    /// Explicit cancellation takes precedence when both conditions hold.
    DeadlineExceeded,
    /// Strict-mode unresolved linguistic diagnostics.
    Unresolved(Vec<Issue>),
    /// Unexpected violated internal invariant.
    Internal,
}

impl NormalizeError {
    /// Stable snake_case error code, such as `"limit_exceeded"`; the Python
    /// binding reports it as `code`.
    ///
    /// The code identifies the variant only; read [`LimitKind`] or the
    /// unresolved issues from the variant itself.
    pub const fn code(&self) -> &'static str {
        match self {
            Self::InvalidInput => "invalid_input",
            Self::InvalidHint => "invalid_hint",
            Self::InvalidConfiguration => "invalid_configuration",
            Self::LimitExceeded(_) => "limit_exceeded",
            Self::Cancelled => "cancelled",
            Self::DeadlineExceeded => "deadline_exceeded",
            Self::Unresolved(_) => "unresolved",
            Self::Internal => "internal",
        }
    }
}

impl fmt::Display for NormalizeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let message = match self {
            Self::InvalidInput => "input is empty, whitespace-only, or contains forbidden controls",
            Self::InvalidHint => "hint is not a valid whole-expression original-source range",
            Self::InvalidConfiguration => "built-in normalizer configuration is invalid",
            Self::LimitExceeded(kind) => {
                return write!(
                    f,
                    "normalization resource limit exceeded: {}",
                    kind.resource()
                );
            }
            Self::Cancelled => "normalization was cancelled",
            Self::DeadlineExceeded => "normalization deadline expired",
            Self::Unresolved(_) => "strict normalization contains unresolved linguistic work",
            Self::Internal => "normalization invariant failed",
        };
        f.write_str(message)
    }
}

impl std::error::Error for NormalizeError {}

/// One value of every error variant, for label tests.
#[cfg(test)]
pub(crate) fn every_error() -> [NormalizeError; 8] {
    let errors = [
        NormalizeError::InvalidInput,
        NormalizeError::InvalidHint,
        NormalizeError::InvalidConfiguration,
        NormalizeError::LimitExceeded(LimitKind::Input),
        NormalizeError::Cancelled,
        NormalizeError::DeadlineExceeded,
        NormalizeError::Unresolved(Vec::new()),
        NormalizeError::Internal,
    ];
    for error in &errors {
        // No wildcard: a new variant fails to compile here. Add it to this match
        // and to the array above, so its code is tested.
        match error {
            NormalizeError::InvalidInput
            | NormalizeError::InvalidHint
            | NormalizeError::InvalidConfiguration
            | NormalizeError::LimitExceeded(_)
            | NormalizeError::Cancelled
            | NormalizeError::DeadlineExceeded
            | NormalizeError::Unresolved(_)
            | NormalizeError::Internal => {}
        }
    }
    errors
}

#[cfg(test)]
mod tests {
    use super::{LimitKind, NormalizeError};

    #[test]
    fn limit_messages_identify_the_bounded_resource() {
        let cases = [
            (LimitKind::Input, "input length"),
            (LimitKind::Hints, "hint count"),
            (LimitKind::Candidates, "candidate records"),
            (LimitKind::Result, "result allocation"),
        ];
        let messages = cases.map(|(kind, resource)| {
            let message = NormalizeError::LimitExceeded(kind).to_string();
            assert!(message.contains(resource), "{kind:?}: {message}");
            message
        });
        for (index, message) in messages.iter().enumerate() {
            assert!(!messages[..index].contains(message), "{message}");
        }
    }
}
