"""The fast scan: a tiny separate program (fastscan/FastScan.cs) reads the drive's own index of files. Only it runs as
admin, only after the user agrees in Windows' prompt, and it can do nothing but read. It talks to us through a one-way
pipe that only we can listen to and that carries nothing back.
"""
import _winapi
import ctypes
import os
import secrets
import struct
import sys
import time
from array import array
from ctypes import wintypes as w

from .tree import Tree


class NotFast(Exception):
    """The fast scan isn't possible here; the text says why. The normal scan always is."""


def program():
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "fastscan",
                        "Disk View fast scan.exe")


class _Run(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR), ("lpFile", w.LPCWSTR),
                ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD),
                ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]


def ask_windows(letter, pipe, verb="runas"):
    """Start the reader through Windows' admin prompt. Returns a process handle. Waits until the user has answered."""
    from .instance import find_window
    shell, ole = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("ole32")
    ole.CoInitializeEx(None, 2)
    try:
        r = _Run(ctypes.sizeof(_Run), 0x40 | 0x400, find_window(os.getpid()), verb, program(), f"{letter} {pipe}", None, 0)
        if not shell.ShellExecuteExW(ctypes.byref(r)):
            code = ctypes.get_last_error()
            raise NotFast("You said no to the admin prompt." if code == 1223 else f"Windows couldn't start the fast scan ({ctypes.FormatError(code).strip()}).")
        return r.hProcess
    finally:
        ole.CoUninitialize()


class Unpacker:
    """Turns the reader's messages into a Tree. Checks everything: a short or odd message is an error, never a short total."""

    def __init__(self, letter, progress=lambda done, total: None):
        self.letter, self.progress = letter, progress
        self.raw, self.data, self.size, self.done = bytearray(), [], 0, False

    def feed(self, chunk):
        self.raw += chunk
        at = 0
        while len(self.raw) - at >= 5:
            n = struct.unpack_from("<i", self.raw, at + 1)[0]
            if not 0 <= n <= 1 << 20:
                raise NotFast("The fast scan sent something unexpected.")
            if len(self.raw) - at < 5 + n:
                break
            kind, body = self.raw[at], bytes(memoryview(self.raw)[at + 5:at + 5 + n])
            at += 5 + n
            if kind == ord("D"):
                self.data.append(body)
            elif kind == ord("P") and n == 16:
                self.progress(*struct.unpack("<qq", body))
            elif kind == ord("E"):
                raise NotFast(body.decode("utf-8", "replace"))
            elif kind == ord("K"):
                self.done = True
            else:
                raise NotFast("The fast scan sent something unexpected.")
        del self.raw[:at]

    def tree(self):
        if not self.done or self.raw:
            raise NotFast("The fast scan stopped early.")
        whole = memoryview(b"".join(self.data))
        self.data = []
        n, chars, files, torn, orphans, _ = struct.unpack_from("<6q", whole)
        at, t = 48, Tree(self.letter)

        def take(size):
            nonlocal at
            at += size
            if at > len(whole):
                raise NotFast("The fast scan stopped early.")
            return whole[at - size:at]
        names = str(take(chars), "utf-16-le", "surrogatepass").split("\0")
        cols = {}
        for name, kind, size in (("parent", "i", 4), ("size", "q", 8), ("stamp", "q", 8), ("flags", "B", 1), ("first", "i", 4),
                                 ("count", "i", 4), ("ids", "q", 8)):
            cols[name] = array(kind)
            cols[name].frombytes(take(n * size))
        if len(names) != n or at != len(whole):
            raise NotFast("The fast scan's answer doesn't add up.")
        if torn:
            raise NotFast("Windows was busy changing the drive's index.")
        names[0] = self.letter + ":"
        ids = cols.pop("ids")
        t.names, t.nfiles = names, array("i", bytes(4 * n))
        for k, v in cols.items():
            setattr(t, k, v)
        return t, ids, {"files": files, "torn": torn, "orphans": orphans}


def read(letter, stopped, progress, start=ask_windows):
    """(tree, ids, counts). Raises NotFast; returns None if `stopped()` became true."""
    if not os.path.exists(program()):
        raise NotFast("The fast scan program is missing from the app folder.")
    name = "DiskView-" + secrets.token_hex(16)
    # inbound only, one single reader, nobody else may have made this name before, no access over the network
    pipe = _winapi.CreateNamedPipe("\\\\.\\pipe\\" + name, 0x1 | 0x80000 | 0x40000000, 0x8, 1, 0, 1 << 20, 0, 0)
    process, waiting = None, None
    try:
        waiting = _winapi.ConnectNamedPipe(pipe, overlapped=True)
        process = start(letter, name)
        deadline = time.time() + 15
        while _winapi.WaitForSingleObject(waiting.event, 100) != 0:
            if stopped():
                return None
            if time.time() > deadline or _winapi.WaitForSingleObject(process, 0) == 0:
                raise NotFast("The fast scan didn't start properly.")
        waiting = None
        who = w.ULONG()
        if not ctypes.WinDLL("kernel32").GetNamedPipeClientProcessId(w.HANDLE(pipe), ctypes.byref(who)) or \
                who.value != ctypes.WinDLL("kernel32").GetProcessId(w.HANDLE(process)):
            raise NotFast("Something else answered instead of the fast scan.")
        u = Unpacker(letter, progress)
        while True:
            try:
                waiting, _ = _winapi.ReadFile(pipe, 1 << 20, overlapped=True)
                quiet = time.time()
                while _winapi.WaitForSingleObject(waiting.event, 100) != 0:
                    if stopped():
                        return None
                    if time.time() - quiet > 60:
                        raise NotFast("The fast scan stopped answering.")
                n, _ = waiting.GetOverlappedResult(True)
                got = waiting.getbuffer()
                waiting = None
            except OSError as e:
                waiting = None
                if e.winerror == 109:  # the other side is finished
                    break
                raise
            u.feed(got[:n])
        return None if stopped() else u.tree()
    finally:
        if waiting:
            waiting.cancel()
        _winapi.CloseHandle(pipe)  # the reader notices and exits
        if process:
            _winapi.CloseHandle(process)
