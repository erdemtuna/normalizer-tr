use super::{Attempt, Context};
use crate::{
    IssueCategory,
    domain::{
        electronic::{self},
        lexicon,
    },
    interpretation::Value,
    notation,
};
pub(super) fn read(ctx: &Context<'_>, index: usize) -> Option<Attempt> {
    let tokens = ctx.tokens;
    let token = tokens[index];
    let source = token.text;
    if source == "&" {
        return Some(Attempt::new(Ok(Value::Symbol("ve".to_owned())), index));
    }
    if source.starts_with('#') {
        return Some(Attempt::new(
            electronic::hashtag(source)
                .map(Value::Symbol)
                .ok_or(IssueCategory::Unsupported),
            index,
        ));
    }
    if !tokens.get(index + 1).is_some_and(|next| {
        notation::label(source) && next.text.chars().any(|c| c.is_ascii_digit())
    }) && let Some(reading) = lexicon::lexical_reading(source)
    {
        return Some(Attempt::new(
            reading.map(|(entry, case)| Value::Lexical(entry, case)),
            index,
        ));
    }

    None
}
