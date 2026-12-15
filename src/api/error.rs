//! Explicit normalization and resource failures.
use super::Issue;
use std::fmt;

/// Resource limit which was exceeded.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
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
/// and may change in any release. Match on the error variant and [`LimitKind`]
/// instead of parsing the message.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum NormalizeError {
    /// Empty/all-whitespace input or unsupported control/Bidi_Control characters.
    InvalidInput,
    /// Invalid hint range, content, overlap, or protected-expression boundary.
    InvalidHint,
    /// Bundled assets or project-owned patterns are inconsistent.
    InvalidConfiguration,
    /// A documented resource limit was exceeded.
    LimitExceeded(LimitKind),
    /// Cooperative cancellation or monotonic deadline.
    Cancelled,
    /// Strict-mode unresolved linguistic diagnostics.
    Unresolved(Vec<Issue>),
    /// Unexpected violated internal invariant.
    Internal,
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
            Self::Cancelled => "normalization was cancelled or its deadline expired",
            Self::Unresolved(_) => "strict normalization contains unresolved linguistic work",
            Self::Internal => "normalization invariant failed",
        };
        f.write_str(message)
    }
}

impl std::error::Error for NormalizeError {}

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
