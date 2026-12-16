"""Published core package contents.

This lives outside `scripts/tests/release` because the release `inspect` job runs
that area without Cargo or network access.
"""

import subprocess
import unittest

from scripts.common import ROOT
from scripts.release.inspection import check_members


class CorePackageTests(unittest.TestCase):
    def test_core_package_passes_release_member_checks(self) -> None:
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
        # Cargo prints native separators; release archives use `/`.
        check_members(name.replace("\\", "/") for name in files)


if __name__ == "__main__":
    unittest.main()
