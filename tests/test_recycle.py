import json
import os
import pathlib
import unittest

from diskview import recycle, settings
from diskview.engine import Engine, Problem
from diskview.knowledge import Knowledge
from diskview.store import Store
from tests.util import DiskCase, MB

PLACES = {"{win}": r"C:\Windows", "{sys}": "C:", "{home}": r"C:\Users\Sam", "{pd}": r"C:\ProgramData",
          "{local}": r"C:\Users\Sam\AppData\Local", "{roam}": r"C:\Users\Sam\AppData\Roaming"}


class Blocked(unittest.TestCase):
    def test_what_may_never_be_moved(self):
        k = Knowledge(PLACES)
        for p in ("C:\\", r"C:\Windows", r"c:\WINDOWS\System32\x.dll", r"C:\Windows\Installer\a.msi", r"C:\Program Files\App\a.exe",
                  r"C:\Program Files (x86)", r"C:\ProgramData\x", r"C:\pagefile.sys", r"C:\hiberfil.sys", r"C:\Users", r"C:\Users\Sam",
                  r"C:\Users\Sam\AppData", r"C:\Users\Sam\AppData\Local", r"C:\Users\Sam\AppData\Roaming", r"C:\Users\Sam\AppData\Local\Temp", r"C:\Users\Other",
                  r"C:\Users\Sam\AppData\Local\ToolDeck", r"C:\Users\Sam\AppData\Local\ToolDeck\DiskView\C.scan.gz",
                  r"D:\$RECYCLE.BIN\S-1\x", r"D:\System Volume Information", r"C:\Users\Sam\Documents", r"C:\Users\Sam\Desktop", r"D:\EFI", r"C:\Users\Sam\.ssh", r"C:\Users\Sam\Videos\name.", r"C:\Users\Sam\dir \x",
                  "C:\\Users\\Sam\\" + "x" * 250, os.path.dirname(recycle.__file__), os.path.dirname(os.path.dirname(recycle.__file__))):
            self.assertTrue(recycle.blocked(p, k), p)
        for p in (r"C:\Users\Sam\Videos\a.mp4", r"C:\Users\Sam\AppData\Local\Temp\x", r"D:\Games\Old", r"C:\WindowsBackup\x", r"C:\Program Files Old\x"):
            self.assertEqual(recycle.blocked(p, k), "", p)


class Moving(DiskCase):
    def setUp(self):
        super().setUp()
        self.put("big\\a.bin", 3 * MB)
        self.put("big\\sub\\b.bin", 2 * MB)
        self.put("keep.bin", MB)
        self.moved = []
        self.e = self.engine()
        self.e.start("T")
        self.e.wait()
        self.addCleanup(setattr, recycle, "allowed", False)

    def engine(self):
        e = Engine(Store(self.data), {"T": self.root})
        def mover(path):
            os.rename(path, os.path.join(self.tmp, f"bin{len(self.moved)}"))
            self.moved.append(path)
        e.mover = mover
        return e

    def ask(self, rel, **k):
        t = self.e.trees["T"]
        i = t.find("T:\\" + rel)
        return self.e.recycle({"drive": "T", "gen": self.e.gen["T"], "id": i, "path": t.path(i)} | k)

    def refused(self, rel, code, **k):
        with self.assertRaises(Problem) as c:
            self.ask(rel, **k)
        self.assertEqual(c.exception.code, code, c.exception)
        self.assertEqual(self.moved, [])

    def test_off_by_default_and_when_the_settings_file_is_junk(self):
        self.refused("big", 403)
        with self.assertRaises(PermissionError):
            recycle.move(self.root + "\\keep.bin")
        self.assertTrue(os.path.exists(self.root + "\\keep.bin"))
        for junk in ("", "[]", "{", '{"recycle": "yes"}', '{"recycle": 1}', "null"):
            pathlib.Path(self.data, "settings.json").write_text(junk)
            self.assertEqual(self.engine().settings, settings.DEFAULTS, junk)

    def test_the_switch_is_remembered_and_off_means_off(self):
        self.e.set_settings({"recycle": True})
        self.assertTrue(self.engine().settings["recycle"] and recycle.allowed)
        self.e.set_settings({"recycle": False})
        self.assertFalse(self.engine().settings["recycle"] or recycle.allowed)
        self.refused("big", 403)
        with self.assertRaises(Problem):
            self.e.set_settings({"recycle": "true"})

    def test_totals_and_search_follow_a_move_even_after_a_restart(self):
        self.e.set_settings({"recycle": True})
        gap = self.e.view({"drive": "T", "gen": self.e.gen["T"], "id": 0})["gap"]
        self.ask("big")
        self.assertEqual(self.moved, [self.root + "\\big"])
        for e in (self.e, self.engine()):
            v = e.view({"drive": "T", "gen": e.gen.get("T", 1), "id": 0})
            self.assertEqual((v["folder"]["size"], v["folder"]["files"], [i["name"] for i in v["items"]], v["rest"], v["gap"]),
                             (MB, 1, ["keep.bin"], None, gap))
            self.assertEqual(e.view({"drive": "T", "gen": e.gen["T"], "id": 0, "mode": "search", "text": "b.bin"})["count"], 0)
        self.assertEqual(len(self.e.store.history("T")), 1)

    def test_only_exactly_what_was_confirmed(self):
        self.e.set_settings({"recycle": True})
        self.refused("big", 409, path="T:\\keep.bin")
        self.refused("big", 409, path=None)
        self.refused("big", 409, gen=99, path="T:\\gone\\x")
        self.put("keep.bin", 2 * MB)
        os.utime(self.root + "\\keep.bin", (2e9, 2e9))
        self.refused("keep.bin", 409)
        os.remove(self.root + "\\keep.bin")
        self.refused("keep.bin", 410)

    def test_never_deletes_for_good(self):
        self.e.set_settings({"recycle": True})
        real = recycle.bin_problem
        recycle.bin_problem = lambda path, size: "would be deleted for good"
        try:
            self.refused("big", 403)
        finally:
            recycle.bin_problem = real
        self.assertIn("bigger than", real(self.root + "\\big", 1 << 60))
        self.assertEqual(real(self.root + "\\big", 5 * MB), "")

    def test_system_items_and_other_windows_installations(self):
        self.put("Backup\\OldWin\\System32\\ntoskrnl.exe", 100)
        self.put("Backup\\OldWin\\Fonts\\a.ttf", 100)
        self.put("Backup\\photos\\a.jpg", 100)
        self.put("marked.bin", 100)
        winattr = __import__("ctypes").windll.kernel32.SetFileAttributesW
        winattr(self.root + "\\marked.bin", 0x4)
        self.e.start("T")
        self.e.wait()
        self.e.set_settings({"recycle": True})
        for rel in ("Backup", "Backup\\OldWin", "Backup\\OldWin\\Fonts", "Backup\\OldWin\\Fonts\\a.ttf", "marked.bin"):
            self.refused(rel, 403)
        self.ask("Backup\\photos")
        self.assertEqual(len(self.moved), 1)

    def test_when_windows_refuses_nothing_changes_in_the_view(self):
        self.e.set_settings({"recycle": True})
        def busy(path):
            raise recycle.Refused("Windows couldn't move it.")
        self.e.mover = busy
        before = self.e.trees["T"].size[0]
        self.refused("big", 409)
        self.assertEqual(self.e.trees["T"].size[0], before)
