import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.release.source import (
    MAX_TAG_DEPTH,
    SOURCE_WORKFLOW,
    SourceProvenance,
    check_inspect_job,
    check_manifest_provenance,
    check_source_run,
    release_artifact_id,
    resolve_source_run,
    tag_commit,
)

REPOSITORY = "owner/repo"
# Any release the run names; the checkout version plays no part.
TAG = "v0.10.0"
COMMIT = "a" * 40
RUN_ID = "40506752379"
ARTIFACT_ID = 12735398728
SOURCE = SourceProvenance(RUN_ID, COMMIT, TAG)
UNSTABLE_TAGS = (
    "main",
    "v1.2",
    "v1.2.3-rc.1",
    "v1.2.3+build",
    "v01.2.3",
    "refs/tags/v1.2.3",
    "1.2.3",
    "v1.2.3/../main",
    "",
)
# Names GitHub stored with archived release runs (v0.8.0 onward). They are
# literals so that renaming the workflow and constants together still fails here.
ARCHIVED_INSPECT_JOB = "Complete artifact set and provenance"
ARCHIVED_ARTIFACT = "verified-release"


def source_run(**changes: Any) -> dict[str, Any]:
    return {
        "repository": {"full_name": REPOSITORY},
        "head_repository": {"full_name": REPOSITORY},
        "path": SOURCE_WORKFLOW,
        "event": "workflow_dispatch",
        "status": "completed",
        "conclusion": "success",
        "head_branch": TAG,
        "head_sha": COMMIT,
        **changes,
    }


def inspect_job(**changes: Any) -> dict[str, Any]:
    return {
        "name": ARCHIVED_INSPECT_JOB,
        "status": "completed",
        "conclusion": "success",
        **changes,
    }


def release_artifact(**changes: Any) -> dict[str, Any]:
    return {
        "id": ARTIFACT_ID,
        "name": ARCHIVED_ARTIFACT,
        "expired": False,
        "digest": "sha256:" + "c" * 64,
        **changes,
    }


def annotated_tag(sha: str) -> dict[str, Any]:
    return {"ref": f"refs/tags/{TAG}", "object": {"type": "tag", "sha": sha}}


class SourceRunTests(unittest.TestCase):
    def test_release_dispatch_on_tag_commit_is_accepted(self) -> None:
        check_source_run(source_run(), REPOSITORY, TAG, COMMIT)

    def test_provenance_cannot_hold_malformed_fields(self) -> None:
        for stable in ("v0.10.0", "v1.0.0", "v12.34.56"):
            with self.subTest(tag=stable):
                self.assertEqual(SourceProvenance(RUN_ID, COMMIT, stable).tag, stable)
        cases = [
            *(({"tag": tag}, "stable release tag") for tag in UNSTABLE_TAGS),
            ({"run_id": "0"}, "positive integer"),
            ({"run_id": "1 2"}, "positive integer"),
            ({"head": COMMIT[:12]}, "full commit ID"),
            ({"head": "A" * 40}, "full commit ID"),
            ({"head": "--output=x"}, "full commit ID"),
        ]
        for change, message in cases:
            fields = {"run_id": RUN_ID, "head": COMMIT, "tag": TAG, **change}
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(RuntimeError, message),
            ):
                SourceProvenance(**fields)

    def test_failed_publication_run_remains_recoverable(self) -> None:
        check_source_run(source_run(conclusion="failure"), REPOSITORY, TAG, COMMIT)

    def test_each_identity_field_is_required(self) -> None:
        for field, change in (
            ("repository", {"repository": {"full_name": "other/repo"}}),
            ("head_repository", {"head_repository": {"full_name": "fork/repo"}}),
            ("head_repository", {"head_repository": None}),
            ("path", {"path": ".github/workflows/ci.yml"}),
            ("event", {"event": "push"}),
            ("event", {"event": "pull_request"}),
            ("status", {"status": "in_progress"}),
            ("head_branch", {"head_branch": "main"}),
            ("head_sha", {"head_sha": "b" * 40}),
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(RuntimeError, f"differs: .*{field}"),
            ):
                check_source_run(source_run(**change), REPOSITORY, TAG, COMMIT)

    def test_artifact_inspection_must_succeed_once(self) -> None:
        check_inspect_job([{"name": "other", "conclusion": "failure"}, inspect_job()])
        for jobs in (
            [],
            [inspect_job(conclusion="skipped")],
            [inspect_job(conclusion="failure")],
            [inspect_job(status="in_progress", conclusion=None)],
            [inspect_job(), inspect_job()],
        ):
            with (
                self.subTest(jobs=jobs),
                self.assertRaisesRegex(RuntimeError, "inspection"),
            ):
                check_inspect_job(jobs)

    def test_release_artifact_must_be_unique_and_live(self) -> None:
        self.assertEqual(
            release_artifact_id(
                [release_artifact(name="other", id=1), release_artifact()]
            ),
            ARTIFACT_ID,
        )
        for artifacts in (
            [],
            [release_artifact(expired=True)],
            [release_artifact(), release_artifact(id=ARTIFACT_ID + 1)],
            [release_artifact(id="12")],
            [release_artifact(id=True)],
            [release_artifact(digest=None)],
            [
                {
                    key: value
                    for key, value in release_artifact().items()
                    if key != "digest"
                }
            ],
            [release_artifact(digest="sha256:")],
            [release_artifact(digest="md5:" + "c" * 32)],
            [release_artifact(digest="sha256:" + "C" * 64)],
        ):
            with self.subTest(artifacts=artifacts), self.assertRaises(RuntimeError):
                release_artifact_id(artifacts)

    def test_manifest_must_name_the_validated_run_revision_and_release(self) -> None:
        record = {
            "workflow_run_id": RUN_ID,
            "source_head": COMMIT,
            "version": TAG.removeprefix("v"),
        }
        check_manifest_provenance(record, SOURCE)
        check_manifest_provenance({**record, "workflow_run_id": int(RUN_ID)}, SOURCE)
        for change in (
            {"workflow_run_id": "1"},
            {"workflow_run_id": None},
            {"source_head": "b" * 40},
            {"version": "0.9.0"},
            {"version": TAG},
            {"version": None},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(RuntimeError, "differs"),
            ):
                check_manifest_provenance({**record, **change}, SOURCE)


class TagCommitTests(unittest.TestCase):
    def resolve(self, *responses: Any) -> str:
        with patch(
            "scripts.release.source.github_json", side_effect=list(responses)
        ) as api:
            commit = tag_commit(REPOSITORY, TAG)
        self.assertEqual(
            api.call_args_list[0].args, (f"repos/{REPOSITORY}/git/ref/tags/{TAG}",)
        )
        return commit

    def test_lightweight_and_annotated_tags_reach_the_commit(self) -> None:
        commit = {"type": "commit", "sha": COMMIT}
        self.assertEqual(
            self.resolve({"ref": f"refs/tags/{TAG}", "object": commit}), COMMIT
        )
        self.assertEqual(
            self.resolve(annotated_tag("t" * 40), {"object": commit}), COMMIT
        )

    def test_missing_inexact_or_unbounded_tags_fail(self) -> None:
        missing = subprocess.CalledProcessError(1, ["gh", "api"])
        with (
            patch("scripts.release.source.github_json", side_effect=missing),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            tag_commit(REPOSITORY, TAG)
        inexact = {**annotated_tag("t" * 40), "ref": f"refs/tags/{TAG}.1"}
        with self.assertRaisesRegex(RuntimeError, "exactly"):
            self.resolve(inexact)
        with self.assertRaisesRegex(RuntimeError, "identify a commit"):
            self.resolve(
                {"ref": f"refs/tags/{TAG}", "object": {"type": "tree", "sha": "t"}}
            )
        cycle = annotated_tag("t" * 40)
        with self.assertRaisesRegex(RuntimeError, "reach a commit"):
            self.resolve(cycle, *[{"object": cycle["object"]}] * MAX_TAG_DEPTH)


class ResolveSourceRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.output = Path(self.enterContext(tempfile.TemporaryDirectory())) / "out"
        self.output.touch()
        self.enterContext(patch.dict("os.environ", {"GITHUB_OUTPUT": str(self.output)}))
        self.enterContext(patch("sys.stdout"))
        self.tag_commit = self.enterContext(
            patch("scripts.release.source.tag_commit", return_value=COMMIT)
        )

    def responses(self, changes: dict[str, Any]) -> dict[str, Any]:
        runs = f"repos/{REPOSITORY}/actions/runs/{RUN_ID}"
        return {
            runs: source_run(),
            f"{runs}/jobs?filter=latest&per_page=100": {
                "total_count": 1,
                "jobs": [inspect_job()],
            },
            f"{runs}/artifacts?name={ARCHIVED_ARTIFACT}": {
                "total_count": 1,
                "artifacts": [release_artifact()],
            },
            **{runs + suffix: value for suffix, value in changes.items()},
        }

    def resolve(self, responses: dict[str, Any], run_id: str = RUN_ID) -> None:
        with patch("scripts.release.source.github_json", side_effect=responses.get):
            resolve_source_run(run_id, REPOSITORY)

    def test_valid_run_exposes_only_validated_outputs(self) -> None:
        self.resolve(self.responses({}))
        self.assertEqual(
            self.output.read_text(encoding="utf-8"),
            f"run-id={RUN_ID}\nartifact-id={ARTIFACT_ID}\nhead={COMMIT}\ntag={TAG}\n",
        )
        self.tag_commit.assert_called_once_with(REPOSITORY, TAG)

    def test_the_run_names_its_release_independent_of_the_checkout(self) -> None:
        self.resolve(self.responses({"": source_run(head_branch="v0.8.2")}))
        self.tag_commit.assert_called_once_with(REPOSITORY, "v0.8.2")
        self.assertTrue(
            self.output.read_text(encoding="utf-8").endswith("tag=v0.8.2\n")
        )

    def test_unstable_branches_are_rejected_before_any_tag_lookup(self) -> None:
        # GitHub reports no head branch for some runs.
        for tag in (*UNSTABLE_TAGS, None):
            with self.subTest(tag=tag):
                with self.assertRaisesRegex(RuntimeError, "stable release tag"):
                    self.resolve(self.responses({"": source_run(head_branch=tag)}))
                self.tag_commit.assert_not_called()
                self.assertEqual(self.output.read_text(encoding="utf-8"), "")

    def test_tag_must_name_the_run_commit(self) -> None:
        self.tag_commit.return_value = "b" * 40
        with self.assertRaisesRegex(RuntimeError, "differs: head_sha"):
            self.resolve(self.responses({}))
        self.assertEqual(self.output.read_text(encoding="utf-8"), "")

    def test_invalid_sources_write_no_outputs(self) -> None:
        cases: tuple[tuple[str, dict[str, Any]], ...] = (
            ("0", {}),
            ("012", {}),
            ("12 34", {}),
            (RUN_ID, {"": source_run(head_sha="b" * 40)}),
            (
                RUN_ID,
                {
                    "/jobs?filter=latest&per_page=100": {
                        "total_count": 1,
                        "jobs": [inspect_job(conclusion="skipped")],
                    }
                },
            ),
            (
                RUN_ID,
                {
                    "/jobs?filter=latest&per_page=100": {
                        "total_count": 101,
                        "jobs": [inspect_job()],
                    }
                },
            ),
            (
                RUN_ID,
                {
                    f"/artifacts?name={ARCHIVED_ARTIFACT}": {
                        "total_count": 1,
                        "artifacts": [release_artifact(expired=True)],
                    }
                },
            ),
        )
        for run_id, changes in cases:
            with self.subTest(run_id=run_id, changes=changes):
                with self.assertRaises(RuntimeError):
                    self.resolve(self.responses(changes), run_id)
                self.assertEqual(self.output.read_text(encoding="utf-8"), "")
