"""Turns a tree into what one screen shows. Every view adds up: shown items + `rest` = `total`."""
import heapq
import time

from .tree import CLOUD, DIR, LINK, SHARED, UNREAD

MODES = ("items", "files", "old", "clear", "grew", "search")
GREW_MIN = 5 << 20
OLD_DAYS = 182


def _kind(tree, know, i):
    return "sys" if know.is_system(tree, i) else "folder" if tree.is_dir(i) else "file"


def _item(tree, know, i, size, m, merge=True, name=None, **extra):
    end = tree.merge_chain(i, m) if merge and tree.is_dir(i) else i
    subs = heapq.nlargest(14, (c for c in tree.children(end) if m[c] > 0), key=m.__getitem__)
    f = tree.flags[i]
    note = ("Windows won't let this app look inside." if f & UNREAD else
            "A link to another place. It takes no space itself." if f & LINK else
            "Only in the cloud, not on this disk." if f & CLOUD else
            "Shared with another folder and counted there." if f & SHARED else "")
    why = know.explain(tree, i) or (know.explain(tree, end) if end != i else "")
    out = {"id": i, "open": end, "name": name or tree.names[i], "path": tree.path(i), "size": size, "whole": tree.size[i],
           "kind": _kind(tree, know, i), "dir": tree.is_dir(i), "files": tree.nfiles[i], "stamp": tree.stamp[i],
           "why": " ".join(t for t in (note, why) if t),
           "subs": [{"id": c, "name": tree.names[c], "size": m[c], "kind": _kind(tree, know, c)} for c in subs]}
    out.update(extra)
    return out


def _up(tree, i):
    """Where "back" goes: past the folders that were skipped on the way in."""
    i = tree.parent[i]
    while i > 0 and tree.merge_chain(i, tree.size) != i:
        i = tree.parent[i]
    return i if i >= 0 else None


class Growth:
    """Change since an earlier scan. Anything the earlier scan didn't list was under 1 MB or didn't exist."""

    def __init__(self, tree, before):
        self.tree, self.before = tree, before

    def of(self, i):
        t = self.tree
        parts = []
        while i >= 0:
            parts.append(t.names[i].lower())
            i = t.parent[i]
        return "\\".join(reversed(parts))

    def children(self, folder):
        base = self.of(folder) + "\\"
        t = self.tree
        return {c: t.size[c] - self.before.get(base + t.names[c].lower(), 0) for c in t.children(folder)}

    def total(self, folder):
        return self.tree.size[folder] - self.before.get(self.of(folder), 0)


def build(tree, know, folder, mode, n, before=None, text="", now=None):
    now = now or time.time()
    if not tree.is_dir(folder):
        folder = tree.parent[folder]
    m, note, rest_name = tree.size, "", None
    items, total, count = [], tree.size[folder], sum(1 for c in tree.children(folder) if tree.names[c])
    if mode in ("items", "old"):
        if mode == "old":
            m = tree.old_sizes(int(now // 86400 * 86400) - OLD_DAYS * 86400)
            total, count = m[folder], sum(1 for c in tree.children(folder) if m[c] > 0)
        top = heapq.nlargest(n, (c for c in tree.children(folder) if m[c] > 0), key=m.__getitem__)
        items = [_item(tree, know, c, m[c], m) for c in top]
    elif mode == "files":
        items = [_item(tree, know, c, m[c], m, where=tree.path(tree.parent[c]))
                 for c in tree.biggest_files(folder, n)]
        rest_name = "all other files"
    elif mode == "clear":
        all_ = [c for c in know.clearable(tree, now) if tree.inside(c[0], folder)]
        total, count = sum(c[2] for c in all_), len(all_)
        items = [_item(tree, know, c[0], c[2], m, False, c[1], how=c[4]) | {"why": c[3]} for c in all_[:n]]
    elif mode == "grew":
        g = Growth(tree, before)
        ch = g.children(folder)
        up = sorted((c for c in ch if ch[c] >= GREW_MIN), key=lambda c: -ch[c])
        total, count = sum(ch[c] for c in up), len(up)
        net = g.total(folder)
        for c in up[:n]:
            it = _item(tree, know, c, ch[c], m, False)
            inner = g.children(c)
            it["subs"] = [{"id": k, "name": tree.names[k], "size": inner[k], "kind": _kind(tree, know, k)}
                          for k in heapq.nlargest(14, (k for k in inner if inner[k] >= GREW_MIN), key=inner.__getitem__)]
            # lumps may add up to more than the net growth when something else in there shrank
            over = sum(s["size"] for s in it["subs"])
            if over > ch[c]:
                for s in it["subs"]:
                    s["size"] = s["size"] * ch[c] // over
            it["now"] = tree.size[c]
            items.append(it)
        note = {"net": net}
    elif mode == "search":
        hits, count = tree.search(text, n)
        items = [_item(tree, know, c, m[c], m, False, where=tree.path(tree.parent[c])) for c in hits]
        total = sum(i["size"] for i in items)  # matches can sit inside each other, so there is no honest grand total
    out = {"folder": {"id": folder, "name": tree.names[folder], "path": tree.path(folder), "size": tree.size[folder],
                      "files": tree.nfiles[folder], "why": know.explain(tree, folder) if folder else ""},
           "chain": [{"id": i, "name": tree.names[i]} for i in tree.chain(folder)],
           "up": _up(tree, folder), "mode": mode, "items": items, "total": total, "count": count, "extra": note or None, "rest": None, "gap": 0}
    left = total - sum(i["size"] for i in items)
    if left > 0 and mode != "search":
        more = count - len(items)
        out["rest"] = {"name": rest_name or f"{more:,} smaller item{'' if more == 1 else 's'}", "size": left}
    if not folder and mode in ("items", "files"):
        out["gap"] = max(0, tree.meta["used"] - tree.size[0] - tree.meta.get("binned", 0))
    return out
