"""Moving one item to the Recycle Bin. Works only while the user has switched it on in Settings, only through Windows' own
Recycle Bin, and refuses whenever Windows would delete for good instead."""
import ctypes
import os
import winreg
from ctypes import wintypes as w

from . import winfs

allowed = False  # set from the Settings switch; every new process (scan helpers too) starts with False


class Refused(Exception):
    pass


class _Op(ctypes.Structure):
    _fields_ = [("hwnd", w.HWND), ("func", w.UINT), ("source", ctypes.c_void_p), ("target", ctypes.c_void_p),
                ("flags", w.WORD), ("aborted", w.BOOL), ("names", ctypes.c_void_p), ("title", w.LPCWSTR)]


def blocked(path, know):
    """Why this item may never be moved, or ''."""
    p = os.path.normcase(os.path.normpath(path))
    parts = p.split("\\")
    if len(parts) < 2 or not parts[1]:
        return "A whole drive can't be moved to the Recycle Bin."
    if parts[1] in ("$recycle.bin", "system volume information", "recovery", "boot", "bootmgr", "bootnxt", "efi", "$winreagent", "$extend", "perflogs", "windowsapps", "msocache", "documents and settings"):
        return "Windows needs this. Disk View won't touch it."
    pl = {k: os.path.normcase(v) for k, v in know.places.items()}
    app = os.path.normcase(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    data = os.path.normcase(os.path.join(know.places["{local}"], "ToolDeck", "DiskView"))
    whole = [pl["{win}"], *(pl["{sys}"] + "\\" + n for n in ("program files", "program files (x86)", "hiberfil.sys", "pagefile.sys", "swapfile.sys")),
             pl["{pd}"], app, data]
    for r in whole:  # the folder itself, anything in it, or a folder that contains it
        if r and (p == r or p.startswith(r + "\\") or r.startswith(p + "\\")):
            return "Windows or installed programs need this. Remove programs in Settings > Apps instead."
    for r in (pl["{home}"], pl["{home}"] + "\\appdata", pl["{local}"], pl["{roam}"], pl["{home}"] + "\\appdata\\locallow"):
        if r and (p == r or r.startswith(p + "\\")):
            return "This holds your whole profile or all your apps' settings. Look inside and pick something smaller."
    if p in personal(pl["{home}"]):
        return "This is one of your main folders. Look inside and pick what you don't need."
    if p == pl["{local}"] + "\\temp":
        return "Running apps keep files in here. Look inside and pick what is old, or use Windows' own Temporary files page."
    if p.count("\\") == 2 and os.path.dirname(p) == os.path.dirname(pl["{home}"]):
        return "This is a whole user profile."
    if len(path) > 250:
        return "The path is too long for the Recycle Bin. Use Explorer."
    if any(x != x.rstrip(" .") for x in path.split("\\")[1:]):
        return "Its name ends in a dot or space, which the Recycle Bin can't handle safely."  # Windows would hit another file
    return ""


def personal(home):
    """Documents, Desktop, Pictures and so on, also when they were moved to another drive or into OneDrive."""
    out = {home + "\\" + n for n in ("documents", "desktop", "downloads", "pictures", "music", "videos", "onedrive", "saved games",
                                    "contacts", "favorites", ".ssh")}
    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                v = winreg.EnumValue(k, i)[1]
                if isinstance(v, str):
                    out.add(os.path.normcase(os.path.normpath(winreg.ExpandEnvironmentStrings(v))))
    except OSError:
        pass
    return out


def holds_windows(tree, i):
    """Any Windows installation, on any drive: not from inside it, and not a folder that contains one."""
    for k, n in enumerate(tree.names):
        if n.lower() == "ntoskrnl.exe" and tree.names[tree.parent[k]].lower() == "system32":
            top = tree.parent[tree.parent[k]]
            if tree.inside(i, top) or tree.inside(top, i):
                return "There is a Windows installation here. Disk View won't touch it."
    return ""


def bin_problem(path, size):
    """Why Windows would delete this for good instead of keeping it in the bin, or ''."""
    root = path[:2] + "\\"
    if winfs.k32.GetDriveTypeW(root) != 3:
        return "This drive has no Recycle Bin, so it would be deleted for good. Disk View doesn't do that."
    name = ctypes.create_unicode_buffer(64)
    if not winfs.k32.GetVolumeNameForVolumeMountPointW(root, name, 64):
        return "Windows didn't say whether this drive has a Recycle Bin."
    guid = name.value[name.value.index("{"):name.value.index("}") + 1]
    base = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + "\\Volume\\" + guid) as k:
            if winreg.QueryValueEx(k, "NukeOnDelete")[0]:
                return "The Recycle Bin is switched off for this drive, so it would be deleted for good. Disk View doesn't do that."
            most = winreg.QueryValueEx(k, "MaxCapacity")[0]
    except OSError:
        return "Windows hasn't set up a Recycle Bin for this drive yet. Use Explorer."
    if size >= most * (1 << 20):
        return f"It is bigger than this drive's Recycle Bin ({most / 1024:.0f} GB), so it would be deleted for good. Disk View doesn't do that."
    return ""


def move(path, hwnd=None):
    if not allowed:
        raise PermissionError(13, "Disk View is view-only")
    shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    ole.CoInitializeEx(None, 2)
    try:
        names = ctypes.create_unicode_buffer(path + "\0")  # ends with two zeros: exactly one item
        op = _Op(hwnd, 3, ctypes.cast(names, ctypes.c_void_p), None, 0x40 | 0x10 | 0x4000)  # undoable, no second question,
        code = shell.SHFileOperationW(ctypes.byref(op))                                  # but warn before deleting for good
    finally:
        ole.CoUninitialize()
    if op.aborted:
        raise Refused("Nothing was moved.")
    if code or os.path.lexists(path):
        raise Refused("Windows couldn't move it. It may be open in another program, or need admin rights.")
