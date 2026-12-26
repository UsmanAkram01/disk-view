import json
import os
import subprocess
import sys

from tests.util import DiskCase

ATTACK = r'''
import json, os, pathlib, shutil, socket, subprocess, sys, urllib.request, winreg
sys.path.insert(0, os.getcwd())
from diskview import guard, winfs
root, data = sys.argv[1:]
v, folder = os.path.join(root, "precious.txt"), os.path.join(root, "folder")
guard.lock(data)
tries = {
 "remove": lambda: os.remove(v), "unlink": lambda: pathlib.Path(v).unlink(), "long path": lambda: os.remove("\\\\?\\" + v),
 "write": lambda: open(v, "w"), "append": lambda: open(v, "ab"), "r+": lambda: open(v, "r+b"), "new file": lambda: open(v + "2", "x"),
 "os.open": lambda: os.open(v, os.O_RDWR), "truncate": lambda: os.truncate(v, 0), "write_text": lambda: pathlib.Path(v).write_text("x"),
 "rename": lambda: os.rename(v, v + "2"), "replace": lambda: os.replace(v, os.path.join(data, "x")),
 "bring over": lambda: os.replace(os.path.join(data, "mine.txt"), v), "rmdir": lambda: os.rmdir(folder), "mkdir": lambda: os.mkdir(folder + "2"),
 "rmtree": lambda: shutil.rmtree(root), "copy onto": lambda: shutil.copyfile(os.path.join(data, "mine.txt"), v), "move": lambda: shutil.move(v, data),
 "chmod": lambda: os.chmod(v, 0o444), "utime": lambda: os.utime(v, (1, 1)), "link": lambda: os.link(v, v + "2"),
 "dot dot": lambda: os.remove(os.path.join(data, "..", "root", "precious.txt")), "look-alike folder": lambda: open(data + "-evil.txt", "w"),
 "cmd": lambda: subprocess.run(["cmd", "/c", "del", v]), "shell": lambda: subprocess.run("del " + v, shell=True), "system": lambda: os.system("del " + v),
 "startfile": lambda: os.startfile(v), "registry": lambda: winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Software\\DiskViewTest"),
 "socket": lambda: socket.create_connection(("127.0.0.1", 9)), "udp": lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", 9)),
 "look up a name": lambda: socket.getaddrinfo("localhost", 80), "web": lambda: urllib.request.urlopen("http://127.0.0.1:9/"),
 "raw delete right": lambda: winfs.open_to_look(v, 0x10000), "raw read right": lambda: winfs.open_to_look(v, 0x80000000)}
got = {}
for name, f in tries.items():
    try:
        f(); got[name] = "ALLOWED"
    except PermissionError as e:
        got[name] = "refused" if "Disk View" in str(e) else "other: " + str(e)
    except Exception as e:
        got[name] = "other: " + repr(e)
with open(os.path.join(data, "own.txt"), "w") as f: f.write("ok")
os.replace(os.path.join(data, "own.txt"), os.path.join(data, "own2.txt")); os.remove(os.path.join(data, "own2.txt"))
got["own data folder works"] = "refused"
print(json.dumps(got))
'''


class Guard(DiskCase):
    def test_every_way_to_change_a_file_is_refused(self):
        v = self.put("precious.txt", 1000)
        os.mkdir(os.path.join(self.root, "folder"))
        os.mkdir(self.data)
        with open(os.path.join(self.data, "mine.txt"), "w") as f:
            f.write("mine")
        with open(v, "rb") as f:
            before = f.read(), os.stat(v).st_mtime_ns, sorted(os.listdir(self.root)), sorted(os.listdir(self.tmp))
        r = subprocess.run([sys.executable, "-c", ATTACK, self.root, self.data], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual({k: x for k, x in json.loads(r.stdout).items() if x != "refused"}, {})
        with open(v, "rb") as f:
            self.assertEqual((f.read(), os.stat(v).st_mtime_ns, sorted(os.listdir(self.root)), sorted(os.listdir(self.tmp))), before)
