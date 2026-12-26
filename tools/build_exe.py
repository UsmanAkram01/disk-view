"""Build dist/Disk View/Disk View.exe: one folder with everything inside, nothing to install. py -3.15 tools/build_exe.py
Runs the tests first. Only ever deletes this project's own build/ and dist/ folders."""
import os
import shutil
import subprocess
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "Disk View"
EXCLUDE = ["tkinter", "numpy", "PIL", "matplotlib", "scipy", "pandas", "unittest", "pydoc", "test", "cryptography",
           "PyQt5", "PyQt6", "PySide2", "PySide6", "gi", "cefpython3"]


def add_licences(out):
    """Put the notices next to the exe; stop if something in the build has none."""
    import make_notices
    from PyInstaller.archive.readers import CArchiveReader
    arc, inner = CArchiveReader(os.path.join(out, NAME + ".exe")), os.path.join(out, "_internal")
    found = {m for n in arc.toc if n.endswith(".pyz") for m in arc.open_embedded_archive(n).toc}
    missing = make_notices.uncovered(found | {d for d in os.listdir(inner) if os.path.isdir(os.path.join(inner, d)) and "." not in d})
    if missing:
        raise SystemExit(f"no licence notice for: {', '.join(missing)} (add them to tools/make_notices.py)")
    shutil.copyfile(os.path.join(PROJ, "LICENSE"), os.path.join(out, "LICENSE.txt"))
    shutil.copyfile(make_notices.write(), os.path.join(out, "THIRD-PARTY-LICENSES.txt"))


def main():
    os.chdir(PROJ)
    sys.path.insert(0, os.path.join(PROJ, "tools"))
    import build_fastscan
    reader = build_fastscan.build()
    t = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."], capture_output=True, text=True)
    print("tests:", (t.stdout + t.stderr).strip().splitlines()[-1], flush=True)
    if t.returncode:
        print(t.stdout + t.stderr)
        return 1
    for d in ("build", "dist"):
        full = os.path.realpath(d)
        if os.path.dirname(full) != os.path.realpath(PROJ):
            raise SystemExit(f"refusing to delete {full}: not a folder of this project")
        shutil.rmtree(full, ignore_errors=False) if os.path.isdir(full) else None
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed", "--name", NAME, "--log-level", "WARN",
           "--icon", os.path.join(PROJ, "assets", "app.ico"), "--paths", PROJ, "--hidden-import", "diskview.__main__",
           "--add-data", os.path.join(PROJ, "diskview", "ui") + os.pathsep + "diskview/ui",
           "--add-data", reader + os.pathsep + "fastscan",
           "--workpath", os.path.join("build", "work"), "--specpath", "build", "--distpath", "dist"]
    for m in EXCLUDE:
        cmd += ["--exclude-module", m]
    if subprocess.run(cmd + ["DiskView.pyw"]).returncode:
        return 1
    out = os.path.join(PROJ, "dist", NAME)
    add_licences(out)
    size = sum(os.path.getsize(os.path.join(p, f)) for p, _, fs in os.walk(out) for f in fs)
    print(f"built {out} ({size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
