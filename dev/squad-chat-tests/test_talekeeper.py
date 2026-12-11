"""(2026-12-11) squad-chat/talekeeper.py: missions the leader reached, topic order, who is really there."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "squad-chat")))
import talekeeper as T  # noqa: E402


class Story(unittest.TestCase):
    def setUp(self):
        self.story = T.parse_story("windurst:3:0,1,2|zilart:65535:|cop:110:101")

    def test_parse(self):
        self.assertEqual(self.story["windurst"], {"current": 3, "done": [0, 1, 2]})
        self.assertEqual(self.story["zilart"]["done"], [])
        self.assertEqual(T.parse_story("bad||x:y:z")["x"], {"current": T.NO_MISSION, "done": []})

    def test_block_lists_only_reached_missions(self):
        block = T.story_block(self.story)
        self.assertIn(T.mission_name("windurst", 3), block)
        self.assertIn("The Rites of Life", block)
        self.assertNotIn(T.mission_name("windurst", 5), block)
        self.assertEqual(T.story_block({}), "")

    def test_spoiler_refused_reached_allowed(self):
        later = T.mission_name("cop", 128)            # The Mothercrystals, not reached
        self.assertEqual(T.spoiled(f"Can't wait for {later}!", self.story), later)
        self.assertEqual(T.spoiled("The Rites of Life was rough.", self.story), "")

    def test_topic_sources(self):
        profile = {"goal": "find her brother", "hooks": ["owes Kade 500 gil"]}
        kinds = {T.pick_topic(self.story, "Port Windurst", profile, random.Random(i))[0] for i in range(200)}
        self.assertTrue({"zone", "mission", "interest"} <= kinds)
        self.assertEqual(T.pick_topic({}, "", {}, random.Random(1)), ("zone", "Vana'diel"))


class Presence(unittest.TestCase):
    everyone = ["Kade", "Rinonana", "Audi"]

    def test_talking_to_an_absent_mate(self):
        present = ["Rinonana"]
        self.assertEqual(T.addresses_absent("Kade, you ready?", present, self.everyone), "Kade")
        self.assertEqual(T.addresses_absent("Thanks Audi, that was close.", present, self.everyone), "Audi")
        self.assertEqual(T.addresses_absent("Kade is right here with us.", present, self.everyone), "Kade")

    def test_missing_them_is_fine(self):
        present = ["Rinonana"]
        self.assertEqual(T.addresses_absent("Wish Kade were here for this.", present, self.everyone), "")
        self.assertEqual(T.addresses_absent("Rinonana, watch the left!", present, self.everyone), "")

    def test_absent_block(self):
        self.assertIn("Kade", T.absent_block(["Rinonana"], self.everyone))
        self.assertEqual(T.absent_block(self.everyone, self.everyone), "")


class Groups(unittest.TestCase):
    talk = {"Kade": 1.5, "Rino": 1.0, "Shy": 0.2, "Audi": 2.0}.get

    def test_group_words(self):
        for line in ("hey y'all", "you guys rock", "hi", "o/", "thanks all!", "@all pull", "morning everyone"):
            self.assertTrue(T.is_group_line(line), line)
        for line in ("is that all?", "nice pull", "Kade what time is it", "the party is fun"[:0] or "gj"):
            self.assertFalse(T.is_group_line(line), line)

    def test_chain_named_first_silent_out_capped(self):
        present = ["Kade", "Rino", "Shy", "Audi"]
        for seed in range(20):
            chain = T.plan_chain(present, "hey everyone, Rino too", self.talk, 3, random.Random(seed))
            self.assertEqual(chain[0], "Rino")
            self.assertNotIn("Shy", chain)
            self.assertEqual(len(chain), 3)
            self.assertEqual(len(set(chain)), 3)
        self.assertEqual(T.plan_chain(present, "Shy, you two", self.talk, 1, random.Random(1)), ["Shy"])  # named, even if quiet

    def test_heard(self):
        self.assertEqual(T.heard_block([]), "")
        self.assertIn("Kade: hey!", T.heard_block([("Kade", "hey!")]))
        self.assertTrue(1.5 <= T.chain_gap(random.Random(2)) <= 4.0)


class Memory(unittest.TestCase):
    mates = {"Kade", "Rino"}

    def test_weights(self):
        L = "Hurami"
        self.assertEqual(T.line_weight(L, "", L, self.mates), T.W_LEADER)
        self.assertEqual(T.line_weight("Kade", L, L, self.mates), T.W_REPLY)
        self.assertEqual(T.line_weight("Kade", "Rino", L, self.mates), T.W_BANTER)
        self.assertEqual(T.line_weight("Kade", "narrator", L, self.mates), T.W_EVENT)
        self.assertEqual(T.line_weight("Aldric", "", L, self.mates), T.W_OTHER)

    def test_banter_fades_leader_stays(self):
        now = 100000.0
        leader = {"who": "Hurami", "text": "we promised Ayame", "w": 1.0, "at": now - 3600}
        banter = [{"who": "Kade", "text": f"b{i}", "w": 0.2, "at": now - 1800 - i} for i in range(30)]
        kept = T.select_recent([leader] + banter, now, 12)
        self.assertEqual(kept, [leader])                      # half-hour-old banter has faded away entirely
        fresh = [{"who": "Kade", "text": f"f{i}", "w": 0.2, "at": now - i} for i in range(20)]
        kept = T.select_recent([leader] + fresh, now, 12)
        self.assertIn(leader, kept)                           # never pushed out by a flood of fresh banter
        self.assertEqual(len(kept), 12)
        self.assertEqual(kept[0], leader)                     # still in the order it was said

    def test_old_lines_without_weights(self):
        self.assertEqual(T.strength({"text": "x"}, 5.0), 0.5)
        self.assertEqual(len(T.select_recent([{"text": "a"}, {"text": "b"}], 5.0, 12)), 2)


class Emotes(unittest.TestCase):
    def test_event(self):
        e = T.emote_event("Hurami", "waves")
        self.assertIn("Hurami just waves at you", e)
        self.assertIn("no asterisks", e)


if __name__ == "__main__":
    unittest.main()
