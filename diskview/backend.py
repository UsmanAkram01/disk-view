"""What the page can ask for. pywebview hands calls straight to Python: no server, no port, nothing to connect to."""
import logging
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .engine import Problem

UI_URL = (Path(__file__).resolve().parent / "ui" / "index.html").as_uri()
log = logging.getLogger("diskview")


def answer(engine, path, body):
    if path == "state":
        return engine.state()
    if path == "view":
        return engine.view(body)
    if path == "scan":
        if not isinstance(body.get("drive"), str):
            raise Problem("Bad request.")
        engine.start(body["drive"])
        return {"ok": True}
    if path == "cancel":
        engine.cancel()
        return {"ok": True}
    if path == "unread":
        return engine.unread(body.get("drive"))
    if path == "reveal":
        return engine.reveal(body)
    if path == "copy":
        return engine.copy_path(body)
    if path == "settings":
        return engine.set_settings(body)
    if path == "recycle":
        return engine.recycle(body)
    raise Problem("Not found.", 404)


def dispatch(engine, path, body):
    """(status, data). Never raises: a bug becomes a message in the window and a line in the log."""
    try:
        if not isinstance(body, dict):
            raise Problem("Bad request.")
        return 200, answer(engine, path, body)
    except Problem as e:
        return e.code, {"error": str(e)}
    except Exception as e:  # noqa: BLE001
        log.exception("request failed: %s", path)
        return 500, {"error": f"Something went wrong: {type(e).__name__}. Details are in the log."}


def is_ui_page(url):
    """True only for the app's own index.html."""
    if not isinstance(url, str):
        return False
    u = urlsplit(url)
    if u.scheme.lower() != "file" or u.netloc:
        return False

    def norm(p):
        return os.path.normcase(os.path.normpath(unquote(p).lstrip("/")))
    return norm(u.path) == norm(urlsplit(UI_URL).path)


class Bridge:
    """The page sees exactly one function, pywebview.api.call (names starting with _ are not exposed)."""

    def __init__(self, engine, current_url):
        self._engine, self._url = engine, current_url

    def call(self, path, body=None):
        if not is_ui_page(self._url()):
            return {"status": 403, "data": {"error": "Not allowed."}}
        status, data = dispatch(self._engine, path, body)
        return {"status": status, "data": data}
