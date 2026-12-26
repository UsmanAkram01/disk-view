"""Compiles fastscan/FastScan.cs with the C# compiler that is part of Windows. py -3.15 tools/build_fastscan.py"""
import os
import subprocess

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSC = os.path.join(os.environ["SystemRoot"], "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe")


def build():
    src, exe = os.path.join(PROJ, "fastscan", "FastScan.cs"), os.path.join(PROJ, "fastscan", "Disk View fast scan.exe")
    test = os.path.join(PROJ, "fastscan", "test-only.exe")  # reads disk images, never packed into the app
    for out, more in ((exe, []), (test, ["/define:TEST"])):
        subprocess.run([CSC, "/nologo", "/optimize+", "/platform:x64", "/target:winexe", "/warnaserror+", *more, "/out:" + out, src], check=True)
    return exe


if __name__ == "__main__":
    print(build())
