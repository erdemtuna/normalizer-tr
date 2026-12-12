//! Current bounded coverage, conservative ambiguity and typed intent.
use normalizer_tr::{
    AmbiguityPolicy, FallbackClass, Hint, HintKind, IssueCategory, NORMALIZER_ID, NormalizeError,
    NormalizeOptions, Normalizer, SegmentKind, SourceRange,
};

fn complete(input: &str, expected: &str) {
    let result = Normalizer::new()
        .unwrap()
        .normalize(input, &NormalizeOptions::default())
        .unwrap();
    assert!(result.complete(), "{input}: {:?}", result.issues());
    assert_eq!(result.normalized_text(), expected, "{input}");
    assert_eq!(result.normalizer_id(), NORMALIZER_ID);
}

#[test]
fn composite_source_target_and_derived_tail_goldens() {
    for (input, output) in [
        ("%3'ten", "yüzde üçten"),
        ("%3,25'ten", "yüzde üç virgül iki beşten"),
        ("TL'den", "Türk lirasından"),
        ("25 TL'den", "yirmi beş Türk lirasından"),
        ("5 kg'dan", "beş kilogramdan"),
        ("5 kg'lık kutu", "beş kilogramlık kutu"),
        ("3 GB'lık", "üç gigabaytlık"),
        ("100 TL'lik", "yüz Türk liralık"),
        ("100,50 TL'lik", "yüz Türk lirası elli kuruşluk"),
        ("25 USD'lik", "yirmi beş dolarlık"),
        ("45 ms", "kırk beş milisaniye"),
        ("45 ms'ye düştü", "kırk beş milisaniyeye düştü"),
        ("500 ms'lik", "beş yüz milisaniyelik"),
        ("10'luk", "onluk"),
        ("25'lik", "yirmi beşlik"),
        ("100'lük", "yüzlük"),
        ("3'lük", "üçlük"),
        ("30'luk bir indirim", "otuzluk bir indirim"),
        ("1990'lı yıllarda", "bin dokuz yüz doksanlı yıllarda"),
        ("80'li yıllar", "seksenli yıllar"),
        ("80’li yıllar", "seksenli yıllar"),
        ("2000'li yılların başı", "iki binli yılların başı"),
        ("4'lü", "dörtlü"),
        ("10'lu", "onlu"),
        ("90'lılar", "doksanlılar"),
        ("90'lılardan", "doksanlılardan"),
        ("5'liye", "beşliye"),
        ("1.'nin", "birincinin"),
        ("4.'ye", "dördüncüye"),
        ("3'üncü'nün", "üçüncünün"),
        ("3'üncünün", "üçüncünün"),
        ("1'incinin", "birincinin"),
        ("6'ncı'ya", "altıncıya"),
        ("25,05 TL'den", "yirmi beş Türk lirası beş kuruştan"),
        ("25 USD'den", "yirmi beş dolardan"),
        ("25,05 USD'den", "yirmi beş dolar beş sentten"),
        ("KDV'den", "katma değer vergisinden"),
        ("PTT'ye", "pe te teye"),
        ("NATO'da", "natoda"),
        ("IBAN'ın", "ibanın"),
        ("TBMM'nin", "te be me menin"),
        ("Prof. Ali", "profesör Ali"),
        ("vb.", "ve benzeri"),
        ("PTT NATO IBAN", "pe te te nato iban"),
    ] {
        complete(input, output);
    }
}

#[test]
fn explicitly_allowed_unit_aliases_area_volume_rates() {
    for (symbol, word) in [
        ("mg", "miligram"),
        ("µg", "mikrogram"),
        ("μg", "mikrogram"),
        ("gr", "gram"),
        ("ml", "mililitre"),
        ("lt", "litre"),
        ("dk", "dakika"),
        ("sn", "saniye"),
        ("sa", "saat"),
        ("m²", "metrekare"),
        ("cm²", "santimetrekare"),
        ("km²", "kilometrekare"),
        ("m³", "metreküp"),
    ] {
        complete(&format!("2 {symbol}"), &format!("iki {word}"));
    }
    complete("90 km/sa", "doksan kilometre saat");
    complete("90 km/h", "doksan kilometre saat");
    complete("5 m/s", "beş metre saniye");
    complete("-0,05 ml'den", "eksi sıfır virgül sıfır beş mililitreden");
    complete("5 m²'ye", "beş metrekareye");
    complete("5 m³'e", "beş metrekübe");
    complete("5 m³'ün", "beş metrekübün");
    complete("5 m³'te", "beş metreküpte");
    complete("2 sa'ten", "iki saatten");
    complete("2 sa'te", "iki saatte");
}

#[test]
fn four_currency_exact_positions_minor_units_and_signs() {
    for (input, output) in [
        ("$40", "kırk dolar"),
        ("€14,05", "on dört avro beş sent"),
        ("25 GBP", "yirmi beş sterlin"),
        ("-0,50 USD", "eksi sıfır dolar elli sent"),
        ("+0,00 EUR", "artı sıfır avro"),
        ("1.234,5 £", "bin iki yüz otuz dört sterlin elli peni"),
        ("GBP 25", "yirmi beş sterlin"),
        ("TL 25", "yirmi beş Türk lirası"),
        ("25€", "yirmi beş avro"),
        ("25€'ya", "yirmi beş avroya"),
        ("25₺'dan", "yirmi beş Türk lirasından"),
        ("₺25", "yirmi beş Türk lirası"),
    ] {
        complete(input, output);
    }
}

#[test]
fn contextual_ranges_keep_written_order_and_exact_fractional_zeros() {
    complete("10-15 Kişi", "on ila on beş Kişi");
    for (input, output) in [
        ("10-15 kişi", "on ila on beş kişi"),
        ("15-10 adet", "on beş ila on adet"),
        (
            "1,05-2,50 kg",
            "bir virgül sıfır beş ila iki virgül beş sıfır kilogram",
        ),
        ("-5--2 gün", "eksi beş ila eksi iki gün"),
        ("3–4 yaş", "üç ila dört yaş"),
    ] {
        complete(input, output);
    }
}

#[test]
fn national_phone_grouping_retains_zeros_and_international_prefix() {
    complete("telefon 25 TL", "telefon yirmi beş Türk lirası");
    complete("telefon 3 adet", "telefon üç adet");
    complete(
        "TELEFON 5321234567",
        "TELEFON beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi",
    );
    complete(
        "0005 001 02 03",
        "sıfır sıfır sıfır beş sıfır sıfır bir sıfır iki sıfır üç",
    );
    complete("+90", "artı doksan");
    complete("+90532", "artı doksan bin beş yüz otuz iki");
    complete("0 1 2", "sıfır bir iki");
    complete("0 5", "sıfır beş");
    complete(
        "0 0 0 0 0 0 0 0 0 0 0",
        "sıfır sıfır sıfır sıfır sıfır sıfır sıfır sıfır sıfır sıfır sıfır",
    );
    complete(
        "0,000000000",
        "sıfır virgül sıfır sıfır sıfır sıfır sıfır sıfır sıfır sıfır sıfır",
    );
    complete(
        "0-123456789 kişi",
        "sıfır ila yüz yirmi üç milyon dört yüz elli altı bin yedi yüz seksen dokuz kişi",
    );
    complete(
        "0850 222 33 44",
        "sıfır sekiz yüz elli iki yüz yirmi iki otuz üç kırk dört",
    );
    complete(
        "0850-222-33-44",
        "sıfır sekiz yüz elli iki yüz yirmi iki otuz üç kırk dört",
    );
    complete(
        "08502223344",
        "sıfır sekiz yüz elli iki yüz yirmi iki otuz üç kırk dört",
    );
    complete(
        "+90 (532) 123 45 67",
        "artı doksan beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi",
    );
    complete(
        "0505 001 02 03",
        "sıfır beş yüz beş sıfır sıfır bir sıfır iki sıfır üç",
    );
    complete(
        "telefon 5321234567",
        "telefon beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi",
    );
}

#[test]
fn full_turkish_iban_checksum_and_groups() {
    let expected = "te re üç üç, sıfır sıfır sıfır altı, bir sıfır sıfır beş, bir dokuz yedi sekiz, altı dört beş yedi, sekiz dört bir üç, iki altı";
    complete("TR330006100519786457841326", expected);
    complete("TR33 0006 1005 1978 6457 8413 26", expected);
    let n = Normalizer::new().unwrap();
    for last in '0'..='9' {
        if last == '6' {
            continue;
        }
        let input = format!("TR33000610051978645784132{last}");
        let result = n.normalize(&input, &NormalizeOptions::default()).unwrap();
        assert!(!result.complete());
        assert_eq!(result.normalized_text(), input);
    }
}

#[test]
fn iban_capture_does_not_claim_ordinary_words_or_following_lexical_quantities() {
    complete("tren ve trafik bugün sakin", "tren ve trafik bugün sakin");
    complete("trafik 25 örnek içerir", "trafik yirmi beş örnek içerir");
    let product = Normalizer::new()
        .unwrap()
        .normalize("AB12 25 TL", &NormalizeOptions::default())
        .unwrap();
    assert_eq!(product.normalized_text(), "AB12 yirmi beş Türk lirası");
    assert!(!product.complete());
    assert_eq!(product.issues().len(), 1);
    assert_eq!(product.issues()[0].range(), SourceRange::new(0, 4));
    assert_eq!(product.segments()[2].kind(), SegmentKind::Money);
    assert_eq!(product.segments()[2].range(), SourceRange::new(5, 10));
    let iban = "TR33 0006 1005 1978 6457 8413 26";
    let spoken = "te re üç üç, sıfır sıfır sıfır altı, bir sıfır sıfır beş, bir dokuz yedi sekiz, altı dört beş yedi, sekiz dört bir üç, iki altı";
    let n = Normalizer::new().unwrap();
    for (tail, expected) in [
        ("NATO", "nato"),
        ("PTT", "pe te te"),
        ("25 TL", "yirmi beş Türk lirası"),
    ] {
        let source = format!("{iban} {tail}");
        let r = n.normalize(&source, &NormalizeOptions::default()).unwrap();
        assert!(r.complete());
        assert!(r.issues().is_empty());
        assert_eq!(r.normalized_text(), format!("{spoken} {expected}"));
        assert_eq!(r.segments()[0].kind(), SegmentKind::Iban);
        assert_eq!(r.segments()[0].range(), SourceRange::new(0, iban.len()));
        assert_eq!(
            r.segments()[2].range(),
            SourceRange::new(iban.len() + 1, source.len())
        );
    }
    for expression in [
        "TR3A 0006 1005 1978 6457 8413 26",
        "TR33 0006 1005 1978 6457 8413 2A",
        "TR33 00A6 1005 1978 6457 8413 26",
        "TR33 0006 1005 1978 6457 8413 26 00",
        "TRAA 0006 1005 1978 6457 8413 26",
    ] {
        let source = format!("{expression} sonraki sözcükler");
        let r = n.normalize(&source, &NormalizeOptions::default()).unwrap();
        assert!(!r.complete());
        assert_eq!(r.normalized_text(), source);
        assert_eq!(r.issues().len(), 1);
        assert_eq!(r.issues()[0].range(), SourceRange::new(0, expression.len()));
        assert_eq!(r.segments()[0].kind(), SegmentKind::Unresolved);
        assert_eq!(
            r.segments()[0].range(),
            SourceRange::new(0, expression.len())
        );
    }
}

#[test]
fn web_addresses_and_role_aware_symbols_preserve_all_components() {
    complete("WEB ornek.net", "WEB ornek nokta net");
    let long = format!("https://ornek.com/{}", "a".repeat(4096));
    complete(
        &long,
        &format!(
            "ha te te pe es iki nokta eğik çizgi eğik çizgi ornek nokta kom eğik çizgi {}",
            "a".repeat(4096)
        ),
    );
    complete("info@ornek.com", "info et ornek nokta kom");
    complete(
        "User01@Ornek.com.tr",
        "User sıfır bir et Ornek nokta com nokta te re",
    );
    complete("#yapayzeka & araştırma", "hashtag yapayzeka ve araştırma");
    complete(
        "www.ornek.com",
        "çift ve çift ve çift ve nokta ornek nokta kom",
    );
    complete("web ornek.net", "web ornek nokta net");
    complete(
        "HTTPS://Ornek.com/A00",
        "ha te te pe es iki nokta eğik çizgi eğik çizgi Ornek nokta kom eğik çizgi A sıfır sıfır",
    );
    complete(
        "https://ornek.com/a@b?x=2",
        "ha te te pe es iki nokta eğik çizgi eğik çizgi ornek nokta kom eğik çizgi a et b soru işareti x eşittir iki",
    );
    complete(
        "https://ornek.com:8080/a01?x=2&y=%20#bolum",
        "ha te te pe es iki nokta eğik çizgi eğik çizgi ornek nokta kom iki nokta sekiz sıfır sekiz sıfır eğik çizgi a sıfır bir soru işareti x eşittir iki ve y eşittir yüzde iki sıfır kare bolum",
    );
    complete(
        "(https://ornek.com/a(b)).",
        "(ha te te pe es iki nokta eğik çizgi eğik çizgi ornek nokta kom eğik çizgi a aç parantez b kapat parantez).",
    );
}

#[test]
fn inflected_ordinal_cues_hold_in_every_policy() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected, ordinal) in [
        ("XX. yüzyılda", "yirminci yüzyılda", SourceRange::new(0, 3)),
        (
            "XXI. yüzyılın sonu",
            "yirmi birinci yüzyılın sonu",
            SourceRange::new(0, 4),
        ),
        ("20. yüzyılda", "yirminci yüzyılda", SourceRange::new(0, 3)),
        ("20. yüzyıl", "yirminci yüzyıl", SourceRange::new(0, 3)),
        (
            "II. Dünya Savaşı'nda",
            "ikinci Dünya Savaşı'nda",
            SourceRange::new(0, 3),
        ),
        (
            "II. Dünya Savaşı'ndan",
            "ikinci Dünya Savaşı'ndan",
            SourceRange::new(0, 3),
        ),
        (
            "II. DÜNYA SAVAŞI'NDA",
            "ikinci DÜNYA SAVAŞI'NDA",
            SourceRange::new(0, 3),
        ),
        (
            "II. Dünya Savaşı\u{2019}nda",
            "ikinci Dünya Savaşı\u{2019}nda",
            SourceRange::new(0, 3),
        ),
        ("20. YÜZYILDA", "yirminci YÜZYILDA", SourceRange::new(0, 3)),
        ("XX. YÜZYILDA", "yirminci YÜZYILDA", SourceRange::new(0, 3)),
        (
            "XXI. YÜZYILIN SONU",
            "yirmi birinci YÜZYILIN SONU",
            SourceRange::new(0, 4),
        ),
    ] {
        for ambiguity_policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = normalizer
                .normalize(
                    input,
                    &NormalizeOptions {
                        ambiguity_policy,
                        ..Default::default()
                    },
                )
                .unwrap();
            assert!(
                result.complete(),
                "{input} {ambiguity_policy:?}: {:?}",
                result.issues()
            );
            assert!(
                result.fallbacks().is_empty(),
                "{input} {ambiguity_policy:?}"
            );
            assert_eq!(
                result.normalized_text(),
                expected,
                "{input} {ambiguity_policy:?}"
            );
            let segment = result
                .segments()
                .iter()
                .find(|segment| matches!(segment.kind(), SegmentKind::Ordinal | SegmentKind::Roman))
                .unwrap_or_else(|| panic!("{input} {ambiguity_policy:?}: no ordinal segment"));
            assert_eq!(segment.range(), ordinal, "{input} {ambiguity_policy:?}");
        }
    }
}

#[test]
fn unfinished_apostrophe_cues_are_not_ordinal_in_any_policy() {
    let normalizer = Normalizer::new().unwrap();
    for (input, fallback) in [
        ("II. Dünya Savaşı'", "ı ı nokta Dünya Savaşı'"),
        ("II. Dünya Savaşı\u{2019}", "ı ı nokta Dünya Savaşı\u{2019}"),
        ("XX. yüzyıl'", "iks iks nokta yüzyıl'"),
        ("20. yüzyıl'", "yirmi. yüzyıl'"),
        ("20. yüzyıl\u{2019}", "yirmi. yüzyıl\u{2019}"),
    ] {
        let preserved = normalizer
            .normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Preserve,
                    ..Default::default()
                },
            )
            .unwrap();
        assert!(!preserved.complete(), "{input}");
        assert!(
            preserved.segments().iter().all(|segment| !matches!(
                segment.kind(),
                SegmentKind::Ordinal | SegmentKind::Roman
            )),
            "{input}"
        );
        assert!(
            normalizer
                .normalize(
                    input,
                    &NormalizeOptions {
                        ambiguity_policy: AmbiguityPolicy::Reject,
                        ..Default::default()
                    },
                )
                .is_err(),
            "{input}"
        );
        let relaxed = normalizer
            .normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Fallback,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(relaxed.normalized_text(), fallback, "{input}");
    }
}

#[test]
fn reviewed_ordinal_nouns_establish_ordinal_intent() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected, ordinal) in [
        (
            "Kredinizin 3. taksiti gecikmiş.",
            "Kredinizin üçüncü taksiti gecikmiş.",
            SourceRange::new(11, 13),
        ),
        (
            "Ofisimiz binanın 12. katında.",
            "Ofisimiz binanın on ikinci katında.",
            SourceRange::new(18, 21),
        ),
        (
            "Bu ay sizi 2. kez arıyoruz.",
            "Bu ay sizi ikinci kez arıyoruz.",
            SourceRange::new(11, 13),
        ),
        (
            "Başvurunuz 1. sırada.",
            "Başvurunuz birinci sırada.",
            SourceRange::new(12, 14),
        ),
        ("Bu 50. madde", "Bu ellinci madde", SourceRange::new(3, 6)),
        ("3. seansa", "üçüncü seansa", SourceRange::new(0, 2)),
        ("3. derse", "üçüncü derse", SourceRange::new(0, 2)),
        ("3. maddeye", "üçüncü maddeye", SourceRange::new(0, 2)),
        ("3. sınıfa", "üçüncü sınıfa", SourceRange::new(0, 2)),
        ("3. sayfaya", "üçüncü sayfaya", SourceRange::new(0, 2)),
        ("3. bölüme", "üçüncü bölüme", SourceRange::new(0, 2)),
        ("3. kademeye", "üçüncü kademeye", SourceRange::new(0, 2)),
        ("3. seansın", "üçüncü seansın", SourceRange::new(0, 2)),
        ("3. dersin", "üçüncü dersin", SourceRange::new(0, 2)),
        ("3. maddenin", "üçüncü maddenin", SourceRange::new(0, 2)),
        ("3. sınıfın", "üçüncü sınıfın", SourceRange::new(0, 2)),
        ("3. sayfanın", "üçüncü sayfanın", SourceRange::new(0, 2)),
        ("3. bölümün", "üçüncü bölümün", SourceRange::new(0, 2)),
        ("3. kademenin", "üçüncü kademenin", SourceRange::new(0, 2)),
        ("3. maddeyi", "üçüncü maddeyi", SourceRange::new(0, 2)),
        ("3. sayfayı", "üçüncü sayfayı", SourceRange::new(0, 2)),
        ("3. kademeyi", "üçüncü kademeyi", SourceRange::new(0, 2)),
        (
            "3. kattaki ofis",
            "üçüncü kattaki ofis",
            SourceRange::new(0, 2),
        ),
        (
            "2. sıradaki kişi",
            "ikinci sıradaki kişi",
            SourceRange::new(0, 2),
        ),
        ("3. sınıftaki", "üçüncü sınıftaki", SourceRange::new(0, 2)),
        ("3. sayfadaki", "üçüncü sayfadaki", SourceRange::new(0, 2)),
        ("3. bölümdeki", "üçüncü bölümdeki", SourceRange::new(0, 2)),
        ("3. dersteki", "üçüncü dersteki", SourceRange::new(0, 2)),
        ("3. maddedeki", "üçüncü maddedeki", SourceRange::new(0, 2)),
        ("3. kademedeki", "üçüncü kademedeki", SourceRange::new(0, 2)),
    ] {
        for ambiguity_policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = normalizer
                .normalize(
                    input,
                    &NormalizeOptions {
                        ambiguity_policy,
                        ..Default::default()
                    },
                )
                .unwrap();
            assert!(result.complete(), "{input} {ambiguity_policy:?}");
            assert_eq!(
                result.normalized_text(),
                expected,
                "{input} {ambiguity_policy:?}"
            );
            let segment = result
                .segments()
                .iter()
                .find(|segment| segment.kind() == SegmentKind::Ordinal)
                .unwrap_or_else(|| panic!("{input} {ambiguity_policy:?}: no ordinal segment"));
            assert_eq!(segment.range(), ordinal, "{input} {ambiguity_policy:?}");
        }
    }
}

#[test]
fn nouns_outside_the_reviewed_list_keep_the_sentence_reading() {
    let normalizer = Normalizer::new().unwrap();
    let fallback = NormalizeOptions {
        ambiguity_policy: AmbiguityPolicy::Fallback,
        ..Default::default()
    };
    for (input, expected) in [
        ("Toplam 25. ifadesi", "Toplam yirmi beş. ifadesi"),
        ("2026. yıl", "iki bin yirmi altı. yıl"),
        ("12. yılında", "on iki. yılında"),
        ("3. kalem", "üç. kalem"),
        ("7. bölge", "yedi. bölge"),
    ] {
        let preserved = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert!(
            !preserved.complete(),
            "{input}: Preserve must stay unresolved"
        );
        assert!(
            !preserved
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Ordinal),
            "{input}: no ordinal segment"
        );
        let relaxed = normalizer.normalize(input, &fallback).unwrap();
        assert_eq!(relaxed.normalized_text(), expected, "{input}");
    }
}

#[test]
fn unreviewed_apostrophe_tails_do_not_license_ordinal_intent() {
    let normalizer = Normalizer::new().unwrap();
    for (input, issues, fallback_text, fallbacks) in [
        (
            "3. kat'xyz",
            vec![(IssueCategory::Ambiguous, 0, 2)],
            "üç. kat'xyz",
            vec![(0, 2, FallbackClass::Number, IssueCategory::Ambiguous)],
        ),
        (
            "3. kat’xyz",
            vec![(IssueCategory::Ambiguous, 0, 2)],
            "üç. kat’xyz",
            vec![(0, 2, FallbackClass::Number, IssueCategory::Ambiguous)],
        ),
        (
            "3. kat'AB12",
            vec![
                (IssueCategory::Ambiguous, 0, 2),
                (IssueCategory::InvalidExpression, 3, 11),
            ],
            "üç. kat kesme a be on iki",
            vec![
                (0, 2, FallbackClass::Number, IssueCategory::Ambiguous),
                (
                    3,
                    11,
                    FallbackClass::Number,
                    IssueCategory::InvalidExpression,
                ),
            ],
        ),
        (
            "3. kat’AB12",
            vec![
                (IssueCategory::Ambiguous, 0, 2),
                (IssueCategory::InvalidExpression, 3, 13),
            ],
            "üç. kat kesme a be on iki",
            vec![
                (0, 2, FallbackClass::Number, IssueCategory::Ambiguous),
                (
                    3,
                    13,
                    FallbackClass::Number,
                    IssueCategory::InvalidExpression,
                ),
            ],
        ),
    ] {
        let preserve = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert_eq!(preserve.normalized_text(), input, "{input}");
        assert!(!preserve.complete(), "{input}");
        assert_eq!(
            preserve
                .issues()
                .iter()
                .map(|issue| (issue.category(), issue.range().start(), issue.range().end()))
                .collect::<Vec<_>>(),
            issues,
            "{input}"
        );
        assert!(
            !preserve
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Ordinal),
            "{input}"
        );
        assert_eq!(
            normalizer.normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Reject,
                    ..Default::default()
                },
            ),
            Err(NormalizeError::Unresolved(preserve.issues().to_vec())),
            "{input}"
        );

        let fallback = normalizer
            .normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Fallback,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(fallback.normalized_text(), fallback_text, "{input}");
        assert!(
            fallback.complete() && fallback.issues().is_empty(),
            "{input}"
        );
        assert_eq!(
            fallback
                .fallbacks()
                .iter()
                .map(|record| {
                    (
                        record.range().start(),
                        record.range().end(),
                        record.attempted_class(),
                        record.original_category().unwrap(),
                    )
                })
                .collect::<Vec<_>>(),
            fallbacks,
            "{input}"
        );
        assert!(
            !fallback
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Ordinal),
            "{input}"
        );
    }
}

#[test]
fn unreviewed_contexts_keep_cardinal_and_letter_readings() {
    let normalizer = Normalizer::new().unwrap();
    let fallback = NormalizeOptions {
        ambiguity_policy: AmbiguityPolicy::Fallback,
        ..Default::default()
    };
    for (input, expected) in [
        ("Toplam 25. ifadesi", "Toplam yirmi beş. ifadesi"),
        ("25. ifadesi", "yirmi beş. ifadesi"),
        ("2026. yıl", "iki bin yirmi altı. yıl"),
        ("IV", "ı ve"),
        ("I.", "ı nokta"),
    ] {
        let result = normalizer.normalize(input, &fallback).unwrap();
        assert_eq!(result.normalized_text(), expected, "{input}");
        assert!(
            !result
                .segments()
                .iter()
                .any(|segment| matches!(segment.kind(), SegmentKind::Ordinal | SegmentKind::Roman)),
            "{input}"
        );
    }
}

#[test]
fn canonical_contextual_romans_and_all_new_hints() {
    complete("II. DÜNYA SAVAŞI", "ikinci DÜNYA SAVAŞI");
    complete("II. dünya savaşı", "ikinci dünya savaşı");
    complete("II. Dünya Savaşı", "ikinci Dünya Savaşı");
    complete("XXI. yüzyıl", "yirmi birinci yüzyıl");
    complete("XX. yüzyılda", "yirminci yüzyılda");
    complete("XXI. yüzyılın sonu", "yirmi birinci yüzyılın sonu");
    complete("20. yüzyılda", "yirminci yüzyılda");
    complete("20. yüzyıl", "yirminci yüzyıl");
    complete("II. Dünya Savaşı'nda", "ikinci Dünya Savaşı'nda");
    complete("II. Dünya Savaşı'ndan", "ikinci Dünya Savaşı'ndan");
    let n = Normalizer::new().unwrap();
    for (input, kind, output, segment) in [
        (
            "25.",
            HintKind::Ordinal,
            "yirmi beşinci",
            SegmentKind::Ordinal,
        ),
        (
            "1.'nin",
            HintKind::Ordinal,
            "birincinin",
            SegmentKind::Ordinal,
        ),
        ("IV", HintKind::Roman, "dört", SegmentKind::Roman),
        ("II.", HintKind::Roman, "ikinci", SegmentKind::Roman),
        ("IV'üncü", HintKind::Roman, "dördüncü", SegmentKind::Roman),
        (
            "IV'üncünün",
            HintKind::Roman,
            "dördüncünün",
            SegmentKind::Roman,
        ),
        ("II.'nin", HintKind::Roman, "ikincinin", SegmentKind::Roman),
        (
            "MMMCMXCIX",
            HintKind::Roman,
            "üç bin dokuz yüz doksan dokuz",
            SegmentKind::Roman,
        ),
        (
            "10-15",
            HintKind::Range,
            "on ila on beş",
            SegmentKind::Range,
        ),
        (
            "5321234567",
            HintKind::Telephone,
            "beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi",
            SegmentKind::Telephone,
        ),
        (
            "ornek.com",
            HintKind::Electronic,
            "ornek nokta kom",
            SegmentKind::Electronic,
        ),
    ] {
        let options = NormalizeOptions {
            hints: vec![Hint::new(SourceRange::new(0, input.len()), kind)],
            ..Default::default()
        };
        let result = n.normalize(input, &options).unwrap();
        assert!(result.complete());
        assert_eq!(result.normalized_text(), output);
        assert_eq!(result.segments()[0].kind(), segment);
    }
}

#[test]
fn invalid_ambiguous_and_unsupported_composites_are_atomic() {
    let n = Normalizer::new().unwrap();
    for input in [
        "IV",
        "I.",
        "Toplam 25.",
        "10-15",
        "TR12 0006 1005",
        "tr330006100519786457841326",
        "TR330006100519786457841327",
        "TR000006100519786457841326",
        "TR990006100519786457841326",
        "DE330006100519786457841326",
        "TR33 00061005 1978 6457 8413 26",
        "TR33 0006 1005 1978 6457 8413 2A",
        "TR3A 0006 1005 1978 6457 8413 26",
        "TR33 00A6 1005 1978 6457 8413 26",
        "TR33 0006 1005 1978 6457 8413 26 00",
        "%3'den",
        "%3,25'den",
        "%3'ten'de",
        "25 TL'dan",
        "5 kg'den",
        "5 kg'lıklar",
        "10'luklar",
        "1990'li",
        "80'lı",
        "1,5'li",
        "-5'li",
        "5'lilik",
        "90'lılerden",
        "40'ıncılık",
        "1,5'luk",
        "1,5'lik",
        "-5'lik",
        "+5'luk",
        "5 °C'lik",
        "5 km/sa'lik",
        "1.'nın",
        "4.'ya",
        "1,005 USD",
        "25 JPY",
        "25 XAU",
        "25 USD EUR",
        "$25 USD",
        "25€ EUR",
        "5 kg + 2 kg",
        "10-15 kişi = 2",
        "5 MG",
        "Prof.'e'nin'den",
        "vb.'nin'in",
        "5 Μg",
        "5 km/s",
        "5 m^2",
        "2 sa'tan",
        "2 sa'ta",
        "1e3 kg",
        "90 mph",
        "3 + 4 = 7",
        "0850 22 33 44",
        "tel 123",
        "0532 123 45 6X",
        "+90 1 2",
        "www.örnek.com",
        "https://xn--rnek-4qa.com/a",
        "info@xn--rnek-4qa.com",
        "user@örnek.com",
        "\"user\"@ornek.com",
        "\"user name\"@ornek.com",
        "ftp://ornek.com/a",
        "https://user:secret@ornek.com/a",
        "https://ornek.com/%ZZ",
        "https://ornek.com:99999/a",
        "https://ornek.invalid/a",
        "ornek.com",
    ] {
        let r = n.normalize(input, &NormalizeOptions::default()).unwrap();
        assert!(!r.complete(), "{input}");
        assert_eq!(r.normalized_text(), input, "{input}");
        assert_eq!(
            n.normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Reject,
                    ..Default::default()
                }
            ),
            Err(NormalizeError::Unresolved(r.issues().to_vec())),
            "{input}"
        );
    }
}

#[test]
fn malformed_new_hints_do_not_legalize_values_or_partial_ranges() {
    let n = Normalizer::new().unwrap();
    for (input, kind) in [
        ("IIII", HintKind::Roman),
        ("VX", HintKind::Roman),
        ("MMMM", HintKind::Roman),
        ("25", HintKind::Ordinal),
        ("1,2.", HintKind::Ordinal),
        ("12:34", HintKind::Range),
        ("+44 5321234567", HintKind::Telephone),
        ("https://ornek.com/%G0", HintKind::Electronic),
    ] {
        let r = n.normalize(
            input,
            &NormalizeOptions {
                hints: vec![Hint::new(SourceRange::new(0, input.len()), kind)],
                ..Default::default()
            },
        );
        assert_eq!(r, Err(NormalizeError::InvalidHint), "{input}");
    }
}

#[test]
fn clock_minutes_keep_their_leading_zero() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "Kurye saat 09:05'te kapınızda olacak.",
            "Kurye saat dokuz sıfır beşte kapınızda olacak.",
        ),
        (
            "Saat 09:07'de başlayacak.",
            "Saat dokuz sıfır yedide başlayacak.",
        ),
        ("Saat 10:05'te görüşelim.", "Saat on sıfır beşte görüşelim."),
    ] {
        for ambiguity_policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = normalizer
                .normalize(
                    input,
                    &NormalizeOptions {
                        ambiguity_policy,
                        ..Default::default()
                    },
                )
                .unwrap();
            assert!(result.complete(), "{input} {ambiguity_policy:?}");
            assert_eq!(
                result.normalized_text(),
                expected,
                "{input} {ambiguity_policy:?}"
            );
        }
    }
}

#[test]
fn identifier_cues_read_the_digits_one_by_one() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "Başvuru numaranız 20261114.",
            "Başvuru numaranız iki sıfır iki altı bir bir bir dört.",
        ),
        (
            "Kargo takip numaranız 7340 1129 58.",
            "Kargo takip numaranız yedi üç dört sıfır bir bir iki dokuz beş sekiz.",
        ),
        (
            "Hesap kodunuz 118734",
            "Hesap kodunuz bir bir sekiz yedi üç dört",
        ),
        ("PIN 1234", "PIN bir iki üç dört"),
        ("Kod 12345", "Kod bir iki üç dört beş"),
        ("Kod: 1234", "Kod: bir iki üç dört"),
        ("PIN: 1234", "PIN: bir iki üç dört"),
        (
            "Numara: 1234567890",
            "Numara: bir iki üç dört beş altı yedi sekiz dokuz sıfır",
        ),
        ("Kod : 1234", "Kod : bir iki üç dört"),
        ("Müşteri sayısı: 25000", "Müşteri sayısı: yirmi beş bin"),
        (
            "Hesap numaranız 123456",
            "Hesap numaranız bir iki üç dört beş altı",
        ),
        (
            "Fatura numaranız 123456",
            "Fatura numaranız bir iki üç dört beş altı",
        ),
        ("IBAN 123456", "iban bir iki üç dört beş altı"),
        (
            "Müşteri numaranız 004512",
            "Müşteri numaranız sıfır sıfır dört beş bir iki",
        ),
    ] {
        for ambiguity_policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = normalizer
                .normalize(
                    input,
                    &NormalizeOptions {
                        ambiguity_policy,
                        ..Default::default()
                    },
                )
                .unwrap();
            assert!(result.complete(), "{input} {ambiguity_policy:?}");
            assert_eq!(
                result.normalized_text(),
                expected,
                "{input} {ambiguity_policy:?}"
            );
        }
    }
}

#[test]
fn generic_account_and_invoice_words_do_not_imply_identifier_digits() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "Hesabınıza 1234 yatırıldı.",
            "Hesabınıza bin iki yüz otuz dört yatırıldı.",
        ),
        (
            "Fatura tutarınız 250000",
            "Fatura tutarınız iki yüz elli bin",
        ),
        (
            "Fatura tutarınız: 250000",
            "Fatura tutarınız: iki yüz elli bin",
        ),
        ("Hesap bakiyeniz 250000", "Hesap bakiyeniz iki yüz elli bin"),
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
            assert!(
                result.complete() && result.issues().is_empty(),
                "{input} {policy:?}"
            );
            assert_eq!(result.normalized_text(), expected, "{input} {policy:?}");
            assert!(
                !result
                    .segments()
                    .iter()
                    .any(|segment| segment.kind() == SegmentKind::Digits),
                "{input} {policy:?}"
            );
        }
    }
}

#[test]
fn quantity_forms_block_preceding_identifier_cues() {
    let normalizer = Normalizer::new().unwrap();
    for (input, range) in [
        ("Kimlik ücretiniz 250000", SourceRange::new(18, 24)),
        ("Dosya bedeliniz 250000", SourceRange::new(16, 22)),
        ("Referans sayınız 250000", SourceRange::new(19, 25)),
        ("Kimlik ücreti 250000", SourceRange::new(15, 21)),
        ("Dosya bedeli 250000", SourceRange::new(13, 19)),
        ("Referans sayısı 250000", SourceRange::new(18, 24)),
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
            assert_eq!(
                result.normalized_text(),
                format!("{}iki yüz elli bin", &input[..range.start()]),
                "{input} {policy:?}"
            );
            assert!(
                result.complete() && result.issues().is_empty() && result.fallbacks().is_empty(),
                "{input} {policy:?}"
            );
            assert!(!result.fallback_used(), "{input} {policy:?}");
            let segments = result.segments();
            assert_eq!(segments.len(), 2, "{input} {policy:?}");
            assert_eq!(segments[0].range(), SourceRange::new(0, range.start()));
            assert_eq!(segments[0].kind(), SegmentKind::Verbatim);
            assert_eq!(segments[0].text(), &input[..range.start()]);
            assert_eq!(segments[1].range(), range, "{input} {policy:?}");
            assert_eq!(segments[1].kind(), SegmentKind::Cardinal);
            assert_eq!(segments[1].rule_id(), "number");
        }
    }
}

#[test]
fn identifier_digits_need_an_explicit_field_word() {
    let normalizer = Normalizer::new().unwrap();
    // A generic domain noun does not certify a code. The word that sits in
    // front of the number keeps its value reading, so an amount stays an amount.
    for (input, expected, number) in [
        (
            "Başvuru ücretiniz 250000",
            "Başvuru ücretiniz iki yüz elli bin",
            SourceRange::new(20, 26),
        ),
        (
            "Başvuru ücretiniz: 250000",
            "Başvuru ücretiniz: iki yüz elli bin",
            SourceRange::new(21, 27),
        ),
        (
            "Poliçe priminiz 250000",
            "Poliçe priminiz iki yüz elli bin",
            SourceRange::new(17, 23),
        ),
        (
            "Başvuru sayınız 250000",
            "Başvuru sayınız iki yüz elli bin",
            SourceRange::new(19, 25),
        ),
        (
            "Abone bedeliniz 250000",
            "Abone bedeliniz iki yüz elli bin",
            SourceRange::new(16, 22),
        ),
        (
            "Poliçe 20261114",
            "Poliçe yirmi milyon iki yüz altmış bir bin yüz on dört",
            SourceRange::new(8, 16),
        ),
        (
            "Başvuru 20261114",
            "Başvuru yirmi milyon iki yüz altmış bir bin yüz on dört",
            SourceRange::new(9, 17),
        ),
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
            assert_eq!(result.normalized_text(), expected, "{input} {policy:?}");
            assert!(
                result.complete() && result.issues().is_empty() && result.fallbacks().is_empty(),
                "{input} {policy:?}"
            );
            assert!(
                !result
                    .segments()
                    .iter()
                    .any(|segment| segment.kind() == SegmentKind::Digits),
                "{input} {policy:?}"
            );
            let value = result
                .segments()
                .iter()
                .find(|segment| segment.range() == number)
                .expect("the number keeps one segment");
            assert_eq!(value.kind(), SegmentKind::Cardinal, "{input} {policy:?}");
        }
    }
    // An explicit field word keeps the digit reading.
    for (input, expected, digits) in [
        (
            "Hesap numaranız 123456",
            "Hesap numaranız bir iki üç dört beş altı",
            SourceRange::new(17, 23),
        ),
        (
            "Hesap kodunuz 118734",
            "Hesap kodunuz bir bir sekiz yedi üç dört",
            SourceRange::new(14, 20),
        ),
        ("PIN 1234", "PIN bir iki üç dört", SourceRange::new(4, 8)),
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
            assert_eq!(result.normalized_text(), expected, "{input} {policy:?}");
            assert!(
                result.complete() && result.issues().is_empty() && result.fallbacks().is_empty(),
                "{input} {policy:?}"
            );
            let segment = result
                .segments()
                .iter()
                .find(|segment| segment.range() == digits)
                .expect("the code has one segment");
            assert_eq!(segment.kind(), SegmentKind::Digits, "{input} {policy:?}");
        }
    }
}

#[test]
fn a_between_phrase_selects_ile_for_a_clock_range() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "Kurye perşembe 09:00-13:00 arası gelecek.",
            "Kurye perşembe dokuz ile on üç arası gelecek.",
        ),
        (
            "Şubemiz 09:00–17:30 saatleri arasında açık.",
            "Şubemiz dokuz ile on yedi otuz saatleri arasında açık.",
        ),
        (
            "Açılış 09:00-13:00 saatleri aralığında.",
            "Açılış dokuz ile on üç saatleri aralığında.",
        ),
        (
            "Mesai 09:00-13:00 olarak duyuruldu.",
            "Mesai dokuz ila on üç olarak duyuruldu.",
        ),
        (
            "Aralık 09:00-13:00 zaman aralığında.",
            "Aralık dokuz ila on üç zaman aralığında.",
        ),
    ] {
        let result = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert_eq!(result.normalized_text(), expected, "{input}");
    }
}

#[test]
fn values_and_telephone_shapes_keep_their_reading() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "Müşteri sayısı 25000 oldu.",
            "Müşteri sayısı yirmi beş bin oldu.",
        ),
        ("Kart limiti 25000 lira.", "Kart limiti yirmi beş bin lira."),
        (
            "532 123 45 67'den",
            "beş yüz otuz iki yüz yirmi üç kırk beş altmış yediden",
        ),
    ] {
        let result = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert_eq!(result.normalized_text(), expected, "{input}");
    }
}

#[test]
fn quantity_owners_win_over_identifier_cues() {
    let normalizer = Normalizer::new().unwrap();
    for policy in [
        AmbiguityPolicy::Preserve,
        AmbiguityPolicy::Reject,
        AmbiguityPolicy::Fallback,
    ] {
        let result = normalizer
            .normalize(
                "Kod 250000 TL",
                &NormalizeOptions {
                    ambiguity_policy: policy,
                    ..Default::default()
                },
            )
            .unwrap();
        assert!(result.complete(), "Kod 250000 TL {policy:?}");
        assert_eq!(
            result.normalized_text(),
            "Kod iki yüz elli bin Türk lirası",
            "{policy:?}"
        );
        assert!(
            !result
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Digits),
            "Kod 250000 TL {policy:?}"
        );
    }

    for (input, range, fallback_text) in [
        (
            "Kod 123456 kg'ye",
            SourceRange::new(4, 16),
            "Kod yüz yirmi üç bin dört yüz elli altı kilogram kesme ye",
        ),
        (
            "Kargo takip numaranız 7340 1129 58 TL",
            SourceRange::new(23, 38),
            "Kargo takip numaranız yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz Türk lirası",
        ),
    ] {
        let preserve = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert_eq!(preserve.normalized_text(), input, "{input}");
        assert!(!preserve.complete(), "{input}");
        assert_eq!(
            preserve
                .issues()
                .iter()
                .map(|issue| (issue.range(), issue.category()))
                .collect::<Vec<_>>(),
            [(range, IssueCategory::InvalidExpression)],
            "{input}"
        );
        assert!(
            !preserve
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Digits),
            "{input}"
        );
        assert_eq!(
            normalizer.normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Reject,
                    ..Default::default()
                },
            ),
            Err(NormalizeError::Unresolved(preserve.issues().to_vec())),
            "{input}"
        );
        let fallback = normalizer
            .normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Fallback,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(fallback.normalized_text(), fallback_text, "{input}");
        assert!(
            fallback.complete() && fallback.issues().is_empty(),
            "{input}"
        );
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
                range,
                FallbackClass::Quantity,
                Some(IssueCategory::InvalidExpression)
            )],
            "{input}"
        );
    }
}

#[test]
fn grouped_identifier_stops_at_the_sentence_period() {
    let normalizer = Normalizer::new().unwrap();
    for policy in [
        AmbiguityPolicy::Preserve,
        AmbiguityPolicy::Reject,
        AmbiguityPolicy::Fallback,
    ] {
        let result = normalizer
            .normalize(
                "Kod 7340 1129 58. 42",
                &NormalizeOptions {
                    ambiguity_policy: policy,
                    ..Default::default()
                },
            )
            .unwrap();
        assert!(
            result.complete() && result.issues().is_empty(),
            "{policy:?}"
        );
        assert_eq!(
            result.normalized_text(),
            "Kod yedi üç dört sıfır bir bir iki dokuz beş sekiz. kırk iki",
            "{policy:?}"
        );
        let digits: Vec<_> = result
            .segments()
            .iter()
            .filter(|segment| segment.kind() == SegmentKind::Digits)
            .map(|segment| segment.range())
            .collect();
        assert_eq!(digits, [SourceRange::new(4, 16)], "{policy:?}");
    }
}

#[test]
fn identifier_quantity_and_compound_owners_stay_atomic() {
    let normalizer = Normalizer::new().unwrap();
    for (input, range, fallback_text, class) in [
        (
            "Kod 123456 oz",
            SourceRange::new(4, 13),
            "Kod yüz yirmi üç bin dört yüz elli altı oz",
            FallbackClass::Quantity,
        ),
        (
            "Kod 123456 cl",
            SourceRange::new(4, 13),
            "Kod yüz yirmi üç bin dört yüz elli altı cl",
            FallbackClass::Quantity,
        ),
        (
            "Kod 123456 cm^2",
            SourceRange::new(4, 15),
            "Kod yüz yirmi üç bin dört yüz elli altı santimetre şapka işareti iki",
            FallbackClass::Quantity,
        ),
        (
            "Kod 123456 / 7",
            SourceRange::new(4, 14),
            "Kod yüz yirmi üç bin dört yüz elli altı eğik çizgi yedi",
            FallbackClass::Expression,
        ),
    ] {
        let preserve = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert_eq!(preserve.normalized_text(), input, "{input}");
        assert!(!preserve.complete(), "{input}");
        assert_eq!(
            preserve
                .issues()
                .iter()
                .map(|issue| (issue.range(), issue.category()))
                .collect::<Vec<_>>(),
            [(range, IssueCategory::Unsupported)],
            "{input}"
        );
        assert!(
            !preserve
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Digits),
            "{input}"
        );
        assert_eq!(
            normalizer.normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Reject,
                    ..Default::default()
                },
            ),
            Err(NormalizeError::Unresolved(preserve.issues().to_vec())),
            "{input}"
        );
        let fallback = normalizer
            .normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Fallback,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(fallback.normalized_text(), fallback_text, "{input}");
        assert!(
            fallback.complete() && fallback.issues().is_empty(),
            "{input}"
        );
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
            [(range, class, Some(IssueCategory::Unsupported))],
            "{input}"
        );
    }
}

#[test]
fn grouped_identifier_terminal_owner_stays_atomic() {
    let normalizer = Normalizer::new().unwrap();
    for (input, preserve_text, range, fallback_text, class) in [
        (
            "Kod 7340 1129 58 oz",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz 58 oz",
            SourceRange::new(14, 19),
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz oz",
            FallbackClass::Quantity,
        ),
        (
            "Kod 7340 1129 58 cl",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz 58 cl",
            SourceRange::new(14, 19),
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz cl",
            FallbackClass::Quantity,
        ),
        (
            "Kod 7340 1129 58 cm^2",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz 58 cm^2",
            SourceRange::new(14, 21),
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz santimetre şapka işareti iki",
            FallbackClass::Quantity,
        ),
        (
            "Kod 7340 1129 58 / 7",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz 58 / 7",
            SourceRange::new(14, 20),
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz eğik çizgi yedi",
            FallbackClass::Expression,
        ),
        (
            "Kod 7340 1129 58 = 7",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz 58 = 7",
            SourceRange::new(14, 20),
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz eşittir yedi",
            FallbackClass::Expression,
        ),
        (
            "Kod 7340 1129 58 + 7",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz 58 + 7",
            SourceRange::new(14, 20),
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz artı yedi",
            FallbackClass::Expression,
        ),
        (
            "Kod 7340 1129 58 - 7",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz 58 - 7",
            SourceRange::new(14, 20),
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz tire yedi",
            FallbackClass::Expression,
        ),
    ] {
        let preserve = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert_eq!(preserve.normalized_text(), preserve_text, "{input}");
        assert!(!preserve.complete(), "{input}");
        assert_eq!(
            preserve
                .issues()
                .iter()
                .map(|issue| (issue.range(), issue.category()))
                .collect::<Vec<_>>(),
            [(range, IssueCategory::Unsupported)],
            "{input}"
        );
        assert!(
            !preserve
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Digits),
            "{input}"
        );
        assert_eq!(
            normalizer.normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Reject,
                    ..Default::default()
                },
            ),
            Err(NormalizeError::Unresolved(preserve.issues().to_vec())),
            "{input}"
        );
        let fallback = normalizer
            .normalize(
                input,
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Fallback,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(fallback.normalized_text(), fallback_text, "{input}");
        assert!(
            fallback.complete() && fallback.issues().is_empty(),
            "{input}"
        );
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
            [(range, class, Some(IssueCategory::Unsupported))],
            "{input}"
        );
    }
}

#[test]
fn single_code_sentence_period_stays_outside_the_claim() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected, range) in [
        (
            "PIN 1234. 42",
            "PIN bir iki üç dört. kırk iki",
            SourceRange::new(4, 8),
        ),
        (
            "Kod 12345. 42",
            "Kod bir iki üç dört beş. kırk iki",
            SourceRange::new(4, 9),
        ),
        (
            "Kod 20261114. 42",
            "Kod iki sıfır iki altı bir bir bir dört. kırk iki",
            SourceRange::new(4, 12),
        ),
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
            assert!(
                result.complete() && result.issues().is_empty(),
                "{input} {policy:?}"
            );
            assert_eq!(result.normalized_text(), expected, "{input} {policy:?}");
            let digits: Vec<_> = result
                .segments()
                .iter()
                .filter(|segment| segment.kind() == SegmentKind::Digits)
                .map(|segment| segment.range())
                .collect();
            assert_eq!(digits, [range], "{input} {policy:?}");
        }
    }
}

#[test]
fn rejected_two_group_run_does_not_certify_its_suffix() {
    let normalizer = Normalizer::new().unwrap();
    for policy in [
        AmbiguityPolicy::Preserve,
        AmbiguityPolicy::Reject,
        AmbiguityPolicy::Fallback,
    ] {
        let result = normalizer
            .normalize(
                "Kod 1234 5678",
                &NormalizeOptions {
                    ambiguity_policy: policy,
                    ..Default::default()
                },
            )
            .unwrap();
        assert!(
            result.complete() && result.issues().is_empty(),
            "{policy:?}"
        );
        assert_eq!(
            result.normalized_text(),
            "Kod bin iki yüz otuz dört beş bin altı yüz yetmiş sekiz",
            "{policy:?}"
        );
        assert!(
            !result
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Digits),
            "{policy:?}"
        );
    }

    let preserve = normalizer
        .normalize("Kod 1234 5678.", &NormalizeOptions::default())
        .unwrap();
    assert_eq!(
        preserve.normalized_text(),
        "Kod bin iki yüz otuz dört 5678."
    );
    assert!(!preserve.complete());
    assert_eq!(
        preserve
            .issues()
            .iter()
            .map(|issue| (issue.range(), issue.category()))
            .collect::<Vec<_>>(),
        [(SourceRange::new(9, 14), IssueCategory::Ambiguous)]
    );
    assert_eq!(
        normalizer.normalize(
            "Kod 1234 5678.",
            &NormalizeOptions {
                ambiguity_policy: AmbiguityPolicy::Reject,
                ..Default::default()
            },
        ),
        Err(NormalizeError::Unresolved(preserve.issues().to_vec()))
    );
    let fallback = normalizer
        .normalize(
            "Kod 1234 5678.",
            &NormalizeOptions {
                ambiguity_policy: AmbiguityPolicy::Fallback,
                ..Default::default()
            },
        )
        .unwrap();
    assert_eq!(
        fallback.normalized_text(),
        "Kod bin iki yüz otuz dört beş bin altı yüz yetmiş sekiz."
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
            SourceRange::new(9, 14),
            FallbackClass::Number,
            Some(IssueCategory::Ambiguous)
        )]
    );
}

#[test]
fn uncued_and_overlong_groups_are_not_identifier_digits() {
    let normalizer = Normalizer::new().unwrap();
    for (input, expected) in [
        (
            "7340 1129 58",
            "yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz",
        ),
        (
            "Kod 7340 1129 58 1234 5678 9012 3456 7890",
            "Kod yedi bin üç yüz kırk bin yüz yirmi dokuz elli sekiz bin iki yüz otuz dört beş bin altı yüz yetmiş sekiz dokuz bin on iki üç bin dört yüz elli altı yedi bin sekiz yüz doksan",
        ),
    ] {
        let result = normalizer
            .normalize(input, &NormalizeOptions::default())
            .unwrap();
        assert!(result.complete(), "{input}");
        assert_eq!(result.normalized_text(), expected, "{input}");
        assert!(
            !result
                .segments()
                .iter()
                .any(|segment| segment.kind() == SegmentKind::Digits),
            "{input}"
        );
    }
}
