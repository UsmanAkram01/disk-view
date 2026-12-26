import logging
import os
import pathlib
import random
import time

from diskview import views
from diskview.engine import Engine, Problem
from diskview.knowledge import Knowledge
from diskview.store import Store
from diskview.tree import DIR, Tree
from tests.util import DiskCase, MB
import unittest


logging.getLogger("diskview").addHandler(logging.NullHandler())
logging.getLogger("diskview").propagate = False


def random_tree(seed, folders=60):
    r = random.Random(seed)
    t, todo = Tree("T"), [0]
    while todo and folders:
        d = todo.pop(r.randrange(len(todo)))
        folders -= 1
        n = r.randrange(0, 9)
        kinds = [DIR if r.random() < .4 else 0 for _ in range(n)]
        at = t.add_children(d, [f"n{len(t) + k}{r.choice(['.iso', '.TXT', ''])}" for k in range(n)],
                            [0 if k else r.choice([0, r.randrange(1, 10 ** 9)]) for k in kinds],
                            [0 if k else r.randrange(1, 1000) for k in kinds], kinds)
        todo += [at + k for k in range(n) if kinds[k]]
    t.add_up()
    t.meta = {"used": t.size[0] + 12345, "time": 1, "serial": 1}
    return t


class Arithmetic(unittest.TestCase):
    def test_every_view_adds_up_and_is_the_true_top(self):
        k = Knowledge()
        for seed in range(80):
            t = random_tree(seed)
            for folder in [i for i in range(len(t)) if t.is_dir(i)][:12]:
                files = [i for i in range(len(t)) if not t.is_dir(i) and t.inside(i, folder)]
                self.assertEqual(t.size[folder], sum(t.size[i] for i in files))
                self.assertEqual(t.nfiles[folder], len(files))
                for n in (1, 3, 200):
                    v = views.build(t, k, folder, "items", n)
                    self.assertEqual(sum(i["size"] for i in v["items"]) + (v["rest"] or {"size": 0})["size"], t.size[folder])
                    want = sorted((t.size[c] for c in t.children(folder) if t.size[c]), reverse=True)[:n]
                    self.assertEqual([i["size"] for i in v["items"]], want)
                    v = views.build(t, k, folder, "files", n)
                    self.assertEqual([i["size"] for i in v["items"]], sorted((t.size[i] for i in files if t.size[i]), reverse=True)[:n])
                    self.assertEqual(sum(i["size"] for i in v["items"]) + (v["rest"] or {"size": 0})["size"], t.size[folder])
                old = t.old_sizes(500)
                self.assertEqual(old[folder], sum(t.size[i] for i in files if t.stamp[i] < 500))

    def test_unseen_space_is_shown_only_at_the_drive(self):
        t = random_tree(3)
        self.assertEqual(views.build(t, Knowledge(), 0, "items", 5)["gap"], 12345)
        t.meta["used"] = 0
        self.assertEqual(views.build(t, Knowledge(), 0, "items", 5)["gap"], 0)

    def test_search(self):
        t = random_tree(5)
        want = [i for i in range(1, len(t)) if ".txt" in t.names[i].lower()]
        hits, count = t.search(".tXt", 4)
        self.assertEqual(count, len(want))
        self.assertEqual([t.size[i] for i in hits], sorted((t.size[i] for i in want), reverse=True)[:4])


class Answers(DiskCase):
    def engine(self, places=None):
        e = Engine(Store(self.data), {"T": self.root})
        e.know = Knowledge(places or {"{win}": "T:\\Windows", "{sys}": "T:", "{home}": "T:\\me", "{local}": "T:\\me\\Local",
                                      "{roam}": "T:\\me\\Roaming", "{pd}": "T:\\ProgramData"})
        return e

    def rescan(self, e):
        e.start("T")
        e.wait()
        self.assertIsNone(e.error)

    def view(self, e, mode="items", path="T:\\", **k):
        return e.view({"drive": "T", "gen": -1, "id": 0, "path": path, "mode": mode} | k)

    def test_old_needs_both_dates_to_be_old(self):
        self.put("old.bin", MB, days_old=300)
        fresh = self.put("unpacked-yesterday.bin", MB)
        os.utime(fresh, (1, 1))  # looks ancient, but arrived on this disk just now
        e = self.engine()
        self.rescan(e)
        self.assertEqual([i["name"] for i in self.view(e, "old")["items"]], ["old.bin"])

    def test_clearable_counts_only_old_temp_files_and_never_twice(self):
        self.put("me\\Local\\Temp\\old.tmp", 2 * MB, days_old=20)
        self.put("me\\Local\\Temp\\new.tmp", 5 * MB)
        self.put("me\\Local\\pip\\cache\\p.whl", 3 * MB)
        self.put("me\\Local\\Microsoft\\Edge\\User Data\\Default\\Cache\\c", MB)
        self.put("me\\Local\\Microsoft\\Edge\\User Data\\Default\\Login Data", 9 * MB)
        self.put("me\\Documents\\thesis.docx", 50 * MB)
        e = self.engine()
        self.rescan(e)
        v = self.view(e, "clear")
        self.assertEqual([(i["name"], i["size"]) for i in v["items"]],
                         [("pip cache", 3 * MB), ("Old temp files", 2 * MB), ("Edge cache", MB)])
        self.assertTrue(all(i["why"] and i["how"] for i in v["items"]))
        self.assertEqual(self.view(e, "clear", "T:\\me\\Documents")["items"], [])

    def test_what_grew(self):
        self.put("app\\log", 10 * MB)
        self.put("same\\x", 30 * MB)
        self.put("gone\\x", 20 * MB)
        e = self.engine()
        self.rescan(e)
        with self.assertRaises(Problem) as c:
            self.view(e, "grew")
        self.assertEqual(c.exception.code, 409)
        time.sleep(1.1)
        self.put("app\\log", 25 * MB)
        self.put("new\\x", 8 * MB)
        os.remove(self.root + "\\gone\\x")
        self.rescan(e)
        v = self.view(e, "grew")
        self.assertEqual([(i["name"], i["size"]) for i in v["items"]], [("app", 15 * MB), ("new", 8 * MB)])
        self.assertEqual(v["extra"]["net"], 3 * MB)

    def test_scan_survives_restart_and_bad_files(self):
        self.put("a\\bad\ud800.bin", MB)
        e = self.engine()
        self.rescan(e)
        again = self.engine()
        self.assertEqual(self.view(again)["folder"]["size"], MB)
        p = os.path.join(self.data, "T.scan.gz")
        whole = pathlib.Path(p).read_bytes()
        for bad in (whole[:len(whole) // 2], b"", b"junk", whole[:40] + b"\0\0\0\0" + whole[44:]):
            with open(p, "wb") as f:
                f.write(bad)
            self.assertIsNone(Store(self.data).load("T"))
            self.assertTrue(os.path.exists(p + ".damaged"))

    def test_another_disk_with_the_same_letter_is_not_mixed_up(self):
        e = self.engine()
        self.rescan(e)
        e.trees["T"].meta["serial"] ^= 1
        with self.assertRaises(Problem):
            self.view(e)

    def test_failed_or_cancelled_scan_keeps_the_last_one(self):
        self.put("a\\x", MB)
        e = self.engine()
        self.rescan(e)
        before = pathlib.Path(self.data, "T.scan.gz").read_bytes()
        from diskview import engine as mod
        real = mod.Scan.run
        for boom in (mod.Cancelled(), mod.DriveGone("gone"), RuntimeError("x")):
            def run(self, boom=boom):
                raise boom
            mod.Scan.run = run
            try:
                e.start("T")
                e.wait()
            finally:
                mod.Scan.run = real
            self.assertIsNone(e.scan)
            self.assertEqual(bool(e.error), not isinstance(boom, mod.Cancelled))
            self.assertEqual(self.view(e)["folder"]["size"], MB)
        self.assertEqual(pathlib.Path(self.data, "T.scan.gz").read_bytes(), before)

    def test_full_disk_while_saving_warns_and_keeps_the_result(self):
        self.put("a\\x", MB)
        e = self.engine()
        def full(tree):
            raise OSError(28, "No space left on device")
        e.store.save = full
        self.rescan(e)
        self.assertIn("couldn't be saved", e.warning["T"])
        self.assertEqual(self.view(e)["folder"]["size"], MB)

    def test_page_showing_an_older_scan_goes_by_path(self):
        self.put("keep\\deep\\x", MB)
        e = self.engine()
        self.rescan(e)
        v = self.view(e, path="T:\\keep\\deep")
        os.rename(self.root + "\\keep\\deep", self.root + "\\keep\\renamed")
        self.rescan(e)
        v = e.view({"drive": "T", "gen": v["gen"], "id": v["folder"]["id"], "path": v["folder"]["path"]})
        self.assertEqual(v["folder"]["name"], "keep")

    def test_show_in_explorer_only_for_things_that_exist(self):
        self.put("a, b & c\\x y.bin", MB)
        e, seen = self.engine(), []
        e.explorer = lambda path, inside=False: seen.append((path, inside))
        self.rescan(e)
        i = e.trees["T"].find("T:\\a, b & c\\x y.bin")
        e.reveal({"drive": "T", "gen": e.gen["T"], "id": i})
        folder, file = self.root + "\\a, b & c", self.root + "\\a, b & c\\x y.bin"
        self.assertEqual(seen, [(file, False)])
        # "inside" opens the folder itself. A file must never be opened like that: Explorer would start it.
        e.reveal({"drive": "T", "gen": e.gen["T"], "id": i, "inside": True})
        e.reveal({"drive": "T", "gen": e.gen["T"], "id": e.trees["T"].find("T:\\a, b & c"), "inside": True})
        self.assertEqual(seen[1:], [(file, False), (folder, True)])
        os.remove(file)
        with self.assertRaises(Problem):
            e.reveal({"drive": "T", "gen": e.gen["T"], "id": i})

    def test_history_is_thinned(self):
        s = Store(self.data)
        day = int(time.time()) - 86400 * 50
        for d in range(50):
            for k in range(3):
                open(os.path.join(self.data, "history", f"T-{day + d * 86400 + k * 60}.json.gz"), "wb").close()
        s._tidy("T")
        kept = s.history("T")
        self.assertLessEqual(len(kept), 36)
        self.assertGreaterEqual(len({time.strftime("%j", time.localtime(t)) for t in kept}), 30)
