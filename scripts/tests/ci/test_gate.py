import unittest
from typing import Any

from scripts.ci.gate import require_ci
from scripts.ci.scope import AUDIT_JOB, SCOPE_JOB, SCOPED_JOBS


class GateTests(unittest.TestCase):
    def test_gate_requires_every_job_to_succeed(self) -> None:
        def needs(**results: str | None) -> dict[str, dict[str, Any]]:
            jobs: dict[str, dict[str, Any]] = {
                job: {"result": "success", "outputs": {}}
                for job in (SCOPE_JOB, AUDIT_JOB, *SCOPED_JOBS)
            }
            jobs[SCOPE_JOB]["outputs"] = dict.fromkeys(SCOPED_JOBS, "true")
            for job, result in results.items():
                jobs[job.replace("_", "-")]["result"] = result
            return jobs

        require_ci(needs())
        for status in ("failure", "cancelled", "skipped", "pending", None):
            with self.subTest(status=status), self.assertRaises(RuntimeError):
                require_ci(needs(msrv=status))
        for job in (SCOPE_JOB, AUDIT_JOB, "windows"):
            jobs = needs()
            del jobs[job]
            with self.subTest(missing=job), self.assertRaises(RuntimeError):
                require_ci(jobs)
        with self.assertRaises(RuntimeError):
            require_ci({})

    def test_gate_error_explains_abandoned_jobs_without_accepting_them(self) -> None:
        jobs: dict[str, dict[str, Any]] = {
            job: {"result": "success"} for job in (SCOPE_JOB, AUDIT_JOB, *SCOPED_JOBS)
        }
        jobs[SCOPE_JOB]["outputs"] = dict.fromkeys(SCOPED_JOBS, "true")
        for result, hinted in (("abandoned", True), ("cancelled", False)):
            jobs["portable-binding"]["result"] = result
            with (
                self.subTest(result=result),
                self.assertRaisesRegex(
                    RuntimeError, f"portable-binding: {result}"
                ) as error,
            ):
                require_ci(jobs)
            self.assertEqual("CI retry run summary" in str(error.exception), hinted)

    def test_gate_accepts_only_jobs_the_successful_scope_deselected(self) -> None:
        def needs(
            selected: set[str],
            skipped: set[str],
            *,
            scope: str = "success",
            outputs: bool = True,
        ) -> dict[str, dict[str, Any]]:
            jobs: dict[str, dict[str, Any]] = {
                job: {"result": "skipped" if job in skipped else "success"}
                for job in (AUDIT_JOB, *SCOPED_JOBS)
            }
            jobs[SCOPE_JOB] = {
                "result": scope,
                "outputs": (
                    {job: str(job in selected).lower() for job in SCOPED_JOBS}
                    if outputs
                    else {}
                ),
            }
            return jobs

        require_ci(needs({"browser-wasm"}, set(SCOPED_JOBS) - {"browser-wasm"}))
        require_ci(needs(set(), set(SCOPED_JOBS)))
        for case in (
            needs(set(SCOPED_JOBS), {"windows"}),
            needs(set(), set(SCOPED_JOBS), scope="failure"),
            needs(set(), set(SCOPED_JOBS), outputs=False),
            needs(set(SCOPED_JOBS), {AUDIT_JOB}),
        ):
            with self.subTest(case=case), self.assertRaises(RuntimeError):
                require_ci(case)
        unknown = needs(set(), set(SCOPED_JOBS))
        unknown["new-job"] = {"result": "skipped"}
        with self.assertRaises(RuntimeError):
            require_ci(unknown)
