import re
import subprocess
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from scripts.ci.checks import main
from scripts.ci.scope import SCOPE_JOB, SCOPED_JOBS, dependency_changes, select_jobs
from scripts.common import ROOT

Change = Callable[[Path], object]


class CiScopeTests(unittest.TestCase):
    base = "b" * 40

    def test_narrow_scopes_select_only_the_jobs_that_read_them(self) -> None:
        everything = frozenset(SCOPED_JOBS)
        for paths, expected in (
            (["assets/social-preview.png", "SECURITY.md"], set()),
            ([".github/ISSUE_TEMPLATE/bug.yml"], set()),
            ([".github/PULL_REQUEST_TEMPLATE.md"], set()),
            (["bindings/wasm/playground/styles.css"], {"browser-wasm"}),
            (["bindings/wasm/tests/npm/package-lock.json"], {"browser-wasm"}),
            (["assets/x.png", "bindings/wasm/tests/contract.mjs"], {"browser-wasm"}),
            (["package.json", "package-lock.json", "biome.json"], {"browser-wasm"}),
            (
                ["tsconfig.json", "tsconfig.node.json", "tsconfig.worker.json"],
                {"browser-wasm"},
            ),
            (["uv.lock"], {"windows", "portable-binding"}),
            (
                ["pyproject.toml", "bindings/wasm/playground/a"],
                {"windows", "portable-binding", "browser-wasm"},
            ),
        ):
            with self.subTest(paths=paths):
                self.assertEqual(select_jobs(paths), expected)
        for paths in (
            [],
            ["README.md"],
            ["CHANGELOG.md"],
            ["docs/fallback.md"],
            ["src/pipeline.rs"],
            ["assets-old/x.png"],
            ["bindings/wasm/testsuite.mjs"],
            ["bindings/wasm/js/index.mjs"],
            ["bindings/wasm/npm/README.md"],
            ["bindings/wasm/npm/package.template.json"],
            ["tsconfig.base.json"],
            ["uv.lock.bak"],
            ["bindings/python/pyproject.toml"],
            ["scripts/ci/checks.py"],
            [".github/workflows/ci.yml"],
            ["assets/x.png", "README.md"],
        ):
            with self.subTest(paths=paths):
                self.assertEqual(select_jobs(paths), everything)

    def run_scope(
        self, root: Path, event_name: str, base: str
    ) -> tuple[dict[str, str], str]:
        output, summary = root / "outputs", root / "summary"
        with (
            patch("sys.argv", ["ci-checks", "scope", "--base", base]),
            patch.dict(
                "os.environ",
                {
                    "GITHUB_EVENT_NAME": event_name,
                    "GITHUB_OUTPUT": str(output),
                    "GITHUB_STEP_SUMMARY": str(summary),
                },
            ),
        ):
            main()
        outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
        return outputs, summary.read_text()

    def git_fixture(self, root: Path, changes: Change) -> tuple[Path, str]:
        source = root / "source"
        source.mkdir()

        def git(*args: str) -> str:
            return subprocess.check_output(
                ["git", *args], cwd=source, text=True, stderr=subprocess.PIPE
            ).strip()

        git("init", "--quiet")
        git("config", "user.name", "Scope fixture")
        git("config", "user.email", "scope@example.invalid")
        (source / "src").mkdir()
        (source / "src" / "pipeline.rs").write_text("code\n")
        git("add", ".")
        git("commit", "--quiet", "-m", "base")
        base = git("rev-parse", "HEAD")
        changes(source)
        git("add", "--all")
        git("commit", "--quiet", "-m", "change")
        return source, base

    def test_pull_request_scope_uses_the_whole_pr_diff_and_rename_sources(self) -> None:
        def write(path: str, text: str = "new\n") -> Change:
            def change(source: Path) -> None:
                target = source / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)

            return change

        def rename(source: Path) -> None:
            (source / "assets").mkdir()
            (source / "src" / "pipeline.rs").rename(source / "assets" / "pipeline.rs")

        cases: tuple[tuple[Change, str, set[str]], ...] = (
            (write("assets/social-preview.png"), "false", set()),
            (
                write("bindings/wasm/playground/styles.css"),
                "false",
                {"browser-wasm"},
            ),
            (
                write("uv.lock"),
                "true",
                {"windows", "portable-binding"},
            ),
            (rename, "false", set(SCOPED_JOBS)),
            (write("README.md"), "false", set(SCOPED_JOBS)),
        )
        for change, audit, selected in cases:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source, base = self.git_fixture(root, change)
                with (
                    self.subTest(change=change),
                    patch("scripts.ci.scope.ROOT", source),
                ):
                    outputs, summary = self.run_scope(root, "pull_request", base)
                self.assertEqual(outputs.pop("audit"), audit)
                self.assertEqual(
                    outputs,
                    {job: str(job in selected).lower() for job in SCOPED_JOBS},
                )
                self.assertIn(base, summary)

    def test_push_and_dispatch_run_every_job(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, base = self.git_fixture(
                root, lambda source: (source / "SECURITY.md").write_text("new\n")
            )
            with patch("scripts.ci.scope.ROOT", source):
                outputs, _ = self.run_scope(root, "push", base)
        self.assertEqual(outputs.pop("audit"), "false")
        self.assertEqual(set(outputs.values()), {"true"})
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("scripts.ci.scope.subprocess.check_output") as reads,
        ):
            outputs, summary = self.run_scope(Path(directory), "workflow_dispatch", "")
        reads.assert_not_called()
        self.assertEqual(set(outputs.values()), {"true"})
        self.assertIn("workflow_dispatch", summary)

    def test_missing_base_or_git_failure_cannot_emit_a_skip(self) -> None:
        for base, failure, error in (
            ("", None, RuntimeError),
            ("HEAD", None, RuntimeError),
            ("a" * 39, None, RuntimeError),
            (
                self.base,
                subprocess.CalledProcessError(128, ["git", "diff"]),
                subprocess.CalledProcessError,
            ),
        ):
            with (
                self.subTest(base=base),
                tempfile.TemporaryDirectory() as directory,
                patch("scripts.ci.scope.subprocess.check_output", side_effect=failure),
            ):
                root = Path(directory)
                with self.assertRaises(error):
                    self.run_scope(root, "pull_request", base)
                self.assertFalse((root / "outputs").exists())
                self.assertFalse((root / "summary").exists())

    def test_workflow_wires_every_scoped_job_to_the_scope_and_gate(self) -> None:
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        jobs = workflow.split("\njobs:\n", 1)[1]
        sections = {
            section.split(":", 1)[0].strip(): section
            for section in re.split(r"\n(?=  [A-Za-z][\w-]*:\n)", "\n" + jobs)
            if section.strip()
        }
        for job in SCOPED_JOBS:
            with self.subTest(job=job):
                self.assertIn("\n    needs: scope\n", sections[job])
                self.assertIn(
                    f"\n    if: needs.scope.outputs.{job} == 'true'\n", sections[job]
                )
                self.assertIn(
                    f"\n      {job}: ${{{{ steps.scope.outputs.{job} }}}}\n",
                    sections[SCOPE_JOB],
                )
        self.assertIn(
            "needs: [scope, windows, msrv, portable-binding, browser-wasm, "
            "contracts, advisories]",
            sections["gate"],
        )
        self.assertIn("if: always()", sections["gate"])

    def test_dependency_selection_covers_manifests_constraints_and_workflows(
        self,
    ) -> None:
        for path in (
            "Cargo.toml",
            "Cargo.lock",
            "bindings/python/Cargo.toml",
            "bindings/python/pyproject.toml",
            "bindings/wasm/Cargo.toml",
            "pyproject.toml",
            "uv.lock",
            ".github/workflows/release.yml",
            ".github/dependabot.yml",
            "rust-toolchain.toml",
        ):
            with self.subTest(path=path):
                self.assertTrue(dependency_changes([path]))
        self.assertFalse(dependency_changes(["README.md", "src/pipeline.rs"]))
