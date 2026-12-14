//! Source-faithful fallback policy acceptance contract.
use normalizer_tr::{
    AmbiguityPolicy, FallbackClass, FallbackDiagnostic, FallbackReason, FallbackStrategy, Hint,
    HintKind, IssueCategory, LimitKind, MAX_INPUT_BYTES, MAX_RESULT_BYTES, NormalizeError,
    NormalizeOptions, NormalizeResult, Normalizer, Segment, SegmentKind, SourceRange, WorkControl,
};

const MELTING_FACE: &str = "\u{1FAE0}";
const MELTING_FACE_SPEECH: &str = "unikod u artı bir fe a e sıfır";
const FAMILY: &str = "\u{1F468}\u{200D}\u{1F469}\u{200D}\u{1F467}";
const FAMILY_SPEECH: &str = concat!(
    "unikod u artı bir fe dört altı sekiz ",
    "unikod u artı iki sıfır sıfır de ",
    "unikod u artı bir fe dört altı dokuz ",
    "unikod u artı iki sıfır sıfır de ",
    "unikod u artı bir fe dört altı yedi"
);
const VARIATION: &str = "\u{1F642}\u{FE0F}";
const VARIATION_SPEECH: &str = "unikod u artı bir fe altı dört iki unikod u artı fe e sıfır fe";
const POLICIES: [AmbiguityPolicy; 3] = [
    AmbiguityPolicy::Preserve,
    AmbiguityPolicy::Reject,
    AmbiguityPolicy::Fallback,
];

#[test]
fn padded_period_does_not_split_invalid_quantity_notation() {
    let normalizer = Normalizer::new().unwrap();
    for (source, category) in [
        ("0042. kg/m", IssueCategory::Unsupported),
        ("0042. kg/m²", IssueCategory::Unsupported),
        ("0042. 2TL", IssueCategory::InvalidExpression),
        ("0042. 12 TL", IssueCategory::InvalidExpression),
        ("0042. 123 456 TL", IssueCategory::InvalidExpression),
    ] {
        let range = SourceRange::new(0, source.len());
        let preserved = normalizer.normalize(source, &Default::default()).unwrap();
        assert_eq!(preserved.normalized_text(), source);
        assert!(!preserved.complete());
        assert_eq!(preserved.issues().len(), 1);
        assert_eq!(preserved.issues()[0].range(), range);
        assert_eq!(preserved.issues()[0].category(), category);
        let options = |ambiguity_policy| NormalizeOptions {
            ambiguity_policy,
            ..Default::default()
        };
        assert_eq!(
            normalizer.normalize(source, &options(AmbiguityPolicy::Reject)),
            Err(NormalizeError::Unresolved(preserved.issues().to_vec()))
        );
        let fallback = normalizer
            .normalize(source, &options(AmbiguityPolicy::Fallback))
            .unwrap();
        assert!(fallback.complete() && fallback.issues().is_empty());
        assert_eq!(fallback.fallbacks().len(), 1);
        let record = &fallback.fallbacks()[0];
        assert_eq!(record.range(), range);
        assert_eq!(record.original_category(), Some(category));
        assert_eq!(record.attempted_class(), FallbackClass::Quantity);
    }
}

#[test]
fn electronic_neighbors_do_not_keep_a_period_inside_a_padded_code() {
    let normalizer = Normalizer::new().unwrap();
    for url in ["https://ornek.com", "www.ornek.com/yol"] {
        let source = format!("Kod 0042. {url}");
        let control = format!("Kod 0042! {url}");
        for ambiguity_policy in POLICIES {
            let options = NormalizeOptions {
                ambiguity_policy,
                ..Default::default()
            };
            let result = normalizer.normalize(&source, &options);
            let control = normalizer.normalize(&control, &options);
            if ambiguity_policy == AmbiguityPolicy::Reject {
                let Err(NormalizeError::Unresolved(issues)) = &result else {
                    panic!("expected unresolved digits");
                };
                assert_eq!(issues.len(), 1);
                assert_eq!(issues[0].range(), SourceRange::new(4, 8));
                assert_eq!(result, control);
                continue;
            }
            let result = result.unwrap();
            let control = control.unwrap();
            assert_eq!(result.issues(), control.issues());
            assert_eq!(result.fallbacks(), control.fallbacks());
            assert_eq!(
                result.normalized_text(),
                control.normalized_text().replacen('!', ".", 1)
            );
            assert_eq!(
                result.segments().last().unwrap().kind(),
                SegmentKind::Electronic
            );
        }
    }
}

#[test]
fn sentence_periods_are_outside_zero_padded_code_diagnostics() {
    let normalizer = Normalizer::new().unwrap();
    let prefix = "O\u{308}nce “";
    for (digits, spoken) in [
        ("0042", "sıfır sıfır dört iki"),
        ("0718", "sıfır yedi bir sekiz"),
        ("007", "sıfır sıfır yedi"),
        ("046", "sıfır dört altı"),
        ("004512", "sıfır sıfır dört beş bir iki"),
    ] {
        let tail = ".”\nSonra";
        let source = format!("{prefix}{digits}{tail}");
        let punctuated_control = format!("{prefix}{digits}!”\nSonra");
        let range = SourceRange::new(prefix.len(), prefix.len() + digits.len());
        for policy in POLICIES {
            let options = NormalizeOptions {
                ambiguity_policy: policy,
                ..Default::default()
            };
            let result = normalizer.normalize(&source, &options);
            let control = normalizer.normalize(&punctuated_control, &options);
            if policy == AmbiguityPolicy::Reject {
                let Err(NormalizeError::Unresolved(issues)) = &result else {
                    panic!("expected one unresolved code");
                };
                assert_eq!(issues.len(), 1);
                assert_eq!(issues[0].range(), range);
                assert_eq!(issues[0].category(), IssueCategory::InvalidExpression);
                assert_eq!(result, control);
                continue;
            }
            let result = result.unwrap();
            let control = control.unwrap();
            assert_eq!(result.issues(), control.issues());
            assert_eq!(result.fallbacks(), control.fallbacks());
            assert_eq!(result.segments()[1].range(), range);
            assert_eq!(result.segments()[2].kind(), SegmentKind::Verbatim);
            assert_eq!(result.segments()[2].text(), tail);
            if policy == AmbiguityPolicy::Preserve {
                assert_eq!(result.normalized_text(), source);
                assert!(!result.complete() && result.fallbacks().is_empty());
                assert_eq!(result.issues()[0].range(), range);
            } else {
                assert_eq!(result.normalized_text(), format!("{prefix}{spoken}{tail}"));
                assert!(result.complete() && result.issues().is_empty());
                assert_eq!(result.fallbacks().len(), 1);
                let diagnostic = &result.fallbacks()[0];
                assert_eq!(diagnostic.range(), range);
                assert_eq!(diagnostic.reason(), FallbackReason::LeadingZeroes);
                assert_eq!(diagnostic.strategy(), FallbackStrategy::Literal);
                assert_eq!(
                    diagnostic.original_category(),
                    Some(IssueCategory::InvalidExpression)
                );
            }
        }
    }
}

#[test]
fn code_hints_keep_the_period_outside_unless_it_is_explicitly_selected() {
    let normalizer = Normalizer::new().unwrap();
    for policy in POLICIES {
        for (kind, end, expected) in [
            (HintKind::Digits, 4, "sıfır sıfır dört iki."),
            (HintKind::Digits, 5, "sıfır sıfır dört iki"),
            (HintKind::Cardinal, 4, "kırk iki."),
        ] {
            let result = normalizer
                .normalize(
                    "0042.",
                    &NormalizeOptions {
                        ambiguity_policy: policy,
                        hints: vec![Hint::new(SourceRange::new(0, end), kind)],
                    },
                )
                .unwrap();
            assert_eq!(result.normalized_text(), expected);
            assert!(
                result.complete() && result.issues().is_empty() && result.fallbacks().is_empty()
            );
            assert_eq!(result.segments()[0].range(), SourceRange::new(0, end));
        }
    }
}

fn options() -> NormalizeOptions {
    NormalizeOptions {
        ambiguity_policy: AmbiguityPolicy::Fallback,
        ..Default::default()
    }
}

fn assert_partition(input: &str, result: &NormalizeResult) {
    use unicode_segmentation::UnicodeSegmentation;
    let mut boundaries: Vec<_> = input
        .grapheme_indices(true)
        .map(|(start, _)| start)
        .collect();
    boundaries.push(input.len());
    let mut cursor = 0;
    for segment in result.segments() {
        assert_eq!(segment.range().start(), cursor);
        cursor = segment.range().end();
        assert!(boundaries.contains(&cursor));
        assert!(!segment.text().is_empty());
        if segment.kind() == SegmentKind::Verbatim {
            assert_eq!(segment.text(), &input[segment.range().start()..cursor]);
        }
    }
    assert_eq!(cursor, input.len());
    assert_eq!(
        result
            .segments()
            .iter()
            .map(|segment| segment.text())
            .collect::<String>(),
        result.normalized_text()
    );
}

fn assert_symbol_owner(
    input: &str,
    result: &NormalizeResult,
    range: SourceRange,
    expected: &str,
    strategy: FallbackStrategy,
) {
    assert_eq!(result.normalized_text(), expected);
    assert!(result.complete());
    assert!(result.issues().is_empty());
    assert!(result.fallback_used());
    assert_eq!(result.fallbacks().len(), 1);
    let record = &result.fallbacks()[0];
    assert_eq!(record.range(), range);
    assert_eq!(record.attempted_class(), FallbackClass::Symbol);
    assert_eq!(record.reason(), FallbackReason::UnhandledSymbol);
    assert_eq!(record.original_category(), None);
    assert_eq!(record.strategy(), strategy);
    let owners: Vec<_> = result
        .segments()
        .iter()
        .filter(|segment| segment.kind() == SegmentKind::Fallback)
        .collect();
    assert_eq!(owners.len(), 1);
    assert_eq!(owners[0].range(), range);
    assert_eq!(owners[0].rule_id(), "source.fallback");
    assert_partition(input, result);
}

#[test]
fn unicode_scalar_sequences_keep_exact_speech_and_one_original_owner() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (MELTING_FACE, MELTING_FACE_SPEECH),
        (FAMILY, FAMILY_SPEECH),
        (VARIATION, VARIATION_SPEECH),
        ("\u{301}", "unikod u artı sıfır üç sıfır bir"),
        ("\u{10FFFF}", "unikod u artı bir sıfır fe fe fe fe"),
    ] {
        for policy in POLICIES {
            let options = NormalizeOptions {
                ambiguity_policy: policy,
                ..Default::default()
            };
            let result = normalizer.normalize(input, &options).unwrap();
            if policy == AmbiguityPolicy::Fallback {
                assert_symbol_owner(
                    input,
                    &result,
                    SourceRange::new(0, input.len()),
                    expected,
                    FallbackStrategy::UnicodeCodePoint,
                );
            } else {
                assert_eq!(result.normalized_text(), input);
                assert!(result.complete());
                assert!(result.issues().is_empty());
                assert!(!result.fallback_used());
                assert_eq!(result.segments().len(), 1);
                assert_eq!(result.segments()[0].kind(), SegmentKind::Verbatim);
                assert_partition(input, &result);
            }
        }
    }
    let input = format!("{FAMILY}{VARIATION}{MELTING_FACE}");
    let expected = format!("{FAMILY_SPEECH} {VARIATION_SPEECH} {MELTING_FACE_SPEECH}");
    let result = normalizer.normalize(&input, &options()).unwrap();
    assert_symbol_owner(
        &input,
        &result,
        SourceRange::new(0, input.len()),
        &expected,
        FallbackStrategy::UnicodeCodePoint,
    );
}

#[test]
fn unicode_18_conjunct_linkers_join_the_following_consonant_in_every_policy() {
    use unicode_segmentation::UnicodeSegmentation;
    // Unicode 18 relaxed GB9c: a conjunct linker joins the next consonant without a
    // preceding consonant. Literal boundaries make a segmentation-table change explicit.
    let input = "Dr.\u{94D}\u{915}";
    let boundaries: Vec<_> = input
        .grapheme_indices(true)
        .map(|(start, _)| start)
        .collect();
    assert_eq!(boundaries, [0, 1, 2]);
    let normalizer = Normalizer::new().unwrap();
    for policy in POLICIES {
        let options = NormalizeOptions {
            ambiguity_policy: policy,
            ..Default::default()
        };
        let result = normalizer.normalize(input, &options).unwrap();
        assert_eq!(result.normalized_text(), input, "{policy:?}");
        assert!(result.complete());
        assert!(result.issues().is_empty());
        assert!(!result.fallback_used());
        assert!(result.fallbacks().is_empty());
        assert_eq!(result.segments().len(), 1);
        let segment = &result.segments()[0];
        assert_eq!(segment.range(), SourceRange::new(0, 9));
        assert_eq!(segment.kind(), SegmentKind::Verbatim);
        assert_eq!(segment.rule_id(), "source.verbatim");
    }
}

#[test]
fn unicode_spelling_uses_nfc_recognition_with_original_identifier_provenance() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        ("Ж12", "unikod u artı sıfır dört bir altı bir iki"),
        ("A\u{30A}12", "unikod u artı sıfır sıfır ce beş bir iki"),
        ("\u{C5}12", "unikod u artı sıfır sıfır ce beş bir iki"),
    ] {
        let mut preserved_issues = None;
        for policy in POLICIES {
            let options = NormalizeOptions {
                ambiguity_policy: policy,
                ..Default::default()
            };
            match normalizer.normalize(input, &options) {
                Ok(result) => {
                    assert_partition(input, &result);
                    assert_eq!(result.segments().len(), 1);
                    assert_eq!(
                        result.segments()[0].range(),
                        SourceRange::new(0, input.len())
                    );
                    if policy == AmbiguityPolicy::Fallback {
                        assert_eq!(result.normalized_text(), expected);
                        assert!(result.complete() && result.issues().is_empty());
                        assert_eq!(result.segments()[0].kind(), SegmentKind::Fallback);
                        assert_eq!(result.segments()[0].rule_id(), "source.fallback");
                        assert_eq!(result.fallbacks().len(), 1);
                        let record = &result.fallbacks()[0];
                        assert_eq!(record.range(), SourceRange::new(0, input.len()));
                        assert_eq!(record.attempted_class(), FallbackClass::Identifier);
                        assert_eq!(record.reason(), FallbackReason::ProtectedIdentifier);
                        assert_eq!(
                            record.original_category(),
                            Some(IssueCategory::ProtectedIdentifier)
                        );
                        assert_eq!(record.strategy(), FallbackStrategy::UnicodeCodePoint);
                    } else {
                        assert_eq!(policy, AmbiguityPolicy::Preserve);
                        assert_eq!(result.normalized_text(), input);
                        assert!(!result.complete());
                        assert!(!result.fallback_used());
                        assert_eq!(result.segments()[0].kind(), SegmentKind::Unresolved);
                        assert_eq!(result.issues().len(), 1);
                        assert_eq!(result.issues()[0].range(), SourceRange::new(0, input.len()));
                        assert_eq!(
                            result.issues()[0].category(),
                            IssueCategory::ProtectedIdentifier
                        );
                        preserved_issues = Some(result.issues().to_vec());
                    }
                }
                Err(NormalizeError::Unresolved(issues)) => {
                    assert_eq!(policy, AmbiguityPolicy::Reject);
                    assert_eq!(Some(issues), preserved_issues);
                }
                other => panic!("unexpected identifier outcome for {input:?}: {other:?}"),
            }
        }
    }
}

#[test]
fn unicode_owners_keep_decomposed_neighbors_padding_crlf_and_hint_protection() {
    let normalizer = Normalizer::new().unwrap();
    let prefix = "o\u{308}";
    let suffix = "eve\r\n";
    let input = format!("{prefix}{FAMILY}{suffix}");
    let expected = format!("{prefix} {FAMILY_SPEECH} {suffix}");
    let owner = SourceRange::new(prefix.len(), prefix.len() + FAMILY.len());
    let result = normalizer.normalize(&input, &options()).unwrap();
    assert_symbol_owner(
        &input,
        &result,
        owner,
        &expected,
        FallbackStrategy::UnicodeCodePoint,
    );
    for policy in POLICIES {
        for (source, hint) in [
            (
                input.as_str(),
                Hint::new(SourceRange::new(0, 1), HintKind::Digits),
            ),
            (
                FAMILY,
                Hint::new(
                    SourceRange::new(0, '\u{1F468}'.len_utf8()),
                    HintKind::Digits,
                ),
            ),
            (
                "Ж12",
                Hint::new(SourceRange::new("Ж".len(), "Ж12".len()), HintKind::Digits),
            ),
        ] {
            let options = NormalizeOptions {
                ambiguity_policy: policy,
                hints: vec![hint],
            };
            assert_eq!(
                normalizer.normalize(source, &options),
                Err(NormalizeError::InvalidHint)
            );
        }
        for source in ["\u{0}", "a\u{202E}b"] {
            let options = NormalizeOptions {
                ambiguity_policy: policy,
                ..Default::default()
            };
            assert_eq!(
                normalizer.normalize(source, &options),
                Err(NormalizeError::InvalidInput)
            );
        }
    }
}

#[test]
fn unicode_result_boundary_neighbors_follow_actual_target_record_sizes() {
    use std::mem::size_of;
    let normalizer = Normalizer::new().unwrap();
    for (prefix, suffix) in [("", ""), ("o\u{308}", ""), ("o\u{308}", "eve\r\n")] {
        let padding = usize::from(!prefix.is_empty()) + usize::from(!suffix.is_empty());
        let segments = 1 + padding;
        let overhead = size_of::<NormalizeResult>()
            + size_of::<FallbackDiagnostic>()
            + segments * size_of::<Segment>();
        let text_allowance = (MAX_RESULT_BYTES - overhead) / 2;
        let other_text = prefix.len() + suffix.len() + padding;
        let spoken_step = MELTING_FACE_SPEECH.len() + " ".len();
        let last_success = (text_allowance - other_text + " ".len()) / spoken_step;
        assert!(last_success > 0);
        for count in [last_success - 1, last_success, last_success + 1] {
            let input = format!("{prefix}{}{suffix}", MELTING_FACE.repeat(count));
            assert!(input.len() <= MAX_INPUT_BYTES);
            let outcome = normalizer.normalize(&input, &options());
            if count > last_success {
                assert_eq!(
                    outcome,
                    Err(NormalizeError::LimitExceeded(LimitKind::Result))
                );
                continue;
            }
            let speech = vec![MELTING_FACE_SPEECH; count].join(" ");
            let expected = format!(
                "{prefix}{}{speech}{}{suffix}",
                if prefix.is_empty() { "" } else { " " },
                if suffix.is_empty() { "" } else { " " },
            );
            let result = outcome.unwrap();
            assert_eq!(result.segments().len(), segments);
            assert_symbol_owner(
                &input,
                &result,
                SourceRange::new(prefix.len(), input.len() - suffix.len()),
                &expected,
                FallbackStrategy::UnicodeCodePoint,
            );
        }
    }
}

#[test]
fn all_policies_keep_named_symbols_primary_readings_and_ordinary_combining_prose() {
    let normalizer = Normalizer::new().unwrap();
    for policy in POLICIES {
        let mut options = NormalizeOptions {
            ambiguity_policy: policy,
            ..Default::default()
        };
        for source in ["25 TL; saat 09:30", "q\u{301}", "προ Hello"] {
            let expected = normalizer
                .normalize(source, &NormalizeOptions::default())
                .unwrap();
            let result = normalizer.normalize(source, &options).unwrap();
            assert_eq!(result, expected);
            assert!(result.complete() && !result.fallback_used());
        }
        let source = "hello🙂world";
        let result = normalizer.normalize(source, &options).unwrap();
        if policy == AmbiguityPolicy::Fallback {
            assert_symbol_owner(
                source,
                &result,
                SourceRange::new("hello".len(), "hello🙂".len()),
                "hello gülümseyen yüz world",
                FallbackStrategy::Literal,
            );
        } else {
            assert_eq!(result.normalized_text(), source);
            assert!(result.complete() && !result.fallback_used());
        }
        options
            .hints
            .push(Hint::new(SourceRange::new(0, 2), HintKind::Roman));
        let result = normalizer.normalize("IV", &options).unwrap();
        assert_eq!(result.normalized_text(), "dört");
        assert!(result.complete() && !result.fallback_used());
    }
}

#[test]
fn fallback_readings_are_source_faithful_and_diagnostic() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        ("1.234", "bin iki yüz otuz dört"),
        ("00042", "sıfır sıfır sıfır dört iki"),
        ("AB12", "a be bir iki"),
        ("IV", "ı ve"),
        ("Toplam 25.", "Toplam yirmi beş."),
        ("10-15", "on tire on beş"),
        ("1/2/3", "bir eğik çizgi iki eğik çizgi üç"),
        ("12:30", "on iki otuz"),
        ("40.03.2026", "kırk Mart iki bin yirmi altı"),
        (
            "tarih 31.02.2026",
            "tarih otuz bir Şubat iki bin yirmi altı",
        ),
    ] {
        let result = normalizer.normalize(input, &options()).unwrap();
        assert_eq!(result.normalized_text(), expected, "{input}");
        assert!(result.complete(), "{input}");
        assert!(result.issues().is_empty(), "{input}");
        assert!(result.fallback_used(), "{input}");
        assert!(!result.fallbacks().is_empty(), "{input}");
        assert!(
            result
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Fallback)
        );
        assert_eq!(
            result
                .segments()
                .iter()
                .map(|s| s.text())
                .collect::<String>(),
            result.normalized_text()
        );
        assert_eq!(result.segments()[0].range().start(), 0);
        assert_eq!(result.segments().last().unwrap().range().end(), input.len());
    }
}

#[test]
fn normal_readings_and_valid_hints_win() {
    let normalizer = Normalizer::new().unwrap();
    for input in [
        "25 TL",
        "4,25",
        "saat 12:05",
        "%37,5'lik",
        "II. Dünya Savaşı",
        "0850 222 33 44",
        "https://ornek.com/a@b?x=2",
    ] {
        let primary = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert!(primary.complete());
        let fallback = normalizer.normalize(input, &options()).unwrap();
        assert_eq!(fallback.normalized_text(), primary.normalized_text());
        assert_eq!(fallback.segments(), primary.segments());
        assert!(!fallback.fallback_used());
    }
    let mut hinted = options();
    hinted
        .hints
        .push(Hint::new(SourceRange::new(0, 2), HintKind::Roman));
    let result = normalizer.normalize("IV", &hinted).unwrap();
    assert_eq!(result.normalized_text(), "dört");
    assert!(!result.fallback_used());
}

#[test]
fn malformed_identifiers_have_one_claim_and_no_fragment_certification() {
    let normalizer = Normalizer::new().unwrap();
    for input in [
        "https://name:pw@ornek.com/x%ZZ",
        "AB0012",
        "Ж12",
        "abc_0002",
    ] {
        let result = normalizer.normalize(input, &options()).unwrap();
        assert!(result.complete());
        assert_eq!(result.fallbacks().len(), 1, "{input}");
        assert_eq!(
            result.fallbacks()[0].range(),
            SourceRange::new(0, input.len())
        );
        assert_eq!(result.segments().len(), 1);
        assert_eq!(result.segments()[0].kind(), SegmentKind::Fallback);
        assert!(!result.normalized_text().contains("%ZZ"));
    }
    let result = normalizer.normalize("AB0012", &options()).unwrap();
    assert_eq!(result.normalized_text(), "a be sıfır sıfır bir iki");
    let result = normalizer
        .normalize("προ Hello q\u{301}", &options())
        .unwrap();
    assert_eq!(result.normalized_text(), "προ Hello q\u{301}");
    assert!(!result.fallback_used());
}

#[test]
fn uncovered_symbols_are_rendered_without_global_word_rewriting() {
    let normalizer = Normalizer::new().unwrap();
    let result = normalizer.normalize("hello🙂world", &options()).unwrap();
    assert_eq!(result.normalized_text(), "hello gülümseyen yüz world");
    assert_eq!(result.fallbacks()[0].range(), SourceRange::new(5, 9));
    let result = normalizer.normalize("🫠", &options()).unwrap();
    assert_eq!(result.normalized_text(), "unikod u artı bir fe a e sıfır");
    assert_eq!(
        result.fallbacks()[0].strategy(),
        FallbackStrategy::UnicodeCodePoint
    );
    assert!(result.complete());
    for input in ["→", "\\", "|", "✓", "<3", ":D", "***"] {
        let result = normalizer.normalize(input, &options()).unwrap();
        assert!(result.complete(), "{input}");
        assert!(!result.normalized_text().is_empty(), "{input}");
        assert!(result.fallback_used(), "{input}");
    }
}

#[test]
fn errors_remain_errors_and_hints_cannot_be_ignored() {
    let normalizer = Normalizer::new().unwrap();
    for input in ["", " ", "a\u{202e}12", "a\u{200f}b"] {
        assert_eq!(
            normalizer.normalize(input, &options()),
            Err(NormalizeError::InvalidInput)
        );
    }
    let mut invalid_hint = options();
    invalid_hint
        .hints
        .push(Hint::new(SourceRange::new(0, 1), HintKind::Cardinal));
    assert_eq!(
        normalizer.normalize("3 + 4", &invalid_hint),
        Err(NormalizeError::InvalidHint)
    );
    let control = WorkControl::default();
    control.cancel();
    assert_eq!(
        normalizer.normalize_controlled("🙂", &options(), &control),
        Err(NormalizeError::Cancelled)
    );
}

#[test]
fn default_partial_contract_is_unchanged() {
    let result = Normalizer::new()
        .unwrap()
        .normalize("25 TL; 1.234", &NormalizeOptions::default())
        .unwrap();
    assert_eq!(result.normalized_text(), "yirmi beş Türk lirası; 1.234");
    assert!(!result.complete());
    assert!(!result.fallback_used());
    assert!(result.fallbacks().is_empty());
}

#[test]
fn validated_temporal_preferences_reuse_normal_rendering_and_inflection() {
    let normalizer = Normalizer::new().unwrap();
    for (input, cued, strategy) in [
        ("12:00", "saat 12:00", FallbackStrategy::PreferredTime),
        ("09:30'da", "saat 09:30'da", FallbackStrategy::PreferredTime),
        (
            "14.03.2026'da",
            "tarih 14.03.2026'da",
            FallbackStrategy::PreferredDate,
        ),
    ] {
        let ordinary = normalizer
            .normalize(cued, &NormalizeOptions::default())
            .unwrap();
        let result = normalizer.normalize(input, &options()).unwrap();
        let expected = ordinary.normalized_text().split_once(' ').unwrap().1;
        assert_eq!(result.normalized_text(), expected, "{input}");
        assert_eq!(result.fallbacks()[0].strategy(), strategy);
        assert!(result.complete());
    }
}

#[test]
fn invalid_values_are_not_repaired_or_certified() {
    use normalizer_tr::{FallbackClass, FallbackReason, IssueCategory};
    let normalizer = Normalizer::new().unwrap();
    for (input, expected, class, strategy) in [
        (
            "saat 25:70",
            "saat yirmi beş yetmiş",
            FallbackClass::Time,
            FallbackStrategy::SurfaceTime,
        ),
        (
            "2026-03-40",
            "kırk Mart iki bin yirmi altı",
            FallbackClass::Date,
            FallbackStrategy::SurfaceDate,
        ),
        (
            "tarih 31.13.2026",
            "tarih otuz bir nokta on üç nokta iki bin yirmi altı",
            FallbackClass::Date,
            FallbackStrategy::Literal,
        ),
        (
            "25,123 TL",
            "yirmi beş virgül bir iki üç Türk lirası",
            FallbackClass::Quantity,
            FallbackStrategy::Literal,
        ),
        (
            "1.234'te",
            "bin iki yüz otuz dörtte",
            FallbackClass::Number,
            FallbackStrategy::PreferredNumber,
        ),
        (
            "1.234'dan",
            "bin iki yüz otuz dört kesme dan",
            FallbackClass::Number,
            FallbackStrategy::Literal,
        ),
    ] {
        let result = normalizer.normalize(input, &options()).unwrap();
        assert_eq!(result.normalized_text(), expected, "{input}");
        assert!(result.complete());
        assert_eq!(result.fallbacks().len(), 1);
        assert_eq!(result.fallbacks()[0].attempted_class(), class, "{input}");
        assert_eq!(result.fallbacks()[0].strategy(), strategy, "{input}");
    }
    let input = "TR00 0006 1005 1978 6457 8413 26";
    let result = normalizer.normalize(input, &options()).unwrap();
    assert_eq!(
        result.normalized_text(),
        "te re sıfır sıfır sıfır sıfır sıfır altı bir sıfır sıfır beş bir dokuz yedi sekiz altı dört beş yedi sekiz dört bir üç iki altı"
    );
    assert_eq!(
        result.fallbacks()[0].range(),
        SourceRange::new(0, input.len())
    );
    assert_eq!(
        result.fallbacks()[0].original_category(),
        Some(IssueCategory::ProtectedIdentifier)
    );
    assert_eq!(
        result.fallbacks()[0].reason(),
        FallbackReason::ProtectedIdentifier
    );
    assert_eq!(result.segments()[0].kind(), SegmentKind::Fallback);
    assert_ne!(result.segments()[0].rule_id(), "iban.tr.mod97");
}

#[test]
fn graphemes_nfc_crlf_and_normal_punctuation_keep_original_coordinates() {
    use unicode_segmentation::UnicodeSegmentation;
    let normalizer = Normalizer::new().unwrap();
    for input in [
        "o\u{308}🙂\r\nABC",
        "👨‍👩‍👧",
        "🙂\u{fe0f}",
        ":D\u{301}",
        "q\u{301}🙂",
        "\u{301}",
        "a\u{200b}b",
        "I\u{307}12",
    ] {
        let result = normalizer.normalize(input, &options()).unwrap();
        let mut boundaries: Vec<_> = input
            .grapheme_indices(true)
            .map(|(start, _)| start)
            .collect();
        boundaries.push(input.len());
        let mut end = 0;
        for segment in result.segments() {
            assert_eq!(segment.range().start(), end);
            end = segment.range().end();
            assert!(boundaries.contains(&end), "{input:?}");
            assert!(!segment.text().is_empty(), "{input:?}");
        }
        assert_eq!(end, input.len());
        assert!(result.complete());
        assert!(result.fallback_used());
    }
    let result = normalizer.normalize("o\u{308}🙂!", &options()).unwrap();
    assert_eq!(result.normalized_text(), "o\u{308} gülümseyen yüz!");
    assert_eq!(result.fallbacks()[0].range(), SourceRange::new(3, 7));
    let result = normalizer
        .normalize("Söz: (merhaba), \"evet\"!\r\n", &options())
        .unwrap();
    assert_eq!(result.normalized_text(), "Söz: (merhaba), \"evet\"!\r\n");
    assert!(!result.fallback_used());
    let result = normalizer.normalize("π", &options()).unwrap();
    assert_eq!(result.normalized_text(), "pi");
    assert_eq!(result.fallbacks()[0].strategy(), FallbackStrategy::Literal);
}

#[test]
fn fallback_limits_deadlines_and_concurrency_are_real_controls() {
    use normalizer_tr::{LimitKind, MAX_INPUT_BYTES};
    use std::time::Instant;
    let normalizer = Normalizer::new().unwrap();
    assert_eq!(
        normalizer.normalize(&"a".repeat(MAX_INPUT_BYTES + 1), &options()),
        Err(NormalizeError::LimitExceeded(LimitKind::Input))
    );
    assert_eq!(
        normalizer.normalize(&"🙂 ".repeat(4097), &options()),
        Err(NormalizeError::LimitExceeded(LimitKind::Candidates))
    );
    assert_eq!(
        normalizer.normalize(&"🫠".repeat(MAX_INPUT_BYTES / 4), &options()),
        Err(NormalizeError::LimitExceeded(LimitKind::Result))
    );
    assert_eq!(
        normalizer.normalize_controlled(
            "ABC🙂",
            &options(),
            &WorkControl::new(Some(Instant::now()))
        ),
        Err(NormalizeError::Cancelled)
    );
    let expected = normalizer
        .normalize("AB0012; 🫠; 40.03.2026", &options())
        .unwrap();
    std::thread::scope(|scope| {
        for _ in 0..8 {
            let expected = &expected;
            let normalizer = &normalizer;
            scope.spawn(move || {
                for _ in 0..20 {
                    assert_eq!(
                        normalizer
                            .normalize("AB0012; 🫠; 40.03.2026", &options())
                            .unwrap(),
                        *expected
                    );
                }
            });
        }
    });
}

#[cfg(feature = "serde")]
#[test]
fn serialized_fallback_contract_has_no_parallel_completion_flag() {
    let result = Normalizer::new()
        .unwrap()
        .normalize("🙂", &options())
        .unwrap();
    let serialized = serde_json::to_value(&result).unwrap();
    assert_eq!(serialized["complete"], true);
    assert_eq!(serialized["fallback_used"], true);
    assert_eq!(serialized["issues"], serde_json::json!([]));
    assert_eq!(
        serialized["fallbacks"][0],
        serde_json::json!({
            "range":{"start":0,"end":4}, "attempted_class":"Symbol", "reason":"UnhandledSymbol",
            "original_category":null, "strategy":"Literal"
        })
    );
    assert!(serialized.get("fully_rendered").is_none());
    assert_eq!(serialized["segments"][0]["kind"], "Fallback");
}

#[cfg(feature = "serde")]
#[test]
fn serialized_code_point_provenance_retains_owner_level_contract() {
    let result = Normalizer::new()
        .unwrap()
        .normalize(VARIATION, &options())
        .unwrap();
    let serialized = serde_json::to_value(&result).unwrap();
    assert_eq!(serialized["normalized_text"], VARIATION_SPEECH);
    assert_eq!(serialized["complete"], true);
    assert_eq!(serialized["fallback_used"], true);
    assert_eq!(serialized["issues"], serde_json::json!([]));
    assert_eq!(
        serialized["fallbacks"],
        serde_json::json!([{
            "range": {"start": 0, "end": VARIATION.len()},
            "attempted_class": "Symbol",
            "reason": "UnhandledSymbol",
            "original_category": null,
            "strategy": "UnicodeCodePoint",
        }])
    );
    assert_eq!(
        serialized["segments"],
        serde_json::json!([{
            "range": {"start": 0, "end": VARIATION.len()},
            "kind": "Fallback",
            "text": VARIATION_SPEECH,
            "rule_id": "source.fallback",
        }])
    );
    assert!(serialized.get("fully_rendered").is_none());
}

proptest::proptest! {
    #![proptest_config(proptest::test_runner::Config::with_cases(256))]
    #[test]
    fn arbitrary_unicode_is_complete_or_a_real_input_error(
        scalars in proptest::collection::vec(proptest::prelude::any::<char>(), 0..100)
    ) {
        let input: String = scalars.into_iter().collect();
        let normalizer = Normalizer::new().unwrap();
        match normalizer.normalize(&input, &options()) {
            Ok(result) => {
                proptest::prop_assert!(result.complete());
                proptest::prop_assert!(result.issues().is_empty());
                proptest::prop_assert_eq!(result.fallback_used(), !result.fallbacks().is_empty());
                proptest::prop_assert_eq!(normalizer.normalize(&input, &options()).unwrap(), result.clone());
                let mut end = 0;
                let mut boundaries: Vec<_> = unicode_segmentation::UnicodeSegmentation::grapheme_indices(input.as_str(), true)
                    .map(|(start, _)| start).collect();
                boundaries.push(input.len());
                for segment in result.segments() {
                    proptest::prop_assert_eq!(segment.range().start(), end);
                    end = segment.range().end();
                    proptest::prop_assert!(boundaries.contains(&end));
                    proptest::prop_assert!(!segment.text().is_empty());
                    proptest::prop_assert_ne!(segment.kind(), SegmentKind::Unresolved);
                    if segment.kind() == SegmentKind::Verbatim {
                        proptest::prop_assert_eq!(segment.text(), &input[segment.range().start()..end]);
                    }
                }
                proptest::prop_assert_eq!(end, input.len());
                proptest::prop_assert_eq!(result.segments().iter().map(|segment| segment.text()).collect::<String>(), result.normalized_text());
                proptest::prop_assert_eq!(result.segments().iter().filter(|segment| segment.kind() == SegmentKind::Fallback).map(|segment| segment.range()).collect::<Vec<_>>(),
                    result.fallbacks().iter().map(|record| record.range()).collect::<Vec<_>>());
            }
            Err(error) => proptest::prop_assert_eq!(error, NormalizeError::InvalidInput),
        }
    }
}
