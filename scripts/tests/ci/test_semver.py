import tempfile
import unittest
from pathlib import Path

from scripts.ci.semver import MAJOR, PATCH, checkout_release_type, release_type


class SemverReleaseTypeTests(unittest.TestCase):
    def test_only_a_pre_one_minor_bump_relaxes_api_checks(self) -> None:
        for base, head, expected in (
            ("0.10.0", "0.10.0", PATCH),
            ("0.10.0", "0.10.1", PATCH),
            ("0.10.0", "0.11.0", MAJOR),
            ("0.10.2", "0.11.0", MAJOR),
            ("0.11.0", "1.0.0", PATCH),
            ("1.0.0", "1.1.0", PATCH),
            ("1.0.0", "2.0.0", PATCH),
        ):
            with self.subTest(base=base, head=head):
                self.assertEqual(release_type(base, head), expected)

    def test_decreased_or_unsupported_versions_fail(self) -> None:
        for base, head in (
            ("0.11.0", "0.10.0"),
            ("0.10.1", "0.10.0"),
            ("0.10.0", "0.11.0-rc.1"),
            ("0.10", "0.11.0"),
            ("0.010.0", "0.11.0"),
        ):
            with self.subTest(base=base, head=head), self.assertRaises(RuntimeError):
                release_type(base, head)

    def test_versions_are_read_from_each_core_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            roots = {}
            for name, version in (("base", "0.10.0"), ("head", "0.11.0")):
                root = Path(directory) / name
                root.mkdir()
                (root / "Cargo.toml").write_text(
                    f'[package]\nname = "normalizer-tr"\nversion = "{version}"\n',
                    encoding="utf-8",
                )
                roots[name] = root
            self.assertEqual(checkout_release_type(roots["base"], roots["head"]), MAJOR)
            self.assertEqual(checkout_release_type(roots["head"], roots["head"]), PATCH)


if __name__ == "__main__":
    unittest.main()
