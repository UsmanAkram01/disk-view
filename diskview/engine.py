"""Holds the scans in memory, runs one scan at a time and answers the page's questions."""
import logging
import os
import shutil
import subprocess
import threading
import time

from . import recycle, settings, views, winfs
from .knowledge import Knowledge
from .scanner import Cancelled, DriveGone, Scan

log = logging.getLogger("diskview")


class Problem(Exception):
    def __init__(self, text, code=400):
        super().__init__(text)
        self.code = code


class Engine:
    def __init__(self, store, roots=None):
        self.store, self.know = store, Knowledge()
        self.roots = roots  # tests: {letter: folder scanned as if it were that drive}
        self.trees, self.gen = {}, {}
        self.lock = threading.RLock()
        self.scan, self.error, self.warning, self._thread = None, None, {}, None
        self._snap = (None, None)
        self._loaded = set()
        self.settings = store.settings()
        recycle.allowed = self.settings["recycle"]

    # -- drives -------------------------------------------------------------------------------------------------------
    def letters(self):
        return sorted(self.roots) if self.roots else winfs.drives()

    def _root(self, letter):
        return self.roots[letter] if self.roots else letter + ":\\"

    def tree(self, letter):
        """The current scan of a drive, loaded from disk the first time. None if there is none for this very disk."""
        with self.lock:
            if letter not in self._loaded:
                self._loaded.add(letter)
                t = self.store.load(letter)
                if t:
                    self.trees[letter], self.gen[letter] = t, 1
            t = self.trees.get(letter)
        if t:
            vol = winfs.volume(os.path.splitdrive(self._root(letter))[0] + "\\")
            if vol and vol[2] != t.meta["serial"]:
                return None  # another disk now uses this letter
        return t

    def state(self):
        drives = []
        for L in self.letters():
            root = self._root(L)
            try:
                u = shutil.disk_usage(root)
            except OSError:
                continue
            t = self.tree(L)
            vol = winfs.volume(os.path.splitdrive(root)[0] + "\\")
            drives.append({"letter": L, "label": vol[0] if vol else "", "total": u.total, "free": u.free,
                           "scan": {"time": t.meta["time"], "gen": self.gen[L], "unread": len(t.unread), "seconds": t.meta["seconds"],
                                    "check": t.meta["check"],
                                    "history": self.store.history(L, bool(t.meta.get("fast"))),
                                    "fast": bool(t.meta.get("fast"))} if t else None})
        s = self.scan
        run = {"letter": s.letter, "files": s.files, "bytes": s.bytes, "used": s.used, "where": s.where,
               "phase": s.phase, "fast": s.fast} if s else None
        return {"drives": drives, "running": run, "error": self.error, "warning": self.warning, "settings": self.settings}

    # -- scanning -----------------------------------------------------------------------------------------------------
    def start(self, letter):
        with self.lock:
            if self.scan:
                raise Problem(f"Already scanning {self.scan.letter}:", 409)
            if letter not in self.letters():
                raise Problem(f"Drive {letter}: isn't ready.", 404)
            self.error = None
            self.warning.pop(letter, None)
            self.scan = Scan(letter, self.roots[letter] if self.roots else None, self.settings["fast"] and not self.roots)
            self._thread = threading.Thread(target=self._run, args=(self.scan,), daemon=True)
            self._thread.start()

    def _run(self, scan):
        try:
            tree = scan.run()
            tree.pack()
            scan.phase = "saving"
            if scan.note:
                self.warning[scan.letter] = scan.note
            with self.lock:
                self._loaded.add(scan.letter)
                self.trees[scan.letter] = tree
                self.gen[scan.letter] = self.gen.get(scan.letter, 0) + 1
            try:
                self.store.save(tree)
            except OSError as e:
                log.exception("saving failed")
                self.warning[scan.letter] = f"This scan couldn't be saved ({e.strerror}), so it will be gone when you close the app."
        except Cancelled:
            pass
        except DriveGone as e:
            self.error = str(e)
        except Exception as e:  # noqa: BLE001
            log.exception("scan failed")
            self.error = f"The scan failed: {e}. Nothing was changed; your last scan is still here."
        finally:
            self.scan = None

    def cancel(self):
        if self.scan:
            self.scan.cancel()

    def wait(self, seconds=60):
        t = self._thread
        if t:
            t.join(seconds)

    # -- questions ----------------------------------------------------------------------------------------------------
    def _need(self, letter):
        t = self.tree(letter) if isinstance(letter, str) else None
        if not t:
            raise Problem("This drive hasn't been scanned yet.", 404)
        return t

    def _entry(self, t, letter, body):
        i = body.get("id", 0)
        if type(i) is not int or not 0 <= i < len(t):
            raise Problem("No such item.", 404)
        if body.get("gen") != self.gen[letter]:  # the page still shows an older scan: go by path instead
            path = body.get("path")
            return t.find(path, nearest=True) if isinstance(path, str) else 0
        return i

    def view(self, body):
        L, mode, n = body.get("drive"), body.get("mode", "items"), body.get("n", 8)
        if mode not in views.MODES or type(n) is not int or not 1 <= n <= 200:
            raise Problem("Bad request.")
        t = self._need(L)
        folder, before, since = self._entry(t, L, body), None, None
        text = body.get("text", "")
        if mode == "search" and (not isinstance(text, str) or not text.strip() or len(text) > 300):
            raise Problem("Type something to search for.")
        if mode == "grew":
            older = [h for h in self.store.history(L, bool(t.meta.get("fast"))) if h < int(t.meta["time"])]
            since = body.get("since") if body.get("since") in older else None
            for when in [since] if since else older:
                if self._snap[0] != (L, when):
                    self._snap = ((L, when), self.store.snapshot(L, when, t.meta["serial"], bool(t.meta.get("fast"))))
                if self._snap[1] is not None:
                    before, since = self._snap[1], when
                    break
            if before is None:
                raise Problem("There is no earlier scan to compare with yet. Rescan another day to see what grew.", 409)
        out = views.build(t, self.know, folder, mode, n, before, text.strip() if mode == "search" else "")
        out.update(gen=self.gen[L], drive=L, since=since, scanned=t.meta["time"])
        return out

    def unread(self, letter):
        t = self._need(letter)
        return {"items": [{"path": t.path(i), "why": why} for i, why in t.unread]}

    def _path(self, body):
        L = body.get("drive")
        t = self._need(L)
        if body.get("gen") != self.gen[L]:
            raise Problem("The drive was rescanned. Try again.", 409)
        path = t.path(self._entry(t, L, body))
        if self.roots:
            path = self._root(L) + path[2:]
        return path

    def copy_path(self, body):
        if not winfs.copy_text(self._path(body)):
            raise Problem("Another app is using the clipboard. Try again.", 409)
        return {"ok": True}

    def set_settings(self, body):
        try:
            fine = all(settings.ok(k, v) for k, v in body.items())
        except TypeError:
            fine = False
        if not fine:
            raise Problem("Bad request.")
        new = self.settings | body
        if not new["recycle"]:  # switching off must work even if saving doesn't
            recycle.allowed = False
            self.settings = self.settings | {"recycle": False}
        try:
            self.store.set_settings(new)
        except OSError as e:
            raise Problem(f"The setting couldn't be saved ({e.strerror}).", 500) from None
        recycle.allowed, self.settings = new["recycle"], new
        return {"settings": self.settings}

    def recycle(self, body):
        """Move one item to the Recycle Bin. `path` must be what the user saw when confirming."""
        if not self.settings["recycle"]:
            raise Problem("Disk View is set to look only. You can change that in Settings.", 403)
        with self.lock:
            if self.scan:
                raise Problem("Wait until the scan is finished.", 409)
            L = body.get("drive")
            t, path = self._need(L), self._path(body)
            i = self._entry(t, L, body)
            if body.get("path") != t.path(i):
                raise Problem("That isn't the item you confirmed. Nothing was moved.", 409)
            why = recycle.blocked(t.path(i), self.know) or recycle.holds_windows(t, i)
            if why:
                raise Problem(why, 403)
            try:
                s = os.lstat(winfs.long_path(path))
            except OSError:
                raise Problem("It isn't there any more. Rescan to update.", 410) from None
            attr = s.st_file_attributes
            if attr & 0x4:
                raise Problem("Windows marks this as a system item. Disk View won't touch it.", 403)
            if attr & winfs.A_REPARSE and s.st_reparse_tag & winfs.NAME_SURROGATE:
                raise Problem("This is a link to another place. Use Explorer for links.", 403)
            if bool(attr & winfs.A_DIR) != t.is_dir(i) or (not t.is_dir(i) and int(max(s.st_mtime, s.st_birthtime)) != t.stamp[i]):
                raise Problem("It has changed since the scan. Rescan first, so you can see what you are moving.", 409)
            why = recycle.bin_problem(path, max(t.size[i], 0 if t.is_dir(i) else s.st_size))
            if why:
                raise Problem(why, 403)
            try:
                self.mover(path)
            except recycle.Refused as e:
                raise Problem(str(e) + " Rescan if you want to be sure.", 409) from None
            log.info("moved to the Recycle Bin: %s", path)
            t.meta["binned"] = t.meta.get("binned", 0) + t.forget(i)
            try:
                self.store.save(t, snapshot=False)
            except OSError:
                log.exception("saving after a move failed")
        return {"ok": True}

    @staticmethod
    def mover(path):
        from .instance import find_window
        recycle.move(path, find_window(os.getpid()))

    def reveal(self, body):
        path = self._path(body)
        if not os.path.lexists(winfs.long_path(path)):
            raise Problem("It isn't there any more. Rescan to update.", 410)
        # Only a folder may be opened itself: Explorer would start a file.
        self.explorer(path, body.get("inside") is True and os.path.isdir(winfs.long_path(path)))
        return {"ok": True}

    @staticmethod
    def explorer(path, inside=False):  # a Windows path can't contain a quote, so quoting it is safe
        exe = os.path.join(os.environ["SystemRoot"], "explorer.exe")
        # Name the program separately: Python 3.15 garbles the command line it shows the guard, which then refuses.
        subprocess.Popen(f'"{exe}" "{path}"' if inside or len(path) <= 3 else f'"{exe}" /select,"{path}"', executable=exe)
