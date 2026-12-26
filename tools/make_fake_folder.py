"""Fills a new folder with small made-up files, for exe_check.ps1. py -3.15 tools/make_fake_folder.py <new folder> [groups=40]
Prints how many files it made (1800 per group, plus one with a size). Delete the folder yourself afterwards."""
import concurrent.futures
import os
import sys

root, groups = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 40
if os.path.exists(root):
    raise SystemExit("That folder already exists. Give a new one.")


def fill(a):
    for b in range(25):
        for d in range(24):
            p = os.path.join(root, "t", str(a), "s", f"{b}d{d}")
            os.makedirs(p)
            for f in range(3):
                open(os.path.join(p, f"file{f}.dat"), "wb").close()


with concurrent.futures.ThreadPoolExecutor(8) as e:
    list(e.map(fill, range(groups)))
os.mkdir(os.path.join(root, "big, one"))
with open(os.path.join(root, "big, one", "a b.dat"), "wb") as f:  # the only one with a size, so the app has something to list
    f.write(bytes(2 ** 20))
print(groups * 25 * 24 * 3 + 1, "files")
