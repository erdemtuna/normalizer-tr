"""Stable entry points for development-only performance report consumers."""

from .performance_native import admit_native
from .performance_outcomes import validate_input, validate_outcome
from .performance_python import admit_python
from .performance_schema import (
    NATIVE_METHOD,
    POLICIES,
    VERSION,
    WorkloadKey,
    digest,
    load,
    validate_timing,
)
from .performance_workloads import inventory, prepared_inputs, python_counts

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
