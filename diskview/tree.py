"""The scanned drive, held in flat arrays (1.8 million entries fit comfortably in memory).

Entry 0 is the drive itself. Children of a folder sit next to each other and always come after it, so totals can be added
up in one backwards pass.
"""
import heapq
from array import array

DIR, SHARED, UNREAD, CLOUD, LINK = 1, 2, 4, 8, 16
CHAIN = 0.97  # a folder that is almost entirely one subfolder is shown as one item



class Names:
    """A finished list of names as one block of text: about a third of the memory of a million separate strings."""
    STEP = 20_000  # names turned into text at a time

    def __init__(self, block):
        self.block, self.at, self.changed = block, array("I", [0]), {}
        done = 0
        while done <= len(block):  # in pieces, so that finding the names doesn't need the memory this saves
            end = block.find(b"\0", done + (1 << 20))
            end = len(block) if end < 0 else end
            for name in block[done:end].split(b"\0"):
                done += len(name) + 1
                self.at.append(done)

    @classmethod
    def of(cls, names):
        return cls("\0".join(names).encode("utf-8", "surrogatepass"))

    def __len__(self):
        return len(self.at) - 1

    def __getitem__(self, i):
        if i < 0:
            raise IndexError(i)
        if i in self.changed:
            return self.changed[i]
        return self.block[self.at[i]:self.at[i + 1] - 1].decode("utf-8", "surrogatepass")

    def __setitem__(self, i, name):
        self.changed[i] = name

    def __iter__(self):
        for a in range(0, len(self), self.STEP):
            b = min(a + self.STEP, len(self))
            some = self.block[self.at[a]:self.at[b] - 1].decode("utf-8", "surrogatepass").split("\0")
            if self.changed:
                some = [self.changed.get(a + k, n) for k, n in enumerate(some)]
            yield from some


class Tree:
    COLS = (("parent", "i"), ("size", "q"), ("stamp", "q"), ("flags", "B"), ("first", "i"), ("count", "i"),
            ("nfiles", "i"))

    def __init__(self, letter):
        self.letter = letter
        self.names = [letter + ":"]
        self.parent, self.size, self.stamp = array("i", [-1]), array("q", [0]), array("q", [0])
        self.flags, self.first = array("B", [DIR]), array("i", [0])
        self.count, self.nfiles = array("i", [0]), array("i", [0])
        self.unread = []      # [entry, reason]
        self.meta = {}        # time, used, total, serial, seconds, fs
        self._old = (None, None)

    def __len__(self):
        return len(self.names)

    def pack(self):
        """Call when the list of names is complete."""
        if not isinstance(self.names, Names) or self.names.changed:
            self.names = Names.of(self.names)

    # -- building ---------------------------------------------------------------------------------------------------
    def add_children(self, folder, names, sizes, stamps, flags):
        at, n = len(self.names), len(names)
        self.first[folder], self.count[folder] = at, n
        self.names.extend(names)
        self.size.extend(sizes)
        self.stamp.extend(stamps)
        self.flags.extend(flags)
        self.parent.extend([folder] * n)
        zero = bytes(4 * n)
        self.first.frombytes(zero)
        self.count.frombytes(zero)
        self.nfiles.frombytes(zero)
        return at

    def count_shared_once(self, ids, ask=lambda path: None):
        """Hard links: several names, one set of bytes. Keep the bytes under one name (never the WinSxS one when there is
        another) and give the other names 0. `ids` holds the file id per entry, 0 = unknown. Windows can leave an old size
        behind under one of the names; when the names disagree, `ask` the file."""
        seen, twice = set(), set()
        known = [(i, fid) for i, fid in enumerate(ids) if fid]
        for i, fid in known:
            if self.size[i]:
                if fid in seen:
                    twice.add(fid)
                else:
                    seen.add(fid)
        del seen
        if not twice:
            return 0
        best, saved, differ = {}, 0, set()
        for i, fid in known:
            if fid in twice and self.size[i]:
                path = self.path(i).lower()
                key = ("\\windows\\winsxs\\" in path, len(path), path)
                if fid not in best:
                    best[fid] = (key, i)
                    continue
                keep, drop = best[fid], (key, i)
                if self.size[i] != self.size[keep[1]]:
                    differ.add(fid)
                    self.size[i] = self.size[keep[1]] = max(self.size[i], self.size[keep[1]])
                if drop[0] < keep[0]:
                    best[fid], drop = drop, keep
                saved += self.size[drop[1]]
                self.size[drop[1]] = 0
                self.flags[drop[1]] |= SHARED
        for fid in differ:
            i = best[fid][1]
            real = ask(self.path(i))
            if real is not None:
                self.size[i] = real
        return saved

    def add_up(self):
        size, parent, flags, nfiles, stamp = self.size, self.parent, self.flags, self.nfiles, self.stamp
        for i in range(len(parent) - 1, 0, -1):
            p = parent[i]
            size[p] += size[i]
            nfiles[p] += nfiles[i] if flags[i] & DIR else 1
            if stamp[i] > stamp[p]:
                stamp[p] = stamp[i]

    def forget(self, i):
        """An item has left the disk: take it and everything in it out of the totals and out of search."""
        size, files = self.size[i], self.nfiles[i] if self.is_dir(i) else 1
        up = self.parent[i]
        while up >= 0:
            self.size[up] -= size
            self.nfiles[up] -= files
            up = self.parent[up]
        todo = [i]
        while todo:
            k = todo.pop()
            todo.extend(self.children(k))
            self.names[k], self.size[k], self.nfiles[k], self.count[k] = "", 0, 0, 0
        self._old = (None, None)
        return size

    # -- finding ----------------------------------------------------------------------------------------------------
    def is_dir(self, i):
        return bool(self.flags[i] & DIR)

    def children(self, i):
        return range(self.first[i], self.first[i] + self.count[i]) if self.count[i] else range(0)

    def chain(self, i):
        out = [i]
        while self.parent[out[-1]] >= 0:
            out.append(self.parent[out[-1]])
        return out[::-1]

    def path(self, i):
        parts = []
        while i >= 0:
            parts.append(self.names[i])
            i = self.parent[i]
        return "\\".join(reversed(parts)) if len(parts) > 1 else parts[0] + "\\"

    def find(self, path, nearest=False):
        parts = [p for p in path.replace("/", "\\").split("\\") if p]
        if not parts or parts[0].lower() != self.names[0].lower():
            return 0 if nearest else None
        at = 0
        for part in parts[1:]:
            low = part.lower()
            hit = next((c for c in self.children(at) if self.names[c].lower() == low), None)
            if hit is None:
                return at if nearest else None
            at = hit
        return at

    def inside(self, i, folder):
        while i >= 0:
            if i == folder:
                return True
            i = self.parent[i]
        return False

    # -- measuring --------------------------------------------------------------------------------------------------
    def old_sizes(self, cutoff):
        """Like `size`, counting only files neither added nor changed since `cutoff` (unix seconds)."""
        if self._old[0] != cutoff:
            size, parent, flags, stamp = self.size, self.parent, self.flags, self.stamp
            old = array("q", bytes(8 * len(size)))
            for i in range(len(parent) - 1, 0, -1):
                if not flags[i] & DIR and stamp[i] < cutoff:
                    old[i] = size[i]
                if old[i]:
                    old[parent[i]] += old[i]
            self._old = (cutoff, old)
        return self._old[1]

    def biggest_files(self, folder, n, measure=None):
        """A folder is never smaller than a file inside it, so opening the biggest thing first gives an exact answer."""
        m = self.size if measure is None else measure
        heap, out = [(-m[folder], folder)], []
        while heap and len(out) < n:
            s, i = heapq.heappop(heap)
            if self.flags[i] & DIR:
                for c in self.children(i):
                    if m[c] > 0:
                        heapq.heappush(heap, (-m[c], c))
            elif s:
                out.append(i)
        return out

    def merge_chain(self, i, m):
        """Follow a folder down while one subfolder holds nearly all of it. Returns the last one."""
        while self.flags[i] & DIR and self.count[i]:
            top = max(self.children(i), key=m.__getitem__)
            if not self.flags[top] & DIR or m[top] <= 0 or m[top] < m[i] * CHAIN:
                break
            i = top
        return i

    def search(self, text, limit):
        """Names containing `text`, biggest first. Returns (entries, how many matched)."""
        low = text.lower()
        hits = [i for i, n in enumerate(self.names) if i and low in n.lower()]
        return heapq.nlargest(limit, hits, key=self.size.__getitem__), len(hits)
