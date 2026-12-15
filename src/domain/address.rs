#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Alias {
    Neighborhood,
    Avenue,
    Street,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Label {
    Number,
    Floor,
    Apartment,
    Postcode,
}

#[derive(Clone, Copy, Debug)]
pub(crate) enum AddressPart {
    Alias(Alias),
    Label(Label),
    BuildingNumber,
    ApartmentSeparator,
    NumberSeparator,
    LocalitySeparator,
    /// The component range contains the validated digits, including any leading zero.
    Postcode {
        implicit_label: bool,
    },
}
