"""The build must stop when something is bundled without a licence notice."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import make_notices  # noqa: E402


class Notices(unittest.TestCase):
    def test_known_modules_pass(self):
        self.assertEqual(make_notices.uncovered({"json", "webview.dom", "diskview.engine", "clr", "setuptools._vendor.tomli"}), [])

    def test_unknown_modules_are_named(self):
        self.assertEqual(make_notices.uncovered({"json", "newlib.core", "setuptools._vendor.newpart.x"}),
                         ["newlib", "setuptools._vendor.newpart"])


if __name__ == "__main__":
    unittest.main()
