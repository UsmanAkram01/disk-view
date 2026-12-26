import gzip
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from array import array

from diskview import fastscan, scanner
from diskview.scanner import Cancelled, Scan
from diskview.tree import DIR, LINK, Tree
from tests.util import DiskCase, KB, MB

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
READER = os.path.join(PROJ, "fastscan", "test-only.exe")  # same source as the real one, but opens an image file


def starter(image):
    kept = []

    def start(letter, pipe):
        import _winapi
        p = subprocess.Popen([READER, image, pipe])
        kept.append(p)
        me = _winapi.GetCurrentProcess()
        return _winapi.DuplicateHandle(me, int(p._handle), me, 0, False, 2)
    start.kept = kept
    return start


def read(image, stopped=lambda: False, progress=lambda a, b: None):
    s = starter(image)
    try:
        return fastscan.read("T", stopped, progress, s)
    finally:
        for p in s.kept:
            p.wait(10)


class RealNtfs(unittest.TestCase):
    """The images were made by the ntfs-3g driver; the lists are what that driver reports (tools/make_ntfs_images.py)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="diskview-test-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        for w in ("tricky", "tiny-clusters", "big-clusters"):
            with gzip.open(f"{HERE}/images/{w}.img.gz") as a, open(f"{cls.tmp}/{w}.img", "wb") as b:
                shutil.copyfileobj(a, b, 1 << 22)

    def test_every_item_matches_the_driver_and_the_disk_is_untouched(self):
        for w in ("tricky", "tiny-clusters", "big-clusters"):
            with self.subTest(w):
                image = f"{self.tmp}/{w}.img"
                with open(image, "rb") as f:
                    before = hashlib.file_digest(f, "sha256").digest()
                tree, ids, info = read(image)
                with open(image, "rb") as f:
                    self.assertEqual(hashlib.file_digest(f, "sha256").digest(), before)
                with gzip.open(f"{HERE}/images/{w}.json.gz") as f:
                    truth = {x[0].replace("/", "\\"): x[1:] for x in json.load(f)}
                got = {tree.path(i)[3:]: i for i in range(1, len(tree))}
                self.assertEqual(set(truth) - set(got), set())
                self.assertTrue(all(n.startswith("$") for n in set(got) - set(truth)))
                self.assertEqual((info["torn"], info["orphans"]), (0, 0))
                for path, (is_dir, _, blocks, names, changed, _, tag) in truth.items():
                    i = got[path]
                    link = bool(tag & 0x20000000)
                    self.assertEqual(bool(tree.flags[i] & LINK), link, path)
                    if link:
                        self.assertEqual((tree.size[i], tree.count[i]), (0, 0), path)
                        continue
                    self.assertEqual(tree.is_dir(i), is_dir, path)
                    if not is_dir:
                        # Linux rounds tiny files that live inside the index up to 512 bytes, Windows to 8
                        self.assertEqual(tree.size[i] if tree.size[i] > 4000 else (tree.size[i] + 511) // 512 * 512, blocks, path)
                        self.assertGreaterEqual(tree.stamp[i], changed - 1, path)
                        self.assertEqual(bool(ids[i]), names > 1, path)
                for i in range(1, len(tree)):
                    self.assertLess(tree.parent[i], i)
                    self.assertIn(i, tree.children(tree.parent[i]))

    def test_shared_files_count_once(self):
        tree, ids, _ = read(self.tmp + "/tricky.img")
        links = tree.find("T:\\links")
        self.assertEqual(tree.count[links], 301)
        tree.count_shared_once(ids)
        tree.add_up()
        self.assertEqual(tree.size[links], 49 * 4 * KB)

    def test_half_written_index_entry_is_never_skipped_silently(self):
        image = self.tmp + "/torn.img"
        shutil.copyfile(self.tmp + "/tricky.img", image)
        with open(image, "r+b") as f:
            raw = f.read()
            at = raw.index("f3.bin".encode("utf-16-le"))
            rec = raw.rindex(b"FILE", 0, at)
            f.seek(rec + 510)
            f.write(bytes([raw[rec + 510] ^ 0xFF]))
        with self.assertRaisesRegex(fastscan.NotFast, "busy"):
            read(image)

    def test_damaged_or_foreign_disks_are_refused_not_guessed(self):
        for name, edit in (("empty", lambda b: b"\0" * MB), ("not ntfs", lambda b: b[:3] + b"EXFAT   " + b[11:]),
                           ("cut short", lambda b: b[:300 * KB]), ("no index", lambda b: b[:0x30] + b"\xff\xff\xff\x7f" + b[0x34:])):
            with self.subTest(name):
                image = self.tmp + "/bad.img"
                with open(self.tmp + "/tricky.img", "rb") as f, open(image, "wb") as g:
                    g.write(edit(f.read(60 * MB)))
                with self.assertRaises(fastscan.NotFast):
                    read(image)

    def test_cancel(self):
        self.assertIsNone(read(self.tmp + "/tricky.img", stopped=lambda: True))


class Pipe(unittest.TestCase):
    def test_a_reader_that_dies_early_is_an_error(self):
        whole = b"D" + struct.pack("<i", 4) + b"abcd"
        for raw in (b"", whole, whole[:-1], whole + b"K" + struct.pack("<i", 0), b"D" + struct.pack("<i", -5), b"X" + struct.pack("<i", 0),
                    b"E" + struct.pack("<i", 2) + b"no"):
            with self.subTest(raw), self.assertRaises((fastscan.NotFast, struct.error)):
                u = fastscan.Unpacker("T")
                u.feed(raw)
                u.tree()

    def test_a_reader_that_never_answers_is_given_up(self):
        import _winapi
        def start(letter, pipe):
            p = subprocess.Popen(["cmd", "/c", "exit"])
            me = _winapi.GetCurrentProcess()
            return _winapi.DuplicateHandle(me, int(p._handle), me, 0, False, 2)
        t = time.time()
        with self.assertRaises(fastscan.NotFast):
            fastscan.read("T", lambda: False, lambda a, b: None, start)
        self.assertLess(time.time() - t, 10)

    def test_the_shipped_reader_without_admin_fails_politely(self):
        """Started without the admin prompt, Windows refuses it the drive. (So this never reads one.)"""
        if __import__("ctypes").windll.shell32.IsUserAnAdmin():
            self.skipTest("running as admin")
        with self.assertRaises(fastscan.NotFast) as c:
            fastscan.read("C", lambda: False, lambda a, b: None, lambda l, p: fastscan.ask_windows(l, p, "open"))
        self.assertNotIn("start properly", str(c.exception))

    def test_the_reader_has_no_code_that_writes_or_connects(self):
        with open(os.path.join(PROJ, "fastscan", "FastScan.cs"), encoding="utf-8") as f:
            code = re.sub(r"//.*", "", f.read())
        for word in ("GENERIC_WRITE", "FileAccess.Write", "FileAccess.ReadWrite", "WriteFile", "File.", "Directory.", "Registry", "System.Net",
                     "Socket", "Process.Start", "DeviceIoControl", "Delete"):
            self.assertNotIn(word, code)
        self.assertEqual(re.findall(r"CreateFileW\(path, (\w+)", code), ["GENERIC_READ"])


class InTheApp(DiskCase):
    def setUp(self):
        super().setUp()
        for a in range(30):
            for b in range(4):
                self.put(f"d{a}\\f{b}.bin", 5000 * (b + 1))

    def raw(self, change=lambda t: None):
        """What a fast reader would hand over for this folder."""
        s = Scan("T", self.root)
        s._folder_by_folder(self.root)
        change(s.tree)
        return lambda letter, stopped, progress: (s.tree, s.ids, {"files": 120, "torn": 0, "orphans": 0})

    def test_a_good_fast_scan_is_used(self):
        s = Scan("T", self.root, True, self.raw())
        t = s.run()
        self.assertEqual((t.meta["fast"], t.nfiles[0], s.note), (True, 120, ""))
        self.assertEqual(t.size[0], self.scan().size[0])

    def test_wrong_sizes_or_missing_files_are_caught_and_scanned_again(self):
        def double(t):
            t.size = array("q", [x * 2 for x in t.size])
        def hide(t):
            for i in range(len(t)):
                if t.flags[i] == DIR and i and t.count[i]:
                    t.count[i] -= 2
        right = self.scan().size[0]
        for change in (double, hide):
            with self.subTest(change.__name__):
                s = Scan("T", self.root, True, self.raw(change))
                t = s.run()
                self.assertEqual((t.meta["fast"], t.size[0], t.nfiles[0]), (False, right, 120))
                self.assertIn("didn't match", s.note)

    def test_saying_no_means_the_normal_scan(self):
        def no(*a):
            raise fastscan.NotFast("You said no to the admin prompt.")
        s = Scan("T", self.root, True, no)
        t = s.run()
        self.assertEqual((t.meta["fast"], t.nfiles[0]), (False, 120))
        self.assertIn("said no", s.note)

    def test_cancel_during_the_prompt(self):
        with self.assertRaises(Cancelled):
            s = Scan("T", self.root, True, lambda *a: s.cancel())
            s.run()
