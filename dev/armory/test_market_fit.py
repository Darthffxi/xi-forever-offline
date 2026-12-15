"""(2026-12-14, Dragus: the app's auction house stayed a plain list) launcher_market.fit keeps a snapshot under what the
armory takes (512 KB): stats go first, then the least offered lines with their details; your own lines stay."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import launcher_market as mk


def market(n, stat=60):
    on = [[10000 + i, i % 2, 100 + i, n - i] for i in range(n)]
    return {"at": 1, "fees": {}, "on": on, "sold": [[r[0], r[1], r[2], 5] for r in on],
            "items": {str(r[0]): [12, 1] for r in on}, "names": {str(r[0]): "Some Item Name %d" % i for i, r in enumerate(on)},
            "mine": [["Hurami", 10001, 0, 500, 1]], "sales": [["Hurami", 10002, 0, 400, 1]],
            "info": {str(r[0]): [3, 75, 4194303] for r in on}, "hist": [[r[0], r[1], r[2], 1700000000] for r in on],
            "stats": {str(r[0]): "x" * stat for r in on}}


class Fit(unittest.TestCase):
    def test_small_is_left_alone(self):
        m = market(100)
        self.assertIs(mk.fit(m), m)

    def test_stats_go_first(self):
        m = market(2500)
        f = mk.fit(m)
        self.assertLessEqual(mk._size(f), mk.MAX_SEND)
        self.assertEqual(len(f["on"]), 2500)                       # every line still there
        self.assertLess(len(f["stats"]), 2500)
        self.assertIn(str(10000), f["stats"])                      # the most offered keep theirs
        self.assertEqual(len(f["info"]), 2500)

    def test_big_is_trimmed_to_fit(self):
        m = market(4000)
        f = mk.fit(m)
        self.assertLessEqual(mk._size(f), mk.MAX_SEND)
        self.assertLess(len(f["on"]), 4000)
        self.assertEqual(f["on"][0], m["on"][0])                   # the most offered stay
        kept = {str(r[0]) for r in f["on"]}
        self.assertTrue(set(f["info"]) <= kept)
        self.assertEqual(f["mine"], m["mine"])                     # your own listings and sales stay
        self.assertEqual(f["sales"], m["sales"])
        self.assertEqual(len(m["on"]), 4000)                       # the original is not changed


if __name__ == "__main__":
    unittest.main()
