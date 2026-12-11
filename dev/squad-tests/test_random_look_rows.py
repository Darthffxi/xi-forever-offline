"""(2026-12-03, Hasuko: "it still says Hume M when I summon them ... the game still thinks they're base Hume Ms"; the
user: the same in the launcher) a Randomized character's mates were made with the row every new mate starts with (a
Hume male), their real look kept apart in [HC]RSLook<id>. These check that the rolled look now reaches the row
(launcher_hardcore.fill_random_squad, launcher_squad.sync_random_looks) and that personality sheets written for the
Hume male are corrected and pointed out (launcher_personality, squad-chat/squad_chat.py).
SQLite in memory stands in for the world database; squad chat runs in a temp folder with no AI.
Run from the kit:  python dev/squad-tests/test_random_look_rows.py"""
import copy
import importlib.util
import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)
import launcher_hardcore as hc          # noqa: E402
import launcher_personality as lp       # noqa: E402
import launcher_squad as sq             # noqa: E402

SPEC = importlib.util.spec_from_file_location("squad_chat_rowlook", os.path.join(KIT, "squad-chat", "squad_chat.py"))
sc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sc)


def world():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE chars (charid INTEGER, charname TEXT)")
    db.execute("CREATE TABLE char_jobs (charid INTEGER, unlocked INTEGER)")
    db.execute("CREATE TABLE char_vars (charid INTEGER, varname TEXT, value INTEGER)")
    db.execute("CREATE TABLE squad_mate (id INTEGER PRIMARY KEY, charid INTEGER, slot INTEGER, name TEXT, race INTEGER, "
               "face INTEGER, nation INTEGER, mjob INTEGER, sjob INTEGER, template INTEGER)")
    db.execute("CREATE TABLE squad_job (squad_id INTEGER, job INTEGER, level INTEGER, exp INTEGER, PRIMARY KEY (squad_id, job))")
    db.execute("CREATE TABLE squad_equip (squad_id INTEGER, job INTEGER, slot INTEGER, itemid INTEGER)")
    db.execute("CREATE TABLE item_equipment (itemId INTEGER, name TEXT)")
    db.executemany("INSERT INTO chars VALUES (?, ?)", [(1, "Fated"), (2, "Ironhide")])
    db.executemany("INSERT INTO char_vars VALUES (?, ?, ?)", [(1, "[HC]Mode", 4), (2, "[HC]Mode", 1)])
    return db


def mate(db, charid, slot, name, race=1, face=0, look=None):
    cur = db.execute("INSERT INTO squad_mate (charid, slot, name, race, face, nation, mjob, sjob, template) "
                     "VALUES (?, ?, ?, ?, ?, 0, 1, 0, 0)", (charid, slot, name, race, face))
    if look is not None:
        db.execute("INSERT INTO char_vars VALUES (?, ?, ?)", (charid, "[HC]RSLook%d" % cur.lastrowid, look))
    return cur.lastrowid


def row(db, mate_id):
    return db.execute("SELECT race, face FROM squad_mate WHERE id = ?", (mate_id,)).fetchone()


class RolledLooksReachTheRows(unittest.TestCase):
    def test_a_squad_fate_fills_has_its_looks_in_its_rows(self):
        db = world()
        made = hc.fill_random_squad(db, 1, random.Random(7))
        self.assertEqual(len(made), hc.RANDOM_SQUAD_SIZE)  # (2026-12-11) nine, though squads hold 18
        races = set()
        for mate_id, race, face in db.execute("SELECT id, race, face FROM squad_mate WHERE charid = 1").fetchall():
            look = db.execute("SELECT value FROM char_vars WHERE charid = 1 AND varname = ?", ("[HC]RSLook%d" % mate_id,)).fetchone()[0]
            self.assertEqual((race, face), (look // 1000, (look // 10) % 100), "the row and the rolled look agree")
            self.assertIn(look % 10, (1, 2, 3))
            self.assertEqual(sq.random_look(db, 1, mate_id), (race, face))
            races.add(race)
        self.assertGreater(len(races), 1, "not all the same race (they were all Hume males on paper)")
        self.assertEqual(sq.sync_random_looks(db, 1), 0, "nothing left to bring up to date")

    def test_the_same_seed_still_rolls_the_same_looks(self):
        # the face and the size are drawn in the order they always were, so a seeded roll did not change
        first, second = world(), world()
        hc.fill_random_squad(first, 1, random.Random(11))
        hc.fill_random_squad(second, 1, random.Random(11))
        looks = lambda db: db.execute("SELECT varname, value FROM char_vars WHERE varname LIKE '[HC]RSLook%' ORDER BY varname").fetchall()
        self.assertEqual(looks(first), looks(second))

        class Watched(random.Random):
            drawn = []

            def randint(self, low, high):
                value = super().randint(low, high)
                if (low, high) in ((0, 15), (1, 3)):
                    self.drawn.append(((low, high), value))
                return value
        db = world()
        hc.fill_random_squad(db, 1, Watched(11))
        self.assertEqual([what for what, _ in Watched.drawn], [(0, 15), (1, 3)] * hc.RANDOM_SQUAD_SIZE, "the face first, then the size")
        faces = [value for what, value in Watched.drawn if what == (0, 15)]
        sizes = [value for what, value in Watched.drawn if what == (1, 3)]
        looks = [value for _, value in db.execute("SELECT id, value FROM squad_mate m JOIN char_vars v ON v.varname = "
                                                  "'[HC]RSLook' || m.id ORDER BY m.id").fetchall()]
        self.assertEqual([(look // 10) % 100 for look in looks], faces)
        self.assertEqual([look % 10 for look in looks], sizes)

    def test_rows_made_before_today_are_brought_up_to_date(self):
        db = world()
        elsa = mate(db, 1, 1, "Elsa", look=7 * 1000 + 12 * 10 + 2)      # a Mithra, face 12
        hruk = mate(db, 1, 2, "Hruk", look=8 * 1000 + 3 * 10 + 1)       # a Galka, face 3
        fresh = mate(db, 1, 3, "Fresh")                                  # not rolled yet
        right = mate(db, 1, 4, "Right", race=4, face=5, look=4 * 1000 + 5 * 10 + 3)
        broken = mate(db, 1, 5, "Broken", look=9 * 1000 + 10)            # no such race
        self.assertEqual(sq.sync_random_looks(db, 1), 2)
        self.assertEqual(row(db, elsa), (7, 12))
        self.assertEqual(row(db, hruk), (8, 3))
        self.assertEqual(row(db, fresh), (1, 0))
        self.assertEqual(row(db, right), (4, 5))
        self.assertEqual(row(db, broken), (1, 0))
        self.assertEqual(sq.sync_random_looks(db, 1), 0, "the second time writes nothing")
        self.assertEqual([m["race"] for m in sq.get_squad(db, 1)], [7, 8, 1, 4, 1])

    def test_a_character_that_is_not_randomized_keeps_the_looks_it_chose(self):
        db = world()
        own = mate(db, 2, 1, "Chosen", race=3, face=9, look=7 * 1000 + 12 * 10 + 2)   # a stray roll from another life
        other = mate(db, 1, 1, "Elsa", look=7 * 1000 + 12 * 10 + 2)
        self.assertEqual(sq.sync_random_looks(db, 2), 0)
        self.assertEqual(row(db, own), (3, 9))
        self.assertEqual(row(db, other), (1, 0), "and another character's mates are not touched")
        # the Randomized character's turn: only its own mates, even with a roll on file under another mate's number
        db.execute("INSERT INTO char_vars VALUES (1, ?, ?)", ("[HC]RSLook%d" % own, 8 * 1000 + 3 * 10 + 1))
        self.assertEqual(sq.sync_random_looks(db, 1), 1)
        self.assertEqual(row(db, other), (7, 12))
        self.assertEqual(row(db, own), (3, 9))


class TheSquadTabUsesThem(unittest.TestCase):
    """The Squad tab is a window, so it is read here, not run."""

    def setUp(self):
        with open(os.path.join(KIT, "launcher_gui.pyw"), encoding="utf-8") as handle:
            self.gui = handle.read()

    def test_the_rows_are_brought_up_to_date_before_the_squad_is_read(self):
        start = self.gui.index("    def load_squad(self")
        body = self.gui[start:self.gui.index("\n    def ", start + 10)]
        self.assertEqual(body.count("sq.sync_random_looks(self.conn, charid)"), 1)
        self.assertLess(body.index("sq.sync_random_looks("), body.index("sq.get_squad("))
        self.assertIn("except Exception", body[body.index("sq.sync_random_looks("):body.index("sq.get_squad(")],
                      "a squad that cannot be brought up to date is still shown")

    def test_the_personality_page_shows_the_note(self):
        start = self.gui.index("    def show_personality(self")
        body = self.gui[start:self.gui.index("\n    def ", start + 10)]
        self.assertIn("lp.written_for_note(found, self._pers_facts()[1])", body)
        self.assertIn("text=other or (", body)


class SheetsWrittenForTheHumeMale(unittest.TestCase):
    def setUp(self):
        self.kit = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.kit, ignore_errors=True)

    def test_the_personality_page_says_when_the_ai_wrote_for_another_race(self):
        ai = dict(lp.new_sheet("Elsa", 1, "WAR", 1), personality="He is a man of few words.", written_by="ai")
        note = lp.written_for_note(ai, 7)
        self.assertIn("for a Hume (male); Elsa is a Mithra.", note)
        self.assertIn("Let the AI write it", note)
        self.assertIsNone(lp.written_for_note(ai, 1), "the same race: nothing to say")
        self.assertIsNone(lp.written_for_note(None, 7))
        self.assertIn("for a Hume (male); Elsa is an Elvaan (female).", lp.written_for_note(ai, 4))
        self.assertIn("Elsa is a Galka.", lp.written_for_note(ai, 8))
        # squad chat has corrected the facts since: its mark keeps the note
        fixed = dict(lp.update_facts(dict(ai), "Elsa", 7, "WAR", 1), written_for="Hume (male)")
        self.assertIn("for a Hume (male); Elsa is a Mithra.", lp.written_for_note(fixed, 7))
        self.assertIsNone(lp.written_for_note(lp.update_facts(dict(ai), "Elsa", 7, "WAR", 1), 7), "facts right, no mark: fine")

    def test_a_sheet_the_player_wrote_is_not_questioned_and_saving_clears_the_mark(self):
        mine = dict(lp.new_sheet("Gregor", 1, "WAR", 1), personality="A Galka of the old mines.", written_by="player")
        self.assertIsNone(lp.written_for_note(mine, 8))
        marked = dict(lp.new_sheet("Elsa", 7, "WAR", 1), personality="Rewritten by hand.", written_by="ai", written_for="Hume (male)")
        lp.save_sheet(self.kit, marked)                       # not by the player (squad chat's own kind of save)
        self.assertEqual(lp.load_sheet(self.kit, "Elsa").get("written_for"), "Hume (male)")
        lp.save_sheet(self.kit, lp.load_sheet(self.kit, "Elsa"), by_player=True)
        saved = lp.load_sheet(self.kit, "Elsa")
        self.assertNotIn("written_for", saved)
        self.assertIsNone(lp.written_for_note(saved, 7))

    def test_a_rewrite_is_asked_for_with_the_race_the_mate_has_now(self):
        lp.save_sheet(self.kit, dict(lp.new_sheet("Elsa", 1, "WAR", 1), personality="He is a man of few words."))
        self.assertEqual(lp.request_ai_sheet(self.kit, "Elsa", 7, "rdm", 14, rewrite=True), "LORE\tElsa\t7\tRDM\t14")
        self.assertEqual(lp.request_ai_sheet(self.kit, "Nobody", 7, "rdm", 14, rewrite=True)[:8], "NEWMATE\t", "no sheet yet: a new one")


class SquadChatCorrectsTheSheet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        sc.BASE, sc.MATES, sc.MEMORY, sc.LOG_DIR, sc.ARCHIVE = base, base / "mates", base / "memory", base / "logs", base / "archive"
        sc.IN_FILE, sc.OUT_FILE, sc.STATE_FILE, sc.LORE_FILE = base / "in.txt", base / "out.txt", base / "state.json", base / "lore.md"
        for directory in (sc.MATES, sc.MEMORY, sc.LOG_DIR, sc.ARCHIVE):
            directory.mkdir(parents=True, exist_ok=True)
        sc.OUT_FILE.write_text("", encoding="utf-8")
        sc.CONFIG = copy.deepcopy(sc.DEFAULT_CONFIG)
        sc.CONFIG["stub"] = True
        sc.LORE = "Vana'diel, 75-era."
        sc.CONTEXT = {"zone": "Southern San d'Oria", "level": 5, "engaged": 0, "party": [], "updated_at": time.time()}
        sc.PROFILES = {}
        for name, by in (("Elsa", "ai"), ("Gregor", "player"), ("Old", None)):
            sheet = {"name": name, "slug": name.lower(), "race": "Hume", "race_id": 1, "sex": "male", "pronouns": "he/him",
                     "job": "WAR", "level": 1, "nation": "San d'Oria", "personality": "He is a man of few words.",
                     "backstory": "He left home young.", "chat_examples": ["Aye."]}
            if by:
                sheet["written_by"] = by
            sc.PROFILES[name] = sheet
            sc.save_profile(sheet, replace=True)
        self.asked = []
        sc.generate_profile = lambda name, race_value, job, level, nation, force=False: self.asked.append((name, race_value, job, level, nation, force))

    def tearDown(self):
        self.tmp.cleanup()

    def notes(self):
        return [line.split("\t", 2)[2] for line in sc.OUT_FILE.read_text(encoding="utf-8").splitlines() if line.startswith("NOTE\t")]

    def test_the_roster_corrects_the_facts_and_says_so_once(self):
        sc.handle_roster("Elsa", "7", "WAR", "1", "San d'Oria")
        elsa = json.loads((sc.MATES / "elsa.json").read_text(encoding="utf-8"))
        self.assertEqual((elsa["race"], elsa["race_id"], elsa["sex"], elsa["pronouns"]), ("Mithra", 7, "female", "she/her"))
        self.assertEqual(elsa["written_for"], "Hume (male)")
        self.assertEqual(elsa["personality"], "He is a man of few words.", "the writing itself is not touched")
        said = " ".join(self.notes())
        self.assertIn("Elsa is a Mithra, but the AI wrote their personality for a Hume (male): !squad lore <slot>", said)
        self.assertEqual(len(self.notes()), 1, "one chat line, not two")
        before = len(self.notes())
        sc.handle_roster("Elsa", "7", "WAR", "1", "San d'Oria")
        sc.handle_roster("Elsa", "8", "WAR", "1", "San d'Oria")          # the player picks a race later (!squad random race)
        self.assertEqual(len(self.notes()), before, "said once")
        self.assertEqual(sc.PROFILES["Elsa"]["written_for"], "Hume (male)", "and the mark still names what it was written for")
        self.assertIn("for a Hume (male); Elsa is a Galka.", lp.written_for_note(sc.PROFILES["Elsa"], 8))

    def test_a_sheet_the_player_wrote_gets_its_facts_and_no_remark(self):
        sc.handle_roster("Gregor", "8", "WAR", "1", "San d'Oria")
        gregor = json.loads((sc.MATES / "gregor.json").read_text(encoding="utf-8"))
        self.assertEqual((gregor["race"], gregor["race_id"]), ("Galka", 8))
        self.assertNotIn("written_for", gregor)
        self.assertEqual(self.notes(), [])

    def test_a_sheet_from_before_sheets_were_marked_counts_as_the_ais(self):
        sc.handle_roster("Old", "4", "WAR", "1", "San d'Oria")
        self.assertEqual(sc.PROFILES["Old"]["written_for"], "Hume (male)")
        self.assertIn("Old is an Elvaan (female)", " ".join(self.notes()))

    def test_no_remark_when_nothing_about_the_race_changed(self):
        sc.handle_roster("Elsa", "1", "WAR", "2", "San d'Oria")           # only the level
        self.assertNotIn("written_for", sc.PROFILES["Elsa"])
        self.assertEqual(self.notes(), [])

    def test_a_rewrite_uses_the_facts_sent_with_it(self):
        sc.handle_line("LORE\tElsa\t7\tRDM\t14")
        self.assertEqual(self.asked[-1], ("Elsa", 7, "RDM", 14, "San d'Oria", True))
        sc.handle_line("LORE\tElsa")                                       # !squad lore in game: the sheet's own, as before
        self.assertEqual(self.asked[-1], ("Elsa", 1, "WAR", 1, "San d'Oria", True))
        sc.handle_line("LORE\tElsa\t0\t??\tabc")                            # nonsense is not believed
        self.assertEqual(self.asked[-1], ("Elsa", 1, "WAR", 1, "San d'Oria", True))
        sc.handle_line("LORE\tElsa\t9\tWARRIOR\t100")
        self.assertEqual(self.asked[-1], ("Elsa", 1, "WAR", 1, "San d'Oria", True))

    def test_a_rewrite_reads_the_sheet_as_it_is_on_disk_now(self):
        path = sc.MATES / "elsa.json"
        sheet = json.loads(path.read_text(encoding="utf-8"))
        sheet.update({"race": "Tarutaru", "race_id": 6, "sex": "female", "nation": "Windurst"})
        path.write_text(json.dumps(sheet), encoding="utf-8")
        later = time.time() + 5
        os.utime(path, (later, later))                                     # edited in the launcher after squad chat read it
        sc.handle_line("LORE\tElsa")
        self.assertEqual(self.asked[-1], ("Elsa", 6, "WAR", 1, "Windurst", True))


if __name__ == "__main__":
    unittest.main(verbosity=1)
