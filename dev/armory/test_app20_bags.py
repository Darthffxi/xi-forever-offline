"""(2026-12-09, app 2.0) Market > My bags: the armory keeps every bag for the owner only; big syncs go in parts."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
import armory_service as svc
import launcher_armory as la


def card(name="Hurami", bags=None):
    c = {"name": name, "race": 5, "face": 1, "mjob": 3, "mlvl": 43, "jobs": {"WHM": 43}}
    if bags is not None:
        c["bags"] = bags
    return c


class Bags(unittest.TestCase):
    def test_kept_and_cleaned(self):
        got = svc.clean_card(card(bags=[{"bag": "Inventory", "items": [[4509, 12, "Distilled Water", 0], [13014, 1, "Leaping Boots", 1],
                                                                        [0, 5, "bad"], ["x", 1], [4509, 0, "none"]]},
                                        {"bag": "XITrove", "items": []}, "junk"]))
        self.assertEqual(got["bags"], [{"bag": "Inventory", "items": [[4509, 12, "Distilled Water", 0], [13014, 1, "Leaping Boots", 1]]}])

    def test_not_public(self):
        got = svc.clean_card(card(bags=[{"bag": "Inventory", "items": [[4509, 1, "Distilled Water"]]}]))
        self.assertNotIn("bags", svc.public_card(got))

    def test_capped(self):
        many = [[4096 + i % 500, 1, "x", 0] for i in range(3000)]
        got = svc.clean_card(card(bags=[{"bag": "Inventory", "items": many}, {"bag": "Mog Safe", "items": many}]))
        self.assertEqual(sum(len(b["items"]) for b in got["bags"]), svc.BAG_STACKS)

    def test_old_card_without_bags(self):
        self.assertNotIn("bags", svc.clean_card(card()))


class Parts(unittest.TestCase):
    def test_parts(self):
        big = [{"name": "C%d" % i, "pad": "x" * 150000} for i in range(6)]
        parts = la.sync_parts(big, limit=380 * 1024)
        self.assertEqual([len(p) for p in parts], [2, 2, 2])
        self.assertEqual([c["name"] for p in parts for c in p], ["C%d" % i for i in range(6)])
        self.assertEqual(len(la.sync_parts([{"name": "huge", "pad": "x" * 500000}])), 1)
        self.assertEqual(la.sync_parts([]), [])


class CardBags(unittest.TestCase):
    def test_build_card_lists_every_bag(self):
        sys.path.insert(0, os.path.join(HERE, "..", "craftzilla"))
        import test_app_trove as TT
        conn = TT.world()
        saved = la._has
        la._has = lambda cur, table: bool(cur.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchall())
        self.addCleanup(setattr, la, "_has", saved)
        c = la.build_card(conn, 1, craft=TT.Z.CRAFT_WORLD, trove=True)
        names = [b["bag"] for b in c["bags"]]
        self.assertEqual(names[-1], "XITrove")
        self.assertTrue(all(r[0] != la.GIL for b in c["bags"] for r in b["items"]))
        trove = {r[0]: r[1] for r in c["bags"][-1]["items"]}
        self.assertEqual(trove.get(640), 35)
        off = la.build_card(conn, 1, craft=TT.Z.CRAFT_WORLD)
        self.assertNotIn("XITrove", [b["bag"] for b in off["bags"]])
        self.assertTrue(svc.clean_card(c)["bags"])


if __name__ == "__main__":
    unittest.main()
