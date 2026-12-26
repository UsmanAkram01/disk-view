"""Saved scans. A scan file is replaced only by a complete newer one; a damaged file is set aside, never trusted."""
import gzip
import json
import os
import re
import time
import zlib
from array import array

from . import settings
from .tree import DIR, Tree

FORMAT = 1
SNAP_MIN = 1 << 20  # snapshots remember everything of 1 MB and up


def data_dir():
    d = os.environ.get("DISKVIEW_DATA_DIR") or os.path.join(os.environ["LOCALAPPDATA"], "ToolDeck", "DiskView")
    os.makedirs(os.path.join(d, "history"), exist_ok=True)
    return d


def _replace(path, write):
    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1, mtime=0) as f:
                write(f)
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class Store:
    def __init__(self, folder=None):
        self.dir = folder or data_dir()
        os.makedirs(os.path.join(self.dir, "history"), exist_ok=True)

    def _file(self, letter):
        return os.path.join(self.dir, f"{letter}.scan.gz")

    def save(self, tree, snapshot=True):
        names = "\0".join(tree.names).encode("utf-8", "surrogatepass")
        head = json.dumps({"format": FORMAT, "letter": tree.letter, "entries": len(tree), "names": len(names),
                           "meta": tree.meta, "unread": tree.unread}).encode()

        def write(f):
            f.write(len(head).to_bytes(8, "little") + head + names)
            for col, _ in Tree.COLS:
                f.write(memoryview(getattr(tree, col)).cast("B"))
        _replace(self._file(tree.letter), write)
        if snapshot:
            self._snapshot(tree)

    def load(self, letter):
        """The last scan, or None. Raises nothing for a bad file: it is renamed to .damaged and ignored."""
        path = self._file(letter)
        if not os.path.exists(path):
            return None
        try:
            with gzip.open(path, "rb") as f:
                head = json.loads(f.read(int.from_bytes(f.read(8), "little")))
                if head["format"] != FORMAT:
                    return None
                n, tree = head["entries"], Tree(letter)
                tree.names = f.read(head["names"]).decode("utf-8", "surrogatepass").split("\0")
                for col, kind in Tree.COLS:
                    a = array(kind)
                    a.frombytes(f.read(n * a.itemsize))
                    if len(a) != n:
                        raise ValueError("file is cut short")
                    setattr(tree, col, a)
                if len(tree.names) != n or f.read(1):
                    raise ValueError("lengths don't match")
                tree.meta, tree.unread = head["meta"], head["unread"]
                return tree
        except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError, MemoryError, OverflowError):
            os.replace(path, path + ".damaged")
            return None

    # -- settings -----------------------------------------------------------------------------------------------------
    def settings(self):
        """Anything unreadable or unexpected means the safe choice: look only."""
        try:
            with open(os.path.join(self.dir, "settings.json"), encoding="utf-8") as f:
                return settings.clean(json.load(f))
        except (OSError, ValueError, RecursionError):
            return settings.clean({})

    def set_settings(self, new):
        path = os.path.join(self.dir, "settings.json")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(new, f)
        os.replace(path + ".tmp", path)

    # -- history: what each scan looked like, for "what grew" ----------------------------------------------------------
    def _snapshot(self, tree):
        sizes, paths = {}, {0: tree.names[0].lower()}
        for i in range(1, len(tree)):  # parents come first, and a big item only sits inside big folders
            if tree.size[i] >= SNAP_MIN:
                p = paths[i] = paths[tree.parent[i]] + "\\" + tree.names[i].lower()
                sizes[p] = tree.size[i]
        sizes[paths[0]] = tree.size[0]
        when = int(tree.meta["time"])
        body = json.dumps({"format": FORMAT, "time": when, "serial": tree.meta["serial"], "sizes": sizes}).encode()
        _replace(os.path.join(self.dir, "history", f"{tree.letter}-{when}{'f' if tree.meta.get('fast') else ''}.json.gz"), lambda f: f.write(body))
        self._tidy(tree.letter, bool(tree.meta.get("fast")))

    def history(self, letter, fast=False):
        """Times of the kept scans, newest first. Fast scans see more than normal ones, so the two are never compared."""
        pat = re.compile(re.escape(letter) + r"-(\d+)" + ("f" if fast else "") + r"\.json\.gz")
        return sorted((int(m[1]) for m in map(pat.fullmatch, os.listdir(os.path.join(self.dir, "history"))) if m),
                      reverse=True)

    def _tidy(self, letter, fast=False):
        """Keep the 6 newest scans plus one a day for the 30 newest days."""
        keep, days = set(), set()
        for k, t in enumerate(self.history(letter, fast)):
            day = time.strftime("%Y%m%d", time.localtime(t))
            if k < 6 or (day not in days and len(days) < 30):
                keep.add(t)
            days.add(day)
        for t in self.history(letter, fast):
            if t not in keep:
                os.remove(os.path.join(self.dir, "history", f"{letter}-{t}{'f' if fast else ''}.json.gz"))

    def snapshot(self, letter, when, serial, fast=False):
        """{path: size} of an earlier scan of the same disk, or None."""
        try:
            with gzip.open(os.path.join(self.dir, "history", f"{letter}-{int(when)}{'f' if fast else ''}.json.gz"), "rb") as f:
                d = json.loads(f.read())
            return d["sizes"] if d["format"] == FORMAT and d["serial"] == serial else None
        except (OSError, EOFError, zlib.error, ValueError, KeyError):
            return None
