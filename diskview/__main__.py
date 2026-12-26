"""Start Disk View: one window that talks to Python directly."""
import json
import logging
import logging.handlers
import os
import sys

from . import APP_NAME, APP_VERSION


def main(run_window=None):
    from .store import Store, data_dir
    folder = data_dir()
    h = logging.handlers.RotatingFileHandler(os.path.join(folder, "diskview.log"), maxBytes=500_000, backupCount=1,
                                             encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[h], format="%(asctime)s %(levelname)s %(message)s")
    if sys.stdout is None or sys.stderr is None:  # no console: libraries that print must not crash the app
        sys.stdout = sys.stderr = open(os.devnull, "w")
    from . import instance
    lock = instance.acquire()
    if lock is None:  # already open: show that window instead
        logging.info("already running: %s", "showed its window" if instance.bring_forward() else "no window found")
        return
    engine = None
    try:
        if getattr(sys, "frozen", False):  # undo Windows' download mark before .NET loads our DLLs
            from pathlib import Path

            from .unblock import unblock_dlls
            unblock_dlls(Path(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))))
        from . import guard
        guard.lock(folder)  # from here on nothing outside the app's own data folder can be changed
        from .engine import Engine
        # Tests only: scan a made-up folder as if it were a drive, in an off-screen window that a script can drive.
        test = json.loads(os.environ.get("DISKVIEW_TEST", "null"))
        engine = Engine(Store(folder), test and test["roots"])
        instance.write_pid()
        logging.info("%s %s started", APP_NAME, APP_VERSION)
        if run_window is None:
            from .desktop import run_window
        if test:
            import webview
            webview.settings["REMOTE_DEBUGGING_PORT"] = test["port"]
            run_window(engine, x=-4000, y=-4000)
        else:
            run_window(engine)
    finally:
        if engine:
            engine.cancel()
            engine.wait(20)  # never leave in the middle of saving
        instance.remove_pid(os.getpid())
        instance.release(lock)
        logging.info("closed")


def start():
    try:
        main()
    except Exception as e:  # noqa: BLE001 - without a console the user would see nothing at all
        logging.exception("could not start")
        import ctypes
        text = f"Disk View couldn't start.\n\n{e}"
        if "Python.Runtime" in str(e):
            text += ("\n\nOne of its files is missing or blocked, usually by an antivirus. Extract the app again into a new "
                     "folder and start it from there.")
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)
        sys.exit(1)


if __name__ == "__main__":
    start()
