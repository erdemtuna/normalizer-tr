"""Published core package contents.

This lives outside `scripts/tests/release` because the release `inspect` job runs
that area without Cargo or network access.
"""

import subprocess
import unittest

from scripts.common import ROOT
from scripts.release.inspection import TOOLCHAIN_FILES


class CorePackageTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
