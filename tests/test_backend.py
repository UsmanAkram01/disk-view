import json

from diskview import backend
from diskview.engine import Engine
from diskview.store import Store
from tests.util import DiskCase, MB


class Backend(DiskCase):
    def setUp(self):
        super().setUp()
        self.put("a\\x.bin", MB)
        self.e = Engine(Store(self.data), {"T": self.root})

    def ask(self, path, body=None):
        return backend.dispatch(self.e, path, {} if body is None and path != "view" else body)

    def test_only_the_apps_own_page_gets_answers(self):
        for url, ok in [(backend.UI_URL, True), (backend.UI_URL.upper().replace("FILE", "file"), True), (None, False),
                        ("https://example.com/index.html", False), (backend.UI_URL.replace("index", "other"), False),
                        ("file://server/share/index.html", False)]:
            got = backend.Bridge(self.e, lambda: url).call("state", {})["status"]
            self.assertEqual(got, 200 if ok else 403, url)

    def test_junk_gets_an_error_not_a_crash(self):
        self.ask("scan", {"drive": "T"})
        self.e.wait()
        for path, body in [("view", None), ("view", []), ("view", "x"), ("view", 5), ("view", {}),
                           ("view", {"drive": ["T"]}), ("view", {"drive": "T", "id": 10 ** 30}),
                           ("view", {"drive": "T", "id": -1}), ("view", {"drive": "T", "id": True}),
                           ("view", {"drive": "T", "n": 0}), ("view", {"drive": "T", "n": "8"}),
                           ("view", {"drive": "T", "mode": []}), ("view", {"drive": "T", "mode": "search", "text": 5}),
                           ("scan", {"drive": 5}), ("scan", {"drive": "Q"}), ("unread", {}),
                           ("reveal", {"drive": "T", "gen": 99, "id": 1}), ("nope", {})]:
            code, r = self.ask(path, body)
            json.dumps(r)
            self.assertIn(code, (400, 404, 409), (path, body, r))
            self.assertTrue(r["error"])

    def test_whole_round_trip(self):
        self.assertIsNone(self.ask("state", {})[1]["drives"][0]["scan"])
        self.assertEqual(self.ask("view", {"drive": "T"})[0], 404)
        self.assertEqual(self.ask("scan", {"drive": "T"})[0], 200)
        self.e.wait()
        code, v = self.ask("view", {"drive": "T"})
        self.assertEqual((code, v["items"][0]["name"], v["items"][0]["size"]), (200, "a", MB))
        self.assertEqual(self.ask("state", {})[1]["running"], None)

    def test_a_bug_becomes_a_message(self):
        self.e.state = lambda: 1 / 0
        code, r = self.ask("state", {})
        self.assertEqual(code, 500)
        self.assertIn("ZeroDivisionError", r["error"])
