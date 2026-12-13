"""(2026-12-13, Hurami: co-op Pankration fights in the hub and friends' worlds) a world's Pankration ladder places, a
match booked there, what its ladders owe you and your monster's defending snapshot stay in that world; reflectors (items),
Pit wins and an unconfirmed result travel. No database needed.
Run from the kit:  python dev/coop-tests/test_passport_pankration_vars.py"""
import os
import sys
import unittest

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)
import launcher_passport as pp          # noqa: E402

STAY = ("[Pankration]Booked", "[Pankration]Challenge", "[Pankration]ChallengeWho", "[Pankration]Ladder",
        "[Pankration]LadderBest1", "[Pankration]LadderSeen", "[Pankration]LadderBlock", "[Pankration]LadderDrop",
        "[Pankration]LadderPower", "[Pankration]OwedGil", "[Pankration]OwedJettons", "[Pankration]OwedTitles",
        "[Pankration]OwedTrophy", "[Pankration]Special", "[Pankration]SpecialPower", "[Pankration]SpecialDrop",
        "[PitMine]Monster", "[PitMine]Name", "[PitMine]Exp", "[PitMine]Record", "[PitMine]Skill3")
GO = ("[Pankration]Result", "[Pankration]ResultExp", "[Pankration]Wins", "[Pankration]OfficialWeek",
      "[Pankration]ExtraSlot", "[Pankration]CoinsHint")


class PankrationVars(unittest.TestCase):
    def test_world_vars_stay(self):
        for name in STAY:
            self.assertTrue(pp._is_world_var(name), name)

    def test_the_rest_travels(self):
        for name in GO:
            self.assertFalse(pp._is_world_var(name), name)

    def test_travel_rows(self):
        block = {"cols": ["charid", "varname", "value"],
                 "rows": [[1, name, 5] for name in STAY + GO]}
        names = {r[1] for r in pp._travel_rows("char_vars", block, {})}
        self.assertEqual(names, set(GO))

    def test_older_world_vars_unchanged(self):
        for name in ("[Bots]LS", "[Bot]Friend", "COOP_GUEST", "[YELL]x"):
            self.assertTrue(pp._is_world_var(name), name)
        self.assertFalse(pp._is_world_var("[Quest]Progress"))


if __name__ == "__main__":
    unittest.main()
