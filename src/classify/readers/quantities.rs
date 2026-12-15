use super::super::{
    boundaries::quantity_tail,
    scan::{Token, group_whitespace, number_fragment, whitespace_between},
};
use super::{Attempt, Context};
use crate::{
    IssueCategory,
    domain::{
        lexicon::Currency,
        quantities::{NumericRange, Quantity},
    },
    interpretation::Value,
    notation::{self, split_suffix},
};

pub(super) fn read(ctx: &Context<'_>, index: usize) -> Option<Attempt> {
    if let Some(attempt) = contextual_range(ctx, index) {
        return Some(attempt);
    }
    let token = ctx.tokens[index];
    let next = ctx
        .tokens
        .get(index + 1)
        .filter(|next| whitespace_between(ctx.text, token.range.end, next.range.start));
    if notation::label(token.text)
        && next.is_some_and(|next| next.text.bytes().any(|b| b.is_ascii_digit()))
    {
        return Some(prefixed(ctx, index));
    }
    if let Some(end) = ctx.money_end(index) {
        let money = trailing_currency(ctx, index, end);
        return Some(finish(ctx, end, money.map(Value::Quantity)));
    }
    if let Some((number, label)) = notation::attached_quantity(token.text) {
        return Some(attached(ctx, index, number, label, next));
    }
    let next = next?;
    let source = token.text;
    if notation::label(next.text) && source.chars().any(|c| c.is_ascii_digit()) {
        return Some(finish(
            ctx,
            index + 1,
            Quantity::parse(source, next.text).map(Value::Quantity),
        ));
    }
    if number_shaped(source) && notation::unsupported_unit_surface(next.text) {
        return Some(Attempt::new(Err(IssueCategory::Unsupported), index + 1));
    }
    None
}

fn prefixed(ctx: &Context<'_>, index: usize) -> Attempt {
    let label = ctx.tokens[index].text;
    let base = label.split(['\'', '’']).next().unwrap_or(label);
    let end = if Currency::parse(base).is_some() {
        amount_end(ctx, index + 1)
    } else {
        index + 1
    };
    let number = &ctx.text[ctx.tokens[index + 1].range.start..ctx.tokens[end].range.end];
    finish(
        ctx,
        end,
        Quantity::parse_prefixed(number, label).map(Value::Quantity),
    )
}

fn trailing_currency(
    ctx: &Context<'_>,
    index: usize,
    end: usize,
) -> Result<Quantity, IssueCategory> {
    let start = ctx.tokens[index].range.start;
    let label = ctx.tokens[end];
    if let Some((last, currency)) = notation::attached_quantity(label.text) {
        Currency::parse(currency).ok_or(IssueCategory::Unsupported)?;
        let number = &ctx.text[start..label.range.start + last.len()];
        let (_, suffix) = split_suffix(label.text).ok_or(IssueCategory::InvalidExpression)?;
        return Quantity::parse_with_suffix(number, currency, suffix);
    }
    let base = label.text.split(['\'', '’']).next().unwrap_or(label.text);
    Currency::parse(base).ok_or(IssueCategory::Unsupported)?;
    Quantity::parse(&ctx.text[start..ctx.tokens[end - 1].range.end], label.text)
}

fn attached(
    ctx: &Context<'_>,
    index: usize,
    number: &str,
    label: &str,
    next: Option<&Token<'_>>,
) -> Attempt {
    if !notation::label(label) {
        return Attempt::new(Err(IssueCategory::Unsupported), index);
    }
    let token = ctx.tokens[index];
    let parts = split_suffix(token.text);
    if Currency::parse(label).is_some()
        && token.text.starts_with(label)
        && parts.is_some_and(|(_, suffix)| suffix.is_none())
        && number_fragment(number)
        && next.is_some_and(|next| {
            group_whitespace(ctx.text, token.range.end, next.range.start)
                && (split_suffix(next.text).is_some_and(|(body, _)| number_fragment(body))
                    || notation::attached_money_tail(next.text).is_some())
        })
    {
        let end = amount_end(ctx, index + 1);
        let body = &ctx.text[token.range.start + label.len()..ctx.tokens[end].range.end];
        return finish(
            ctx,
            end,
            Quantity::parse_prefixed(body, label).map(Value::Quantity),
        );
    }
    let quantity = parts
        .ok_or(IssueCategory::InvalidExpression)
        .and_then(|(_, suffix)| Quantity::parse_with_suffix(number, label, suffix));
    finish(ctx, index, quantity.map(Value::Quantity))
}

fn number_shaped(source: &str) -> bool {
    let base = source.split(['\'', '’']).next().unwrap_or(source);
    base.bytes().any(|b| b.is_ascii_digit())
        && base
            .chars()
            .all(|ch| ch.is_ascii_digit() || matches!(ch, '+' | '-' | ',' | '.'))
}

fn amount_end(ctx: &Context<'_>, index: usize) -> usize {
    let end = ctx.number_end(index);
    ctx.tokens
        .get(end + 1)
        .filter(|next| {
            group_whitespace(ctx.text, ctx.tokens[end].range.end, next.range.start)
                && (notation::attached_money_tail(next.text).is_some()
                    || split_suffix(next.text)
                        .is_some_and(|(body, suffix)| suffix.is_some() && number_fragment(body)))
        })
        .map_or(end, |_| end + 1)
}

fn finish(ctx: &Context<'_>, end: usize, value: Result<Value, IssueCategory>) -> Attempt {
    if let Some(end) = quantity_math_end(ctx.text, ctx.tokens, end) {
        return Attempt::new(Err(IssueCategory::Unsupported), end);
    }
    if ctx.tokens.get(end + 1).is_some_and(|next| {
        quantity_tail(next.text)
            && whitespace_between(ctx.text, ctx.tokens[end].range.end, next.range.start)
    }) {
        return Attempt::new(Err(IssueCategory::InvalidExpression), end + 1);
    }
    Attempt::new(value, end)
}

fn contextual_range(ctx: &Context<'_>, index: usize) -> Option<Attempt> {
    if !number_fragment(ctx.tokens[index].text) {
        return None;
    }
    for end in index..=(index + 2).min(ctx.tokens.len().saturating_sub(1)) {
        let label = ctx.tokens.get(end + 1)?;
        if !ctx.tokens[index..=end]
            .iter()
            .all(|token| number_fragment(token.text) || matches!(token.text, "-" | "–"))
            || ctx.tokens[index..=end]
                .windows(2)
                .any(|pair| !whitespace_between(ctx.text, pair[0].range.end, pair[1].range.start))
        {
            continue;
        }
        let body = &ctx.text[ctx.tokens[index].range.start..ctx.tokens[end].range.end];
        if !body
            .char_indices()
            .any(|(i, ch)| i > 0 && matches!(ch, '-' | '–'))
        {
            continue;
        }
        if !whitespace_between(ctx.text, ctx.tokens[end].range.end, label.range.start) {
            continue;
        }
        if let Some(range) = NumericRange::contextual(body, label.text) {
            return Some(finish(ctx, end + 1, range.map(Value::Range)));
        }
    }
    None
}

fn quantity_math_end(text: &str, tokens: &[Token<'_>], mut end: usize) -> Option<usize> {
    let initial = end;
    while let (Some(operator), Some(number)) = (tokens.get(end + 1), tokens.get(end + 2)) {
        if !super::super::scan::math_operator(operator.text)
            || !number.text.chars().any(|c| c.is_ascii_digit())
            || !whitespace_between(text, tokens[end].range.end, operator.range.start)
            || !whitespace_between(text, operator.range.end, number.range.start)
        {
            break;
        }
        end += 2;
        if tokens.get(end + 1).is_some_and(|tail| {
            notation::label(tail.text)
                && whitespace_between(text, tokens[end].range.end, tail.range.start)
        }) {
            end += 1;
        }
    }
    (end > initial).then_some(end)
}

pub(super) fn unsupported(ctx: &Context<'_>, index: usize) -> Option<Attempt> {
    let token = ctx.tokens[index];
    let text = ctx.text;
    let tokens = ctx.tokens;
    let next = tokens.get(index + 1);
    if matches!(token.text, "%" | "+" | "-" | "√" | "∛")
        && next.is_some_and(|t| {
            t.text.chars().any(char::is_numeric)
                && whitespace_between(text, token.range.end, t.range.start)
        })
    {
        return Some(Attempt::new(Err(IssueCategory::Unsupported), index + 1));
    }
    if notation::unsupported_label(token.text)
        && next.is_some_and(|t| {
            t.text.chars().any(|c| c.is_ascii_digit())
                && whitespace_between(text, token.range.end, t.range.start)
        })
    {
        return Some(Attempt::new(Err(IssueCategory::Unsupported), index + 1));
    }
    if token.text.starts_with('¥') || token.text.ends_with('¥') {
        return Some(Attempt::new(Err(IssueCategory::Unsupported), index));
    }
    if token.text.chars().any(|c| c.is_ascii_digit())
        && next.is_some_and(|t| {
            quantity_tail(t.text) && whitespace_between(text, token.range.end, t.range.start)
        })
    {
        return Some(Attempt::new(Err(IssueCategory::Unsupported), index + 1));
    }
    None
}
