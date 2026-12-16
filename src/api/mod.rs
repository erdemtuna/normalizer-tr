//! Public contract facade; crate-root import paths remain unchanged.

/// Generate `as_str` and a crate-private `ALL` table from one variant list.
///
/// The `match` is exhaustive, so a new variant fails to compile until it is
/// labelled here, and `ALL` is complete by construction.
macro_rules! labels {
    ($ty:ident { $($variant:ident => $label:literal),+ $(,)? }) => {
        impl $ty {
            #[cfg_attr(not(test), allow(dead_code))]
            pub(crate) const ALL: &'static [Self] = &[$(Self::$variant),+];
            /// Stable snake_case label; the Python binding reports it. Where the enum
            /// serializes with Serde, it uses the variant name instead.
            pub const fn as_str(self) -> &'static str {
                match self {
                    $(Self::$variant => $label),+
                }
            }
        }
    };
}

mod control;
mod diagnostics;
mod error;
mod options;
mod result;
mod source;

pub use control::WorkControl;
pub use diagnostics::{
    FallbackClass, FallbackDiagnostic, FallbackReason, FallbackStrategy, Issue, IssueCategory,
};
pub use error::{LimitKind, NormalizeError};
pub use options::{AmbiguityPolicy, Hint, HintKind, NormalizeOptions};
pub use result::{NormalizeResult, Segment, SegmentKind};
pub use source::SourceRange;

#[cfg(test)]
mod tests {
    use super::{
        FallbackClass, FallbackReason, FallbackStrategy, IssueCategory, LimitKind, NormalizeError,
        SegmentKind, error::every_error,
    };
    use std::{collections::HashSet, fmt::Debug};

    /// Shared with the Python, TypeScript and measurement-tool parity checks.
    const LABEL_MANIFEST: &str = include_str!("../../tests/fixtures/labels.json");

    fn label_list<T: Copy>(all: &[T], as_str: fn(T) -> &'static str) -> Vec<&'static str> {
        all.iter().map(|&value| as_str(value)).collect()
    }

    fn snake_case(name: &str) -> String {
        let mut label = String::with_capacity(name.len() + 4);
        for (index, c) in name.char_indices() {
            if c.is_ascii_uppercase() && index > 0 {
                label.push('_');
            }
            label.push(c.to_ascii_lowercase());
        }
        label
    }

    fn assert_labels<T: Copy + Debug>(all: &[T], as_str: fn(T) -> &'static str) {
        let mut seen = HashSet::new();
        for &value in all {
            let label = as_str(value);
            assert_eq!(label, snake_case(&format!("{value:?}")), "{value:?}");
            assert!(seen.insert(label), "duplicate label {label}");
        }
    }

    #[test]
    fn labels_are_unique_snake_case_variant_names() {
        assert_labels(SegmentKind::ALL, SegmentKind::as_str);
        assert_labels(IssueCategory::ALL, IssueCategory::as_str);
        assert_labels(FallbackClass::ALL, FallbackClass::as_str);
        assert_labels(FallbackReason::ALL, FallbackReason::as_str);
        assert_labels(FallbackStrategy::ALL, FallbackStrategy::as_str);
        assert_labels(LimitKind::ALL, LimitKind::as_str);
    }

    #[test]
    fn error_codes_are_unique_snake_case_variant_names() {
        let mut seen = HashSet::new();
        for error in every_error() {
            let debug = format!("{error:?}");
            let variant = debug.split('(').next().unwrap_or_default();
            assert_eq!(error.code(), snake_case(variant), "{debug}");
            assert!(seen.insert(error.code()), "duplicate code {}", error.code());
        }
    }

    #[test]
    fn labels_match_the_shared_manifest() {
        let manifest: serde_json::Value = serde_json::from_str(LABEL_MANIFEST).unwrap();
        let errors = every_error();
        let expected = [
            (
                "segment_kind",
                label_list(SegmentKind::ALL, SegmentKind::as_str),
            ),
            (
                "issue_category",
                label_list(IssueCategory::ALL, IssueCategory::as_str),
            ),
            (
                "fallback_class",
                label_list(FallbackClass::ALL, FallbackClass::as_str),
            ),
            (
                "fallback_reason",
                label_list(FallbackReason::ALL, FallbackReason::as_str),
            ),
            (
                "fallback_strategy",
                label_list(FallbackStrategy::ALL, FallbackStrategy::as_str),
            ),
            ("limit_kind", label_list(LimitKind::ALL, LimitKind::as_str)),
            (
                "error_code",
                errors.iter().map(NormalizeError::code).collect(),
            ),
        ];
        let mut keys: Vec<_> = manifest
            .as_object()
            .unwrap()
            .keys()
            .map(String::as_str)
            .collect();
        keys.sort_unstable();
        let mut expected_keys: Vec<_> = expected.iter().map(|(key, _)| *key).collect();
        expected_keys.sort_unstable();
        assert_eq!(keys, expected_keys);
        for (key, labels) in expected {
            assert_eq!(manifest[key], serde_json::json!(labels), "{key}");
        }
    }

    /// Binding parity checks derive Serde names from the labels; pin that bridge.
    #[cfg(feature = "serde")]
    #[test]
    fn serde_names_are_pascal_case_labels() {
        fn pascal_case(label: &str) -> String {
            label
                .split('_')
                .map(|word| {
                    let mut chars = word.chars();
                    chars.next().map_or_else(String::new, |first| {
                        first.to_ascii_uppercase().to_string() + chars.as_str()
                    })
                })
                .collect()
        }
        fn check<T: Copy + Debug + serde::Serialize>(all: &[T], as_str: fn(T) -> &'static str) {
            for &value in all {
                let serialized = serde_json::to_value(value).unwrap();
                assert_eq!(serialized, pascal_case(as_str(value)), "{value:?}");
            }
        }
        check(SegmentKind::ALL, SegmentKind::as_str);
        check(IssueCategory::ALL, IssueCategory::as_str);
        check(FallbackClass::ALL, FallbackClass::as_str);
        check(FallbackReason::ALL, FallbackReason::as_str);
        check(FallbackStrategy::ALL, FallbackStrategy::as_str);
        check(LimitKind::ALL, LimitKind::as_str);
    }
}
