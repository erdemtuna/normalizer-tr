import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.ci.checks import main
from scripts.common import ROOT
from scripts.performance.baseline import PRE_V2_BASE_SHA, V2_REFERENCE_SHA


class ReleaseRepository:
    """A throwaway repository whose `origin/main` carries release tags."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgSign=false",
                "-c",
                "tag.gpgSign=false",
                *args,
            ],
            cwd=self.root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()

    def commit(self, tag: str | None = None, *, annotated: bool = True) -> str:
        self.git("commit", "--quiet", "--allow-empty", "--message", tag or "change")
        if tag is not None:
            self.git(
                "tag", *(["--annotate", "--message", tag] if annotated else []), tag
            )
        return self.git("rev-parse", "HEAD")

    def publish_main(self) -> None:
        self.git("update-ref", "refs/remotes/origin/main", "main")


class CiTests(unittest.TestCase):
    def run_reference(self, environment: dict[str, str], root: Path) -> Path:
        output = root / "outputs"
        with (
            patch("sys.argv", ["ci-checks", "performance-reference"]),
            patch.dict(
                "os.environ",
                {
                    "GITHUB_OUTPUT": str(output),
                    "GITHUB_STEP_SUMMARY": str(root / "summary"),
                    **environment,
                },
            ),
        ):
            main()
        return output

    def test_pr_base_output_is_explicit_and_ignores_releases(self) -> None:
        pr_base = "c" * 40
        for event_name in ("pull_request", "workflow_dispatch"):
            for base, expected in (
                (PRE_V2_BASE_SHA, (PRE_V2_BASE_SHA, V2_REFERENCE_SHA)),
                (pr_base, (pr_base, pr_base)),
            ):
                with (
                    self.subTest(event_name=event_name, base=base),
                    tempfile.TemporaryDirectory() as directory,
                    patch("scripts.performance.baseline.latest_release") as release,
                ):
                    output = self.run_reference(
                        {"PR_BASE_SHA": base, "GITHUB_EVENT_NAME": event_name},
                        Path(directory),
                    )
                    release.assert_not_called()
                    self.assertEqual(
                        output.read_text(),
                        f"requested={expected[0]}\nrevision={expected[1]}\n",
                    )
                    self.assertFalse((Path(directory) / "summary").exists())

    def test_dispatch_measures_the_newest_earlier_release_on_main(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = ReleaseRepository(root / "repository")
            repository.commit("v0.1.0", annotated=False)
            repository.commit("v0.9.0")
            release = repository.commit("v0.10.0")
            repository.commit("v0.11.0-rc.1")
            repository.commit("v0.11")
            repository.commit()
            repository.publish_main()
            repository.git("switch", "--quiet", "--create", "feature")
            repository.commit("v9.0.0")
            repository.commit()
            with patch("scripts.ci.checks.ROOT", repository.root):
                output = self.run_reference(
                    {"PR_BASE_SHA": "", "GITHUB_EVENT_NAME": "workflow_dispatch"},
                    root,
                )
            self.assertEqual(
                output.read_text(), f"requested={release}\nrevision={release}\n"
            )
            self.assertIn(f"`v0.10.0` (`{release}`)", (root / "summary").read_text())

    def test_dispatch_on_a_release_commit_measures_the_previous_release(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = ReleaseRepository(root / "repository")
            previous = repository.commit("v1.0.0", annotated=False)
            repository.commit("v1.1.0")
            repository.publish_main()
            with patch("scripts.ci.checks.ROOT", repository.root):
                output = self.run_reference(
                    {"PR_BASE_SHA": "", "GITHUB_EVENT_NAME": "workflow_dispatch"},
                    root,
                )
            self.assertEqual(
                output.read_text(), f"requested={previous}\nrevision={previous}\n"
            )

    def test_missing_performance_baseline_cannot_emit_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = ReleaseRepository(root / "repository")
            repository.commit("v1.0.0")
            repository.commit()
            repository.publish_main()
            for environment, message in (
                ({"PR_BASE_SHA": "", "GITHUB_EVENT_NAME": "push"}, "exact base"),
                ({"PR_BASE_SHA": "v1.0.0"}, "exact base"),
            ):
                with (
                    self.subTest(environment=environment),
                    self.assertRaisesRegex(RuntimeError, message),
                ):
                    self.run_reference(environment, root)
            repository.git("tag", "--delete", "v1.0.0")
            with (
                patch("scripts.ci.checks.ROOT", repository.root),
                self.assertRaisesRegex(RuntimeError, "no earlier vX.Y.Z release"),
            ):
                self.run_reference(
                    {"PR_BASE_SHA": "", "GITHUB_EVENT_NAME": "workflow_dispatch"},
                    root,
                )
            self.assertFalse((root / "outputs").exists())
            self.assertFalse((root / "summary").exists())

    def test_required_entry_points_import_only_the_standard_library(self) -> None:
        # The required scope and gate jobs run on a bare runner Python.
        loaded = subprocess.run(
            [
                sys.executable,
                "-S",
                "-c",
                (
                    "import sys, scripts.ci.checks; "
                    "print(*sorted(m for m in sys.modules if m.startswith('scripts')))"
                ),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        self.assertIn("scripts.ci.checks", loaded)
        for module in loaded:
            self.assertTrue(
                module in {"scripts", "scripts.ci", "scripts.common"}
                or module.startswith("scripts.ci."),
                module,
            )
