"""Thin, read-only wrappers around the Windows file APIs.

Directory listings come from GetFileInformationByHandleEx(FileIdBothDirectoryInfo). Unlike os.scandir it also returns
the space really allocated on disk and the file id, which is what lets hard-linked files be counted once.
"""
import ctypes
import os
import struct
import time
from ctypes import wintypes as w

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
k32.CreateFileW.restype = w.HANDLE
k32.CloseHandle.argtypes = [w.HANDLE]
k32.GetFileInformationByHandleEx.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
k32.GetFileInformationByHandleEx.restype = w.BOOL
k32.GetDriveTypeW.argtypes = [w.LPCWSTR]
k32.GetVolumeInformationW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD),
                                      ctypes.POINTER(w.DWORD), w.LPWSTR, w.DWORD]
k32.SetErrorMode(1)  # no "insert a disk" pop-ups for empty card readers

INVALID = ctypes.c_void_p(-1).value
A_DIR, A_SPARSE, A_REPARSE, A_COMPRESSED, A_RECALL_OPEN = 0x10, 0x200, 0x400, 0x800, 0x40000
NAME_SURROGATE = 0x20000000  # symlinks and junctions: the data lives somewhere else
E_NOT_FOUND = (2, 3)
E_DRIVE_GONE = (21, 55, 1006, 1112, 1117, 1167)
E_UNSUPPORTED = (1, 50, 87, 124)
_ENTRY = struct.Struct("<I4xq8xq8xqqIII28xq")
_NAME_AT = _ENTRY.size
EPOCH = 11644473600


def error(code, path):
    return OSError(None, ctypes.FormatError(code).strip(), path, code)


LIST, DETAILS = 0x1, 0x80  # list a folder's names; read a file's size and dates


def open_to_look(path, access, flags=0x02000000):
    """The only place the app opens anything itself. It can't ask for file contents or for any right to change or delete,
    and 3 = "open existing" can't create anything."""
    if access not in (0, LIST, DETAILS):
        raise PermissionError("Disk View is view-only")
    return k32.CreateFileW(path, access, 7, None, 3, flags, None)


def list_dir(path, buf):
    """Yield (name, attributes, logical, allocated, stamp, file_id, reparse_tag). `stamp` is the later of created and
    modified (unix seconds): an old file unpacked yesterday is new to this disk. Raises OSError with .winerror."""
    h = open_to_look(path, LIST)
    if h == INVALID:
        raise error(ctypes.get_last_error(), path)
    out = []
    try:
        unpack = _ENTRY.unpack_from
        while True:
            if not k32.GetFileInformationByHandleEx(h, 10, buf, len(buf)):
                code = ctypes.get_last_error()
                if code == 18:  # no more files
                    return out
                raise error(code, path)
            raw = buf.raw
            at = 0
            while True:
                nxt, made, wrote, logical, alloc, attr, nlen, tag, fid = unpack(raw, at)
                start = at + _NAME_AT
                name = str(raw[start:start + nlen], "utf-16-le", "surrogatepass")
                if name != "." and name != "..":
                    out.append((name, attr, logical, alloc, (made if made > wrote else wrote) // 10000000 - EPOCH, fid,
                                tag if attr & A_REPARSE else 0))
                if not nxt:
                    break
                at += nxt
    finally:
        k32.CloseHandle(h)


def allocated(path):
    """Space a file really takes, asked of the file itself. None if it can't be asked. Never downloads cloud files."""
    h = open_to_look(path, DETAILS, 0x02200000)
    if h == INVALID:
        return None
    try:
        info = (ctypes.c_int64 * 3)()  # FILE_STANDARD_INFO: allocated, logical, links + flags
        return info[0] if k32.GetFileInformationByHandleEx(h, 1, info, 24) else None
    finally:
        k32.CloseHandle(h)


def volume(root):
    """(label, filesystem, serial) of a drive root such as 'C:\\\\', or None if it isn't ready."""
    label, fs, serial = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261), w.DWORD(0)
    if not k32.GetVolumeInformationW(root, label, 261, ctypes.byref(serial), None, None, fs, 261):
        return None
    return label.value, fs.value, serial.value


def spins(path):
    """True for a hard disk with moving parts, False for an SSD or when Windows can't say. Asks the device, reads no data."""
    h = open_to_look("\\\\.\\" + path[:2], 0, 0)
    if h == INVALID:
        return False
    try:
        ask, got, n = (w.DWORD * 3)(7, 0, 0), (w.DWORD * 3)(), w.DWORD(0)  # StorageDeviceSeekPenaltyProperty
        ok = k32.DeviceIoControl(w.HANDLE(h), 0x2D1400, ask, 12, got, 12, ctypes.byref(n), None)
        return bool(ok and n.value >= 9 and got[2] & 0xFF)
    finally:
        k32.CloseHandle(h)


def drives():
    """Letters of ready fixed and removable drives."""
    mask, out = k32.GetLogicalDrives(), []
    for i in range(26):
        if mask >> i & 1:
            root = chr(65 + i) + ":\\"
            if k32.GetDriveTypeW(root) in (2, 3) and volume(root):
                out.append(chr(65 + i))
    return out


def copy_text(text):
    """Put text on the clipboard. False if another app keeps it busy."""
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32.GlobalAlloc.restype = k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalAlloc.argtypes = [w.UINT, ctypes.c_size_t]
    k32.GlobalLock.argtypes = k32.GlobalUnlock.argtypes = k32.GlobalFree.argtypes = [ctypes.c_void_p]
    u32.SetClipboardData.argtypes, u32.SetClipboardData.restype = [w.UINT, ctypes.c_void_p], ctypes.c_void_p
    for _ in range(10):
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        raw = text.encode("utf-16-le", "surrogatepass") + b"\0\0"
        mem = k32.GlobalAlloc(2, len(raw))
        if not mem:
            return False
        ctypes.memmove(k32.GlobalLock(mem), raw, len(raw))
        k32.GlobalUnlock(mem)
        u32.EmptyClipboard()
        if u32.SetClipboardData(13, mem):  # Windows owns the memory from here on
            return True
        k32.GlobalFree(mem)
        return False
    finally:
        u32.CloseClipboard()


def long_path(path):
    return path if path.startswith("\\\\") else "\\\\?\\" + os.path.normpath(path)
