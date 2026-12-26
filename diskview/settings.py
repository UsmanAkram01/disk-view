"""The user's choices. Anything unreadable or unexpected falls back to its default, one setting at a time; the defaults for
the switches are the safe ones."""
import re

DEFAULTS = {"recycle": False, "fast": False, "palette": "space", "own": {"folder": "#86adff", "file": "#ffab52", "sys": "#3fcfae"},
            "keys": {}}
PALETTES = ("space", "aurora", "ember", "candy", "clear", "own")
ACTIONS = ("back", "top", "search", "rescan", "settings", "view", "more", "fewer", "straighten", "drive", "explorer")
COLOUR = re.compile(r"#[0-9a-f]{6}")
COMBO = re.compile(r"(Ctrl\+)?(Alt\+)?(Shift\+)?(F([1-9]|1[0-2])|[A-Za-z]{4,10}|Up|Down|Left|Right|End|\S)")


def ok(name, v):
    if name in ("recycle", "fast"):
        return type(v) is bool
    if name == "palette":
        return isinstance(v, str) and v in PALETTES
    if name == "own":
        return isinstance(v, dict) and set(v) == {"folder", "file", "sys"} and all(isinstance(c, str) and COLOUR.fullmatch(c) for c in v.values())
    if name == "keys":  # only what differs from the built-in shortcuts
        return isinstance(v, dict) and set(v) <= set(ACTIONS) and len(set(v.values())) == len(v) and \
            all(isinstance(c, str) and COMBO.fullmatch(c) and c not in ("Escape", "Enter", "Tab") for c in v.values())
    return False


def clean(d):
    d = d if isinstance(d, dict) else {}
    out = {}
    for k, default in DEFAULTS.items():
        try:
            out[k] = d[k] if k in d and ok(k, d[k]) else default
        except TypeError:  # e.g. a list where a word belongs
            out[k] = default
    return out
