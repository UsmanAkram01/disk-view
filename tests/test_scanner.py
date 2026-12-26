import getpass
import multiprocessing
import os
import subprocess
import threading
import time

from diskview import scanner, winfs
from diskview.scanner import Cancelled, DriveGone, Scan
from diskview.tree import LINK, SHARED, UNREAD
from tests.util import DiskCase, KB, MB, cluster


class Sizes(DiskCase):
    def test_every_total_matches_a_separate_walk(self):
        for a in range(6):
            for b in range(5):
                for c in range(4):
                    self.put(f"a{a}\\b{b}\\f{c}.bin", 5000 * (a + 1) + 7001 * b + 911 * c)
        t = self.scan()
        for folder, _, _ in os.walk(self.root):
            want = files = 0
            for d, _, names in os.walk(folder):
                for n in names:
                    want += cluster(os.path.getsize(os.path.join(d, n)))
                    files += 1
            i = t.find("T:" + folder[len(self.root):])
            self.assertEqual((t.size[i], t.nfiles[i]), (want, files), folder)

    def test_more_entries_than_one_listing_buffer_holds(self):
        for k in range(3000):
            self.put(f"many\\file-with-a-fairly-long-name-{k:05}.txt", 0)
        t = self.scan()
        self.assertEqual(t.nfiles[0], 3000)
        self.assertEqual(len(set(t.names)), 3002)

    def test_hard_link_counts_once(self):
        a = self.put("one\\x.bin", 3 * MB)
        os.mkdir(self.root + "\\two-longer")
        os.link(a, self.root + "\\two-longer\\x.bin")
        t = self.scan()
        self.assertEqual(t.size[0], 3 * MB)
        self.assertEqual(self.size(t, "one"), 3 * MB)
        self.assertEqual(self.size(t, "two-longer"), 0)
        self.assertTrue(t.flags[t.find("T:\\two-longer\\x.bin")] & SHARED)

    def test_link_whose_folder_listing_is_out_of_date(self):
        """The bug seen on Edge's .pak files: a second name keeps saying the size the file had when it was linked."""
        a = self.put("z\\x.bin", 10)
        os.mkdir(self.root + "\\a")
        os.link(a, self.root + "\\a\\x.bin")
        with open(a, "wb") as f:
            f.write(os.urandom(2 * MB))
        self.assertGreaterEqual(self.scan().size[0], 2 * MB)

    def test_listing_that_says_nothing_on_disk_is_not_believed(self):
        """Windows does this for some hard-linked files. The file itself knows better."""
        self.put("d\\ka.pak", 500 * KB)
        self.put("d\\empty.txt", 0)
        real = scanner.list_folder
        def stale(path, buf):
            return [(n, a, l, 0, *rest) for n, a, l, _, *rest in real(path, buf)]
        scanner.list_folder = stale
        try:
            self.assertEqual(self.scan().size[0], cluster(500 * KB))
        finally:
            scanner.list_folder = real

    def test_shared_with_winsxs_is_counted_outside_it(self):
        a = self.put("Windows\\WinSxS\\p\\x.dll", MB)
        os.makedirs(self.root + "\\Windows\\System32\\very\\deep\\folder\\indeed")
        os.link(a, self.root + "\\Windows\\System32\\very\\deep\\folder\\indeed\\x.dll")
        t = self.scan()
        self.assertEqual((self.size(t, "Windows\\WinSxS"), self.size(t, "Windows\\System32")), (0, MB))

    def test_sparse_file_counts_real_space(self):
        p = self.root + "\\disk.vhdx"
        open(p, "wb").close()
        subprocess.run(["fsutil", "sparse", "setflag", p], check=True, capture_output=True)
        with open(p, "r+b") as f:
            f.seek(500 * MB)
            f.write(b"x")
        self.assertLess(self.scan().size[0], MB)

    def test_compressed_file_counts_real_space(self):
        p = self.root + "\\log.txt"
        with open(p, "wb") as f:
            f.write(b"a" * 8 * MB)
        subprocess.run(["compact", "/c", p], check=True, capture_output=True)
        got = self.scan().size[0]
        self.assertEqual(got, winfs.allocated(p))
        self.assertLess(got, 4 * MB)


class Awkward(DiskCase):
    def test_junction_is_not_followed(self):
        self.put("real\\x.bin", MB)
        subprocess.run(["cmd", "/c", "mklink", "/J", self.root + "\\loop", self.root], check=True, capture_output=True)
        t = self.scan()
        self.assertEqual(t.size[0], MB)
        self.assertTrue(t.flags[t.find("T:\\loop")] & LINK)

    def test_folder_we_may_not_open_is_reported(self):
        self.put("locked\\x.bin", MB)
        self.put("open\\y.bin", MB)
        p, who = self.root + "\\locked", getpass.getuser()
        subprocess.run(["icacls", p, "/deny", f"{who}:(RD)"], check=True, capture_output=True)
        try:
            t = self.scan()
        finally:
            subprocess.run(["icacls", p, "/remove:d", who], check=True, capture_output=True)
        self.assertEqual([t.path(i) for i, _ in t.unread], ["T:\\locked"])
        self.assertTrue(t.flags[t.unread[0][0]] & UNREAD)
        self.assertEqual(t.size[0], MB)

    def test_long_paths_and_odd_names(self):
        deep = "\\".join(["folder-" + "x" * 40] * 9)
        self.put(deep + "\\end.bin", 5000)
        self.put("اردو \U0001f600\\n.bin", 5000)
        self.put("trailing dot.\\n.bin", 5000)
        self.put("bad\ud800name.bin", 5000)
        t = self.scan()
        self.assertEqual((t.size[0], t.nfiles[0], t.unread), (4 * 8 * KB, 4, []))
        self.assertGreater(len(t.path(t.find("T:\\" + deep + "\\end.bin"))), 400)

    def test_empty_drive(self):
        t = self.scan()
        self.assertEqual((len(t), t.size[0]), (1, 0))

    def test_files_vanishing_during_the_scan_are_not_errors(self):
        for k in range(300):
            self.put(f"d{k}\\x", 1)
        def wipe():
            for k in range(299, -1, -1):
                try:
                    os.remove(self.root + f"\\d{k}\\x")
                    os.rmdir(self.root + f"\\d{k}")
                except OSError:
                    pass
        w = threading.Thread(target=wipe)
        w.start()
        t = self.scan()
        w.join()
        self.assertEqual([u for u in t.unread if "denied" not in u[1].lower()], [])  # "delete pending" shows as denied

    def test_missing_root_and_cancel(self):
        with self.assertRaises(DriveGone):
            Scan("T", self.root + "\\nope").run()
        s = Scan("T", self.root)
        s.cancel()
        with self.assertRaises(Cancelled):
            s.run()

    def swap(self, name, new):
        old = getattr(scanner, name)
        setattr(scanner, name, new)
        self.addCleanup(setattr, scanner, name, old)
        return old

    def test_drive_pulled_out_midway_ends_the_scan(self):
        for k in range(40):
            self.put(f"d{k}\\x", 1)
        def flaky(path, buf):
            if path.endswith("d7"):
                raise winfs.error(1167, path)
            return real(path, buf)
        real = self.swap("list_folder", flaky)
        with self.assertRaises(DriveGone):
            self.scan()

    def test_a_bug_in_the_scanner_is_never_swallowed(self):
        self.swap("list_folder", lambda p, b: 1 / 0)
        with self.assertRaises(ZeroDivisionError):
            self.scan()

    def test_plain_listing_for_other_file_systems_agrees(self):
        self.put("a\\x.bin", 10000)
        self.put("a\\b\\y.bin", 70000)
        def unsupported(*a):
            raise winfs.error(50, "")
        real, winfs.list_dir = winfs.list_dir, unsupported
        try:
            t = self.scan()
        finally:
            winfs.list_dir = real
        self.assertEqual((t.size[0], t.nfiles[0]), (cluster(10000) + cluster(70000), 2))

    def test_never_asks_for_the_right_to_read_a_file(self):
        self.put("d\\big.bin", 65 * MB)
        self.put("d\\small.bin", 10)
        real, seen, opened = winfs.k32.CreateFileW, [], []
        class Spy:
            def __getattr__(self, n):
                return getattr(real_k32, n)
            def CreateFileW(self, path, access, share, sec, how, *a):
                seen.append((os.path.isdir(path), access))
                opened.append(how)
                return real(path, access, share, sec, how, *a)
        real_k32, winfs.k32 = winfs.k32, Spy()
        try:
            self.scan()
        finally:
            winfs.k32 = real_k32
        self.assertIn((False, 0x80), seen)  # 0x80 = attributes only
        self.assertEqual({a for d, a in seen if not d}, {0x80})
        self.assertEqual({a for d, a in seen if d}, {0x1})
        self.assertEqual(set(opened), {3})  # only ever opens what already exists


class SelfCheck(DiskCase):
    def test_reports_a_match_and_catches_a_wrong_size(self):
        for k in range(60):
            self.put(f"d\\f{k}", 5000 + k * 100)
        c = self.scan().meta["check"]
        self.assertGreater(c["asked"], 50)
        self.assertEqual((c["wrong"], c["ours"]), (0, c["windows"]))
        real = scanner.list_folder
        def lying(path, buf):
            return [(n, a, l, al * 2, *rest) for n, a, l, al, *rest in real(path, buf)]
        scanner.list_folder = lying
        try:
            c = self.scan().meta["check"]
        finally:
            scanner.list_folder = real
        self.assertEqual(c["wrong"], c["asked"])


class Shared(DiskCase):
    """The same folder read by helper processes must give the same answer as reading it alone."""

    def setUp(self):
        super().setUp()
        for a in range(8):
            for b in range(6):
                for c in range(3):
                    self.put(f"a{a}\\b{b}\\c{c}\\f.bin", 3000 * (a + b + c) + 1)
        os.link(self.root + "\\a1\\b1\\c1\\f.bin", self.root + "\\a7\\b5\\again.bin")
        self.was = scanner.ALONE, scanner.BUDGET
        self.addCleanup(lambda: setattr(scanner, "ALONE", self.was[0]) or setattr(scanner, "BUDGET", self.was[1]))

    def flat(self, t):
        return sorted((t.path(i), t.size[i], t.stamp[i], t.nfiles[i], t.flags[i], t.count[i]) for i in range(len(t)))

    def test_same_answer(self):
        alone = self.flat(self.scan())
        scanner.ALONE, scanner.BUDGET = 5, 7
        t = self.scan()
        self.assertEqual(self.flat(t), alone)
        for i in range(1, len(t)):
            self.assertLess(t.parent[i], i)
            self.assertIn(i, t.children(t.parent[i]))

    def test_cancel_while_helpers_run(self):
        scanner.ALONE, scanner.BUDGET = 5, 1
        s = Scan("T", self.root)
        add = s._add
        def stop_after_first(part, owners):
            out = add(part, owners)
            if owners != [0]:
                s.cancel()
            return out
        s._add = stop_after_first
        start = time.time()
        with self.assertRaises(Cancelled):
            s.run()
        self.assertLess(time.time() - start, 10)
        self.assertEqual(multiprocessing.active_children(), [])

    def test_crashed_helper_is_an_error_not_a_short_total(self):
        scanner.ALONE, scanner.BUDGET = 5, 1
        s = Scan("T", self.root)
        add = s._add
        def kill(part, owners):
            out = add(part, owners)
            for p in multiprocessing.active_children():
                p.kill()
            return out
        s._add = kill
        with self.assertRaises(RuntimeError):
            s.run()
