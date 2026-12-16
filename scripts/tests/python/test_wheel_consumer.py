import ast
import sys
import unittest

from scripts.common import PYTHON_CONSUMER, PYTHON_CONSUMER_REPORT, ROOT
from scripts.performance.schema import POLICIES
from scripts.python import wheel_consumer

INSTALLED_PACKAGE = "normalizer_tr"


class WheelConsumerTests(unittest.TestCase):
    """Release tags carry this file; it must run with only the installed wheel."""

    def test_imports_only_the_standard_library_and_the_installed_wheel(self) -> None:
        tree = ast.parse((ROOT / PYTHON_CONSUMER).read_text(encoding="utf-8"))
        modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "relative imports need the repository")
                modules.add((node.module or "").split(".")[0])
        self.assertIn(INSTALLED_PACKAGE, modules)
        self.assertEqual(
            sorted(modules - set(sys.stdlib_module_names) - {INSTALLED_PACKAGE}), []
        )

    def test_policies_and_report_path_match_their_readers(self) -> None:
        self.assertEqual(wheel_consumer.POLICIES, POLICIES)
        self.assertEqual(wheel_consumer.REPORT, PYTHON_CONSUMER_REPORT)
