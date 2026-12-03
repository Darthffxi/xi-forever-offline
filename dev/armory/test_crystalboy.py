"""Crystal Boy phone sync: hub queue + launcher apply into Ashita crystalboy config.
Run: python dev/armory/test_crystalboy.py
"""
import base64
import json
import os
import shutil
import sys
import tempfile
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, KIT)
sys.path.insert(0, os.path.join(KIT, "dev", "armory"))
import armory_service as S  # noqa: E402
import launcher_armory as A  # noqa: E402


OWNER = "owner-test"
PHONE = "phone-test"


class CrystalBoyHub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="xifo-cb-")
        self.arm = S.Armory(self.tmp)
        card = S.clean_card({
            "name": "Tester", "race": 1, "face": 0, "size": 0, "nation": 0, "mjob": 1, "sjob": 0, "mlvl": 10, "slvl": 0,
            "hp": 100, "mp": 0, "jobs": {"WAR": 10}, "equip": [], "crafts": {}, "rank": 1, "fame": {}, "quests": 0,
            "titles": 0, "keyitems": 0, "playtime": 0, "gil": 0, "squad": [], "world": "Test",
            "fishing": {"skill": 0, "rank": 0, "cap": 10, "rods": [], "bait": []},
            "crystalboy": {"device": True, "carts": [{"id": 8105, "name": "Dragonland I"}]},
        })
        with self.arm.lock:
            self.arm.cards["tester"] = {"owner": OWNER, "card": card, "vis": "hidden", "token": "t", "synced": 1}
            self.arm.state["phones"][PHONE] = {"owner": OWNER, "made": 1}
            self.arm.save()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_upload_and_queue(self):
        sav = base64.b64encode(b"\x00\x01\x02\xff" * 8).decode("ascii")
        out = self.arm.crystalboy(OWNER, {
            "id": "cbtest0001", "char": "Tester", "rom": "Dragonland 1.gbc", "title": "DRAGONLAND 1",
            "playtime": 100, "sav": sav, "finished": False,
        })
        self.assertTrue(out.get("ok"))
        reports = self.arm.crystalboy_reports(OWNER)["reports"]
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["title"], "DRAGONLAND 1")
        self.assertEqual(reports[0]["sav"], sav)
        again = self.arm.crystalboy(OWNER, {
            "id": "cbtest0001", "char": "Tester", "rom": "Dragonland 1.gbc", "title": "DRAGONLAND 1",
            "playtime": 100, "sav": sav,
        })
        self.assertTrue(again.get("again"))
        saves = self.arm.crystalboy_saves(OWNER, "Tester")["saves"]
        self.assertEqual(len(saves), 1)
        self.assertEqual(saves[0]["rom"], "Dragonland 1.gbc")
        self.arm.crystalboy_done(OWNER, ["cbtest0001"])
        self.assertEqual(self.arm.crystalboy_reports(OWNER)["reports"], [])


class CrystalBoyApply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="xifo-cb-ashita-")
        self.cfg = {"ashita_dir": self.tmp}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_writes_save_playtime_and_claim(self):
        sav = b"SRAM" + bytes(range(32))
        logs = []
        done = A.apply_crystalboy(self.cfg, [{
            "id": "cb1", "char": "Hero", "rom": "Dragonland 1.gbc", "title": "DRAGONLAND 1",
            "playtime": 8 * 3600, "sav": base64.b64encode(sav).decode("ascii"), "finished": False,
        }], log=logs.append)
        self.assertEqual(done, ["cb1"])
        root = os.path.join(self.tmp, "config", "addons", "crystalboy")
        sav_path = os.path.join(root, "saves", "Hero", "Dragonland 1.sav")
        with open(sav_path, "rb") as handle:
            self.assertEqual(handle.read(), sav)
        play = A._cb_read_playtime(os.path.join(root, "claims", "Hero", "playtime.lua"))
        self.assertEqual(play["DRAGONLAND 1"], 8 * 3600)
        claims = A._cb_claim_keys(os.path.join(root, "claims", "Hero", "claims.lua"))
        self.assertIn("DRAGONLAND 1", claims)
        self.assertTrue(any("Dragonland I" in line for line in logs))

    def test_playtime_keeps_the_higher_value(self):
        root = os.path.join(self.tmp, "config", "addons", "crystalboy", "claims", "Hero")
        os.makedirs(root, exist_ok=True)
        A._cb_write_playtime(os.path.join(root, "playtime.lua"), {"DRAGONLAND 1": 5000})
        A.apply_crystalboy(self.cfg, [{
            "id": "cb2", "char": "Hero", "rom": "Dragonland 1.gbc", "title": "DRAGONLAND 1",
            "playtime": 1200, "sav": "", "finished": False,
        }], log=lambda m: None)
        play = A._cb_read_playtime(os.path.join(root, "playtime.lua"))
        self.assertEqual(play["DRAGONLAND 1"], 5000)


if __name__ == "__main__":
    unittest.main()
