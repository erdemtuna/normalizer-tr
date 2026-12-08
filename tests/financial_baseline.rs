//! Exact report baseline and reusable contrasting financial frames.
use normalizer_tr::{AmbiguityPolicy, NormalizeOptions, Normalizer, SegmentKind, SourceRange};

#[test]
fn exact_financial_baseline_and_original_partition() {
    let input = include_str!("fixtures/financial-input.txt").trim_end_matches(['\r', '\n']);
    let expected = include_str!("fixtures/financial-output.txt").trim_end_matches(['\r', '\n']);
    assert_eq!(input.len(), 108);
    let normalizer = Normalizer::new().unwrap();
    for policy in [
        AmbiguityPolicy::Preserve,
        AmbiguityPolicy::Reject,
        AmbiguityPolicy::Fallback,
    ] {
        let result = normalizer
            .normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: policy,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(result.normalized_text(), expected);
        assert!(result.complete());
        assert!(result.issues().is_empty());
        assert!(!result.fallback_used());
        let transformed: Vec<_> = result
            .segments()
            .iter()
            .filter(|s| s.kind() != SegmentKind::Verbatim)
            .map(|s| (s.kind(), s.range()))
            .collect();
        assert_eq!(
            transformed,
            [
                (SegmentKind::Date, SourceRange::new(0, 13)),
                (SegmentKind::Time, SourceRange::new(19, 27)),
                (SegmentKind::Percent, SourceRange::new(51, 60)),
                (SegmentKind::Abbreviation, SourceRange::new(70, 73)),
                (SegmentKind::Money, SourceRange::new(80, 95)),
            ]
        );
        let mut cursor = 0;
        for segment in result.segments() {
            assert_eq!(segment.range().start(), cursor);
            cursor = segment.range().end();
            if segment.kind() == SegmentKind::Verbatim {
                assert_eq!(segment.text(), &input[segment.range().start()..cursor]);
            }
        }
        assert_eq!(cursor, input.len());
        assert_eq!(
            result
                .segments()
                .iter()
                .map(|s| s.text())
                .collect::<String>(),
            expected
        );
    }
}

#[test]
fn reusable_temporal_financial_variants() {
    let normalizer = Normalizer::new().unwrap();
    let cases = [
        (
            "29.02.2024'te saat 10:00'da %4'lük ve 1.000,05 TL.",
            "yirmi dokuz Şubat iki bin yirmi dörtte saat onda yüzde dörtlük ve bin Türk lirası beş kuruş.",
        ),
        (
            "01.01.2000'de saat 01:04'te %6'lık KDV 0,5 TRY",
            "bir Ocak iki binde saat bir sıfır dörtte yüzde altılık katma değer vergisi sıfır Türk lirası elli kuruş",
        ),
        (
            "31.12.2025'te saat 23:59'da %10'luk -0,00 TL",
            "otuz bir Aralık iki bin yirmi beşte saat yirmi üç elli dokuzda yüzde onluk eksi sıfır Türk lirası",
        ),
    ];
    for (input, expected) in cases {
        let result = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert_eq!(result.normalized_text(), expected, "{input}");
        assert!(result.complete(), "{input}: {:?}", result.issues());
    }
}

#[test]
fn dot_minor_money_reads_the_kurus_that_american_usage_writes() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "Toplam borcunuz 2450.75 TL.",
            "Toplam borcunuz iki bin dört yüz elli Türk lirası yetmiş beş kuruş.",
        ),
        ("Tutar 1.5 TL.", "Tutar bir Türk lirası elli kuruş."),
        ("Tutar 0.50 TL.", "Tutar sıfır Türk lirası elli kuruş."),
    ] {
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = normalizer
                .normalize(
                    input,
                    &NormalizeOptions {
                        ambiguity_policy: policy,
                        ..Default::default()
                    },
                )
                .unwrap();
            assert!(result.complete(), "{input} {policy:?}");
            assert_eq!(result.normalized_text(), expected, "{input} {policy:?}");
        }
    }
}

#[test]
fn grouping_and_quantity_dots_are_not_minor_units() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "Kalan bakiye 1.250 TL.",
            "Kalan bakiye bin iki yüz elli Türk lirası.",
        ),
        (
            "Kalan bakiye 1.250,50 TL.",
            "Kalan bakiye bin iki yüz elli Türk lirası elli kuruş.",
        ),
        (
            "Tutar 12.345.678 TL.",
            "Tutar on iki milyon üç yüz kırk beş bin altı yüz yetmiş sekiz Türk lirası.",
        ),
    ] {
        let result = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert!(result.complete(), "{input}");
        assert_eq!(result.normalized_text(), expected, "{input}");
    }
    // A dot without a currency stays a quantity reading.
    let preserve = normalizer
        .normalize("Hacim 1.5 litre", &NormalizeOptions::default())
        .unwrap();
    assert!(!preserve.complete());
    assert_eq!(preserve.normalized_text(), "Hacim 1.5 litre");
    assert!(
        normalizer
            .normalize(
                "Hacim 1.5 litre",
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Reject,
                    ..Default::default()
                },
            )
            .is_err()
    );
    let quantity = normalizer
        .normalize(
            "Hacim 1.5 litre",
            &NormalizeOptions {
                ambiguity_policy: AmbiguityPolicy::Fallback,
                ..Default::default()
            },
        )
        .unwrap();
    assert_eq!(quantity.normalized_text(), "Hacim bir nokta beş litre");
}
