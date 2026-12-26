"""Makes genuine NTFS disk images full of made-up files, plus a list of what the NTFS driver itself says is in them.
Runs inside Linux (WSL) as root in its own mount space: needs an unpacked ntfs-3g package. Usage: make_ntfs_images.py <ntfs-3g folder> <out> <which>"""
import json
import os
import random
import struct
import subprocess
import sys

tools, out, which = sys.argv[1:4]
env = dict(os.environ, LD_LIBRARY_PATH=tools + "/lib/x86_64-linux-gnu")
img, mnt = f"/tmp/dvtest/{which}.img", f"/tmp/dvtest/mnt-{which}"
size, cluster = {"tricky": (300, 4096), "tiny-clusters": (60, 512), "big": (1500, 4096), "big-clusters": (400, 65536)}[which]
os.makedirs(mnt, exist_ok=True)
if os.path.exists(img):
    os.remove(img)
with open(img, "wb") as f:
    f.truncate(size << 20)
subprocess.run([tools + "/sbin/mkntfs", "-F", "-Q", "-q", "-s", "512", "-p", "0", "-H", "0", "-S", "0", "-c", str(cluster), img], check=True, env=env, stdout=subprocess.DEVNULL)
subprocess.run([tools + "/bin/ntfs-3g", "-o", "compression,streams_interface=xattr,special_files=wsl", img, mnt], check=True, env=env)
r = random.Random(3)


def put(rel, n, seed=None):
    p = os.path.join(mnt, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"made up " * (n // 8 + 1) if n > 4096 else r.randbytes(n))
        f.truncate(n)
    return p


try:
    if which == "big":
        for a in range(60):
            for b in range(20):
                d = f"{mnt}/top{a}/sub{b}"
                os.makedirs(d)
                for k in range(100):
                    open(f"{d}/file-{a}-{b}-{k}.dat", "wb").close()
    else:
        for a in range(12):
            for b in range(8):
                for k in range(6):
                    put(f"a{a}/b{b}/f{k}.bin", r.choice([0, 1, 7, 300, 690, 900, 5000, 70000]))
        x = put("links/one.bin", 200000)
        for k in range(300):  # so many names that they spill into extra index records
            os.link(x, f"{mnt}/links/another-rather-long-name-for-the-same-file-{k:04}.bin")
        s = put("sparse.vhdx", 10)
        with open(s, "r+b") as f:
            f.truncate(200 << 20)
            for k in range(0, 200, 5):
                f.seek(k << 20)
                f.write(b"x" * 5000)
        os.makedirs(mnt + "/packed")
        if cluster <= 4096:
            os.setxattr(mnt + "/packed", "system.ntfs_attrib", struct.pack("<I", 0x810))
        with open(mnt + "/packed/log.txt", "wb") as f:
            f.write(b"the same line again and again\n" * 60000)
        os.setxattr(put("with-stream.txt", 20), "user.hidden", b"z" * 30000)
        for n in ("اردو \U0001f600.txt", "UPPER lower.TXT", "a" * 250, " lead and trail."[:-1], "semi;colon & 100%.txt"):
            put("names/" + n, 4000)
        put("/".join(["deep" * 10] * 20) + "/end.bin", 9000)
        os.makedirs(mnt + "/junction")
        t = "\\??\\C:\\Windows".encode("utf-16-le")
        body = struct.pack("<HHHH", 0, len(t), len(t) + 2, 0) + t + b"\0\0\0\0"
        os.setxattr(mnt + "/junction", "system.ntfs_reparse_data", struct.pack("<IHH", 0xA0000003, len(body), 0) + body)
        os.symlink("links/one.bin", mnt + "/shortcut")
        # chop the free space up, so big files and the index itself end up in many pieces
        for k in range(1500 if which == "tiny-clusters" else 300):
            put(f"chop/c{k}", 6000 if which == "tiny-clusters" else 9000)
        for k in range(0, 1500 if which == "tiny-clusters" else 300, 2):
            os.remove(f"{mnt}/chop/c{k}")
        left = os.statvfs(mnt)
        put("in-pieces.bin", int(left.f_bavail * left.f_bsize * (.55 if which == "tiny-clusters" else .2)))
        for k in range(6000 if which == "tiny-clusters" else 800):
            put(f"many/m{k}", r.choice([0, 20]))
        os.rename(mnt + "/a3", mnt + "/names/moved")
        subprocess.run(["rm", "-r", mnt + "/a4"], check=True)
    truth = []
    for d, dirs, files in os.walk(mnt):
        for n in dirs + files:
            p = os.path.join(d, n)
            s = os.lstat(p)
            tag = 0
            try:
                tag = struct.unpack_from("<I", os.getxattr(p, "system.ntfs_reparse_data", follow_symlinks=False))[0]
            except OSError:
                pass
            truth.append([p[len(mnt) + 1:], n in dirs, s.st_size, s.st_blocks * 512, s.st_nlink, int(s.st_mtime), s.st_ino, tag])
        dirs[:] = [n for n in dirs if n != "junction"]
finally:
    subprocess.run(["umount", mnt], check=True)
with open(f"{out}/{which}.json", "w") as f:
    json.dump(truth, f)
subprocess.run(["cp", "--sparse=always", img, f"{out}/{which}.img"], check=True)
print(which, len(truth), "items")
