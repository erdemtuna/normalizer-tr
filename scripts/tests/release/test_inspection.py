import subprocess
import sys
import tomllib
import unittest

from scripts.common import ROOT, version
from scripts.release.inspection import (
    TOOLCHAIN_FILES,
    check_members,
    check_metadata,
    wheel_platform,
)

VERSION = version()

METADATA = (
    "Name: normalizer-tr\n"
    f"Version: {VERSION}\n"
    "Requires-Python: <3.15, >=3.11\n"
    "License-Expression: Apache-2.0\n"
)


class InspectionTests(unittest.TestCase):
    def test_archive_inspection_does_not_load_samplers_or_installed_binding(
        self,
    ) -> None:
        loaded = subprocess.check_output(
            [
                sys.executable,
                "-S",
                "-c",
                "import sys, scripts.release.inspection; print(*sys.modules)",
            ],
            cwd=ROOT,
            text=True,
        ).split()
        self.assertNotIn("scripts.performance", loaded)
        self.assertNotIn("normalizer_tr", loaded)

    def test_property_replay_seeds_use_portable_checkout_endings(self) -> None:
        seeds = list((ROOT / "tests").rglob("*.proptest-regressions"))
        self.assertTrue(seeds)
        for seed in seeds:
            relative = seed.relative_to(ROOT).as_posix()
            with self.subTest(path=relative):
                attributes = subprocess.check_output(
                    ["git", "check-attr", "eol", "--", relative],
                    cwd=ROOT,
                    text=True,
                )
                self.assertTrue(attributes.strip().endswith(": eol: lf"))
                self.assertNotIn(b"\r", seed.read_bytes())

    def test_native_license_assets_and_notices_follow_the_lock(self) -> None:
        packages = tomllib.loads((ROOT / "Cargo.lock").read_text())["package"]
        licensed = {f"{package['name']}-{package['version']}" for package in packages}
        toolchain = tomllib.loads((ROOT / "rust-toolchain.toml").read_text())[
            "toolchain"
        ]["channel"]
        licensed.add(f"rust-std-{toolchain}")
        assets = ROOT / "bindings/python/licenses"
        for directory in assets.iterdir():
            if directory.is_dir() and any(directory.iterdir()):
                self.assertIn(directory.name, licensed)
        dependencies = tomllib.loads((ROOT / "Cargo.toml").read_text())["dependencies"]
        required = {
            name
            for name, dependency in dependencies.items()
            if not isinstance(dependency, dict) or not dependency.get("optional")
        }
        required.update(
            package["name"]
            for package in packages
            if package["name"].startswith("pyo3")
        )
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_bytes()
        self.assertEqual(
            notices,
            (ROOT / "bindings/python/THIRD_PARTY_NOTICES-PROJECT.md").read_bytes(),
        )
        for package in packages:
            if package["name"] in required:
                directory = assets / f"{package['name']}-{package['version']}"
                self.assertTrue(directory.is_dir(), directory)
                self.assertTrue(any(directory.glob("LICENSE*")), directory)
                if package["name"] in dependencies:
                    self.assertIn(
                        f"| {package['name']} | {package['version']} |".encode(),
                        notices,
                    )
                if package["name"] == "pyo3":
                    self.assertIn(f"PyO3 {package['version']}".encode(), notices)
                if package["name"] == "unicode-normalization":
                    self.assertTrue((directory / "LICENSE-UNICODE").is_file())

    def test_metadata_accepts_normalized_requirement_order_and_spacing(self) -> None:
        check_metadata(METADATA.encode())

    def test_metadata_cannot_weaken_the_matrix_or_add_runtime_dependencies(
        self,
    ) -> None:
        for text in (
            METADATA.replace(">=3.11", ">=3.10"),
            METADATA.replace("normalizer-tr", "different-package"),
            METADATA.replace(f"Version: {VERSION}", "Version: 99.0.0"),
            METADATA + "Requires-Dist: torch\n",
        ):
            with self.subTest(text=text), self.assertRaises(RuntimeError):
                check_metadata(text.encode())

    def test_archive_excludes_secrets_models_and_cross_platform_traversal(self) -> None:
        check_members(["normalizer_tr/__init__.py", "licenses/COPYRIGHT-library.html"])
        for name in (
            "../outside",
            r"..\outside",
            r"C:\outside",
            "/outside",
            "normalizer_tr/.env.production",
            "credentials.toml",
            "integrations/example.py",
            "decoder.pt",
            ".git/config",
            *(f"normalizer_tr-{VERSION}/{name}" for name in TOOLCHAIN_FILES),
        ):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                check_members([name])

    def test_core_package_leaves_the_toolchain_to_source_consumers(self) -> None:
        # The sdist copies the core crate from this list, so it covers both archives.
        files = subprocess.check_output(
            [
                "cargo",
                "package",
                "-p",
                "normalizer-tr",
                "--locked",
                "--list",
                "--allow-dirty",
            ],
            cwd=ROOT,
            text=True,
        ).splitlines()
        self.assertIn("Cargo.toml", files)
        self.assertFalse(TOOLCHAIN_FILES.intersection(files))

    def test_platform_matrix_does_not_claim_other_architectures(self) -> None:
        for tag, expected in (
            ("win_amd64", "windows"),
            ("manylinux_2_28_x86_64", "linux"),
            ("macosx_12_0_x86_64", "macos-x64"),
            ("macosx_12_0_arm64", "macos-arm64"),
        ):
            self.assertEqual(wheel_platform(tag), expected)
        for tag in ("win_arm64", "musllinux_1_2_x86_64", "manylinux_2_28_aarch64"):
            with self.subTest(tag=tag), self.assertRaises(RuntimeError):
                wheel_platform(tag)


if __name__ == "__main__":
    unittest.main()
