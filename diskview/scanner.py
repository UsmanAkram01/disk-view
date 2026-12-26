"""Reads names, sizes and dates of a whole drive without admin rights. It never opens a file's contents, never follows
links and never writes to the drive.

Python runs one thread at a time, so a big drive is shared out between a few helper processes. Each takes some folders,
reads up to BUDGET of them, and hands back what it found plus the folders it didn't get to.
"""
import concurrent.futures as cf
import ctypes
import multiprocessing
import os
import random
import shutil
import threading
import time
from array import array
from concurrent.futures.process import BrokenProcessPool

from . import fastscan, guard, winfs
from .tree import CLOUD, DIR, LINK, UNREAD, Tree

ALONE = 400     # folders read before helpers are started; small drives never need them
BUDGET = 2500   # folders per helper turn: small enough to stop quickly and share evenly
ASK_FILE = 64 << 20  # the folder listing can lag behind for files being written: ask big files directly


class Cancelled(Exception):
    pass


class DriveGone(Exception):
    pass


def list_folder(path, buf):
    try:
        return winfs.list_dir(path + "\\", buf)
    except OSError as e:
        if e.winerror not in winfs.E_UNSUPPORTED:
            raise
    out = []  # some drives (e.g. a few network or USB file systems) lack the detailed listing
    with os.scandir(path + "\\") as it:
        for d in it:
            s = d.stat(follow_symlinks=False)
            a = winfs.allocated(d.path) if not d.is_dir(follow_symlinks=False) else 0
            out.append((d.name, s.st_file_attributes, s.st_size, s.st_size if a is None else a,
                        int(max(s.st_mtime, s.st_birthtime)), 0, s.st_reparse_tag))
    return out


class Part:
    """What one turn found. Entries 0..k-1 stand for the k folders it was given; new entries follow."""

    def __init__(self, k):
        self.names = []
        self.parent, self.first, self.count = array("i"), array("i", [0] * k), array("i", [0] * k)
        self.size, self.stamp, self.ids, self.flags = array("q"), array("q"), array("q"), array("B")
        self.unread, self.left = [], []
        self.files = self.folders = self.bytes = 0
        self.where = ""


def read_part(paths, budget, letter, deep=True):
    """Read up to `budget` folders starting from `paths`. deep=False goes level by level, to spread out the work."""
    buf = ctypes.create_string_buffer(65536)
    out, k = Part(len(paths)), len(paths)
    todo = list(enumerate(paths))
    at = 0
    while budget and (todo if deep else at < len(todo)):
        if deep:
            here, path = todo.pop()
        else:
            here, path = todo[at]
            at += 1
        budget -= 1
        try:
            listing = list_folder(path, buf)
        except OSError as e:
            if e.winerror in winfs.E_DRIVE_GONE:
                raise DriveGone(f"Drive {letter}: stopped responding ({e.strerror}).") from None
            if e.winerror not in winfs.E_NOT_FOUND:  # deleted while we were scanning is fine
                out.unread.append((here, e.strerror))
            continue
        start = len(out.names) + k
        for name, attr, logical, alloc, stamp, fid, tag in listing:
            flag, size = 0, 0
            if attr & winfs.A_DIR:
                flag, fid, stamp = DIR, 0, 0
                if tag & winfs.NAME_SURROGATE:
                    flag |= LINK
                elif attr & winfs.A_RECALL_OPEN:
                    flag |= CLOUD
                else:
                    todo.append((len(out.names) + k, path + "\\" + name))
                    out.folders += 1
            else:
                out.files += 1
                if tag & winfs.NAME_SURROGATE:
                    flag, fid = LINK, 0
                else:
                    size = alloc
                    # Listings also say "0 on disk" for some hard-linked files that are not empty (seen on Edge's .pak
                    # files).
                    if logical >= ASK_FILE or (logical and not alloc) or (
                            logical > 1 << 20 and attr & (winfs.A_SPARSE | winfs.A_COMPRESSED)):
                        real = winfs.allocated(path + "\\" + name)
                        size = alloc if real is None else real
                    out.bytes += size
            out.names.append(name)
            out.size.append(size)
            out.stamp.append(stamp if stamp > 0 else 0)
            out.flags.append(flag)
            out.ids.append(fid)
        n = len(listing)
        out.first[here], out.count[here] = start if n else 0, n
        out.parent.extend([here] * n)
        out.first.frombytes(bytes(4 * n))
        out.count.frombytes(bytes(4 * n))
        out.where = path[4:]
    out.left = todo if deep else todo[at:]
    return out


def _leave_with_parent():
    """In a helper: change nothing at all, and if the app is killed, don't linger."""
    guard.lock()
    parent = multiprocessing.parent_process()
    threading.Thread(target=lambda: (parent.join(), os._exit(1)), daemon=True).start()


def helpers(root):
    """A spinning disk gets slower when several readers pull at it; everything else gets faster."""
    if winfs.spins(root):
        return 2
    return max(2, min(4, (os.cpu_count() or 4) - 2))  # more than 4 was no faster when measured


class Scan:
    """One run. Watch .files / .bytes / .where / .phase from another thread; call .cancel() to stop."""

    def __init__(self, letter, root=None, fast=False, reader=fastscan.read):
        self.letter, self.fast, self.reader, self.note = letter, fast, reader, ""
        self.root = winfs.long_path(root or letter + ":\\")  # `root` lets tests scan a small folder as if it were a drive
        self.files = self.folders = self.bytes = self.used = 0
        self.where, self.phase = "", "reading"
        self._stop = threading.Event()

    def cancel(self):
        self._stop.set()

    def run(self):
        start = time.time()
        plain = self.root[4:]
        vol = winfs.volume(os.path.splitdrive(plain)[0] + "\\")
        if vol is None:
            raise DriveGone(f"Drive {self.letter}: isn't ready.")
        self.used = self._usage().used
        self._check()
        fast = self.fast and self._fast(vol)
        if not fast:
            self._folder_by_folder(plain)
        tree = self.tree
        self._check()
        self.phase = "adding up"
        # only NTFS promises file ids that identify a file
        shared = tree.count_shared_once(self.ids, self._ask) if vol[1] == "NTFS" else 0
        del self.ids
        self._check()
        self.phase = "double-checking"
        check = self._compare()
        if fast and (check["wrong"] > check["asked"] * 0.02 or self._folders_wrong() > 0.05):
            # never show numbers Windows disagrees with
            self.note = "The fast scan didn't match Windows' own figures, so I scanned the normal way instead."
            self.fast, self.phase = False, "reading"
            return self.run()
        tree.add_up()
        usage = self._usage()
        tree.meta = {"time": time.time(), "seconds": round(time.time() - start, 1), "used": usage.used,
                     "total": usage.total, "serial": vol[2], "fs": vol[1], "shared": shared, "check": check, "fast": fast}
        return tree

    def _fast(self, vol):
        """Try the fast scan. False means: do it the normal way."""
        if vol[1] != "NTFS":
            self.note = f"Fast scan needs an NTFS drive and this one is {vol[1]}, so I scanned the normal way."
            return False
        self.phase = "waiting for your answer to the Windows prompt"

        def progress(done, total):
            self.phase, self.bytes = "reading", int(self.used * done / max(1, total))
        try:
            got = self.reader(self.letter, self._stop.is_set, progress)
        except fastscan.NotFast as e:
            self.note, self.phase, self.bytes = f"{e} I scanned the normal way instead.", "reading", 0
            return False
        self._check()
        self.tree, self.ids, info = got
        self.files, self.bytes = info["files"], self.used
        return True

    def _folders_wrong(self, sample=150):
        """Share of random folders whose list of names differs from what Windows lists right now."""
        t, asked, wrong, buf = self.tree, 0, 0, ctypes.create_string_buffer(65536)
        for _ in range(sample * 40):
            if asked >= sample:
                break
            i = random.randrange(len(t))
            i = i if t.flags[i] == DIR else t.parent[i]
            if i <= 0 or t.flags[i] != DIR:
                continue
            try:
                there = {e[0] for e in list_folder(self.root.rstrip("\\") + t.path(i)[2:], buf)}
            except OSError:
                continue
            asked += 1
            wrong += len(there ^ {t.names[c] for c in t.children(i)}) > max(1, len(there) // 20)
        return wrong / asked if asked else 0

    def _folder_by_folder(self, plain):
        self.files = self.folders = self.bytes = 0
        self.tree, self.ids = Tree(self.letter), array("q", [0])
        first = read_part([self.root.rstrip("\\")], ALONE, self.letter, deep=False)
        if first.unread and not first.unread[0][0]:
            raise DriveGone(f"Drive {self.letter}: can't be opened ({first.unread[0][1]}).")
        left = self._add(first, [0])
        if left:
            self._share(left, helpers(plain))

    def _compare(self, sample=2000):
        """Ask Windows about random files, one by one, and compare with what the fast listing said. Files that changed
        after being read are left out: they are news, not mistakes."""
        t, asked, wrong, ours, real = self.tree, 0, 0, 0, 0
        for _ in range(sample * 2 if len(t) > 1 else 0):
            if asked >= sample:
                break
            i = random.randrange(1, len(t))
            if t.flags[i]:
                continue
            path = self.root.rstrip("\\") + t.path(i)[2:]
            size = winfs.allocated(path)
            try:
                s = os.stat(path, follow_symlinks=False)
            except OSError:
                continue
            if size is None or int(max(s.st_mtime, s.st_birthtime)) != t.stamp[i]:
                continue
            asked += 1
            ours += t.size[i]
            real += size
            wrong += size != t.size[i]
        return {"asked": asked, "wrong": wrong, "ours": ours, "windows": real}

    def _usage(self):
        try:
            return shutil.disk_usage(self.root[4:])
        except OSError:
            raise DriveGone(f"Drive {self.letter}: isn't there any more.") from None

    def _ask(self, path):
        return winfs.allocated(self.root.rstrip("\\") + path[2:])

    def _check(self):
        if self._stop.is_set():
            raise Cancelled()

    def _add(self, part, owners):
        """Put a part into the tree. Returns the folders still to read as (entry, path)."""
        t, k = self.tree, len(owners)
        shift = len(t) - k

        def entry(i):
            return owners[i] if i < k else i + shift
        for i in range(k):
            if part.count[i]:
                t.first[owners[i]], t.count[owners[i]] = part.first[i] + shift, part.count[i]
        t.names.extend(part.names)
        t.parent.extend([owners[p] if p < k else p + shift for p in part.parent])
        t.first.extend([f + shift if f else 0 for f in part.first[k:]])
        t.count.extend(part.count[k:])
        t.size.extend(part.size)
        t.stamp.extend(part.stamp)
        t.flags.extend(part.flags)
        t.nfiles.frombytes(bytes(4 * len(part.names)))
        self.ids.extend(part.ids)
        for i, why in part.unread:
            t.flags[entry(i)] |= UNREAD
            t.unread.append([entry(i), why])
        self.files += part.files
        self.folders += part.folders
        self.bytes += part.bytes
        self.where = part.where or self.where
        return [(entry(i), p) for i, p in part.left]

    def _share(self, left, n):
        pool = cf.ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("spawn"),
                                      initializer=_leave_with_parent)
        running = {}

        def hand_out(folders, turns):
            for j in range(min(turns, len(folders))):
                some = folders[j::turns]  # every n-th one, so neighbours in a huge folder are spread out
                job = pool.submit(read_part, [p for _, p in some], BUDGET, self.letter)
                running[job] = [e for e, _ in some]
        try:
            hand_out(left, n * 4)
            while running:
                done, _ = cf.wait(running, timeout=0.2, return_when=cf.FIRST_COMPLETED)
                self._check()
                for job in done:
                    more = self._add(job.result(), running.pop(job))
                    if more:
                        hand_out(more, 1 if len(running) > n * 3 else 4)
        except BrokenProcessPool:
            raise RuntimeError("a helper process stopped unexpectedly") from None
        finally:
            if running:
                pool.terminate_workers()
            pool.shutdown(wait=True, cancel_futures=True)
            for p in multiprocessing.active_children():
                p.join(5)
