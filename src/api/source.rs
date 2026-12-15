//! Public original-source coordinates.

/// Original-source half-open UTF-8 byte range.
///
/// Ranges are ordered lexicographically by `(start, end)`, not by containment.
/// Coordinates constructed by callers are unchecked; they need not be within a
/// particular string or on UTF-8 or grapheme boundaries.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[cfg_attr(feature = "serde", derive(serde::Serialize))]
pub struct SourceRange {
    pub(crate) start: usize,
    pub(crate) end: usize,
}

impl SourceRange {
    /// Construct unchecked coordinates, including empty or reversed ranges.
    ///
    /// Normalization validates hint coordinates against the original text.
    pub const fn new(start: usize, end: usize) -> Self {
        Self { start, end }
    }
    /// Inclusive start byte offset.
    pub const fn start(self) -> usize {
        self.start
    }
    /// Exclusive end byte offset.
    pub const fn end(self) -> usize {
        self.end
    }
    /// Number of bytes in the range, or zero if the range is reversed.
    pub const fn len(self) -> usize {
        self.end.saturating_sub(self.start)
    }
    /// Whether the range is empty or reversed (`start >= end`).
    pub const fn is_empty(self) -> bool {
        self.start >= self.end
    }
}

/// Convert coordinates without validating them against any text.
///
/// Use [`str::get`] to check bounds and UTF-8 boundaries before slicing.
/// This conversion preserves both offsets, even for a reversed range.
impl From<SourceRange> for core::ops::Range<usize> {
    fn from(range: SourceRange) -> Self {
        range.start..range.end
    }
}

#[cfg(test)]
mod tests {
    use std::{collections::HashSet, ops::Range};

    use super::SourceRange;

    #[test]
    fn byte_lengths_and_emptiness_cover_reversed_and_extreme_coordinates() {
        const CASES: [(SourceRange, usize, bool); 8] = [
            (SourceRange::new(4, 9), 5, false),
            (SourceRange::new(0, 0), 0, true),
            (SourceRange::new(42, 42), 0, true),
            (SourceRange::new(9, 4), 0, true),
            (SourceRange::new(usize::MAX, 0), 0, true),
            (SourceRange::new(usize::MAX, usize::MAX), 0, true),
            (SourceRange::new(0, usize::MAX), usize::MAX, false),
            (SourceRange::new(usize::MAX - 1, usize::MAX), 1, false),
        ];
        for (range, len, empty) in CASES {
            assert_eq!(range.len(), len, "{range:?}");
            assert_eq!(range.is_empty(), empty, "{range:?}");
        }
    }

    #[test]
    fn ordering_uses_start_then_end_and_hashing_respects_equality() {
        let earlier = SourceRange::new(1, 9);
        let shorter = SourceRange::new(2, 3);
        let longer = SourceRange::new(2, 4);
        let reversed = SourceRange::new(3, 1);
        let mut ranges = [longer, reversed, shorter, earlier, shorter];
        ranges.sort();
        assert_eq!(ranges, [earlier, shorter, shorter, longer, reversed]);
        let unique: HashSet<_> = ranges.into_iter().collect();
        assert_eq!(unique.len(), 4);
        assert!(unique.contains(&SourceRange::new(2, 3)));
    }

    #[test]
    fn conversion_preserves_offsets_without_certifying_text_boundaries() {
        for (start, end) in [(0, 0), (1, 3), (3, 1), (0, usize::MAX)] {
            let range = SourceRange::new(start, end);
            assert_eq!(Range::from(range), start..end);
        }
        let input = "\u{00fc}e\u{301}";
        assert_eq!(
            input.get(Range::from(SourceRange::new(0, 2))),
            Some("\u{00fc}")
        );
        assert_eq!(input.get(Range::from(SourceRange::new(1, 2))), None);
        assert_eq!(input.get(Range::from(SourceRange::new(3, 1))), None);
        assert_eq!(
            input.get(Range::from(SourceRange::new(0, usize::MAX))),
            None
        );
        assert_eq!(input.get(Range::from(SourceRange::new(2, 3))), Some("e"));
    }
}
