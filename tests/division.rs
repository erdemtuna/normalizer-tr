//! Compact division read as written, with component source coordinates.
use normalizer_tr::{
    AmbiguityPolicy, FallbackClass, Hint, HintKind, IssueCategory, NormalizeError,
    NormalizeOptions, Normalizer, SegmentKind, SourceRange,
};

fn options(policy: AmbiguityPolicy) -> NormalizeOptions {
    NormalizeOptions::default().with_ambiguity_policy(policy)
}

#[test]
fn compact_division_is_read_as_written_in_every_policy() {
    let n = Normalizer::new().unwrap();
    for (source, expected) in [
        ("3/4", "üç bölü dört"),
        ("3/4 pizza", "üç bölü dört pizza"),
        ("pizzanın 3/4'ü", "pizzanın üç bölü dördü"),
        ("3/4'ten", "üç bölü dörtten"),
        ("(1/2)", "(bir bölü iki)"),
        (
            "3/4, 1/2 ve 2/3.",
            "üç bölü dört, bir bölü iki ve iki bölü üç.",
        ),
        ("24/7", "yirmi dört bölü yedi"),
        ("0/5", "sıfır bölü beş"),
        ("3/0", "üç bölü sıfır"),
    ] {
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let r = n.normalize(source, &options(policy)).unwrap();
            assert_eq!(r.normalized_text(), expected, "{source} {policy:?}");
            assert!(r.complete() && r.issues().is_empty() && r.fallbacks().is_empty());
            let mut cursor = 0;
            for segment in r.segments() {
                assert_eq!(segment.range().start(), cursor);
                cursor = segment.range().end();
                assert!(source.is_char_boundary(cursor));
            }
            assert_eq!(cursor, source.len());
        }
    }
}

#[test]
fn division_components_partition_the_original_source() {
    let source = "ö 12/4'ü";
    let r = Normalizer::new()
        .unwrap()
        .normalize(source, &NormalizeOptions::default())
        .unwrap();
    let records: Vec<_> = r
        .segments()
        .iter()
        .map(|s| (s.range(), s.kind(), s.text(), s.rule_id()))
        .collect();
    assert_eq!(
        records[1..],
        [
            (
                SourceRange::new(3, 5),
                SegmentKind::Cardinal,
                "on iki",
                "number"
            ),
            (
                SourceRange::new(5, 6),
                SegmentKind::Symbol,
                " bölü ",
                "expression.division"
            ),
            (
                SourceRange::new(6, 10),
                SegmentKind::Cardinal,
                "dördü",
                "number"
            ),
        ]
    );
}

#[test]
fn other_slash_notation_is_not_division() {
    let n = Normalizer::new().unwrap();
    for source in [
        "03/04",
        "1/2/3",
        "3/4/",
        "3/4 /",
        "3/4 /5",
        "-3/4",
        "3/-4",
        "1,5/2",
        "1.000/3",
        "3 / 4",
        "3/4 kg",
        "3/x",
        "x/4",
        "3/4x",
        "2/3'si",
        "3/4'üncü",
        "14/03/2026",
        "1/1000000000000000",
    ] {
        let r = n
            .normalize(source, &options(AmbiguityPolicy::Preserve))
            .unwrap();
        assert!(!r.complete(), "{source}");
        assert_eq!(r.normalized_text(), source);
        let fallback = n
            .normalize(source, &options(AmbiguityPolicy::Fallback))
            .unwrap();
        assert!(!fallback.normalized_text().contains("bölü"), "{source}");
    }
}

#[test]
fn malformed_slash_continuations_stay_unresolved_in_every_policy() {
    let n = Normalizer::new().unwrap();
    for (source, issue_ranges, fallback_ranges, fallback_text) in [
        (
            "3/4 /",
            vec![SourceRange::new(0, 3)],
            vec![SourceRange::new(0, 3), SourceRange::new(4, 5)],
            "üç eğik çizgi dört eğik çizgi",
        ),
        (
            "3/4 /5",
            vec![SourceRange::new(0, 3), SourceRange::new(4, 6)],
            vec![SourceRange::new(0, 3), SourceRange::new(4, 6)],
            "üç eğik çizgi dört eğik çizgi beş",
        ),
    ] {
        let preserve = n
            .normalize(source, &options(AmbiguityPolicy::Preserve))
            .unwrap();
        assert_eq!(preserve.normalized_text(), source, "{source}");
        assert!(!preserve.complete(), "{source}");
        assert_eq!(
            preserve
                .issues()
                .iter()
                .map(|issue| (issue.range(), issue.category()))
                .collect::<Vec<_>>(),
            issue_ranges
                .iter()
                .map(|range| (*range, IssueCategory::InvalidExpression))
                .collect::<Vec<_>>(),
            "{source}"
        );
        assert!(preserve.fallbacks().is_empty(), "{source}");

        assert_eq!(
            n.normalize(source, &options(AmbiguityPolicy::Reject)),
            Err(NormalizeError::Unresolved(preserve.issues().to_vec())),
            "{source}"
        );

        let fallback = n
            .normalize(source, &options(AmbiguityPolicy::Fallback))
            .unwrap();
        assert_eq!(fallback.normalized_text(), fallback_text, "{source}");
        assert!(
            fallback.complete() && fallback.issues().is_empty(),
            "{source}"
        );
        assert_eq!(
            fallback
                .fallbacks()
                .iter()
                .map(|record| record.range())
                .collect::<Vec<_>>(),
            fallback_ranges,
            "{source}"
        );
        let mut cursor = 0;
        for segment in fallback.segments() {
            assert_eq!(segment.range().start(), cursor, "{source}");
            cursor = segment.range().end();
            assert!(source.is_char_boundary(cursor), "{source}");
        }
        assert_eq!(cursor, source.len(), "{source}");
    }
}

#[test]
fn slash_neighbors_in_separate_expressions_do_not_veto_division() {
    let n = Normalizer::new().unwrap();
    for policy in [AmbiguityPolicy::Preserve, AmbiguityPolicy::Reject] {
        let r = n.normalize("3/4; /help", &options(policy)).unwrap();
        assert_eq!(r.normalized_text(), "üç bölü dört; /help", "{policy:?}");
        assert!(
            r.complete() && r.issues().is_empty() && r.fallbacks().is_empty(),
            "{policy:?}"
        );
    }
    let fallback = n
        .normalize("3/4; /help", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(fallback.normalized_text(), "üç bölü dört; eğik çizgi help");
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| record.range())
            .collect::<Vec<_>>(),
        [SourceRange::new(5, 6)]
    );

    let preserve = n
        .normalize("3/4; /AB12", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "üç bölü dört; /AB12");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [(SourceRange::new(5, 10), IssueCategory::ProtectedIdentifier)]
    );
    assert_eq!(
        n.normalize("3/4; /AB12", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("3/4; /AB12", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(
        fallback.normalized_text(),
        "üç bölü dört; eğik çizgi a be bir iki"
    );
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| {
                (
                    record.range(),
                    record.attempted_class(),
                    record.original_category(),
                )
            })
            .collect::<Vec<_>>(),
        [(
            SourceRange::new(5, 10),
            normalizer_tr::FallbackClass::Identifier,
            Some(IssueCategory::ProtectedIdentifier)
        )]
    );

    let preserve = n
        .normalize("/ 3/4", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "/ 3/4");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [(SourceRange::new(2, 5), IssueCategory::InvalidExpression)]
    );
    assert_eq!(
        n.normalize("/ 3/4", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("/ 3/4", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(fallback.normalized_text(), "eğik çizgi üç eğik çizgi dört");
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| record.range())
            .collect::<Vec<_>>(),
        [SourceRange::new(0, 1), SourceRange::new(2, 5)]
    );

    let preserve = n
        .normalize("3/4, /5", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "üç bölü dört, /5");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [(SourceRange::new(5, 7), IssueCategory::InvalidExpression)]
    );
    assert_eq!(
        n.normalize("3/4, /5", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("3/4, /5", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(fallback.normalized_text(), "üç bölü dört, eğik çizgi beş");
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| record.range())
            .collect::<Vec<_>>(),
        [SourceRange::new(5, 7)]
    );
}

#[test]
fn dates_addresses_and_rates_keep_their_slash_readings() {
    let n = Normalizer::new().unwrap();
    for (source, expected) in [
        ("tarih 03/04/2026", "tarih üç Nisan iki bin yirmi altı"),
        ("2026/12/31", "otuz bir Aralık iki bin yirmi altı"),
        (
            "adres: No:12/4",
            "adres: bina numarası on iki, daire numarası dört",
        ),
        ("5 km/sa", "beş kilometre saat"),
    ] {
        let r = n.normalize(source, &NormalizeOptions::default()).unwrap();
        assert_eq!(r.normalized_text(), expected, "{source}");
    }
}

#[test]
fn wrapper_punctuation_closes_the_slash_guard() {
    let n = Normalizer::new().unwrap();
    let preserve = n
        .normalize("(3/4) /5", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "(üç bölü dört) /5");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [(SourceRange::new(6, 8), IssueCategory::InvalidExpression)]
    );
    assert_eq!(
        n.normalize("(3/4) /5", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("(3/4) /5", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(fallback.normalized_text(), "(üç bölü dört) eğik çizgi beş");
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| record.range())
            .collect::<Vec<_>>(),
        [SourceRange::new(6, 8)]
    );
}

#[test]
fn plain_numeric_neighbor_does_not_veto_division() {
    let n = Normalizer::new().unwrap();
    for source in ["5 3/4", "1 1/2"] {
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = n.normalize(source, &options(policy)).unwrap();
            assert!(
                result.complete() && result.issues().is_empty(),
                "{source} {policy:?}"
            );
            assert_eq!(
                result.normalized_text(),
                match source {
                    "5 3/4" => "beş üç bölü dört",
                    _ => "bir bir bölü iki",
                },
                "{source} {policy:?}"
            );
        }
    }
}

#[test]
fn slash_fragments_are_symmetric_in_both_directions() {
    let n = Normalizer::new().unwrap();

    let preserve = n
        .normalize("3/4 /AB12", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "üç bölü dört /AB12");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [(SourceRange::new(4, 9), IssueCategory::ProtectedIdentifier)]
    );
    assert_eq!(
        n.normalize("3/4 /AB12", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("3/4 /AB12", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(
        fallback.normalized_text(),
        "üç bölü dört eğik çizgi a be bir iki"
    );
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| {
                (
                    record.range(),
                    record.attempted_class(),
                    record.original_category(),
                )
            })
            .collect::<Vec<_>>(),
        [(
            SourceRange::new(4, 9),
            FallbackClass::Identifier,
            Some(IssueCategory::ProtectedIdentifier)
        )]
    );

    let preserve = n
        .normalize("1/2 3/4", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "1/2 3/4");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [
            (SourceRange::new(0, 3), IssueCategory::InvalidExpression),
            (SourceRange::new(4, 7), IssueCategory::InvalidExpression),
        ]
    );
    assert_eq!(
        n.normalize("1/2 3/4", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("1/2 3/4", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(
        fallback.normalized_text(),
        "bir eğik çizgi iki üç eğik çizgi dört"
    );
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| {
                (
                    record.range(),
                    record.attempted_class(),
                    record.original_category(),
                )
            })
            .collect::<Vec<_>>(),
        [
            (
                SourceRange::new(0, 3),
                FallbackClass::Number,
                Some(IssueCategory::InvalidExpression)
            ),
            (
                SourceRange::new(4, 7),
                FallbackClass::Number,
                Some(IssueCategory::InvalidExpression)
            ),
        ]
    );
}

#[test]
fn supported_suffixes_join_the_slash_chain() {
    let n = Normalizer::new().unwrap();
    for (source, fallback, left, right) in [
        (
            "1/2'ye 3/4",
            "bir eğik çizgi iki kesme ye üç eğik çizgi dört",
            (0, 6),
            (7, 10),
        ),
        (
            "1/2 3/4'ten",
            "bir eğik çizgi iki üç eğik çizgi dört kesme ten",
            (0, 3),
            (4, 11),
        ),
        (
            "1/2'ye 3/4'ten",
            "bir eğik çizgi iki kesme ye üç eğik çizgi dört kesme ten",
            (0, 6),
            (7, 14),
        ),
    ] {
        let preserve = n
            .normalize(source, &options(AmbiguityPolicy::Preserve))
            .unwrap();
        assert_eq!(preserve.normalized_text(), source);
        assert!(!preserve.complete());
        assert_eq!(
            preserve
                .issues()
                .iter()
                .map(|issue| (issue.range(), issue.category()))
                .collect::<Vec<_>>(),
            [
                (
                    SourceRange::new(left.0, left.1),
                    IssueCategory::InvalidExpression
                ),
                (
                    SourceRange::new(right.0, right.1),
                    IssueCategory::InvalidExpression
                ),
            ],
            "{source}"
        );
        assert_eq!(
            n.normalize(source, &options(AmbiguityPolicy::Reject)),
            Err(NormalizeError::Unresolved(preserve.issues().to_vec())),
            "{source}"
        );
        let fallback_result = n
            .normalize(source, &options(AmbiguityPolicy::Fallback))
            .unwrap();
        assert_eq!(fallback_result.normalized_text(), fallback, "{source}");
        assert!(fallback_result.complete() && fallback_result.issues().is_empty());
        assert_eq!(
            fallback_result
                .fallbacks()
                .iter()
                .map(|record| record.range())
                .collect::<Vec<_>>(),
            [
                SourceRange::new(left.0, left.1),
                SourceRange::new(right.0, right.1),
            ],
            "{source}"
        );
    }
}

#[test]
fn date_neighbors_keep_temporal_ownership() {
    let n = Normalizer::new().unwrap();
    for (source, expected) in [
        (
            "2026/12/31 3/4",
            "otuz bir Aralık iki bin yirmi altı üç bölü dört",
        ),
        (
            "3/4 2026/12/31",
            "üç bölü dört otuz bir Aralık iki bin yirmi altı",
        ),
    ] {
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = n.normalize(source, &options(policy)).unwrap();
            assert!(
                result.complete() && result.issues().is_empty(),
                "{source} {policy:?}"
            );
            assert_eq!(result.normalized_text(), expected, "{source} {policy:?}");
        }
    }
    for (source, hint_range, expected) in [
        (
            "03/04/2026 3/4",
            (0, 10),
            "üç Nisan iki bin yirmi altı üç bölü dört",
        ),
        (
            "3/4 03/04/2026",
            (4, 14),
            "üç bölü dört üç Nisan iki bin yirmi altı",
        ),
    ] {
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = n
                .normalize(
                    source,
                    &NormalizeOptions::default()
                        .with_ambiguity_policy(policy)
                        .with_hints(vec![Hint::new(
                            SourceRange::new(hint_range.0, hint_range.1),
                            HintKind::Date,
                        )]),
                )
                .unwrap();
            assert!(
                result.complete() && result.issues().is_empty(),
                "{source} {policy:?}"
            );
            assert_eq!(result.normalized_text(), expected, "{source} {policy:?}");
        }
    }
}

#[test]
fn numeric_fragments_join_the_chain_but_protected_owners_do_not() {
    let n = Normalizer::new().unwrap();

    let preserve = n
        .normalize("1/ 3/4", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "1/ 3/4");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [
            (SourceRange::new(0, 2), IssueCategory::InvalidExpression),
            (SourceRange::new(3, 6), IssueCategory::InvalidExpression),
        ]
    );
    assert_eq!(
        n.normalize("1/ 3/4", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("1/ 3/4", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(
        fallback.normalized_text(),
        "bir eğik çizgi üç eğik çizgi dört"
    );
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| {
                (
                    record.range(),
                    record.attempted_class(),
                    record.original_category(),
                )
            })
            .collect::<Vec<_>>(),
        [
            (
                SourceRange::new(0, 2),
                FallbackClass::Number,
                Some(IssueCategory::InvalidExpression)
            ),
            (
                SourceRange::new(3, 6),
                FallbackClass::Number,
                Some(IssueCategory::InvalidExpression)
            ),
        ]
    );

    let preserve = n
        .normalize("/AB12 3/4", &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), "/AB12 üç bölü dört");
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [(SourceRange::new(0, 5), IssueCategory::ProtectedIdentifier)]
    );
    assert_eq!(
        n.normalize("/AB12 3/4", &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize("/AB12 3/4", &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(
        fallback.normalized_text(),
        "eğik çizgi a be bir iki üç bölü dört"
    );
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| {
                (
                    record.range(),
                    record.attempted_class(),
                    record.original_category(),
                )
            })
            .collect::<Vec<_>>(),
        [(
            SourceRange::new(0, 5),
            FallbackClass::Identifier,
            Some(IssueCategory::ProtectedIdentifier)
        )]
    );
}

#[test]
fn the_same_pair_reads_after_an_attached_and_a_spaced_address_field() {
    let n = Normalizer::new().unwrap();
    let expected = "adres: bina numarası on iki, daire numarası dört üç bölü dört";
    for source in ["adres: No:12/4 3/4", "adres: No: 12/4 3/4"] {
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let r = n.normalize(source, &options(policy)).unwrap();
            assert_eq!(r.normalized_text(), expected, "{source} {policy:?}");
            assert!(
                r.complete() && r.issues().is_empty() && r.fallbacks().is_empty(),
                "{source} {policy:?}"
            );
            let mut cursor = 0;
            for segment in r.segments() {
                assert_eq!(segment.range().start(), cursor, "{source}");
                cursor = segment.range().end();
                assert!(source.is_char_boundary(cursor), "{source}");
            }
            assert_eq!(cursor, source.len(), "{source}");
        }
    }
}

#[test]
fn an_accepted_disjoint_hint_does_not_veto_the_pair_after_it() {
    let n = Normalizer::new().unwrap();
    let source = "/12 3/4";
    for policy in [
        AmbiguityPolicy::Preserve,
        AmbiguityPolicy::Reject,
        AmbiguityPolicy::Fallback,
    ] {
        let options =
            options(policy).with_hints([Hint::new(SourceRange::new(0, 3), HintKind::Digits)]);
        let r = n.normalize(source, &options).unwrap();
        assert_eq!(r.normalized_text(), "bir iki üç bölü dört", "{policy:?}");
        assert!(
            r.complete() && r.issues().is_empty() && r.fallbacks().is_empty(),
            "{policy:?}"
        );
    }
}

#[test]
fn accepted_following_digits_hints_bound_only_their_own_source() {
    let n = Normalizer::new().unwrap();
    for (source, prefix, tail) in [
        ("3/4 /12", "", ""),
        ("3/4 /12 5/6", "", " beş bölü altı"),
        ("ö 3/4 /12", "ö ", ""),
        ("o\u{308} 3/4 /12", "o\u{308} ", ""),
    ] {
        let start = prefix.len();
        let hint_range = SourceRange::new(start + 4, start + 7);
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let r = n
                .normalize(
                    source,
                    &NormalizeOptions::default()
                        .with_ambiguity_policy(policy)
                        .with_hints(vec![Hint::new(hint_range, HintKind::Digits)]),
                )
                .unwrap();
            assert_eq!(
                r.normalized_text(),
                format!("{prefix}üç bölü dört bir iki{tail}")
            );
            assert!(r.complete() && r.issues().is_empty() && r.fallbacks().is_empty());
            assert!(!r.fallback_used());
            let parts: Vec<_> = r
                .segments()
                .iter()
                .filter(|s| s.range().start() >= start && s.range().end() <= start + 7)
                .map(|s| (s.range(), s.kind(), s.text(), s.rule_id()))
                .collect();
            assert_eq!(
                parts,
                [
                    (
                        SourceRange::new(start, start + 1),
                        SegmentKind::Cardinal,
                        "üç",
                        "number"
                    ),
                    (
                        SourceRange::new(start + 1, start + 2),
                        SegmentKind::Symbol,
                        " bölü ",
                        "expression.division"
                    ),
                    (
                        SourceRange::new(start + 2, start + 3),
                        SegmentKind::Cardinal,
                        "dört",
                        "number"
                    ),
                    (
                        SourceRange::new(start + 3, start + 4),
                        SegmentKind::Verbatim,
                        " ",
                        "source.verbatim"
                    ),
                    (hint_range, SegmentKind::Digits, "bir iki", "digits.hint"),
                ]
            );
            let mut cursor = 0;
            for segment in r.segments() {
                assert_eq!(segment.range().start(), cursor);
                cursor = segment.range().end();
                assert!(source.is_char_boundary(cursor));
            }
            assert_eq!(cursor, source.len());
        }
    }
}

#[test]
fn following_hint_does_not_hide_cancellation_or_expired_deadlines() {
    let n = Normalizer::new().unwrap();
    for policy in [
        AmbiguityPolicy::Preserve,
        AmbiguityPolicy::Reject,
        AmbiguityPolicy::Fallback,
    ] {
        let cancelled = normalizer_tr::WorkControl::default();
        cancelled.cancel();
        let expired = normalizer_tr::WorkControl::new(Some(std::time::Instant::now()));
        for (control, expected) in [
            (cancelled, NormalizeError::Cancelled),
            (expired, NormalizeError::DeadlineExceeded),
        ] {
            assert_eq!(
                n.normalize_controlled(
                    "3/4 /12",
                    &NormalizeOptions::default()
                        .with_ambiguity_policy(policy)
                        .with_hints(vec![Hint::new(SourceRange::new(4, 7), HintKind::Digits)]),
                    &control
                ),
                Err(expected.clone())
            );
        }
    }
}

#[test]
fn following_hints_do_not_bypass_admission_or_the_original_left_boundary() {
    let n = Normalizer::new().unwrap();
    for policy in [
        AmbiguityPolicy::Preserve,
        AmbiguityPolicy::Reject,
        AmbiguityPolicy::Fallback,
    ] {
        for (source, start, end, kind) in [
            ("3/4 /12", 5, 7, HintKind::Digits),
            ("3/4 /12", 0, 1, HintKind::Digits),
            ("3/4 /12", 4, 7, HintKind::Cardinal),
            ("adres No:12/4 Daire:7", 9, 13, HintKind::Digits),
            ("3/4 2026/12/31", 4, 8, HintKind::Digits),
            ("3/4 /AB12", 7, 9, HintKind::Digits),
        ] {
            assert_eq!(
                n.normalize(
                    source,
                    &NormalizeOptions::default()
                        .with_ambiguity_policy(policy)
                        .with_hints(vec![Hint::new(SourceRange::new(start, end), kind)])
                ),
                Err(NormalizeError::InvalidHint),
                "{source} {policy:?}"
            );
        }
        let source = "1/ 3/4 /12";
        let result = n.normalize(
            source,
            &NormalizeOptions::default()
                .with_ambiguity_policy(policy)
                .with_hints(vec![Hint::new(SourceRange::new(7, 10), HintKind::Digits)]),
        );
        if policy == AmbiguityPolicy::Reject {
            let Err(NormalizeError::Unresolved(issues)) = result else {
                panic!("{result:?}")
            };
            assert_eq!(
                issues
                    .iter()
                    .map(|i| (i.range(), i.category()))
                    .collect::<Vec<_>>(),
                [
                    (SourceRange::new(0, 2), IssueCategory::InvalidExpression),
                    (SourceRange::new(3, 6), IssueCategory::InvalidExpression),
                ]
            );
        } else {
            let r = result.unwrap();
            assert_eq!(
                r.normalized_text(),
                if policy == AmbiguityPolicy::Fallback {
                    "bir eğik çizgi üç eğik çizgi dört bir iki"
                } else {
                    "1/ 3/4 bir iki"
                }
            );
            let ranges = [SourceRange::new(0, 2), SourceRange::new(3, 6)];
            if policy == AmbiguityPolicy::Fallback {
                assert!(r.complete() && r.issues().is_empty());
                assert_eq!(
                    r.fallbacks()
                        .iter()
                        .map(|f| (
                            f.range(),
                            f.attempted_class(),
                            f.reason(),
                            f.original_category(),
                            f.strategy()
                        ))
                        .collect::<Vec<_>>(),
                    ranges.map(|range| (
                        range,
                        FallbackClass::Number,
                        normalizer_tr::FallbackReason::InvalidForm,
                        Some(IssueCategory::InvalidExpression),
                        normalizer_tr::FallbackStrategy::Literal
                    ))
                );
            } else {
                assert!(!r.complete() && r.fallbacks().is_empty());
                assert_eq!(
                    r.issues()
                        .iter()
                        .map(|i| (i.range(), i.category()))
                        .collect::<Vec<_>>(),
                    ranges.map(|range| (range, IssueCategory::InvalidExpression))
                );
            }
        }
    }
}

#[test]
fn an_unresolved_numeric_fragment_still_joins_the_chain() {
    let n = Normalizer::new().unwrap();
    let source = "1/ 3/4";
    let preserve = n
        .normalize(source, &options(AmbiguityPolicy::Preserve))
        .unwrap();
    assert_eq!(preserve.normalized_text(), source);
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [
            (SourceRange::new(0, 2), IssueCategory::InvalidExpression),
            (SourceRange::new(3, 6), IssueCategory::InvalidExpression),
        ]
    );
    assert_eq!(
        n.normalize(source, &options(AmbiguityPolicy::Reject)),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = n
        .normalize(source, &options(AmbiguityPolicy::Fallback))
        .unwrap();
    assert_eq!(
        fallback.normalized_text(),
        "bir eğik çizgi üç eğik çizgi dört"
    );
    assert!(fallback.complete() && fallback.issues().is_empty());
    assert_eq!(
        fallback
            .fallbacks()
            .iter()
            .map(|record| record.range())
            .collect::<Vec<_>>(),
        [SourceRange::new(0, 2), SourceRange::new(3, 6)]
    );
}
