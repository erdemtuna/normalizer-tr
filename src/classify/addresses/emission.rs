//! Atomic field readings and source-partitioning constituent emission.
use super::{fields::Field, push};
use crate::{
    FallbackClass, IssueCategory, NormalizeError, SourceRange,
    classify::Candidate,
    domain::{
        address::{AddressPart, Alias, Label},
        composite::{Component, ComponentValue, Composite},
        numeric::Numeric,
    },
    interpretation::{Reading, UnresolvedFinding, Value},
};

pub(super) fn address_component(range: SourceRange, part: AddressPart) -> Component {
    Component {
        range,
        value: ComponentValue::Address(part),
    }
}

fn number_component(range: SourceRange, value: Numeric) -> Component {
    Component {
        range,
        value: ComponentValue::Numeric(value),
    }
}

pub(super) fn resolved(range: SourceRange, components: Vec<Component>) -> Candidate {
    Candidate {
        range,
        reading: Reading::Resolved(Value::Composite(Composite { components })),
    }
}

pub(super) fn emit(
    text: &str,
    field: Field,
    apartment: bool,
    candidates: &mut Vec<Candidate>,
) -> Result<(), NormalizeError> {
    let range = field.range();
    let mut components = Vec::new();
    match field {
        Field::Alias { kind, .. } => {
            components.push(address_component(range, AddressPart::Alias(kind)));
        }
        Field::Street {
            number,
            alias,
            value: Some(value),
        } => {
            components.push(number_component(number, value));
            if number.end < alias.start {
                components.push(Component::verbatim(SourceRange::new(
                    number.end,
                    alias.start,
                )));
            }
            components.push(address_component(alias, AddressPart::Alias(Alias::Street)));
        }
        Field::Labeled {
            header,
            body: Some(body),
            postal_valid: true,
            ..
        } if header.kind == Label::Postcode => {
            components.push(address_component(
                SourceRange::new(range.start, body.range.start),
                AddressPart::Label(header.kind),
            ));
            components.push(address_component(
                body.range,
                AddressPart::Postcode {
                    implicit_label: false,
                },
            ));
        }
        Field::Labeled {
            header,
            body: Some(body),
            values: Some((first, second)),
            ..
        } => {
            let infer_apartment = header.kind == Label::Number && second.is_some() && !apartment;
            components.push(address_component(
                SourceRange::new(range.start, body.first.start),
                if infer_apartment {
                    AddressPart::BuildingNumber
                } else {
                    AddressPart::Label(header.kind)
                },
            ));
            components.push(number_component(body.first, first));
            if let (Some(second_range), Some(second)) = (body.second, second) {
                components.push(address_component(
                    SourceRange::new(body.first.end, second_range.start),
                    if infer_apartment {
                        AddressPart::ApartmentSeparator
                    } else {
                        AddressPart::NumberSeparator
                    },
                ));
                components.push(number_component(second_range, second));
            }
        }
        _ => {
            return push(
                candidates,
                Candidate {
                    range,
                    reading: Reading::Unresolved(UnresolvedFinding::unresolved(
                        &text[range.start..range.end],
                        FallbackClass::Number,
                        IssueCategory::InvalidExpression,
                    )),
                },
            );
        }
    }
    push(candidates, resolved(range, components))
}
