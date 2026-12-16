use std::time::{Duration, Instant};

use normalizer_tr::{
    AmbiguityPolicy, FallbackDiagnostic, Hint, HintKind, Issue, IssueCategory, NormalizeError,
    NormalizeOptions, NormalizeResult, Normalizer, SourceRange, WorkControl,
};
use pyo3::{
    create_exception,
    exceptions::PyException,
    prelude::*,
    types::{PyList, PyTuple},
};

create_exception!(_native, NativeNormalizationError, PyException);

type IssueRecord = (usize, usize, &'static str, &'static str);
type FallbackRecord = (
    usize,
    usize,
    &'static str,
    &'static str,
    Option<&'static str>,
    &'static str,
);

fn issues(records: &[Issue]) -> Vec<IssueRecord> {
    records
        .iter()
        .map(|issue| {
            (
                issue.range().start(),
                issue.range().end(),
                issue.category().as_str(),
                issue.explanation(),
            )
        })
        .collect()
}

fn fallback_record(record: &FallbackDiagnostic) -> FallbackRecord {
    (
        record.range().start(),
        record.range().end(),
        record.attempted_class().as_str(),
        record.reason().as_str(),
        record.original_category().map(IssueCategory::as_str),
        record.strategy().as_str(),
    )
}

fn error(error: NormalizeError) -> PyErr {
    let (limit, diagnostics) = match &error {
        NormalizeError::Unresolved(records) => (None, issues(records)),
        NormalizeError::LimitExceeded(kind) => (Some(kind.as_str()), Vec::new()),
        _ => (None, Vec::new()),
    };
    NativeNormalizationError::new_err((error.code(), error.to_string(), limit, diagnostics))
}

fn result_record<'py>(py: Python<'py>, result: &NormalizeResult) -> PyResult<Bound<'py, PyTuple>> {
    let segments = PyList::new(
        py,
        result.segments().iter().map(|segment| {
            (
                segment.range().start(),
                segment.range().end(),
                segment.kind().as_str(),
                segment.text(),
                segment.rule_id(),
            )
        }),
    )?;
    (
        result.normalized_text(),
        result.locale(),
        result.normalizer_id(),
        result.complete(),
        segments,
        issues(result.issues()),
        result
            .fallbacks()
            .iter()
            .map(fallback_record)
            .collect::<Vec<_>>(),
    )
        .into_pyobject(py)
}

#[pyclass(frozen, module = "normalizer_tr._native")]
#[derive(Clone, Default)]
struct CancellationToken {
    signal: WorkControl,
}

#[pymethods]
impl CancellationToken {
    #[new]
    fn new() -> Self {
        Self::default()
    }

    fn cancel(&self) {
        self.signal.cancel();
    }
    fn is_cancelled(&self) -> bool {
        self.signal.is_cancelled()
    }
}

#[pyclass(frozen, name = "NativeNormalizer", module = "normalizer_tr._native")]
struct NativeNormalizer {
    inner: Normalizer,
}

#[pymethods]
impl NativeNormalizer {
    #[getter]
    fn normalizer_id(&self) -> &'static str {
        self.inner.normalizer_id()
    }
    #[new]
    fn new() -> PyResult<Self> {
        let inner = Normalizer::new().map_err(error)?;
        Ok(Self { inner })
    }

    #[pyo3(signature = (text, policy, hints, token=None, deadline_ms=None))]
    fn normalize<'py>(
        &self,
        py: Python<'py>,
        text: String,
        policy: &str,
        hints: Vec<(usize, usize, String)>,
        token: Option<PyRef<'_, CancellationToken>>,
        deadline_ms: Option<u64>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let policy = match policy {
            "preserve" => AmbiguityPolicy::Preserve,
            "reject" => AmbiguityPolicy::Reject,
            "fallback" => AmbiguityPolicy::Fallback,
            _ => {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "invalid ambiguity policy",
                ));
            }
        };
        let hints = hints
            .into_iter()
            .map(|(start, end, kind)| {
                let kind = match kind.as_str() {
                    "cardinal" => HintKind::Cardinal,
                    "digits" => HintKind::Digits,
                    "date" => HintKind::Date,
                    "time" => HintKind::Time,
                    "ordinal" => HintKind::Ordinal,
                    "roman" => HintKind::Roman,
                    "range" => HintKind::Range,
                    "telephone" => HintKind::Telephone,
                    "electronic" => HintKind::Electronic,
                    _ => return Err(pyo3::exceptions::PyValueError::new_err("invalid hint kind")),
                };
                Ok(Hint::new(SourceRange::new(start, end), kind))
            })
            .collect::<PyResult<Vec<_>>>()?;
        let deadline = match deadline_ms {
            Some(ms @ 1..=60_000) => Some(
                Instant::now()
                    .checked_add(Duration::from_millis(ms))
                    .ok_or_else(|| error(NormalizeError::Internal))?,
            ),
            Some(_) => return Err(pyo3::exceptions::PyValueError::new_err("invalid deadline")),
            None => None,
        };
        let control = token.map_or_else(
            || WorkControl::new(deadline),
            |token| token.signal.with_deadline(deadline),
        );
        let inner = self.inner.clone();
        let options = NormalizeOptions::default()
            .with_ambiguity_policy(policy)
            .with_hints(hints);
        let result = py.detach(move || inner.normalize_controlled(&text, &options, &control));
        let result = result.map_err(error)?;
        result_record(py, &result)
    }
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeNormalizer>()?;
    module.add_class::<CancellationToken>()?;
    module.add(
        "NativeNormalizationError",
        module.py().get_type::<NativeNormalizationError>(),
    )?;
    module.add("NORMALIZER_ID", normalizer_tr::NORMALIZER_ID)?;
    module.add("BUILD_VERSION", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
