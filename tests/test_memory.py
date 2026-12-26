"""File names are kept as one block instead of one Python object each. Nothing may look different because of it."""
import gzip
import os
import sys
import tempfile
import tracemalloc
import unittest

from diskview import desktop
from diskview.store import Store
from diskview.tree import DIR, Tree

ODD = ["plain.txt", "", "Ünï çödé.dat", "日本語.txt", "🚀 rocket.zip", "half\ud83d.bin", "İstanbul.TXT", "a" * 255]


def tree(names):
    t = Tree("T")
    t.add_children(0, names, [5] * len(names), [1] * len(names), [0] * len(names))
    t.add_up()
    t.meta = {"time": 1000, "serial": 1}
    return t


class Names(unittest.TestCase):
    def test_reads_the_same_as_the_list(self):
        names = ODD * 9000  # several blocks long
        t = tree(names)
        before = list(t.names)
        found = t.search(".txt", 20)
        t.pack()
        self.assertNotIsInstance(t.names, list)
        self.assertEqual(len(t.names), len(before))
        self.assertEqual(list(t.names), before)
        self.assertEqual([t.names[i] for i in range(len(before))], before)
        self.assertEqual(t.search(".txt", 20), found)
        self.assertEqual(t.path(4), "T:\\日本語.txt")
        for bad in (len(before), -1):
            with self.assertRaises(IndexError):
                t.names[bad]

    def test_an_item_that_left_stays_gone_after_saving(self):
        t = tree(ODD)
        t.pack()
        t.forget(1)
        want = ["T:", ""] + ODD[1:]
        self.assertEqual(list(t.names), want)
        self.assertEqual(t.names[1], "")
        self.assertEqual(t.search("plain", 5), ([], 0))
        with tempfile.TemporaryDirectory() as d:
            Store(d).save(t, snapshot=False)
            self.assertEqual(list(Store(d).load("T").names), want)
        self.assertEqual(list(t.names), want)

    def test_the_saved_file_is_the_same_as_before(self):
        t = tree(ODD)
        with tempfile.TemporaryDirectory() as d:
            Store(d).save(t, snapshot=False)
            with gzip.open(os.path.join(d, "T.scan.gz")) as f:
                raw = f.read()
        self.assertIn("\0".join(["T:"] + ODD).encode("utf-8", "surrogatepass"), raw)

    def test_a_loaded_scan_is_small(self):
        n = 100_000
        t = tree([f"some-ordinary-file-{i:07}.dll" for i in range(n)])
        with tempfile.TemporaryDirectory() as d:
            Store(d).save(t, snapshot=False)
            del t
            tracemalloc.start()
            try:
                t = Store(d).load("T")
                per = tracemalloc.get_traced_memory()[0] / n
            finally:
                tracemalloc.stop()
        self.assertEqual(len(t), n + 1)
        self.assertLess(per, 80)  # 33 bytes of numbers + the name itself; a list of strings needs about 120


class Minimised(unittest.TestCase):
    def test_trouble_with_the_engine_is_not_the_users_problem(self):
        class Window:
            native = None  # already closed
        desktop.save_memory(Window())


if __name__ == "__main__":
    unittest.main()
