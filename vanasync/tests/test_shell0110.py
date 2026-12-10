"""(0.11.0, JØ's Theme-Shaped Window handoff) the themed window: shared settings, the Themed / Standard switch, where the
window opens, and the launcher's fallback to the standard window."""
import http.client
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import server  # noqa: E402
import shell_host  # noqa: E402


class WindowPrefsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.prefs = server.WindowPrefs(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_shape_defaults_to_standard(self):
        self.assertEqual(self.prefs.shape(), "standard")
        self.prefs.set_shape("themed")
        self.assertEqual(self.prefs.shape(), "themed")
        with self.assertRaises(ValueError):
            self.prefs.set_shape("round")
        (Path(self.temp.name) / "window.json").write_text("not json", encoding="utf-8")
        self.assertEqual(self.prefs.shape(), "standard")

    def test_newer_settings_win(self):
        self.assertTrue(self.prefs.set_prefs({"savedAt": 200, "prefs": {"theme": "vsr"}}))
        self.assertFalse(self.prefs.set_prefs({"savedAt": 100, "prefs": {"theme": "nox"}}))   # an older copy
        self.assertEqual(self.prefs.prefs()["prefs"]["theme"], "vsr")
        with self.assertRaises(ValueError):
            self.prefs.set_prefs({"savedAt": True, "prefs": {}})
        with self.assertRaises(ValueError):
            self.prefs.set_prefs({"savedAt": 5, "prefs": []})


class EndpointTests(unittest.TestCase):
    def setUp(self):
        import threading
        self.temp = tempfile.TemporaryDirectory()
        self.server = server.Server(0, Path(self.temp.name), bundled=False)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def call(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-VanaSync": "1"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=headers)
        r = c.getresponse()
        out = r.status, json.loads(r.read() or b"null")
        c.close()
        return out

    def test_switch_asks_the_launcher_once(self):
        self.assertEqual(self.call("GET", "/api/window")[1], {"shape": "standard", "themedAvailable": False})
        status, answer = self.call("POST", "/api/window", {"shape": "themed", "reopen": True})
        self.assertEqual((status, answer["shape"]), (200, "themed"))
        self.assertEqual(self.server.game.take_window(), "reopen")
        self.assertIsNone(self.server.game.take_window())

    def test_settings_round_trip(self):
        self.assertEqual(self.call("GET", "/api/prefs")[1], {})
        self.call("POST", "/api/prefs", {"savedAt": 10, "prefs": {"theme": "musicbox", "windowSizes": {"musicbox": [500, 800]}}})
        got = self.call("GET", "/api/prefs")[1]
        self.assertEqual(got["prefs"]["windowSizes"], {"musicbox": [500, 800]})
        self.assertEqual(self.call("POST", "/api/window", {"shape": "oval"})[0], 400)

    def test_shell_script_is_served(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/shell.js", headers={"Origin": f"http://127.0.0.1:{self.port}"})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertIn(b"export class Shell", r.read())
        c.close()


class WhereItOpens(unittest.TestCase):
    SCREENS = [(0, 0, 1920, 1080)]

    def test_saved_place_kept_when_reachable(self):
        self.assertEqual(shell_host.visible_spot({"x": 100, "y": 50, "width": 500, "height": 800}, self.SCREENS),
                         (100, 50, 500, 800))

    def test_unplugged_monitor_brings_it_back(self):
        x, y, w, h = shell_host.visible_spot({"x": 3000, "y": 50, "width": 500, "height": 800}, self.SCREENS)
        self.assertEqual((x, y, w, h), (710, 140, 500, 800))

    def test_nothing_saved_or_too_small(self):
        self.assertEqual(shell_host.visible_spot({}, self.SCREENS)[2:], shell_host.DEFAULT_SIZE)
        self.assertEqual(shell_host.visible_spot({"width": 10, "height": 10}, self.SCREENS)[2:], shell_host.DEFAULT_SIZE)
        self.assertEqual(shell_host.visible_spot({"width": 5000, "height": 5000}, self.SCREENS)[2:], (1920, 1080))

    def test_no_webview_exits_3(self):
        import builtins
        real = builtins.__import__

        def blocked(name, *args, **kwargs):
            if name == "webview":
                raise ImportError("no pywebview here")
            return real(name, *args, **kwargs)

        builtins.__import__ = blocked
        try:
            self.assertEqual(shell_host.main(["shell_host.py", "http://127.0.0.1:1/", tempfile.gettempdir()]), 3)
        finally:
            builtins.__import__ = real


class LauncherFallback(unittest.TestCase):
    """The themed window that cannot start gives way to the standard window, for the session."""

    def test_fallback(self):
        import launcher_vanasync as lv

        class Game:
            def __init__(self):
                self.lock = __import__("threading").Lock()
                self.page_at = None

            def ensure(self):
                return False

            def page_since(self, moment):
                return False

            def closed_on_purpose(self):
                return True          # the standard page said bye when it was switched away

        class Proc:
            def __init__(self, code):
                self.code = code

            def poll(self):
                return self.code

        class Win:
            themed_available = True

            def shape(self):
                return "themed"

        p = lv.Player.__new__(lv.Player)
        p.log = lambda *a: None
        p.server = type("S", (), {"game": Game(), "window": Win()})()
        p.window, p.themed, p.themed_failed = Proc(3), True, False
        p.launched_at, p.last_watch, p.grace_until = time.monotonic(), None, 0.0
        p.next_try, p.gave_up, p.closed_by_user, p.recovering = None, False, False, False
        opened = []
        p.open_window = lambda **kw: opened.append(p.want_themed())
        p.watch()
        self.assertTrue(p.themed_failed)
        self.assertEqual(opened, [False])        # the standard window, although the setting still says themed


if __name__ == "__main__":
    unittest.main()
