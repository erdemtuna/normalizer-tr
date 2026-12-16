"""Validate a dispatch-supplied release run before its artifact is trusted."""

import json
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from scripts.common import (
    COMMIT_SHA,
    JsonMapping,
    append_to_file_from_env,
    parse_release_tag,
    release_tag_name,
)

SOURCE_WORKFLOW = ".github/workflows/release.yml"
SOURCE_EVENT = "workflow_dispatch"
# GitHub stores job and artifact names with each run. Recovery reads them from
# archived runs, so renaming either breaks verification of earlier releases.
INSPECT_JOB = "Complete artifact set and provenance"
RELEASE_ARTIFACT = "verified-release"
COMPLETED = "completed"
SUCCESS = "success"
JOBS_PER_PAGE = 100
# Release tags point at their commit through one annotated tag object; the
# bound only stops malformed or cyclic tag chains.
MAX_TAG_DEPTH = 4
RUN_ID = re.compile(r"[1-9][0-9]*")
ARTIFACT_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


@dataclass(frozen=True)
class SourceProvenance:
    """A release run, its stable release tag and the tag commit a manifest must name.

    Construction validates every field's form, so a malformed value from the
    command line or the API never reaches a git command or a registry check.
    """

    run_id: str
    head: str
    tag: str

    def __post_init__(self) -> None:
        if not RUN_ID.fullmatch(self.run_id):
            raise RuntimeError("source run ID must be a positive integer")
        if not COMMIT_SHA.fullmatch(self.head):
            raise RuntimeError("source revision must be a full commit ID")
        if parse_release_tag(self.tag) is None:
            raise RuntimeError(f"not a stable release tag: {self.tag!r}")

    @property
    def origin(self) -> str:
        return f"{self.tag} at {self.head}"


def github_json(path: str) -> Any:
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))


def check_source_run(run: JsonMapping, repository: str, tag: str, commit: str) -> None:
    """Require this repository's completed release dispatch on the tag commit.

    The overall conclusion is deliberately ignored: a run whose upload succeeded
    and whose post-publication check failed is exactly what recovery verifies.
    """
    expected = {
        "repository": repository,
        "head_repository": repository,
        "path": SOURCE_WORKFLOW,
        "event": SOURCE_EVENT,
        "status": COMPLETED,
        "head_branch": tag,
        "head_sha": commit,
    }
    actual = {
        "repository": (run.get("repository") or {}).get("full_name"),
        "head_repository": (run.get("head_repository") or {}).get("full_name"),
        "path": run.get("path"),
        "event": run.get("event"),
        "status": run.get("status"),
        "head_branch": run.get("head_branch"),
        "head_sha": run.get("head_sha"),
    }
    differences = sorted(key for key, value in expected.items() if actual[key] != value)
    if differences:
        raise RuntimeError(
            f"source run is not this repository's completed {tag} release dispatch;"
            " differs: " + ", ".join(differences)
        )


def check_inspect_job(jobs: Sequence[JsonMapping]) -> None:
    inspections = [job for job in jobs if job.get("name") == INSPECT_JOB]
    if (
        len(inspections) != 1
        or inspections[0].get("status") != COMPLETED
        or inspections[0].get("conclusion") != SUCCESS
    ):
        raise RuntimeError("source run has no successful release artifact inspection")


def release_artifact_id(artifacts: Sequence[JsonMapping]) -> int:
    live = [
        artifact
        for artifact in artifacts
        if artifact.get("name") == RELEASE_ARTIFACT and artifact.get("expired") is False
    ]
    if len(live) != 1:
        raise RuntimeError(f"source run has no unique unexpired {RELEASE_ARTIFACT}")
    identifier = live[0].get("id")
    if not isinstance(identifier, int) or isinstance(identifier, bool):
        raise RuntimeError(f"invalid {RELEASE_ARTIFACT} artifact ID")
    # download-artifact compares digests only when GitHub reports one.
    digest = live[0].get("digest")
    if not isinstance(digest, str) or not ARTIFACT_DIGEST.fullmatch(digest):
        raise RuntimeError(f"{RELEASE_ARTIFACT} has no verifiable sha256 digest")
    return identifier


def tag_commit(repository: str, tag: str) -> str:
    reference = github_json(f"repos/{repository}/git/ref/tags/{tag}")
    if reference.get("ref") != f"refs/tags/{tag}":
        raise RuntimeError(f"release tag {tag} does not resolve exactly")
    target = reference["object"]
    for _ in range(MAX_TAG_DEPTH):
        if target["type"] == "commit":
            return str(target["sha"])
        if target["type"] != "tag":
            raise RuntimeError(f"release tag {tag} does not identify a commit")
        target = github_json(f"repos/{repository}/git/tags/{target['sha']}")["object"]
    raise RuntimeError(f"release tag {tag} does not reach a commit")


def complete_list(payload: JsonMapping, key: str) -> Sequence[JsonMapping]:
    rows: Sequence[JsonMapping] = payload[key]
    if payload["total_count"] != len(rows):
        raise RuntimeError(f"source run {key} listing is incomplete")
    return rows


def check_manifest_provenance(record: JsonMapping, source: SourceProvenance) -> None:
    """Require the manifest to name the validated run, its commit and its release."""
    release = record.get("version")
    if (
        str(record.get("workflow_run_id")) != source.run_id
        or record.get("source_head") != source.head
        or not isinstance(release, str)
        or release_tag_name(release) != source.tag
    ):
        raise RuntimeError(
            "release manifest run, source revision or version differs from the"
            " validated source run"
        )


def resolve_source_run(run_id: str, repository: str) -> None:
    """Validate a recovery source run and expose its artifact as step outputs.

    The release tag comes from the run itself, not the checkout, so any branch
    can verify an earlier release; the tag must still name the run's commit.
    """
    if not RUN_ID.fullmatch(run_id):
        raise RuntimeError("source run ID must be a positive integer")
    runs = f"repos/{repository}/actions/runs/{run_id}"
    run = github_json(runs)
    tag = run.get("head_branch")
    if not isinstance(tag, str) or parse_release_tag(tag) is None:
        raise RuntimeError(f"source run is not a stable release tag dispatch: {tag!r}")
    commit = tag_commit(repository, tag)
    check_source_run(run, repository, tag, commit)
    source = SourceProvenance(run_id, commit, tag)
    check_inspect_job(
        complete_list(
            github_json(f"{runs}/jobs?filter=latest&per_page={JOBS_PER_PAGE}"), "jobs"
        )
    )
    artifact = release_artifact_id(
        complete_list(
            github_json(f"{runs}/artifacts?name={RELEASE_ARTIFACT}"), "artifacts"
        )
    )
    append_to_file_from_env(
        "GITHUB_OUTPUT",
        f"run-id={source.run_id}\nartifact-id={artifact}\n"
        f"head={source.head}\ntag={source.tag}\n",
    )
    print(f"Validated {tag} source run {run_id} at {commit}: artifact {artifact}")
