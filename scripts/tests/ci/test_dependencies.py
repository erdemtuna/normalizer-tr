import tempfile
import unittest
from functools import partial
from pathlib import Path

from scripts.ci.dependencies import (
    check_tool_pins,
    read_tool_pins,
    tool_version,
    write_locked_requirements,
)


class ToolPinTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        binding = self.root / "bindings/python"
        binding.mkdir(parents=True)
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True)
        self.project = self.root / "pyproject.toml"
        self.lock = self.root / "uv.lock"
        self.write_project('build = ["maturin==1.15.0"]\ntest = ["pytest==9.1.1"]\n')
        self.write_lock(maturin="1.15.0", pytest="9.1.1", iniconfig="2.3.0")
        self.build = binding / "pyproject.toml"
        self.build.write_text('[build-system]\nrequires = ["maturin==1.15.0"]\n')
        self.workflow = workflows / "test.yml"
        self.workflow.write_text(
            "- uses: astral-sh/setup-uv@0123\n"
            "- run: uv sync --locked --no-default-groups --group build --group test\n"
        )

    def write_project(self, groups: str) -> None:
        self.project.write_text(
            '[project]\nname = "dev"\nversion = "0"\n\n'
            f"[dependency-groups]\n{groups}"
            'dev = [{ include-group = "build" }]\n'
        )

    def write_lock(self, **versions: str) -> None:
        packages = "".join(
            f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
            'source = { registry = "https://pypi.org/simple" }\n\n'
            for name, version in versions.items()
        )
        self.lock.write_text(
            'version = 1\n\n[[package]]\nname = "dev"\nsource = { virtual = "." }\n\n'
            + packages
        )

    def test_direct_pins_must_match_the_lock(self) -> None:
        check_tool_pins(self.root)
        for versions in (
            {"maturin": "1.14.0", "pytest": "9.1.1"},
            {"maturin": "1.15.0"},
        ):
            with self.subTest(versions=versions):
                self.write_lock(**versions)
                with self.assertRaisesRegex(RuntimeError, "lock differs"):
                    check_tool_pins(self.root)

    def test_build_pin_must_agree_and_be_unique(self) -> None:
        for requires in (
            '["maturin==1.14.0"]',
            '["maturin>=1.15.0"]',
            '["maturin==1.15.0", "maturin==1.14.0"]',
        ):
            with self.subTest(requires=requires):
                self.build.write_text(f"[build-system]\nrequires = {requires}\n")
                with self.assertRaisesRegex(RuntimeError, "build-system"):
                    check_tool_pins(self.root)

    def test_duplicate_installer_action_and_uv_versions_are_rejected(self) -> None:
        setup_uv = "    steps:\n      - name: Set up uv\n        uses: astral-sh/setup-uv@0123\n"
        for text in (
            "run: pip install pytest==9.1.1\n",
            "run: uv pip install pytest==9.0.3\n",
            "run: pip install uv==0.13.15\n",
            "run: uvx pytest@9.1.1 -q\n",
            'maturin-version: "1.15.0"\n',
            "- uses: astral-sh/setup-uv@0123\n  with:\n    version: 0.13.15\n",
            setup_uv + "        with:\n          version: '0.13.15'\n",
            setup_uv
            + "        with: { activate-environment: true, version: 0.13.15 }\n",
            "      - with:\n          version: 0.13.15\n        uses: astral-sh/setup-uv@0123\n",
        ):
            with self.subTest(text=text):
                self.workflow.write_text(text)
                with self.assertRaisesRegex(RuntimeError, "duplicates"):
                    check_tool_pins(self.root)

    def test_other_version_keys_and_action_shas_are_accepted(self) -> None:
        for text in (
            "    strategy:\n      matrix:\n        version: [1, 2]\n",
            (
                "      - uses: pnpm/action-setup@0123\n        with:\n          version: 10\n"
                "      - uses: astral-sh/setup-uv@0123\n        with:\n"
                "          activate-environment: true\n"
            ),
            (
                "      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0\n"
                "        with:\n          python-version: '3.13'\n"
            ),
            "      - uses: PyO3/maturin-action@12345abc\n",
            "run: cargo install cargo-audit --version 0.22.2 --locked\n",
        ):
            with self.subTest(text=text):
                self.workflow.write_text(text)
                check_tool_pins(self.root)

    def test_composite_actions_and_yaml_workflows_are_checked(self) -> None:
        action = self.root / ".github/actions/tools/action.yml"
        action.parent.mkdir(parents=True)
        for consumer in (action, self.workflow.with_suffix(".yaml")):
            with self.subTest(consumer=consumer.name):
                consumer.write_text("run: pip install pytest==9.1.1\n")
                with self.assertRaisesRegex(RuntimeError, consumer.name):
                    check_tool_pins(self.root)
                consumer.unlink()

    def test_retired_lock_references_and_files_are_rejected(self) -> None:
        for text in (
            "run: pip install -c constraints.lock pytest\n",
            "run: pip install -r bindings/python/requirements-dev.txt\n",
        ):
            with self.subTest(text=text):
                self.workflow.write_text(text)
                with self.assertRaisesRegex(RuntimeError, "retired"):
                    check_tool_pins(self.root)
        self.workflow.write_text("run: uv sync --locked\n")
        for name in ("constraints.lock", "requirements-dev.in", "requirements-dev.txt"):
            retired = self.build.parent / name
            with self.subTest(name=name):
                retired.write_text("pytest==9.0.3\n")
                with self.assertRaisesRegex(RuntimeError, "retired"):
                    check_tool_pins(self.root)
                retired.unlink()

    def test_local_consumer_cannot_keep_a_copied_pin(self) -> None:
        scripts = self.root / "scripts"
        scripts.mkdir()
        (scripts / "verify.ps1").write_text("uv pip install pytest==9.1.1\n")
        with self.assertRaisesRegex(RuntimeError, "verify.ps1"):
            check_tool_pins(self.root)

    def test_tool_upgrade_needs_no_workflow_version_edit(self) -> None:
        workflow = self.workflow.read_text()
        self.write_project('build = ["maturin==1.15.0"]\ntest = ["pytest==9.2.0"]\n')
        self.write_lock(maturin="1.15.0", pytest="9.2.0")
        check_tool_pins(self.root)
        self.assertEqual(tool_version("pytest", self.root), "9.2.0")
        self.assertEqual(tool_version("Maturin", self.root), "1.15.0")
        self.assertEqual(self.workflow.read_text(), workflow)

    def test_tool_version_requires_a_matching_direct_pin(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "no direct"):
            tool_version("iniconfig", self.root)
        self.write_lock(maturin="1.15.0", pytest="9.0.3")
        with self.assertRaisesRegex(RuntimeError, "lock differs"):
            tool_version("pytest", self.root)

    def test_locked_requirements_cover_every_platform_without_markers(self) -> None:
        self.write_lock(maturin="1.15.0", pytest="9.1.1", **{"pywin32-ctypes": "0.2.3"})
        output = self.root / "audit.txt"
        write_locked_requirements(output, self.root)
        self.assertEqual(
            output.read_text(),
            "maturin==1.15.0\npytest==9.1.1\npywin32-ctypes==0.2.3\n",
        )
        self.lock.write_text('version = 1\n\n[[package]]\nname = "dev"\n')
        with self.assertRaisesRegex(RuntimeError, "no locked"):
            write_locked_requirements(output, self.root)

    def test_forked_lock_versions_are_rejected(self) -> None:
        self.write_lock(maturin="1.15.0", pytest="9.1.1")
        registry = 'source = { registry = "https://pypi.org/simple" }\n'
        with self.lock.open("a") as lock:
            lock.write(f'[[package]]\nname = "Pytest"\nversion = "8.4.2"\n{registry}\n')
        for check in (
            check_tool_pins,
            partial(write_locked_requirements, self.root / "a"),
        ):
            with (
                self.subTest(check=check),
                self.assertRaisesRegex(RuntimeError, "multiple locked versions"),
            ):
                check(self.root)

    def test_groups_reject_ranges_markers_conflicts_and_empty_pins(self) -> None:
        for groups in (
            'test = ["pytest>=9.1.1"]\n',
            'test = ["pytest"]\n',
            "test = [\"pytest==9.1.1; sys_platform == 'win32'\"]\n",
            'test = [{ include = "build" }]\n',
            'build = ["maturin==1.15.0"]\ntest = ["Maturin==1.14.0"]\n',
            "build = []\n",
        ):
            with self.subTest(groups=groups):
                self.write_project(groups)
                with self.assertRaises(RuntimeError):
                    read_tool_pins(self.root)


if __name__ == "__main__":
    unittest.main()
