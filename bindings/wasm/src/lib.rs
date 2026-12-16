#![cfg(target_arch = "wasm32")]

use normalizer_tr::{
    AmbiguityPolicy, Hint, HintKind, Issue, LimitKind, MAX_HINTS, MAX_INPUT_BYTES, NormalizeError,
    NormalizeOptions, NormalizeResult, Normalizer, SourceRange,
};
use serde::{Deserialize, Serialize};
use wasm_bindgen::prelude::*;

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct WireHint {
    start: usize,
    end: usize,
    kind: HintKind,
}

#[derive(Default, Deserialize, Serialize)]
#[serde(default, deny_unknown_fields)]
struct WireOptions {
    policy: AmbiguityPolicy,
    hints: Vec<WireHint>,
}

impl From<WireOptions> for NormalizeOptions {
    fn from(options: WireOptions) -> Self {
        Self::default()
            .with_ambiguity_policy(options.policy)
            .with_hints(
                options
                    .hints
                    .into_iter()
                    .map(|hint| Hint::new(SourceRange::new(hint.start, hint.end), hint.kind))
                    .collect::<Vec<_>>(),
            )
    }
}

#[derive(Serialize)]
#[serde(tag = "code")]
enum Failure {
    InvalidOptions,
    InvalidInput,
    InvalidHint,
    InvalidConfiguration,
    LimitExceeded { limit: &'static str },
    Cancelled,
    Unresolved { issues: Vec<Issue> },
    Internal,
}

#[derive(Serialize)]
#[serde(tag = "status", rename_all = "lowercase")]
enum Outcome {
    Ok {
        result: NormalizeResult,
    },
    Error {
        #[serde(flatten)]
        failure: Failure,
        message: String,
    },
}

impl From<NormalizeError> for Outcome {
    fn from(error: NormalizeError) -> Self {
        let message = error.to_string();
        let failure = match error {
            NormalizeError::InvalidInput => Failure::InvalidInput,
            NormalizeError::InvalidHint => Failure::InvalidHint,
            NormalizeError::InvalidConfiguration => Failure::InvalidConfiguration,
            NormalizeError::LimitExceeded(kind) => Failure::LimitExceeded {
                limit: match kind {
                    LimitKind::Input => "Input",
                    LimitKind::Hints => "Hints",
                    LimitKind::Candidates => "Candidates",
                    LimitKind::Result => "Result",
                },
            },
            NormalizeError::Cancelled => Failure::Cancelled,
            NormalizeError::Unresolved(issues) => Failure::Unresolved { issues },
            NormalizeError::Internal => Failure::Internal,
        };
        Self::Error { failure, message }
    }
}

#[derive(Serialize)]
struct PreflightLimit {
    max: usize,
    outcome: Outcome,
}

impl PreflightLimit {
    fn new(max: usize, kind: LimitKind) -> Self {
        Self {
            max,
            outcome: NormalizeError::LimitExceeded(kind).into(),
        }
    }
}

fn max_options_json_chars() -> Result<usize, JsValue> {
    // Preserve (tied with Fallback) and Electronic are the longest wire labels.
    let empty = to_json(&WireOptions {
        policy: AmbiguityPolicy::Preserve,
        hints: Vec::new(),
    })?;
    let hint = to_json(&WireHint {
        start: MAX_INPUT_BYTES,
        end: MAX_INPUT_BYTES,
        kind: HintKind::Electronic,
    })?;

    // A JS Number can need 17 significant digits. Allow room for the sign and
    // prefix in "-0.00000" (fixed notation); scientific notation adds less.
    const JS_NUMBER_CHARS: usize = 17 + "-0.00000".len();
    let index_digits = MAX_INPUT_BYTES.ilog10() as usize + 1;
    let format_slack = JS_NUMBER_CHARS.saturating_sub(index_digits);
    let separators = MAX_HINTS.saturating_sub(1);
    Ok(empty.len() + (hint.len() + 2 * format_slack) * MAX_HINTS + separators)
}

#[wasm_bindgen]
pub fn preflight_limits() -> Result<String, JsValue> {
    #[derive(Serialize)]
    struct Limits {
        input: PreflightLimit,
        hints: PreflightLimit,
        options_json_chars: usize,
    }

    to_json(&Limits {
        input: PreflightLimit::new(MAX_INPUT_BYTES, LimitKind::Input),
        hints: PreflightLimit::new(MAX_HINTS, LimitKind::Hints),
        options_json_chars: max_options_json_chars()?,
    })
}

fn to_json(value: &impl Serialize) -> Result<String, JsValue> {
    serde_json::to_string(value).map_err(|error| JsValue::from_str(&error.to_string()))
}

#[wasm_bindgen]
pub struct WasmNormalizer(Normalizer);

#[wasm_bindgen]
impl WasmNormalizer {
    #[wasm_bindgen(constructor)]
    pub fn new() -> Result<Self, JsValue> {
        Normalizer::new()
            .map(Self)
            .map_err(|error| JsValue::from_str(&error.to_string()))
    }

    pub fn normalize(&self, input: &str, options_json: &str) -> Result<String, JsValue> {
        let outcome = match serde_json::from_str::<WireOptions>(options_json) {
            Ok(options) => match self.0.normalize(input, &options.into()) {
                Ok(result) => Outcome::Ok { result },
                Err(error) => error.into(),
            },
            Err(error) => Outcome::Error {
                failure: Failure::InvalidOptions,
                message: error.to_string(),
            },
        };
        to_json(&outcome)
    }
}
