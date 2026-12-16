import contextlib
import io
import json
import os
import tempfile
import unittest
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.ci.checks import main
from scripts.ci.retry import (
    CI_WORKFLOW_PATH,
    FAILED,
    GATE_JOB_NAME,
    Annotations,
    GitHub,
    Job,
    Run,
    abandoned_jobs,
    ineligible,
    retry_abandoned,
    superseded,
)
from scripts.common import ROOT, JsonMapping
from scripts.tests.ci.workflow_yaml import load, mapping, scalar, sequence

# Trimmed from CI runs 49822444860 (abandoned), 49782068880 (queued job cancelled
# by concurrency) and 49606322108 (running job cancelled by concurrency).
CAPACITY_NOTICE: JsonMapping = {
    "annotation_level": "notice",
    "message": "Due to capacity constraints, jobs targeting macOS arm64 runners "
    "may experience longer queue times.",
}
NOT_ACQUIRED: list[JsonMapping] = [
    {
        "annotation_level": "failure",
        "message": "The job was not acquired by Runner of type hosted even after "
        "multiple attempts",
    },
    CAPACITY_NOTICE,
]
SUPERSEDED: list[JsonMapping] = [
    {
        "annotation_level": "failure",
        "message": "Canceling since a higher priority waiting request for "
        "ci-refs/pull/146/merge exists",
    },
    CAPACITY_NOTICE,
]
REPOSITORY_ID = 1401937994
RUN_ID = 49822444860


def job(
    job_id: int, name: str, conclusion: str, *, runner_id: int = 7, steps: int = 5
) -> Job:
    return Job(job_id, name, conclusion, runner_id, steps)


def abandoned(job_id: int = 1, name: str = "Installed binding (macos-15)") -> Job:
    return job(job_id, name, "cancelled", runner_id=0, steps=0)


PASSING = (
    job(10, "Select CI scope", "success"),
    job(11, "Declared minimum Rust 1.94", "skipped", runner_id=0, steps=0),
    job(12, GATE_JOB_NAME, "failure"),
)


def run(**changes: Any) -> Run:
    fields: dict[str, Any] = {
        "id": RUN_ID,
        "attempt": 1,
        "conclusion": "failure",
        "event": "push",
        "head_branch": "main",
        "head_repository_id": REPOSITORY_ID,
        "path": CI_WORKFLOW_PATH,
        "workflow_id": 373201706,
        "created_at": "2026-12-16T14:40:05Z",
    }
    return Run(**(fields | changes))


def annotations_by_id(
    table: dict[int, list[JsonMapping]], read: list[int] | None = None
) -> Annotations:
    def annotations(job: Job) -> Sequence[JsonMapping]:
        if read is not None:
            read.append(job.id)
        return table.get(job.id, [])

    return annotations


class FakeGitHub(GitHub):
    def __init__(self, current: Run, jobs: list[Job], recent: list[Run]) -> None:
        super().__init__("erdemtuna/normalizer-tr")
        self.current, self._jobs, self.recent = current, jobs, recent
        self.reruns: list[int] = []

    def run(self, run_id: int) -> Run:
        assert run_id == self.current.id
        return self.current

    def jobs(self, run: Run) -> list[Job]:
        assert run is self.current
        return self._jobs

    def annotations(self, job: Job) -> list[JsonMapping]:
        return NOT_ACQUIRED if job.unacquired else []

    def recent_runs(self, run: Run) -> list[Run]:
        assert run is self.current
        return self.recent

    def rerun_failed_jobs(self, run: Run) -> None:
        self.reruns.append(run.id)


class AbandonedJobTests(unittest.TestCase):
    def test_reruns_every_job_only_when_all_unsuccessful_jobs_were_abandoned(
        self,
    ) -> None:
        one = abandoned()
        decision = abandoned_jobs([*PASSING, one], annotations_by_id({1: NOT_ACQUIRED}))
        self.assertEqual(decision.jobs, (one,))
        two = (abandoned(1), abandoned(2, "Browser WASM binding"))
        decision = abandoned_jobs(
            [*PASSING, *two], annotations_by_id({1: NOT_ACQUIRED, 2: NOT_ACQUIRED})
        )
        self.assertEqual(decision.jobs, two)

    def test_cancellations_failures_and_mixed_runs_are_not_rerun(self) -> None:
        for jobs, table in (
            ([abandoned()], {1: SUPERSEDED}),
            ([abandoned()], {1: [CAPACITY_NOTICE]}),
            ([abandoned()], {}),
            ([job(1, "macOS", "cancelled", steps=14)], {1: NOT_ACQUIRED}),
            ([job(1, "macOS", "cancelled", steps=0)], {1: NOT_ACQUIRED}),
            ([job(1, "Windows", "failure")], {}),
            ([abandoned(), job(2, "Windows", "failure")], {1: NOT_ACQUIRED}),
            ([job(1, "macOS", "timed_out", runner_id=0, steps=0)], {1: NOT_ACQUIRED}),
            ([], {}),
        ):
            with self.subTest(jobs=jobs, table=table):
                decision = abandoned_jobs([*PASSING, *jobs], annotations_by_id(table))
                self.assertFalse(decision.retry, decision)
                self.assertTrue(decision.reason)

    def test_annotations_are_read_only_for_jobs_that_never_acquired_a_runner(
        self,
    ) -> None:
        read: list[int] = []
        abandoned_jobs(
            [*PASSING, abandoned(), job(2, "Windows", "failure")],
            annotations_by_id({}, read),
        )
        self.assertEqual(read, [])
        abandoned_jobs([*PASSING, abandoned()], annotations_by_id({}, read))
        self.assertEqual(read, [1])


class RunEligibilityTests(unittest.TestCase):
    def test_only_the_first_attempt_of_a_failed_ci_run_is_eligible(self) -> None:
        self.assertIsNone(ineligible(run()))
        for changes in (
            {"attempt": 2},
            {"conclusion": "cancelled"},
            {"conclusion": "success"},
            {"path": ".github/workflows/other.yml"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNotNone(ineligible(run(**changes)))

    def test_a_later_run_in_the_same_concurrency_group_supersedes(self) -> None:
        # Push and manual runs share `ci-refs/heads/<branch>`, in both directions.
        for event, later in (
            ("push", "push"),
            ("push", "workflow_dispatch"),
            ("workflow_dispatch", "push"),
            ("pull_request", "pull_request"),
        ):
            with self.subTest(event=event, later=later):
                current = run(event=event)
                newer = run(id=RUN_ID + 1, event=later)
                self.assertTrue(superseded(current, [current, newer]))
        current = run()
        for other in (
            run(id=RUN_ID - 1),
            run(id=RUN_ID + 1, head_repository_id=REPOSITORY_ID + 1),
            run(id=RUN_ID + 1, head_branch="feature"),
            run(id=RUN_ID + 1, event="pull_request"),
            run(id=RUN_ID + 1, workflow_id=1),
        ):
            with self.subTest(other=other):
                self.assertFalse(superseded(current, [current, other]))


def retry(github: FakeGitHub) -> tuple[bool, str]:
    """Return whether `github`'s run was rerun and the summary, checking the log."""
    with tempfile.TemporaryDirectory() as directory:
        summary = Path(directory) / "summary"
        log = io.StringIO()
        with (
            patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}),
            contextlib.redirect_stdout(log),
        ):
            decision = retry_abandoned(github, github.current.id)
        if decision.reason not in log.getvalue():
            raise AssertionError(f"the log omits {decision.reason!r}")
        return decision.retry, summary.read_text(encoding="utf-8")


class RetryTests(unittest.TestCase):
    def test_reruns_an_abandoned_first_attempt_once_and_reports_it(self) -> None:
        github = FakeGitHub(run(), [*PASSING, abandoned()], [run()])
        retried, summary = retry(github)
        self.assertTrue(retried)
        self.assertEqual(github.reruns, [RUN_ID])
        self.assertIn("rerun, because 1 job\\(s\\) never acquired", summary)
        self.assertIn("- Installed binding \\(macos\\-15\\)\n", summary)

    def test_skipped_runs_are_reported_without_a_rerun(self) -> None:
        for github in (
            FakeGitHub(run(attempt=2), [*PASSING, abandoned()], []),
            FakeGitHub(run(), [*PASSING, job(1, "Windows", "failure")], []),
            FakeGitHub(run(), [*PASSING, abandoned()], [run(id=RUN_ID + 1)]),
        ):
            with self.subTest(run=github.current, jobs=github._jobs):
                retried, summary = retry(github)
                self.assertFalse(retried)
                self.assertEqual(github.reruns, [])
                self.assertIn("no rerun, because", summary)


class UntrustedTextTests(unittest.TestCase):
    def test_fork_controlled_job_names_cannot_start_lines_or_markup(self) -> None:
        name = "macOS\n::warning::forged\r\x1b[31m [link](https://example.com)"
        parsed = Job.from_api({"id": 1, "name": name, "steps": []})
        self.assertNotRegex(parsed.name, r"[\x00-\x1f]")
        github = FakeGitHub(
            run(), [*PASSING, replace(abandoned(), name=parsed.name)], []
        )
        _, report = retry(github)
        self.assertIn(r"\[link\]\(https://example\.com\)", report)
        self.assertNotIn("\n::warning", report)


class GitHubTests(unittest.TestCase):
    def test_calls_the_rest_api_with_numeric_ids_and_query_fields(self) -> None:
        current = run(head_branch="fork; $(touch x)", event="pull_request")
        responses = [
            json.dumps({"total_count": 1, "jobs": [{"id": 1, "name": "macOS"}]}),
            json.dumps(NOT_ACQUIRED),
            json.dumps({"workflow_runs": []}),
            "",
        ]
        github = GitHub("erdemtuna/normalizer-tr")
        with patch("subprocess.check_output", side_effect=responses) as call:
            github.jobs(current)
            github.annotations(abandoned())
            github.recent_runs(current)
            github.rerun_failed_jobs(current)
        repo = "repos/erdemtuna/normalizer-tr"
        expected = [
            ("GET", f"{repo}/actions/runs/{RUN_ID}/attempts/1/jobs", "per_page=100"),
            ("GET", f"{repo}/check-runs/1/annotations", "per_page=100"),
            (
                "GET",
                f"{repo}/actions/workflows/373201706/runs",
                "branch=fork; $(touch x)",
                "created=>=2026-12-16T14:40:05Z",
                "per_page=20",
            ),
            ("POST", f"{repo}/actions/runs/{RUN_ID}/rerun-failed-jobs"),
        ]
        self.assertEqual(
            [arguments.args[0] for arguments in call.call_args_list],
            [
                [
                    "gh",
                    "api",
                    "-X",
                    method,
                    path,
                    *(f for x in fields for f in ("-f", x)),
                ]
                for method, path, *fields in expected
            ],
        )

    def test_jobs_beyond_one_page_fail_instead_of_hiding_failures(self) -> None:
        page = json.dumps({"total_count": 101, "jobs": [{"id": 1, "name": "a"}]})
        with (
            patch("subprocess.check_output", return_value=page),
            self.assertRaisesRegex(RuntimeError, "more than 100 jobs"),
        ):
            GitHub("erdemtuna/normalizer-tr").jobs(run())

    def test_the_command_accepts_only_a_positive_decimal_run_id(self) -> None:
        for value in ("", "0", "-1", "1e3", "12 ", "../1"):
            with (
                self.subTest(value=value),
                patch("sys.argv", ["ci-checks", "retry-abandoned"]),
                patch.dict(
                    os.environ,
                    {
                        "CI_RUN_ID": value,
                        "GITHUB_REPOSITORY": "erdemtuna/normalizer-tr",
                    },
                ),
                patch("scripts.ci.checks.retry_abandoned") as retry,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                main()
            retry.assert_not_called()


class WorkflowWiringTests(unittest.TestCase):
    def test_the_listener_names_ci_and_the_gate_name_matches(self) -> None:
        def document(path: str) -> dict[str, Any]:
            text = (ROOT / path).read_text(encoding="utf-8")
            return mapping(load(text), path)

        ci = document(CI_WORKFLOW_PATH)
        gate = mapping(mapping(ci["jobs"], "jobs")["gate"], "gate")
        self.assertEqual(scalar(gate["name"], "gate"), GATE_JOB_NAME)
        listener = mapping(
            mapping(document(".github/workflows/ci-retry.yml")["on"], "on")[
                "workflow_run"
            ],
            "workflow_run",
        )
        self.assertEqual(sequence(listener["workflows"], "workflows"), [ci["name"]])
        self.assertEqual(sequence(listener["types"], "types"), ["completed"])
        retry = mapping(
            mapping(document(".github/workflows/ci-retry.yml")["jobs"], "jobs")[
                "retry"
            ],
            "retry",
        )
        # The attempt bound stays in `ineligible`, so later attempts log their decision.
        self.assertEqual(
            scalar(retry["if"], "if"),
            f"github.event.workflow_run.conclusion == '{FAILED}'",
        )


if __name__ == "__main__":
    unittest.main()
