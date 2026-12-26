import os
import shutil
import subprocess
import tempfile
import unittest

from diskview.scanner import Scan
from diskview.winfs import long_path

KB, MB = 1024, 1 << 20


class DiskCase(unittest.TestCase):
    """Works in a throwaway folder on a real NTFS disk; the scanner treats it as drive T:."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="diskview-test-")
        self.root = os.path.join(self.tmp, "root")
        self.data = os.path.join(self.tmp, "data")
        os.mkdir(self.root)
        self.addCleanup(shutil.rmtree, long_path(self.tmp), True)

    def put(self, rel, size, days_old=None):
        p = long_path(os.path.join(self.root, rel))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(os.urandom(size))
        if days_old is not None:
            self.age(p, days_old)
        return p

    def age(self, path, days):
        """Set created AND modified back in time."""
        plain = path.removeprefix("\\\\?\\").replace("'", "''")
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"$i=Get-Item -LiteralPath '{plain}';$d=(Get-Date).AddDays(-{days});"
                        "$i.CreationTime=$d;$i.LastWriteTime=$d"], check=True, capture_output=True)

    def scan(self):
        return Scan("T", self.root).run()

    def size(self, tree, rel):
        i = tree.find("T:\\" + rel)
        self.assertIsNotNone(i, rel + " is missing from the scan")
        return tree.size[i]


def cluster(n, c=4096):
    return (n + c - 1) // c * c
