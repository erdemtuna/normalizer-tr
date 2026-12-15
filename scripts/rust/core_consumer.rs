//! Standalone packaged-core consumer. No Python or workspace source path.
#[cfg(test)]
mod tests {
    use normalizer_tr::{
        AmbiguityPolicy, Hint, HintKind, NORMALIZER_ID, NormalizeOptions, Normalizer, SourceRange,
    };
    #[test]
    fn normalized_text_transfers_its_buffer_without_losing_partial_output() {
        let n = Normalizer::new().unwrap();
        for policy in [
            AmbiguityPolicy::Preserve,
            AmbiguityPolicy::Reject,
            AmbiguityPolicy::Fallback,
        ] {
            let result = n
                .normalize(
                    "25 TL",
                    &NormalizeOptions {
                        ambiguity_policy: policy,
                        ..Default::default()
                    },
                )
                .unwrap();
            assert!(result.complete());
            assert!(result.issues().is_empty());
            assert!(result.fallbacks().is_empty());
            let buffer = result.normalized_text().as_ptr();
            let text: String = result.into_normalized_text();
            assert_eq!(text, "yirmi beş Türk lirası");
            assert_eq!(text.as_ptr(), buffer);
        }

        for policy in [AmbiguityPolicy::Preserve, AmbiguityPolicy::Fallback] {
            let result = n
                .normalize(
                    "AB12 25 TL",
                    &NormalizeOptions {
                        ambiguity_policy: policy,
                        ..Default::default()
                    },
                )
                .unwrap();
            let expected = if policy == AmbiguityPolicy::Preserve {
                assert!(!result.complete());
                assert_eq!(result.issues().len(), 1);
                assert_eq!(result.issues()[0].range(), SourceRange::new(0, 4));
                assert!(result.fallbacks().is_empty());
                "AB12 yirmi beş Türk lirası"
            } else {
                assert!(result.complete());
                assert!(result.issues().is_empty());
                assert_eq!(result.fallbacks().len(), 1);
                assert_eq!(result.fallbacks()[0].range(), SourceRange::new(0, 4));
                "a be bir iki yirmi beş Türk lirası"
            };
            let buffer = result.normalized_text().as_ptr();
            let text = result.into_normalized_text();
            assert_eq!(text, expected);
            assert_eq!(text.as_ptr(), buffer);
        }
    }
    #[test]
    fn actual_readings_and_identity() {
        let n = Normalizer::new().unwrap();
        assert_eq!(n.normalizer_id(), NORMALIZER_ID);
        for (input, expected) in [
            ("25 TL'den", "yirmi beş Türk lirasından"),
            ("1.'nin", "birincinin"),
            ("10-15 kişi", "on ila on beş kişi"),
            ("info@ornek.com", "info et ornek nokta kom"),
            ("tren trafik", "tren trafik"),
            ("1 234,50TL", "bin iki yüz otuz dört Türk lirası elli kuruş"),
            ("5°C", "beş derece Santigrat"),
            ("ABC", "ABC"),
            ("tarih 03/04/2026", "tarih üç Nisan iki bin yirmi altı"),
            ("CHP ve AKP", "ce he pe ve a ke pe"),
            ("SGK'ya", "se ge kaya"),
            ("PDF'ten", "pe de eften"),
            ("CHP,AKP:", "ce he pe,a ke pe:"),
            ("Claude'a", "kloda"),
            ("ChatGPT", "çet ci pi ti"),
            ("GitHub Copilot", "git hab ko paylıt"),
            ("25kg;CHP,AKP", "yirmi beş kilogram;ce he pe,a ke pe"),
            ("Claude,Hugging Face,UNKNOWN", "Claude,Hugging Face,UNKNOWN"),
            ("90 km/sa", "doksan kilometre saat"),
            ("600 TL'dir", "altı yüz Türk lirasıdır"),
            ("2026/12/31", "otuz bir Aralık iki bin yirmi altı"),
            ("13:00-17:00 arasında", "on üç ile on yedi arasında"),
            ("2 x 5kg", "iki çarpı beş kilogram"),
            ("adres No:5 2 x 3 Kat:3", "adres numara beş iki çarpı üç kat üç"),
        ] {
            for policy in [
                AmbiguityPolicy::Preserve,
                AmbiguityPolicy::Reject,
                AmbiguityPolicy::Fallback,
            ] {
                let r = n
                    .normalize(
                        input,
                        &NormalizeOptions {
                            ambiguity_policy: policy,
                            ..Default::default()
                        },
                    )
                    .unwrap();
                assert!(r.complete());
                assert!(!r.fallback_used());
                assert_eq!(r.normalized_text(), expected);
            }
        }
    }
    #[test]
    fn hint_and_partial_are_current_api() {
        let n = Normalizer::new().unwrap();
        let r = n
            .normalize(
                "IV",
                &NormalizeOptions {
                    hints: vec![Hint::new(SourceRange::new(0, 2), HintKind::Roman)],
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(r.normalized_text(), "dört");
        let r = n
            .normalize("AB12 25 TL", &NormalizeOptions::default())
            .unwrap();
        assert!(!r.complete());
        assert_eq!(r.normalized_text(), "AB12 yirmi beş Türk lirası");
        assert_eq!(r.issues()[0].range(), SourceRange::new(0, 4));
    }
    #[test]
    fn fallback_is_available_from_packaged_core() {
        let result = Normalizer::new()
            .unwrap()
            .normalize(
                "AB12; 40.03.2026; 🫠",
                &NormalizeOptions {
                    ambiguity_policy: AmbiguityPolicy::Fallback,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(
            result.normalized_text(),
            "a be bir iki; kırk Mart iki bin yirmi altı; unikod u artı bir fe a e sıfır"
        );
        assert!(result.complete());
        assert!(result.issues().is_empty());
        assert_eq!(result.fallbacks().len(), 3);
        assert!(result.fallback_used());
    }
    #[test]
    fn financial_fixture_full_result() {
        let n = Normalizer::new().unwrap();
        let input = "14.03.2026'da saat 09:30'da imzalanan sözleşmede %37,5'lik sapma ve KDV dahil 1.847.293,50 TL fark vardı.";
        let expected = "on dört Mart iki bin yirmi altıda saat dokuz otuzda imzalanan sözleşmede yüzde otuz yedi virgül beşlik sapma ve katma değer vergisi dahil bir milyon sekiz yüz kırk yedi bin iki yüz doksan üç Türk lirası elli kuruş fark vardı.";
        assert_eq!(input.len(), 108);
        let r = n.normalize(input, &NormalizeOptions::default()).unwrap();
        assert!(r.complete());
        assert!(r.issues().is_empty());
        assert_eq!(r.normalized_text(), expected);
        let ranges: Vec<_> = r.segments().iter().map(|s| s.range()).collect();
        assert!(ranges.is_sorted());
        assert!(ranges.iter().all(|range| !range.is_empty()));
        assert_eq!(
            ranges.iter().map(|range| range.len()).sum::<usize>(),
            input.len()
        );
        assert_eq!(
            input.get(std::ops::Range::from(ranges[0])),
            Some("14.03.2026'da")
        );
        assert_eq!(
            r.segments()
                .iter()
                .filter(|s| s.kind() != normalizer_tr::SegmentKind::Verbatim)
                .map(|s| (s.range().start(), s.range().end()))
                .collect::<Vec<_>>(),
            [(0, 13), (19, 27), (51, 60), (70, 73), (80, 95)]
        );
    }
}
