import json
import os
import pathlib
import re

from diskview import settings
from diskview.engine import Engine, Problem
from diskview.store import Store
from tests.util import DiskCase

UI = pathlib.Path(settings.__file__).parent / "ui" / "app.js"


class Settings(DiskCase):
    def engine(self):
        return Engine(Store(self.data), {"T": self.root})

    def test_choices_survive_a_restart(self):
        e = self.engine()
        e.set_settings({"palette": "ember"})
        e.set_settings({"keys": {"search": "Ctrl+K", "back": "Q", "more": "Up", "top": "PageUp", "rescan": "Ctrl+Shift+F12", "fewer": "+"}})
        e.set_settings({"own": {"folder": "#010203", "file": "#ffffff", "sys": "#abcdef"}})
        s = self.engine().settings
        self.assertEqual((s["palette"], s["keys"]["search"], s["own"]["sys"], s["recycle"], s["fast"]), ("ember", "Ctrl+K", "#abcdef", False, False))

    def test_bad_values_are_refused_and_change_nothing(self):
        e = self.engine()
        for bad in ({"palette": "nope"}, {"palette": []}, {"palette": None}, {"own": {"folder": "red"}}, {"own": 5}, {"keys": []}, {"keys": {"format disk": "A"}},
                    {"keys": {"back": "A", "top": "A"}}, {"keys": {"back": "Escape"}}, {"keys": {"back": ""}}, {"keys": {"back": ["A"]}}, {"keys": {"back": "A B"}},
                    {"recycle": 1}, {"something": True}, {"recycle": True, "palette": "nope"}, {"own": {"folder": "#ffffff;}", "file": "#ffffff", "sys": "#ffffff"}}):
            with self.subTest(bad), self.assertRaises(Problem):
                e.set_settings(bad)
        self.assertEqual(e.settings, settings.DEFAULTS)

    def test_one_damaged_setting_does_not_cost_the_others(self):
        os.makedirs(self.data, exist_ok=True)
        pathlib.Path(self.data, "settings.json").write_text(json.dumps({"palette": "candy", "keys": {"back": 5}, "recycle": "yes", "own": [], "x": 1}))
        self.assertEqual(self.engine().settings, settings.DEFAULTS | {"palette": "candy"})

    def test_page_and_app_know_the_same_names(self):
        js = UI.read_text(encoding="utf-8")
        keys = js[js.index("const KEYS = {"):js.index("const NAMED")]
        self.assertEqual(set(re.findall(r"(\w+): \['", keys)), set(settings.ACTIONS))
        for combo in re.findall(r"', '([^']+)'\]", keys):
            self.assertTrue(settings.COMBO.fullmatch(combo), combo)
        pal = js[js.index("const PALETTES = {"):js.index("const coloursOf")]
        self.assertEqual(set(re.findall(r"^  (\w+): \[", pal, re.M)) | {"own"}, set(settings.PALETTES))
