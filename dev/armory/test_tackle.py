"""Tests for the app's shared tackle box (python3 dev/armory/test_tackle.py). Runs a real armory on a free local port."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import armory_service as A  # noqa: E402
from test_armory import card  # noqa: E402

OWNER, OTHER = "a" * 32, "b" * 32
PC, PHONE, STRANGER = "c" * 32, "d" * 32, "e" * 32


class Tackle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.arm = A.Armory(cls.tmp)
        static = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), A.make_handler(cls.arm, static))
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.call("/armory/api/sync", {"cards": [card(), card("Kurami")]}, key=OWNER)
        cls.call("/armory/api/sync", {"cards": [card("Elsewho")]}, key=OTHER)
        for phone, owner in ((PC, OWNER), (PHONE, OWNER), (STRANGER, OTHER)):
            code = cls.call("/armory/api/pair", {}, key=owner)[1]["code"]
            assert cls.call("/armory/api/claim", {"code": code}, phone=phone)[1]["ok"]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    @classmethod
    def call(cls, path, body=None, key=None, phone=None):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["X-Armory-Key"] = key
        if phone:
            headers["X-Armory-Phone"] = phone
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(f"http://127.0.0.1:{cls.port}{path}", data=data, headers=headers,
                                   method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(r, timeout=10) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            text = e.read()
            return e.code, json.loads(text) if text.startswith(b"{") else {}

    def test_1_empty_then_two_devices(self):
        code, out = self.call("/armory/api/tackle?char=Hurami", phone=PC)
        self.assertEqual((code, out["exists"], out["bait"]), (200, False, {}))
        # the PC brings the stock it had and a lure it bought
        code, out = self.call("/armory/api/tackle", {"char": "hurami", "id": "op-pc-0001", "delta": {"17396": 40, "17400": 1}}, phone=PC)
        self.assertEqual(out["bait"], {"17396": 40, "17400": 1})
        # the phone sees it, brings its own stock and uses some
        code, out = self.call("/armory/api/tackle?char=Hurami", phone=PHONE)
        self.assertEqual((out["exists"], out["bait"]["17400"]), (True, 1))
        code, out = self.call("/armory/api/tackle", {"char": "Hurami", "id": "op-ph-0001", "delta": {"17396": 12, "16998": 5}}, phone=PHONE)
        self.assertEqual(out["bait"], {"17396": 52, "17400": 1, "16998": 5})
        code, out = self.call("/armory/api/tackle", {"char": "Hurami", "id": "op-ph-0002", "delta": {"17396": -7}}, phone=PHONE)
        self.assertEqual(out["bait"]["17396"], 45)
        self.assertEqual(self.call("/armory/api/tackle?char=Hurami", phone=PC)[1]["bait"]["17396"], 45)

    def test_2_a_change_counts_once(self):
        first = self.call("/armory/api/tackle", {"char": "Kurami", "id": "op-once-01", "delta": {"17396": 10}}, phone=PC)[1]
        again = self.call("/armory/api/tackle", {"char": "Kurami", "id": "op-once-01", "delta": {"17396": 10}}, phone=PC)[1]
        self.assertEqual((first["bait"], again["bait"], again["rev"]), ({"17396": 10}, {"17396": 10}, first["rev"]))

    def test_3_never_below_zero_and_gone_at_zero(self):
        self.call("/armory/api/tackle", {"char": "Kurami", "id": "op-zero-01", "delta": {"16998": 3}}, phone=PC)
        out = self.call("/armory/api/tackle", {"char": "Kurami", "id": "op-zero-02", "delta": {"16998": -50}}, phone=PHONE)[1]
        self.assertNotIn("16998", out["bait"])

    def test_4_only_your_own_characters_and_paired_phones(self):
        self.assertIn("error", self.call("/armory/api/tackle?char=Hurami", phone=STRANGER)[1])
        self.assertIn("error", self.call("/armory/api/tackle", {"char": "Hurami", "id": "op-bad-001", "delta": {"17396": 99}}, phone=STRANGER)[1])
        self.assertEqual(self.call("/armory/api/tackle?char=Hurami", phone="f" * 32)[0], 403)
        self.assertEqual(self.call("/armory/api/tackle", {"char": "Hurami", "id": "op-bad-002", "delta": {}}, phone="f" * 32)[0], 403)
        self.assertEqual(self.call("/armory/api/tackle?char=Elsewho", phone=STRANGER)[1]["bait"], {})   # boxes are per owner

    def test_5_bad_changes_are_refused(self):
        for body in ({"char": "Hurami", "id": "x", "delta": {"17396": 1}}, {"char": "Hurami", "id": "op-bad-003", "delta": [1]},
                     {"char": "Hurami", "id": "op-bad-004", "delta": {"abc": 1}}, {"char": "Hurami", "id": "op-bad-005", "delta": {"70000": 1}},
                     {"char": "Hurami", "id": "op-bad-006", "delta": {"17396": 100000}}):
            self.assertIn("error", self.call("/armory/api/tackle", body, phone=PC)[1], body)
        self.assertEqual(self.call("/armory/api/tackle?char=Hurami", phone=PC)[1]["bait"]["17396"], 45)

    def test_6_kept_over_a_restart(self):
        again = A.Armory(self.tmp)
        self.assertEqual(again.tackle.get(A.h("owner|" + OWNER), "Hurami")["bait"]["17396"], 45)


if __name__ == "__main__":
    unittest.main()
