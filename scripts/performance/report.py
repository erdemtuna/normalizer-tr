"""Stable entry points for development-only performance report consumers."""

from scripts.performance.native import admit_native
from scripts.performance.outcomes import validate_input, validate_outcome
from scripts.performance.python import admit_python
from scripts.performance.schema import (
    NATIVE_METHOD,
    POLICIES,
    VERSION,
    WorkloadKey,
    digest,
    load,
    validate_timing,
)
from scripts.performance.workloads import inventory, prepared_inputs, python_counts

__all__ = [
    "NATIVE_METHOD",
    "POLICIES",
    "VERSION",
    "WorkloadKey",
    "admit_native",
    "admit_python",
    "digest",
    "inventory",
    "load",
    "prepared_inputs",
    "python_counts",
    "validate_input",
    "validate_outcome",
    "validate_timing",
]
