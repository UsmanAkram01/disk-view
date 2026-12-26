"""Disk View on a made-up drive: no real files are read. py -3.15 tools/demo.py [debug port: window off-screen, for
ui_check.mjs]"""
import os
import random
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from diskview import engine as engine_module, knowledge, winfs  # noqa: E402
from diskview.engine import Engine  # noqa: E402
from diskview.desktop import run_window  # noqa: E402
from diskview.store import Store  # noqa: E402
from diskview.tree import DIR, Tree  # noqa: E402

G, M = 1 << 30, 1 << 20
SAMPLE = {
    "Users": {"Sam": {"AppData": {"Local": {
        "Temp": {"setup-files": 3 * G, "old-export.tmp": 5 * G}, "pip": {"cache": {"wheels": 2 * G}},
        "Game Studio": {"Saved": 6 * G, "Logs": 1 * G}, "NVIDIA": {"DXCache": {"a.nvph": 2 * G}},
        "Microsoft": {"Edge": {"User Data": {"Default": {"Cache": {"data_1": 900 * M}, "History": 40 * M}}}}},
        "Roaming": {"Chat App": {"media": 7 * G}}}, "Videos": {"Holiday 2025.mp4": 18 * G, "Birthday.mp4": 9 * G, "clips": 4 * G},
        "Documents": {"Thesis": 2 * G, "scans.pdf": 300 * M}, ".gradle": {"caches": {"modules-2": 5 * G}},
        "Downloads": {"linux-desktop.iso": 6 * G, "camera-drivers.zip": 700 * M}}},
    "Windows": {"System32": 14 * G, "WinSxS": 12 * G, "Installer": 8 * G, "Fonts": 500 * M},
    "Program Files": {"Photo Editor": 7 * G, "Office Suite": 4 * G, "3D Modeller": 6 * G},
    "Games": {"library": {"Space Trader": 42 * G, "Rally Cup": 28 * G, "Farm Life": 6 * G}},
    "Virtual machines": {"test-server.vmdk": 22 * G, "old-lab.vhdx": 15 * G},
    "$Recycle.Bin": {"S-1-5-21": {"$R1.mkv": 3 * G}}, "hiberfil.sys": 9 * G, "pagefile.sys": 5 * G}


def tree(letter, grow, serial, when):
    r, t = random.Random(4), Tree(letter)

    def fill(at, d):
        names = list(d)
        first = t.add_children(at, names, [v if type(v) is int and "." in n else 0 for n, v in d.items()],
                               [int(when - r.choice([3, 40, 300, 700]) * 86400) if type(v) is int and "." in n else 0
                                for n, v in d.items()], [0 if type(v) is int and "." in n else DIR for n, v in d.items()])
        for k, (n, v) in enumerate(d.items()):
            if type(v) is dict:
                fill(first + k, v)
            elif "." not in n:  # a folder given as a total: split it into uneven files
                cuts = sorted(r.random() ** 2 for _ in range(12)) + [1]
                fill(first + k, {f"{n.lower().replace(' ', '-')}-{j:02}.dat": int(v * (b - a))
                                 for j, (a, b) in enumerate(zip([0] + cuts, cuts))})
    fill(0, SAMPLE | {"Games": {"library": SAMPLE["Games"]["library"] | {"Space Trader": (42 if grow else 30) * G}}})
    t.add_up()
    t.unread = [[t.find(letter + r":\Windows\System32"), "Access is denied."]]
    t.meta = {"time": when, "seconds": 9.1, "used": t.size[0] + 21 * G, "total": 476 * G, "serial": serial, "fs": "NTFS",
              "shared": 0, "check": {"asked": 2000, "wrong": 0, "ours": 9 * G, "windows": 9 * G}}
    return t


def make():
    knowledge._places = lambda: {"{win}": r"C:\Windows", "{sys}": "C:", "{home}": r"C:\Users\Sam", "{pd}": r"C:\ProgramData",
                                 "{local}": r"C:\Users\Sam\AppData\Local", "{roam}": r"C:\Users\Sam\AppData\Roaming"}
    tmp = tempfile.mkdtemp(prefix="diskview-demo-")
    for d in ("c", "e", "e\\photos"):
        os.mkdir(os.path.join(tmp, d))
    with open(os.path.join(tmp, "e", "photos", "one.jpg"), "wb") as f:
        f.write(b"x" * 3 * M)
    store, serial = Store(os.path.join(tmp, "data")), winfs.volume(os.path.splitdrive(tmp)[0] + "\\")[2]
    store.save(tree("C", False, serial, time.time() - 5 * 86400))
    store.save(tree("C", True, serial, time.time() - 7200))
    engine = Engine(store, {"C": os.path.join(tmp, "c"), "E": os.path.join(tmp, "e")})
    real = shutil.disk_usage  # the made-up C: gets a made-up free space too
    engine_module.shutil = SimpleNamespace(disk_usage=lambda root: SimpleNamespace(total=476 * G, free=191 * G)
                                           if root.rstrip("\\").endswith("\\c") else real(root))
    engine.mover = lambda path: os.rename(path, os.path.join(tmp, "pretend-bin"))
    engine.explorer = lambda path, inside=False: print("would open", "inside" if inside else "selected", path, flush=True)
    return engine, tmp


if __name__ == "__main__":
    engine, tmp = make()
    extra = {}
    if len(sys.argv) > 1:
        import webview
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(sys.argv[1])
        extra = {"x": -4000, "y": -4000, "width": 1516, "height": 993}
    run_window(engine, tmp, **extra)
    print("closed", flush=True)
