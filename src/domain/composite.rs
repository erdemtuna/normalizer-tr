use crate::{
    SourceRange,
    domain::{address::AddressPart, numeric::Numeric, quantities::Quantity},
};

/// Components are validated together; their ranges partition one source owner.
#[derive(Clone, Debug)]
pub(crate) struct Composite {
    pub(crate) components: Vec<Component>,
}

#[derive(Clone, Debug)]
pub(crate) struct Component {
    pub(crate) range: SourceRange,
    pub(crate) value: ComponentValue,
}

impl Component {
    pub(crate) fn verbatim(range: SourceRange) -> Self {
        Self {
            range,
            value: ComponentValue::Verbatim,
        }
    }
}

#[derive(Clone, Debug)]
pub(crate) enum ComponentValue {
    Verbatim,
    Multiply {
        leading_space: bool,
        trailing_space: bool,
    },
    Divide,
    Numeric(Numeric),
    Quantity(Quantity),
    Address(AddressPart),
}
