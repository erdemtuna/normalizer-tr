from collections.abc import Mapping
from typing import Any

from .scope import AUDIT_JOB, SCOPE_JOB, SCOPED_JOBS

# GitHub's undocumented result for a job that no hosted runner acquired.
ABANDONED = "abandoned"
ABANDONED_HINT = (
    ". Abandoned jobs never acquired a hosted runner; the CI retry run"
    " summary says whether this run was rerun automatically"
)


def require_ci(needs: Mapping[str, Mapping[str, Any]]) -> None:
    """Accept a skipped scoped job only when the successful scope job deselected it."""
    if not needs:
        raise RuntimeError("required CI jobs are missing")
    scope = needs.get(SCOPE_JOB, {})
    selection = (scope.get("outputs") or {}) if scope.get("result") == "success" else {}
    failures = [
        f"{job}: missing"
        for job in (SCOPE_JOB, AUDIT_JOB, *SCOPED_JOBS)
        if job not in needs
    ]
    for job, state in needs.items():
        result = state.get("result")
        deselected = job in SCOPED_JOBS and selection.get(job) == "false"
        if result != "success" and not (result == "skipped" and deselected):
            failures.append(f"{job}: {result}")
    if failures:
        message = "required CI jobs did not all succeed: " + ", ".join(failures)
        if any(state.get("result") == ABANDONED for state in needs.values()):
            message += ABANDONED_HINT
        raise RuntimeError(message)
