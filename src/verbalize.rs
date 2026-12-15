use crate::{
    NormalizeError, SegmentKind,
    domain::address::{AddressPart, Alias, Label},
    domain::lexicon::{Lexeme, MONTHS},
    domain::temporal::{Clock, Date},
    domain::{numeric::Numeric, quantities::Quantity},
    interpretation::Value,
    morphology::{Inflection, Spoken},
    numerals,
};

pub(crate) fn date_spoken(date: Date) -> Spoken {
    let mut year = numerals::cardinal(u64::from(date.year()));
    let prefix = format!(
        "{} {} ",
        numerals::cardinal(u64::from(date.day())).into_text(),
        MONTHS[usize::from(date.month() - 1)]
    );
    year.prefix(&prefix);
    year
}

pub(crate) fn time_spoken(time: Clock) -> Spoken {
    let hour = numerals::cardinal(u64::from(time.hour()));
    if time.minute() == 0 {
        hour
    } else {
        let mut minute = numerals::cardinal(u64::from(time.minute()));
        if time.minute() < 10 {
            // Two-digit minutes keep the leading zero: `09:05` is `dokuz sıfır beş`.
            minute.prefix("sıfır ");
        }
        minute.prefix(&format!("{} ", hour.into_text()));
        minute
    }
}

pub(crate) struct Rendered {
    pub(crate) kind: SegmentKind,
    pub(crate) rule_id: &'static str,
    pub(crate) text: String,
}

impl Rendered {
    pub(crate) fn new(kind: SegmentKind, rule_id: &'static str, text: String) -> Self {
        Self {
            kind,
            rule_id,
            text,
        }
    }
}

fn numeric(number: &Numeric) -> Rendered {
    Rendered::new(number.kind(), "number", number.render().into_text())
}

fn quantity(value: &Quantity) -> Rendered {
    let kind = if value.is_money() {
        SegmentKind::Money
    } else {
        SegmentKind::Unit
    };
    Rendered::new(kind, "quantity", value.render().into_text())
}

pub(crate) fn render(value: &Value) -> Result<Rendered, NormalizeError> {
    Ok(match value {
        Value::Composite(_) => return Err(NormalizeError::Internal),
        Value::Numeric(number) => numeric(number),
        Value::Digits(text) => {
            Rendered::new(SegmentKind::Digits, "digits.hint", numerals::digits(text))
        }
        Value::IdentifierDigits(text) => Rendered::new(
            SegmentKind::Digits,
            "digits.identifier",
            numerals::digits(text),
        ),
        Value::Date(date, tail) => {
            let mut spoken = date_spoken(*date);
            tail.apply(&mut spoken);
            Rendered::new(SegmentKind::Date, "date.gregorian", spoken.into_text())
        }
        Value::Time(time, locative) => {
            let mut spoken = time_spoken(*time);
            if *locative {
                spoken.inflect(Inflection::Locative);
            }
            Rendered::new(SegmentKind::Time, "time.digital", spoken.into_text())
        }
        Value::Percent(number, case) => {
            let mut spoken = numerals::number(number);
            if let Some(case) = case {
                case.apply(&mut spoken);
            }
            spoken.prefix("yüzde ");
            Rendered::new(SegmentKind::Percent, "percent", spoken.into_text())
        }
        Value::Quantity(value) => quantity(value),
        Value::Lexical(entry, case) => Rendered::new(
            SegmentKind::Abbreviation,
            "abbreviation",
            lexical(*entry, *case),
        ),
        Value::Pronunciation(entry, inflection) => Rendered::new(
            SegmentKind::Pronunciation,
            "pronunciation.name",
            inflection.map_or_else(
                || entry.output.to_owned(),
                |inflection| inflection.render(entry.output, entry.target),
            ),
        ),
        Value::Range(range) => Rendered::new(SegmentKind::Range, "range.context", range.render()),
        Value::ClockRange(range) => Rendered::new(
            SegmentKind::Range,
            "range.clock",
            format!(
                "{} {} {}",
                time_spoken(range.start()).into_text(),
                range.connector(),
                time_spoken(range.end()).into_text()
            ),
        ),
        Value::Telephone(phone) => {
            Rendered::new(SegmentKind::Telephone, "telephone.tr", phone.render())
        }
        Value::Iban(iban) => Rendered::new(SegmentKind::Iban, "iban.tr.mod97", iban.render()),
        Value::Roman(number) => Rendered::new(
            SegmentKind::Roman,
            "roman.canonical",
            number.render().into_text(),
        ),
        Value::Electronic(address) => Rendered::new(
            SegmentKind::Electronic,
            "electronic.ascii",
            address.render().to_owned(),
        ),
        Value::Symbol(text) => Rendered::new(SegmentKind::Symbol, "symbol.prose", text.clone()),
        Value::Letter(letter) => {
            Rendered::new(SegmentKind::Symbol, "letter.name", letter.text().to_owned())
        }
    })
}

pub(crate) fn render_component(
    value: &crate::domain::composite::ComponentValue,
    original: &str,
) -> Rendered {
    use crate::domain::composite::ComponentValue;
    match value {
        ComponentValue::Verbatim => Rendered::new(
            SegmentKind::Verbatim,
            "source.verbatim",
            original.to_owned(),
        ),
        ComponentValue::Divide => Rendered::new(
            SegmentKind::Symbol,
            "expression.division",
            " bölü ".to_owned(),
        ),
        ComponentValue::Multiply {
            leading_space,
            trailing_space,
        } => {
            let text = match (leading_space, trailing_space) {
                (true, true) => " çarpı ",
                (true, false) => " çarpı",
                (false, true) => "çarpı ",
                (false, false) => "çarpı",
            };
            Rendered::new(
                SegmentKind::Symbol,
                "expression.multiplication",
                text.to_owned(),
            )
        }
        ComponentValue::Numeric(number) => numeric(number),
        ComponentValue::Quantity(value) => quantity(value),
        ComponentValue::Address(part) => address(*part, original),
    }
}

fn address(part: AddressPart, original: &str) -> Rendered {
    use SegmentKind::{Abbreviation, Digits, Symbol};
    const POSTCODE: &str = "posta kodu ";
    let (kind, text) = match part {
        AddressPart::Alias(Alias::Neighborhood) => (Abbreviation, "mahallesi"),
        AddressPart::Alias(Alias::Avenue) => (Abbreviation, "caddesi"),
        AddressPart::Alias(Alias::Street) => (Abbreviation, "sokak"),
        AddressPart::Label(Label::Number) => (Abbreviation, "numara "),
        AddressPart::Label(Label::Floor) => (Abbreviation, "kat "),
        AddressPart::Label(Label::Apartment) => (Abbreviation, "daire "),
        AddressPart::Label(Label::Postcode) => (Abbreviation, POSTCODE),
        AddressPart::BuildingNumber => (Abbreviation, "bina numarası "),
        AddressPart::ApartmentSeparator => (Symbol, ", daire numarası "),
        AddressPart::NumberSeparator => (Symbol, " bölü "),
        AddressPart::LocalitySeparator => (Symbol, ", "),
        AddressPart::Postcode { implicit_label } => {
            let mut digits = numerals::digits(original);
            if implicit_label {
                digits.insert_str(0, POSTCODE);
            }
            return Rendered::new(Digits, "address.field", digits);
        }
    };
    Rendered::new(kind, "address.field", text.to_owned())
}

fn lexical(entry: Lexeme, case: Option<Inflection>) -> String {
    let mut spoken = Spoken::lexical(entry.output, entry.target);
    if let Some(case) = case {
        spoken.inflect(case);
    }
    spoken.into_text()
}
