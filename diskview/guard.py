"""Makes the app a viewer by force, not by promise, and keeps it off the network.

Python announces every file change, program start and registry write before doing it (audit events). Once `lock` is called,
anything that would change something outside the app's own data folder is refused. A hook like this can't be removed
again while the app runs. The app's direct Windows calls live in winfs.py; `open_to_look` there can only look.
"""
import os
import sys

CHANGES = {  # event: which arguments are paths that would change
    "os.remove": (0,), "os.rename": (0, 1), "os.rmdir": (0,), "os.mkdir": (0,), "os.truncate": (0,), "os.link": (0, 1),
    "os.symlink": (1,), "os.chmod": (0,), "os.utime": (0,), "os.setxattr": (0,), "shutil.rmtree": (0,), "shutil.move": (0, 1),
    "shutil.copyfile": (1,), "shutil.copymode": (1,), "shutil.copystat": (1,)}
NEVER = ("os.startfile", "os.system", "os.exec", "os.spawn", "winreg.CreateKey", "winreg.DeleteKey", "winreg.DeleteValue",
         "winreg.SetValue", "winreg.SaveKey", "winreg.LoadKey")
NETWORK = ("socket.", "urllib.", "http.client.", "ftplib.", "smtplib.", "poplib.", "imaplib.", "nntplib.", "telnetlib.",
           "winreg.ConnectRegistry", "webbrowser.")
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
W_ACCESS = 0x10000000 | 0x40000000 | 0x10000 | 0x40000 | 0x80000 | 0x2 | 0x4 | 0x10 | 0x40 | 0x100


def _plain(path):
    path = os.fsdecode(path)
    if path.startswith("\\\\?\\"):
        path = path[4:]
    return os.path.normcase(os.path.abspath(path))


def lock(own_folder=None):
    """From now on only `own_folder` can be changed (nothing at all if None)."""
    own = _plain(own_folder) + os.sep if own_folder else None
    explorer = os.path.normcase(os.path.join(os.environ["SystemRoot"], "explorer.exe"))
    programs = {explorer, os.path.normcase(sys.executable), os.path.normcase(getattr(sys, "_base_executable", sys.executable))}
    sys.dont_write_bytecode = True

    def refuse(what):
        raise PermissionError(13, f"Disk View is view-only: {what} was refused")

    def check(path, what):
        if isinstance(path, int) or path is None:  # an already opened file: it was checked when it was opened
            return
        p = _plain(path)
        if p.rstrip("\\").endswith("\\nul") or p == "nul" or p.startswith("\\\\.\\pipe\\"):
            return
        if not own or not (p + os.sep).startswith(own):
            refuse(what)

    def watch(event, args):
        if event == "open":
            path, mode, flags = args
            if (isinstance(mode, str) and set(mode) & set("wax+")) or (isinstance(flags, int) and flags & WRITING):
                check(path, "changing a file")
        elif event in CHANGES:
            for i in CHANGES[event]:
                check(args[i], event)
        elif event.startswith(NETWORK) and event != "socket.gethostname":
            raise PermissionError(13, f"Disk View never uses the network: {event} was refused")
        elif event.startswith(NEVER):
            refuse(event)
        elif event == "_winapi.CreateFile":
            if args[1] & W_ACCESS:
                check(args[0], "changing a file")
        elif event == "subprocess.Popen" or event == "_winapi.CreateProcess":
            app = args[0]
            if not app:
                line = args[1] if isinstance(args[1], str) else (list(args[1]) or [""])[0]
                app = line[1:].split('"')[0] if line.startswith('"') else line.split(" ")[0]
            if os.path.normcase(str(app)) not in programs:
                refuse("starting another program")
    sys.addaudithook(watch)
