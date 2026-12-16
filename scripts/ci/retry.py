"""Rerun CI jobs that GitHub abandoned before a hosted runner acquired them.

When no hosted runner (mostly macOS arm64) takes a queued job, GitHub cancels
it after about 15 minutes: the job has no runner and no steps, and its failure
annotation reads "The job was not acquired by Runner of type hosted even after
multiple attempts". `CI gate` then fails although no code ran. The `CI retry`
workflow calls `retry_abandoned` for each completed CI run. It reruns the
failed jobs, which include the gate, only for the first attempt of a failed
run that no newer run has superseded, and only when every unsuccessful job
other than the gate was abandoned. A run is therefore retried at most once,
and real failures and concurrency or user cancellations are never rerun.

Residual race: a push that lands between the supersession check and the rerun
request can still be cancelled by the rerun, which joins its concurrency group;
GitHub offers no atomic check-and-rerun.
"""

import json
import re
import subprocess
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from scripts.common import JsonMapping, append_step_summary

CI_WORKFLOW_PATH = ".github/workflows/ci.yml"
GATE_JOB_NAME = "CI gate"
RETRIED_ATTEMPT = 1
FAILED = "failure"
PULL_REQUEST = "pull_request"
CANCELLED = "cancelled"
PASSING_CONCLUSIONS = frozenset({"success", "skipped"})
FAILURE_ANNOTATION = "failure"
# GitHub's wording; if it changes, no job matches and retries stop (fail closed).
NOT_ACQUIRED = "was not acquired by Runner"
PAGE_SIZE = 100
RECENT_RUNS = 20
RUN_ID = re.compile(r"[1-9][0-9]*")
# Job names and workflow paths come from the CI run, which a fork PR controls.
CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~&])")

Annotations = Callable[["Job"], Sequence[JsonMapping]]


@dataclass(frozen=True)
class Job:
    id: int
    name: str
    conclusion: str | None
    runner_id: int | None
    steps: int

    @classmethod
    def from_api(cls, payload: JsonMapping) -> "Job":
        return cls(
            id=int(payload["id"]),
            name=CONTROL_CHARACTERS.sub(" ", str(payload["name"])),
            conclusion=payload.get("conclusion"),
            runner_id=payload.get("runner_id"),
            steps=len(payload.get("steps") or ()),
        )

    @property
    def unacquired(self) -> bool:
        """Whether the job was cancelled before any runner ran one of its steps."""
        return self.conclusion == CANCELLED and not self.runner_id and self.steps == 0


@dataclass(frozen=True)
class Run:
    id: int
    attempt: int
    conclusion: str | None
    event: str
    head_branch: str
    head_repository_id: int | None
    path: str
    workflow_id: int
    created_at: str

    @classmethod
    def from_api(cls, payload: JsonMapping) -> "Run":
        head_repository = payload.get("head_repository") or {}
        return cls(
            id=int(payload["id"]),
            attempt=int(payload["run_attempt"]),
            conclusion=payload.get("conclusion"),
            event=str(payload["event"]),
            head_branch=str(payload.get("head_branch") or ""),
            head_repository_id=head_repository.get("id"),
            path=CONTROL_CHARACTERS.sub(" ", str(payload["path"])),
            workflow_id=int(payload["workflow_id"]),
            created_at=str(payload["created_at"]),
        )

    @property
    def concurrency_key(self) -> tuple[bool, int | None, str]:
        """Identify the run's `ci-${{ github.ref }}` concurrency group.

        PR runs use `refs/pull/N/merge`, which their head repository and branch
        stand for; push and manual runs share `refs/heads/<branch>`.
        """
        return (self.event == PULL_REQUEST, self.head_repository_id, self.head_branch)


@dataclass(frozen=True)
class Decision:
    reason: str
    jobs: tuple[Job, ...] = ()

    @property
    def retry(self) -> bool:
        return bool(self.jobs)


def parse_run_id(text: str) -> int:
    if RUN_ID.fullmatch(text) is None:
        raise ValueError(f"CI run ID must be a positive decimal integer, not {text!r}")
    return int(text)


def ineligible(run: Run) -> str | None:
    """Return why `run` may not be retried automatically, if it may not."""
    if run.path != CI_WORKFLOW_PATH:
        return f"the run comes from {run.path}, not {CI_WORKFLOW_PATH}"
    if run.attempt != RETRIED_ATTEMPT:
        return f"attempt {run.attempt} is not the first; further reruns stay manual"
    if run.conclusion != FAILED:
        return f"the run concluded {run.conclusion}, not {FAILED}"
    return None


def is_abandoned(job: Job, annotations: Iterable[JsonMapping]) -> bool:
    return job.unacquired and any(
        annotation.get("annotation_level") == FAILURE_ANNOTATION
        and NOT_ACQUIRED in str(annotation.get("message") or "")
        for annotation in annotations
    )


def abandoned_jobs(jobs: Sequence[Job], annotations: Annotations) -> Decision:
    """Select the jobs to rerun: all unsuccessful non-gate jobs, if all were abandoned."""
    unsuccessful = tuple(
        job
        for job in jobs
        if job.name != GATE_JOB_NAME and job.conclusion not in PASSING_CONCLUSIONS
    )
    if not unsuccessful:
        return Decision("no job other than the gate failed")
    # Check every job's structural signals before reading any annotation.
    for job in unsuccessful:
        if not job.unacquired:
            return Decision(
                f"{job.name} ended {job.conclusion} with a runner or executed steps"
            )
    for job in unsuccessful:
        if not is_abandoned(job, annotations(job)):
            return Decision(
                f"{job.name} was cancelled without a runner-abandonment annotation"
            )
    return Decision(
        f"{len(unsuccessful)} job(s) never acquired a hosted runner", unsuccessful
    )


def superseded(run: Run, recent: Iterable[Run]) -> bool:
    """Whether a later run of the workflow shares the run's concurrency group."""
    return any(
        other.id > run.id
        and other.workflow_id == run.workflow_id
        and other.concurrency_key == run.concurrency_key
        for other in recent
    )


class GitHub:
    """The REST calls the retry needs, through the authenticated `gh` CLI."""

    def __init__(self, repository: str) -> None:
        self.repository = repository

    def _call(self, method: str, path: str, **fields: str | int) -> Any:
        arguments = ["gh", "api", "-X", method, f"repos/{self.repository}/{path}"]
        for name, value in fields.items():
            arguments += ["-f", f"{name}={value}"]
        output = subprocess.check_output(arguments, text=True)
        return json.loads(output) if output.strip() else None

    def run(self, run_id: int) -> Run:
        return Run.from_api(self._call("GET", f"actions/runs/{run_id}"))

    def jobs(self, run: Run) -> list[Job]:
        payload = self._call(
            "GET",
            f"actions/runs/{run.id}/attempts/{run.attempt}/jobs",
            per_page=PAGE_SIZE,
        )
        jobs = [Job.from_api(job) for job in payload["jobs"]]
        if payload["total_count"] > len(jobs):
            raise RuntimeError(f"run {run.id} has more than {PAGE_SIZE} jobs")
        return jobs

    def annotations(self, job: Job) -> list[JsonMapping]:
        # A job's ID is also its check run's ID.
        annotations: list[JsonMapping] = self._call(
            "GET", f"check-runs/{job.id}/annotations", per_page=PAGE_SIZE
        )
        return annotations

    def recent_runs(self, run: Run) -> list[Run]:
        payload = self._call(
            "GET",
            f"actions/workflows/{run.workflow_id}/runs",
            branch=run.head_branch,
            # Keeps other forks' same-named branches from crowding out newer runs.
            created=f">={run.created_at}",
            per_page=RECENT_RUNS,
        )
        return [Run.from_api(other) for other in payload["workflow_runs"]]

    def rerun_failed_jobs(self, run: Run) -> None:
        self._call("POST", f"actions/runs/{run.id}/rerun-failed-jobs")


def retry_abandoned(github: GitHub, run_id: int) -> Decision:
    run = github.run(run_id)
    if reason := ineligible(run):
        decision = Decision(reason)
    else:
        decision = abandoned_jobs(github.jobs(run), github.annotations)
        if decision.retry and superseded(run, github.recent_runs(run)):
            decision = Decision(
                "a newer CI run exists for the same branch and event, "
                "and a rerun would join its concurrency group"
            )
    if decision.retry:
        github.rerun_failed_jobs(run)
    print(f"CI run {run.id} attempt {run.attempt}: {summary_verdict(decision)}")
    append_step_summary(summary(run, decision))
    return decision


def summary_verdict(decision: Decision) -> str:
    return f"{'rerun' if decision.retry else 'no rerun'}, because {decision.reason}"


def markdown_text(text: str) -> str:
    return MARKDOWN_SPECIAL.sub(r"\\\1", text)


def summary(run: Run, decision: Decision) -> str:
    jobs = "".join(f"- {markdown_text(job.name)}\n" for job in decision.jobs)
    return (
        f"## CI retry\n\nCI run {run.id}, attempt {run.attempt}: "
        f"{markdown_text(summary_verdict(decision))}.\n\n{jobs}"
    )
