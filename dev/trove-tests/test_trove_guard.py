"""XITrove M3, batches 1 and 2: the launcher's replacement guard, its preflight, and the guard inside the functions
that replace characters (restore a backup, carry files by hand and at start, co-op return).

Two scratch databases on the test database server (see trovetest.py / cooptest.py). Transfers are made by a STAND-IN
for the server (trovetest.transfer); "two PCs" are two databases and two temporary kit folders in one process; no
game, no launcher window and no real server is started. Run: python test_trove_guard.py"""
import json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trovetest as tt
from trovetest import ct, trove
import launcher_passport as pp

ACC, CHAR = 1000, 21828
T1, T2 = "2026-01-02 03:04:05", "2025-05-06 07:08:09"


def setUpModule():
    try:
        tt.no_endless_waits()
        ct.drop_worlds()
    except Exception as e:
        raise unittest.SkipTest(f"no database to test on ({e})")


def tearDownModule():
    ct.drop_worlds()


class Base(unittest.TestCase):
    """Home PC (XITrove tables, switch on) and a second PC (switch off unless a test says otherwise)."""
    second_has_trove = True

    def setUp(self):
        self.home = tt.make_world(ct.HOME_DB)
        self.second = tt.make_world(ct.HOST_DB, with_trove=self.second_has_trove)
        ct.make_account(self.home, ACC, "homeplayer")
        ct.make_character(self.home, ACC, CHAR, "Traveller")
        ct.run(self.home, "UPDATE chars SET timecreated = ? WHERE charid = ?", (T1, CHAR))
        self.home.commit()
        ct.make_account(self.second, ACC, "secondplayer")
        self.tmp = tempfile.mkdtemp()
        self.kit_home, self.kit_second, self.cloud = (os.path.join(self.tmp, n) for n in ("home", "second", "cloud"))
        for folder in (self.kit_home, self.kit_second, self.cloud):
            os.makedirs(folder)
        tt.set_switch(self.kit_home, True)
        tt.set_switch(self.kit_second, False)
        self.was = trove.KIT_DIR
        trove.KIT_DIR = self.kit_home
        self.lines = []

    def tearDown(self):
        trove.KIT_DIR = self.was
        for conn in (self.home, self.second):
            conn.rollback()
            conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def refused(self, code, fn, *args, **kwargs):
        with self.assertRaises(pp.TroveBlocked) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        self.assertIn("Nothing was changed", str(caught.exception))
        return caught.exception

    def fence(self, conn):
        out = trove.fence_issues(tt.q(conn))
        conn.rollback()
        return out

    def count(self, conn, itemid, charid=CHAR):
        found = tt.rows(conn, "SELECT COALESCE(SUM(quantity), 0) FROM char_inventory WHERE charid = ? AND itemId = ?", (charid, itemid))
        return int(found[0][0])


# ---------------------------------------------------------------------------------------------------------------------
class DecisionTable(Base):
    """launcher_trove.guard_replace / guard_new, row by row (M3 design follow-up 3.4)."""

    def decide(self, conn, token, created=T1, enabled=True, charid=CHAR, **kw):
        try:
            return trove.guard_replace(tt.q(conn), charid, token, created, name="Traveller", enabled=enabled, kit=self.kit_home, **kw)
        finally:
            conn.rollback()

    def code(self, *args, **kw):
        with self.assertRaises(trove.TroveRefusal) as caught:
            self.decide(*args, **kw)
        self.assertIn("Nothing was changed", str(caught.exception))
        return caught.exception.code

    def test_row_1_no_xitrove_tables(self):
        self.second.close()
        self.second = tt.make_world(ct.HOST_DB, with_trove=False)
        ct.make_account(self.second, ACC, "secondplayer")
        ct.make_character(self.second, ACC, CHAR, "Traveller")
        for token in (None, 5):
            for enabled in (True, False):
                self.assertEqual(self.decide(self.second, token, enabled=enabled), "no-xitrove")

    def test_rows_2_and_3_a_record_here(self):
        token = tt.transfer(self.home, ACC, CHAR)
        for enabled in (True, False):
            self.assertEqual(self.decide(self.home, token, enabled=enabled), "match")                 # row 2
            self.assertEqual(self.code(self.home, token + 1 if token < 2000000000 else 1, enabled=enabled), "stale")   # row 3
            self.assertEqual(self.code(self.home, None, enabled=enabled), "stale")                    # row 3: no token
            self.assertEqual(self.code(self.home, 0, enabled=enabled), "stale")
            self.assertEqual(self.code(self.home, -1, enabled=enabled), "stale")

    def test_rows_4_5_6_no_record_here(self):
        self.assertEqual(self.decide(self.home, None, enabled=True), "untouched")                     # row 4
        self.assertEqual(self.decide(self.home, None, enabled=False), "untouched")
        self.assertEqual(self.decide(self.home, 12345, enabled=False), "secondary")                   # row 5
        self.assertEqual(self.code(self.home, 12345, enabled=True), "foreign")                        # row 6

    def test_row_7_another_character_of_the_same_name(self):
        token = tt.transfer(self.home, ACC, CHAR)
        self.assertEqual(self.code(self.home, token, created=T2), "identity")
        self.assertEqual(self.code(self.home, None, created=T2), "identity")
        # without a record here the file's creation time is what the character will have: rows 4-6 judge it
        ct.run(self.home, "DELETE FROM warehouse_char")
        ct.run(self.home, "DELETE FROM char_vars WHERE varname = '[WH]gen'")
        self.home.commit()
        self.assertEqual(self.decide(self.home, None, created=T2), "untouched")
        # ...unless a record of exactly that incoming character (same id, same creation time) is still here
        ct.run(self.home, "INSERT INTO warehouse_char (accid, charid, char_created, gen) VALUES (?, ?, ?, 4242)", (ACC, CHAR, T2))
        self.home.commit()
        self.assertEqual(self.decide(self.home, 4242, created=T2), "match")
        self.assertEqual(self.code(self.home, 4243, created=T2), "stale")
        self.assertEqual(self.code(self.home, None, created=T2), "stale")

    def test_row_8_a_locked_trove(self):
        token = tt.transfer(self.home, ACC, CHAR)
        ct.run(self.home, "UPDATE warehouse_account SET lock_state = 'restored', lock_detail = 'test' WHERE accid = ?", (ACC,))
        self.home.commit()
        self.assertEqual(self.code(self.home, token), "locked")
        self.assertEqual(self.code(self.home, token + 1), "stale")
        # the operator's undo of the offending load: only a copy whose token matches the record
        self.assertEqual(self.decide(self.home, token, operator=True), "match")
        self.assertEqual(self.code(self.home, token + 1, operator=True), "stale")
        # a locked trove and a character without a record: refused for the operator too
        ct.make_character(self.home, ACC, CHAR + 1, "Sibling")
        self.assertEqual(self.code(self.home, None, created=None, charid=CHAR + 1, operator=True), "locked")

    def test_row_9_the_check_cannot_be_made(self):
        def broken(sql, params=()):
            raise RuntimeError("the database went away")
        with self.assertRaises(trove.TroveRefusal) as caught:
            trove.guard_replace(broken, CHAR, 5, T1, name="Traveller", enabled=True, kit=self.kit_home)
        self.assertEqual(caught.exception.code, "check")
        with self.assertRaises(trove.TroveRefusal) as caught:
            trove.guard_new(broken, CHAR, ACC, 5, T1, name="Traveller", enabled=False, kit=self.kit_home)
        self.assertEqual(caught.exception.code, "check")
        self.assertEqual(self.code(self.home, None, charid=999999), "check")                          # no such character
        # only some of the four tables: not a state to judge
        ct.run(self.home, "DROP TABLE warehouse_log")
        self.home.commit()
        self.assertEqual(self.code(self.home, None), "schema")

    def test_an_unfinished_restore_refuses_everything(self):
        os.makedirs(os.path.join(self.kit_home, "backups"))
        with open(trove.journal_path(self.kit_home), "w") as handle:
            handle.write("{}")
        self.assertEqual(self.code(self.home, None), "restore")
        with self.assertRaises(trove.TroveRefusal) as caught:
            trove.guard_new(tt.q(self.home), 5, ACC, None, T1, kit=self.kit_home)
        self.assertEqual(caught.exception.code, "restore")
        os.remove(trove.journal_path(self.kit_home))
        with open(trove.journal_path(self.kit_home) + ".part", "w") as handle:                         # even half-written
            handle.write("{")
        self.assertEqual(self.code(self.home, None), "restore")

    def test_a_new_character(self):
        new = lambda token, enabled, created=T2, charid=555: trove.guard_new(tt.q(self.home), charid, ACC, token, created, name="Newcomer", enabled=enabled, kit=self.kit_home)
        self.assertEqual(new(None, True), "untouched")
        self.assertEqual(new(777, False), "secondary")
        with self.assertRaises(trove.TroveRefusal) as caught:
            new(777, True)
        self.assertEqual(caught.exception.code, "foreign")
        ct.run(self.home, "INSERT INTO warehouse_char (accid, charid, char_created, gen) VALUES (?, 555, ?, 777)", (ACC, T2))
        self.home.commit()
        self.assertEqual(new(777, True), "match")              # this very character was here before and comes back
        with self.assertRaises(trove.TroveRefusal) as caught:
            new(778, True)
        self.assertEqual(caught.exception.code, "stale")

    def test_the_switch_setting(self):
        self.assertTrue(trove.setting_on(self.kit_home))
        self.assertFalse(trove.setting_on(self.kit_second))
        os.remove(os.path.join(self.kit_second, "rates.json"))
        self.assertFalse(trove.setting_on(self.kit_second))                  # never set: off
        with open(os.path.join(self.kit_second, "rates.json"), "w") as handle:
            handle.write("{ not json")
        self.assertTrue(trove.setting_on(self.kit_second))                   # unreadable: the stricter answer
        with open(os.path.join(self.kit_second, "rates.json"), "w") as handle:
            json.dump({"map.EXP_RATE": 2}, handle)
        self.assertFalse(trove.setting_on(self.kit_second))                  # other settings, no key: off


# ---------------------------------------------------------------------------------------------------------------------
class FenceVectors(Base):
    """The shared vectors: launcher_trove.fence_issues must say what the server's fence says, and the guard must allow
    exactly the copies that leave the fence intact. (The same file is run against the real C++ fence in the server
    tests, scripts/tests/modules/xitrove_vectors.lua.)"""

    def vectors(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fence_vectors.txt"), encoding="utf-8") as handle:
            for line in handle:
                if line.strip() and not line.startswith("#"):
                    name, record, created, var, expected = [part.strip() for part in line.split("|")]
                    yield name, (None if record == "-" else int(record)), created, (None if var == "-" else int(var)), expected

    def build(self, record, created, var):
        for table in ("warehouse_char", "warehouse_account"):
            ct.run(self.home, f"DELETE FROM {table}")
        ct.run(self.home, "DELETE FROM char_vars WHERE varname = '[WH]gen'")
        ct.run(self.home, "INSERT INTO warehouse_account (accid, owner_login, owner_created) SELECT id, login, timecreate FROM accounts WHERE id = ?", (ACC,))
        if record is not None:
            ct.run(self.home, "INSERT INTO warehouse_char (accid, charid, char_created, gen) VALUES (?, ?, ?, ?)",
                   (ACC, CHAR, T1 if created == "same" else T2, record))
        if var is not None:
            ct.run(self.home, "INSERT INTO char_vars (charid, varname, value) VALUES (?, '[WH]gen', ?)", (CHAR, var))
        self.home.commit()

    def test_fence_issues_agree_with_the_vectors(self):
        seen = 0
        for name, record, created, var, expected in self.vectors():
            self.build(record, created, var)
            kinds = sorted({i["kind"] for i in self.fence(self.home)})
            self.assertEqual(kinds, [] if expected == "ok" else [expected], name)
            seen += 1
        self.assertGreaterEqual(seen, 10)

    def test_the_guard_allows_exactly_what_leaves_the_fence_intact(self):
        # the world holds the vector's record; a copy carrying the vector's token arrives; XITrove is on here
        for name, record, created, var, expected in self.vectors():
            self.build(record, created, None)
            try:
                trove.guard_replace(tt.q(self.home), CHAR, var, T1, name="Traveller", enabled=True, kit=self.kit_home)
                allowed = True
            except trove.TroveRefusal:
                allowed = False
            self.home.rollback()
            self.assertEqual(allowed, expected == "ok", name)


# ---------------------------------------------------------------------------------------------------------------------
class Preflight(Base):
    def check(self, conn=None, kit=None):
        out = trove.preflight(tt.q(conn or self.home), kit or self.kit_home)
        (conn or self.home).rollback()
        return out

    def test_a_clean_world_passes_and_reads_only(self):
        tt.transfer(self.home, ACC, CHAR)
        before = tt.everything(self.home, CHAR, ACC)
        out = self.check()
        self.assertTrue(out["enable"] and out["start"] and not out["reasons"], out)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)

    def test_missing_partial_and_wrong_engine(self):
        self.second.close()
        self.second = tt.make_world(ct.HOST_DB, with_trove=False)
        out = self.check(self.second)
        self.assertFalse(out["enable"])
        self.assertTrue(out["start"])
        ct.run(self.home, "ALTER TABLE warehouse_log ENGINE = MyISAM")
        self.home.commit()
        out = self.check()
        self.assertFalse(out["enable"])
        self.assertIn("InnoDB", out["reasons"][0])
        ct.run(self.home, "DROP TABLE warehouse_log")
        self.home.commit()
        self.assertFalse(self.check()["enable"])

    def test_a_secondary_pc_is_named_not_blamed(self):                                   # T-H8
        ct.run(self.home, "INSERT INTO char_vars (charid, varname, value) VALUES (?, '[WH]gen', 31337)", (CHAR,))
        self.home.commit()
        out = self.check()
        self.assertFalse(out["enable"])
        self.assertTrue(out["start"])
        self.assertEqual(out["foreign"], ["Traveller"])
        self.assertIn("another PC", out["reasons"][0])
        self.assertIn("Traveller", out["reasons"][0])

    def test_a_restored_character_and_a_locked_account(self):
        token = tt.transfer(self.home, ACC, CHAR)
        ct.run(self.home, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (token % 2000000000 + 1, CHAR))
        self.home.commit()
        out = self.check()
        self.assertFalse(out["enable"])
        self.assertEqual(out["restored"], ["Traveller"])
        ct.run(self.home, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (token, CHAR))
        ct.run(self.home, "UPDATE warehouse_account SET lock_state = 'restored' WHERE accid = ?", (ACC,))
        self.home.commit()
        out = self.check()
        self.assertTrue(out["enable"])                     # the server keeps a locked trove locked; that is not a reason to switch off
        self.assertEqual(out["locked"], [(ACC, "restored")])

    def test_guests_bots_and_the_away_account_are_not_judged(self):
        pp.ensure_tables(self.home)
        ct.make_account(self.home, 2000, "guestacc")
        ct.make_character(self.home, 2000, 3000, "Guesty", linkshell=False)
        ct.run(self.home, "INSERT INTO coop_guest (guest_id, gkey, home_world, home_charid, name, charid, accid, login, nonce, state, arrived, updated) "
                          "VALUES ('g', 'k', 'w', 1, 'Guesty', 3000, 2000, 'guestacc', 'n', 'active', NOW(), NOW())")
        ct.run(self.home, "INSERT INTO char_vars (charid, varname, value) VALUES (3000, '[WH]gen', 5)")
        ct.make_account(self.home, 2001, pp.AWAY_LOGIN)
        ct.make_character(self.home, 2001, 3001, "Awayone", linkshell=False)
        ct.run(self.home, "INSERT INTO char_vars (charid, varname, value) VALUES (3001, '[WH]gen', 6)")
        ct.make_account(self.home, pp.BOT_ACCOUNT_BASE + 1, "bot1")
        ct.make_character(self.home, pp.BOT_ACCOUNT_BASE + 1, pp.BOT_CHAR_BASE + 1, "Botty", linkshell=False)
        ct.run(self.home, "INSERT INTO char_vars (charid, varname, value) VALUES (?, '[WH]gen', 7)", (pp.BOT_CHAR_BASE + 1,))
        self.home.commit()
        out = self.check()
        self.assertTrue(out["enable"], out)

    def test_a_character_deleted_in_the_launcher_does_not_switch_xitrove_off(self):
        """(2026-12-08, Discord: "The XITrove records of _1 do not match") The launcher's delete removes the character's
        '[WH]gen' and keeps its record; such a character cannot log in, so it is not judged. A living character whose
        token is wrong still is."""
        import launcher_charcards as cc
        token = tt.transfer(self.home, ACC, CHAR)
        ct.make_character(self.home, ACC, CHAR + 1, "Sibling", linkshell=False)
        self.home.commit()
        sibling = tt.transfer(self.home, ACC, CHAR + 1)
        self.assertTrue(self.check()["enable"])
        # deleted the launcher's way (CHARACTERS page): renamed _<charid>, accid 0, char_vars gone, the record stays
        self.assertEqual(cc.delete_character(self.home, CHAR, ["homeplayer"]), "Traveller")
        left = tt.rows(self.home, "SELECT c.accid, c.charname, (SELECT COUNT(*) FROM char_vars v WHERE v.charid = c.charid AND v.varname = '[WH]gen'), "
                                  "(SELECT COUNT(*) FROM warehouse_char w WHERE w.charid = c.charid) FROM chars c WHERE c.charid = ?", (CHAR,))[0]
        self.home.rollback()
        self.assertEqual([int(left[0]), str(left[1]), int(left[2]), int(left[3])], [0, f"_{CHAR}", 0, 1])   # (the state Krellion's world was in)
        out = self.check()
        self.assertTrue(out["enable"], out)
        self.assertEqual((out["restored"], out["foreign"], out["reasons"]), ([], [], []))
        self.assertEqual(self.fence(self.home), [])
        # deleted the game's way (the login server: accid 0, char_vars kept): the same
        ct.run(self.home, "UPDATE chars SET accid = 0, original_accid = ? WHERE charid = ?", (ACC, CHAR + 1))
        self.home.commit()
        self.assertTrue(self.check()["enable"])
        # a living character whose token does not match its record still keeps XITrove off
        ct.run(self.home, "UPDATE chars SET accid = ? WHERE charid = ?", (ACC, CHAR + 1))
        ct.run(self.home, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (sibling % 2000000000 + 1, CHAR + 1))
        self.home.commit()
        out = self.check()
        self.assertFalse(out["enable"])
        self.assertEqual(out["restored"], ["Sibling"])
        # ...and so does one without a token at all (a copy from before XITrove), as long as it is not deleted
        ct.run(self.home, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (sibling, CHAR + 1))
        ct.run(self.home, "UPDATE chars SET accid = ?, charname = 'Traveller' WHERE charid = ?", (ACC, CHAR))
        self.home.commit()
        self.assertEqual(self.check()["restored"], ["Traveller"])
        self.assertTrue(token)

    def test_a_journal_stops_the_start(self):
        os.makedirs(os.path.join(self.kit_home, "backups"))
        with open(trove.journal_path(self.kit_home), "w") as handle:
            json.dump({"phase": "swap"}, handle)
        out = self.check()
        self.assertFalse(out["start"])
        self.assertFalse(out["enable"])

    def test_a_failed_read_keeps_it_off(self):
        def broken(sql, params=()):
            raise RuntimeError("gone")
        out = trove.preflight(broken, self.kit_home)
        self.assertFalse(out["enable"])
        self.assertTrue(out["start"])
        self.assertIn("could not be checked", out["reasons"][0])


# ---------------------------------------------------------------------------------------------------------------------
class CharacterRestore(Base):
    """Characters page: "Restore from a backup" (launcher_passport.restore_backup). T-C1 .. T-C5."""

    def test_c1_deposit_then_restore_is_refused_and_changes_nothing(self):
        backup = pp.backup_character(self.home, CHAR)
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
        before = tt.everything(self.home, CHAR, ACC)
        self.refused("stale", pp.restore_backup, self.home, backup)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)
        self.assertEqual(self.count(self.home, 4112), 7)            # the five deposited crystals did not come back
        self.assertEqual(self.fence(self.home), [])

    def test_c2_withdrawal_then_restore_is_refused(self):
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
        backup = pp.backup_character(self.home, CHAR)               # the backup holds 7; 5 are in the trove
        tt.transfer(self.home, ACC, CHAR, "take", 4112, 5)
        before = tt.everything(self.home, CHAR, ACC)
        self.refused("stale", pp.restore_backup, self.home, backup)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)
        self.assertEqual(self.count(self.home, 4112), 12)           # the withdrawn crystals were not lost

    def test_c3_backup_after_the_last_transfer_restores(self):
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
        backup = pp.backup_character(self.home, CHAR)
        ct.run(self.home, "UPDATE char_stats SET mlvl = 55 WHERE charid = ?", (CHAR,))
        self.home.commit()
        pp.restore_backup(self.home, backup)
        self.assertEqual(tt.rows(self.home, "SELECT mlvl FROM char_stats WHERE charid = ?", (CHAR,))[0][0], 30)
        self.assertEqual(self.fence(self.home), [])
        self.assertEqual(self.count(self.home, 4112), 7)

    def test_c4_a_backup_from_before_xitrove(self):
        backup = pp.backup_character(self.home, CHAR)               # no token in it
        pp.restore_backup(self.home, backup)                        # never transferred: as before M3
        tt.transfer(self.home, ACC, CHAR)
        self.refused("stale", pp.restore_backup, self.home, backup)
        # deposit and withdraw the same item again: harmless in fact, refused all the same (the rule is conservative)
        tt.transfer(self.home, ACC, CHAR, "take")
        self.refused("stale", pp.restore_backup, self.home, backup)

    def test_c5_a_recycled_id_does_not_block_the_new_character(self):
        tt.transfer(self.home, ACC, CHAR)                           # the earlier character's record...
        ct.run(self.home, "UPDATE warehouse_char SET char_created = ? WHERE charid = ?", (T2, CHAR))
        ct.run(self.home, "DELETE FROM char_vars WHERE charid = ? AND varname = '[WH]gen'", (CHAR,))    # ...the new one has none
        self.home.commit()
        backup = pp.backup_character(self.home, CHAR)
        ct.run(self.home, "UPDATE char_stats SET mlvl = 44 WHERE charid = ?", (CHAR,))
        self.home.commit()
        pp.restore_backup(self.home, backup)
        self.assertEqual(tt.rows(self.home, "SELECT mlvl FROM char_stats WHERE charid = ?", (CHAR,))[0][0], 30)

    def test_a_locked_trove_and_the_operators_undo(self):
        good = pp.backup_character(self.home, CHAR)                 # before any transfer (no token)
        token = tt.transfer(self.home, ACC, CHAR)
        current = pp.backup_character(self.home, CHAR)              # carries the token of the record
        # an offending load happened by hand, and the server locked the trove
        ct.run(self.home, "DELETE FROM char_vars WHERE charid = ? AND varname = '[WH]gen'", (CHAR,))
        ct.run(self.home, "UPDATE warehouse_account SET lock_state = 'restored' WHERE accid = ?", (ACC,))
        self.home.commit()
        self.refused("stale", pp.restore_backup, self.home, good)
        self.refused("locked", pp.restore_backup, self.home, current)
        self.refused("stale", pp.restore_backup, self.home, good, trove_operator=True)
        pp.restore_backup(self.home, current, trove_operator=True)  # the undo: the copy the trove knows
        self.assertEqual(tt.token_of(self.home, CHAR), token)
        self.assertEqual(self.fence(self.home), [])

    def test_an_unfinished_world_restore_refuses_it(self):
        backup = pp.backup_character(self.home, CHAR)
        os.makedirs(os.path.join(self.kit_home, "backups"))
        with open(trove.journal_path(self.kit_home), "w") as handle:
            handle.write("{}")
        before = tt.everything(self.home, CHAR, ACC)
        self.refused("restore", pp.restore_backup, self.home, backup)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)


# ---------------------------------------------------------------------------------------------------------------------
class Carry(Base):
    """Carry files by hand (load_carry) and at start (sync_in / sync_out). T-K1 .. T-K5, T-H3 .. T-H7."""

    def log(self, line):
        self.lines.append(line)

    def at_home(self):
        return tt.Pc(self.kit_home)

    def at_second(self):
        return tt.Pc(self.kit_second)

    def second_char(self):
        return tt.rows(self.second, "SELECT charid FROM chars WHERE charname = 'Traveller'")[0][0]

    def test_k1_out_and_back_without_a_home_transfer(self):
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
        with self.at_second():
            first = pp.load_carry(self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)     # row 5: secondary
        self.assertTrue(first["new"])
        self.assertEqual(tt.token_of(self.second, first["charid"]), tt.token_of(self.home, CHAR))       # the token is inert there
        ct.run(self.second, "UPDATE char_stats SET mlvl = 31 WHERE charid = ?", (first["charid"],))
        self.second.commit()
        with self.at_home():
            back = pp.load_carry(self.home, pp.save_carry(self.second, first["charid"]), backup_dir=self.tmp)   # row 2
        self.assertFalse(back["new"])
        self.assertEqual(tt.rows(self.home, "SELECT mlvl FROM char_stats WHERE charid = ?", (CHAR,))[0][0], 31)
        self.assertEqual(self.fence(self.home), [])
        self.assertEqual(self.count(self.home, 4112), 7)

    def test_k2_a_stale_file_at_start_is_refused_once_and_not_marked_loaded(self):
        with self.at_home():
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        with self.at_second():
            self.assertEqual(pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log), 1)
        other = self.second_char()
        # home: stores items (its copy goes to the folder at the stop)...
        with self.at_home():
            tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        # ...but the second PC plays its older copy and saves it over the folder file without having loaded home's
        ct.run(self.second, "UPDATE char_stats SET mlvl = 35 WHERE charid = ?", (other,))
        self.second.commit()
        with self.at_second():
            self.assertEqual(pp.sync_out(self.second, self.cloud, self.kit_second, log=self.log), 1)
        before = tt.everything(self.home, CHAR, ACC)
        state_before = pp._sync_state(self.kit_home)["Traveller"]
        self.lines.clear()
        with self.at_home():
            self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 0)        # nothing loaded
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)                                   # the stored items stay stored once
        self.assertEqual(len(self.lines), 1)
        self.assertIn("NOT loaded", self.lines[0])
        self.assertIn("XITrove", self.lines[0])
        state = pp._sync_state(self.kit_home)["Traveller"]
        self.assertEqual((state["mark"], state["made"], state["content"]), (state_before["mark"], state_before["made"], state_before["content"]))
        self.assertTrue(state.get("refused"))                        # remembered as refused, not as loaded
        self.assertFalse(any(n.startswith("Traveller-before-load") for n in os.listdir(self.tmp)))
        # the next start: the same unchanged file is not tried and not announced again
        self.lines.clear()
        with self.at_home():
            self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 0)
        self.assertEqual(self.lines, [])
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)
        # at the stop home's valid copy replaces the refused file, and the second PC takes it
        with self.at_home():
            self.assertEqual(pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log), 1)
        self.assertFalse(pp._sync_state(self.kit_home)["Traveller"].get("refused"))
        with self.at_second():
            self.assertEqual(pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log), 1)
        self.assertEqual(tt.token_of(self.second, other), tt.token_of(self.home, CHAR))
        self.assertEqual(self.count(self.second, 4112, other), 7)
        # a NEW file of the other PC is judged again (here: current, so it loads)
        ct.run(self.second, "UPDATE char_stats SET mlvl = 36 WHERE charid = ?", (other,))
        self.second.commit()
        with self.at_second():
            pp.sync_out(self.second, self.cloud, self.kit_second, log=self.log)
        with self.at_home():
            self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 1)
        self.assertEqual(tt.rows(self.home, "SELECT mlvl FROM char_stats WHERE charid = ?", (CHAR,))[0][0], 36)
        self.assertEqual(self.fence(self.home), [])

    def test_review_f4_a_refused_file_is_kept_before_it_can_be_replaced(self):
        # Finding 4 of the independent review: the second PC played on (levels, gil - nothing to do with XITrove) while
        # home moved items into its trove. Home refuses the second PC's file; that file must not be lost when home's
        # copy replaces it in the shared folder.
        with self.at_home():
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        with self.at_second():
            pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log)
        other = self.second_char()
        with self.at_home():
            tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)                       # home: the token moves on
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        ct.run(self.second, "UPDATE char_stats SET mlvl = 41 WHERE charid = ?", (other,))     # second PC: progress of its own
        ct.run(self.second, "UPDATE char_inventory SET quantity = 7777 WHERE charid = ? AND itemId = 65535", (other,))
        self.second.commit()
        with self.at_second():
            self.assertEqual(pp.sync_out(self.second, self.cloud, self.kit_second, log=self.log), 1)
        cloud_file = os.path.join(self.cloud, "Traveller" + pp.CARRY_EXT)
        theirs = open(cloud_file, "rb").read()
        home_before = tt.everything(self.home, CHAR, ACC)

        # home, at PLAY: refused, nothing replaced - and the refused file itself is kept in this kit's backups
        self.lines.clear()
        with self.at_home():
            self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 0)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), home_before)
        kept = [n for n in os.listdir(os.path.join(self.kit_home, "backups")) if n.startswith("Traveller-not-loaded-") and n.endswith(pp.CARRY_EXT)]
        self.assertEqual(len(kept), 1)
        kept_path = os.path.join(self.kit_home, "backups", kept[0])
        self.assertEqual(open(kept_path, "rb").read(), theirs)                      # byte for byte the other PC's file
        self.assertIn(kept[0], self.lines[0])
        self.assertEqual(pp._sync_state(self.kit_home)["Traveller"]["kept"], kept[0])

        # home, at STOP: its own valid copy replaces the folder file; the kept file is still there
        with self.at_home():
            self.assertEqual(pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log), 1)
        self.assertNotEqual(open(cloud_file, "rb").read(), theirs)
        self.assertEqual(open(kept_path, "rb").read(), theirs)
        other_pc = pp.read_carry(open(kept_path, "rb").read())
        self.assertEqual((other_pc["summary"]["level"], other_pc["summary"]["gil"]), (41, 7777))    # the second PC's progress, intact
        self.assertEqual(pp.read_carry(open(cloud_file, "rb").read())["summary"]["level"], 30)       # home's version
        # both versions exist: home's in its world and in the folder, the second PC's in the kept file (and on that PC)
        self.assertEqual(tt.rows(self.second, "SELECT mlvl FROM char_stats WHERE charid = ?", (other,))[0][0], 41)

        # the kept file is never loaded by itself, and loading it by hand is refused by the same rule
        self.lines.clear()
        with self.at_home():
            self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 0)
            self.refused("stale", pp.load_carry, self.home, open(kept_path, "rb").read(), backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), home_before)
        self.assertEqual(self.count(self.home, 4112), 7)                            # the five stored crystals did not come back

        # the second PC then takes home's copy; what it had is in ITS backups (the launcher's usual "before load" copy)
        with self.at_second():
            self.assertEqual(pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log), 1)
        before_load = [n for n in os.listdir(os.path.join(self.kit_second, "backups")) if n.startswith("Traveller-before-load-")]
        self.assertEqual(len(before_load), 1)

    def test_review_f4_the_folder_file_is_not_replaced_when_it_cannot_be_kept(self):
        with self.at_home():
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        with self.at_second():
            pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log)
        other = self.second_char()
        with self.at_home():
            tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        ct.run(self.second, "UPDATE char_stats SET mlvl = 41 WHERE charid = ?", (other,))
        self.second.commit()
        with self.at_second():
            pp.sync_out(self.second, self.cloud, self.kit_second, log=self.log)
        cloud_file = os.path.join(self.cloud, "Traveller" + pp.CARRY_EXT)
        theirs = open(cloud_file, "rb").read()
        real = pp._keep_refused

        def cannot(*args):
            raise OSError("disk full")
        pp._keep_refused = cannot
        try:
            self.lines.clear()
            with self.at_home():
                self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 0)     # refused all the same
                self.assertTrue(any("could not be kept" in line for line in self.lines), self.lines)
                self.lines.clear()
                self.assertEqual(pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log), 0)    # and NOT replaced
            self.assertEqual(open(cloud_file, "rb").read(), theirs)
            self.assertTrue(any("could not be kept first" in line for line in self.lines), self.lines)
        finally:
            pp._keep_refused = real
        # once it can be kept: kept first, then replaced (also when the copy made at the refusal was deleted meanwhile)
        with self.at_home():
            self.assertEqual(pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log), 1)
        kept = [n for n in os.listdir(os.path.join(self.kit_home, "backups")) if n.startswith("Traveller-not-loaded-")]
        self.assertEqual(len(kept), 1)
        self.assertEqual(open(os.path.join(self.kit_home, "backups", kept[0]), "rb").read(), theirs)
        self.assertNotEqual(open(cloud_file, "rb").read(), theirs)

    def test_k3_a_new_character_with_a_token(self):
        tt.transfer(self.home, ACC, CHAR)
        data = pp.save_carry(self.home, CHAR)
        tt.set_switch(self.kit_second, True)                         # XITrove on at the second PC: two troves for one character
        with self.at_second():
            self.refused("foreign", pp.load_carry, self.second, data, backup_dir=self.tmp)
        self.assertEqual(tt.rows(self.second, "SELECT COUNT(*) FROM chars WHERE charname = 'Traveller'")[0][0], 0)
        tt.set_switch(self.kit_second, False)
        with self.at_second():
            done = pp.load_carry(self.second, data, backup_dir=self.tmp)
            self.assertTrue(done["new"])
            check = trove.preflight(tt.q(self.second), self.kit_second)     # switching it on there afterwards: stays off
            self.second.rollback()
        self.assertFalse(check["enable"])
        self.assertEqual(check["foreign"], ["Traveller"])

    def test_k4_alternating_between_two_pcs_with_the_trove_used_at_home(self):      # T-H6
        with self.at_home():
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        for session in range(1, 5):
            with self.at_second():
                self.assertEqual(pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log), 1, self.lines)
                other = self.second_char()
                ct.run(self.second, "UPDATE char_stats SET mlvl = mlvl + 1 WHERE charid = ?", (other,))
                self.second.commit()
                self.assertEqual(pp.sync_out(self.second, self.cloud, self.kit_second, log=self.log), 1)
            with self.at_home():
                self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 1, self.lines)
                tt.transfer(self.home, ACC, CHAR, "put" if session % 2 else "take", 4112, 2)
                self.assertEqual(self.fence(self.home), [])
                self.assertEqual(pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log), 1)
        self.assertEqual(tt.rows(self.home, "SELECT mlvl FROM char_stats WHERE charid = ?", (CHAR,))[0][0], 34)
        self.assertFalse(any("NOT loaded" in line for line in self.lines), self.lines)
        self.assertEqual(self.count(self.home, 4112) + int(tt.rows(self.home, "SELECT COALESCE(SUM(quantity), 0) FROM warehouse_item")[0][0]), 12)

    def test_k5_a_separately_created_character_of_the_same_name(self):
        tt.transfer(self.home, ACC, CHAR)
        ct.make_character(self.second, ACC, 777, "Traveller")        # made on the second PC, on another day
        ct.run(self.second, "UPDATE chars SET timecreated = ? WHERE charid = 777", (T2,))
        self.second.commit()
        before = tt.everything(self.home, CHAR, ACC)
        with self.at_home():
            self.refused("identity", pp.load_carry, self.home, pp.save_carry(self.second, 777), backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)
        self.assertEqual(str(tt.rows(self.home, "SELECT timecreated FROM chars WHERE charid = ?", (CHAR,))[0][0]), T1)

    def test_h3_two_pcs_that_each_used_a_trove_do_not_accept_each_other(self):
        # the character is on both PCs before it first uses a trove; then XITrove is used on both (the forbidden case)
        with self.at_second():
            first = pp.load_carry(self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)
        other = first["charid"]
        tt.set_switch(self.kit_second, True)
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 12)           # home stores the crystals
        tt.transfer(self.second, ACC, other, "put", 16535, 1)        # the second PC stores the sword
        self.assertNotEqual(tt.token_of(self.home, CHAR), tt.token_of(self.second, other))
        before_second = tt.everything(self.second, other, ACC)
        with self.at_second():
            self.refused("stale", pp.load_carry, self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.second, other, ACC), before_second)     # no second sword
        before_home = tt.everything(self.home, CHAR, ACC)
        with self.at_home():
            self.refused("stale", pp.load_carry, self.home, pp.save_carry(self.second, other), backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before_home)          # no second stack of crystals

    def test_h3_why_tokens_are_random(self):
        # what a counter did: both PCs reach the same value, and the copy is accepted - with the sword now twice.
        # Staged with equal tokens; it documents the remaining chance (1 in 2,000,000,000), it is not relied on.
        with self.at_second():
            first = pp.load_carry(self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)
        other = first["charid"]
        tt.set_switch(self.kit_second, True)
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 12, token=1)
        tt.transfer(self.second, ACC, other, "put", 16535, 1, token=1)
        with self.at_second():
            pp.load_carry(self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)             # accepted
        in_bag = self.count(self.second, 16535, other)
        in_trove = int(tt.rows(self.second, "SELECT COALESCE(SUM(quantity), 0) FROM warehouse_item WHERE itemid = 16535")[0][0])
        self.assertEqual((in_bag, in_trove), (1, 1))                 # the duplicate equal tokens cannot prevent

    def test_h4_a_copied_world(self):
        # home is copied whole (database and all) to the second PC; then each side makes one transfer
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 2)
        self.second.close()
        self.second = tt.make_world(ct.HOST_DB)
        admin = ct.connect()
        try:
            cur = admin.cursor()
            cur.execute("SET foreign_key_checks = 0")
            cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = ? ORDER BY table_name", (ct.HOME_DB,))
            names = [r[0] for r in cur.fetchall()]
            # accounts and chars first: their triggers make empty rows in other tables, which the copy then replaces
            for table in sorted(names, key=lambda n: (n not in ("accounts", "chars"), n)):
                cur.execute(f"DELETE FROM `{ct.HOST_DB}`.`{table}`")
                cur.execute(f"INSERT INTO `{ct.HOST_DB}`.`{table}` SELECT * FROM `{ct.HOME_DB}`.`{table}`")
            admin.commit()
        finally:
            admin.rollback()
            admin.close()
        tt.set_switch(self.kit_second, True)
        self.assertEqual(tt.token_of(self.second, CHAR), tt.token_of(self.home, CHAR))
        with self.at_second():                                       # nothing moved on either side yet: still the same state
            pp.load_carry(self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)
        tt.transfer(self.home, ACC, CHAR, "take", 4112, 2)           # home takes its crystals out
        tt.transfer(self.second, ACC, CHAR, "put", 16535, 1)         # the copy stores the sword
        before = tt.everything(self.second, CHAR, ACC)
        with self.at_second():
            self.refused("stale", pp.load_carry, self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.second, CHAR, ACC), before)
        before = tt.everything(self.home, CHAR, ACC)
        with self.at_home():
            self.refused("stale", pp.load_carry, self.home, pp.save_carry(self.second, CHAR), backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)

    def test_a_second_world_with_its_own_history_for_the_character(self):
        with self.at_second():
            first = pp.load_carry(self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)
        other = first["charid"]
        tt.transfer(self.second, ACC, other)                         # it once used a trove there...
        tt.set_switch(self.kit_second, False)                        # ...which is switched off now
        tt.transfer(self.home, ACC, CHAR)
        with self.at_second():
            self.refused("stale", pp.load_carry, self.second, pp.save_carry(self.home, CHAR), backup_dir=self.tmp)

    def test_a_locked_trove_is_said_at_every_start(self):
        with self.at_home():
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        with self.at_second():
            pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log)
            ct.run(self.second, "UPDATE char_stats SET mlvl = 35 WHERE charid = ?", (self.second_char(),))
            self.second.commit()
            pp.sync_out(self.second, self.cloud, self.kit_second, log=self.log)
        tt.transfer(self.home, ACC, CHAR, "put")
        tt.transfer(self.home, ACC, CHAR, "take")
        ct.run(self.home, "UPDATE warehouse_account SET lock_state = 'restored' WHERE accid = ?", (ACC,))
        ct.run(self.home, "DELETE FROM warehouse_char")              # (so that the file itself would pass: only the lock refuses)
        ct.run(self.home, "DELETE FROM char_vars WHERE varname = '[WH]gen'")
        self.home.commit()
        for _ in range(2):
            self.lines.clear()
            with self.at_home():
                self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 0)
            self.assertEqual(len(self.lines), 1)
            self.assertIn("locked", self.lines[0])
        self.assertFalse(pp._sync_state(self.kit_home)["Traveller"].get("refused"))

    def test_an_unfinished_world_restore_stops_loading(self):
        with self.at_home():
            pp.sync_out(self.home, self.cloud, self.kit_home, log=self.log)
        with self.at_second():
            pp.sync_in(self.second, self.cloud, self.kit_second, log=self.log)
            ct.run(self.second, "UPDATE char_stats SET mlvl = 35 WHERE charid = ?", (self.second_char(),))
            self.second.commit()
            pp.sync_out(self.second, self.cloud, self.kit_second, log=self.log)
        os.makedirs(os.path.join(self.kit_home, "backups"), exist_ok=True)
        with open(trove.journal_path(self.kit_home), "w") as handle:
            handle.write("{}")
        before = tt.everything(self.home, CHAR, ACC)
        self.lines.clear()
        with self.at_home():
            self.assertEqual(pp.sync_in(self.home, self.cloud, self.kit_home, log=self.log), 0)
            self.refused("restore", pp.load_carry, self.home, pp.save_carry(self.second, self.second_char()), backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)
        self.assertIn("interrupted", self.lines[0])


class CarryWithoutTrove(Carry):
    """The same PCs when the second one never had XITrove's tables (row 1 there): the token simply travels."""
    second_has_trove = False

    def test_k1_out_and_back_without_a_home_transfer(self):
        super().test_k1_out_and_back_without_a_home_transfer()

    def test_k4_alternating_between_two_pcs_with_the_trove_used_at_home(self):
        super().test_k4_alternating_between_two_pcs_with_the_trove_used_at_home()

    def test_k2_a_stale_file_at_start_is_refused_once_and_not_marked_loaded(self):
        super().test_k2_a_stale_file_at_start_is_refused_once_and_not_marked_loaded()


for _name in [n for n in dir(Carry) if n.startswith("test_") and n not in ("test_k1_out_and_back_without_a_home_transfer",
              "test_k4_alternating_between_two_pcs_with_the_trove_used_at_home", "test_k2_a_stale_file_at_start_is_refused_once_and_not_marked_loaded")]:
    setattr(CarryWithoutTrove, _name, None)        # (the others need XITrove's tables on the second PC)


# ---------------------------------------------------------------------------------------------------------------------
class Coop(Base):
    """A co-op visit with XITrove history at home. T-O1 .. T-O3 (T-H9)."""

    def setUp(self):
        super().setUp()
        self.host = self.second
        ct.make_character(self.host, ACC, CHAR, "Hostess", linkshell=False)

    def visit(self):
        data, nonce = pp.depart(self.home, CHAR, {"address": "10.0.0.2"})
        guest = pp.import_guest(self.host, data, "g1", "key-g1", "guestone", "pw-g1", stamp={"world": "Host"})
        return data, nonce, guest

    def test_o1_departure_and_return(self):
        token = tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
        _data, _nonce, guest = self.visit()
        self.assertEqual(self.fence(self.home), [])                  # the away character still matches its record
        self.assertEqual(self.fence(self.host), [])                  # the guest's token is not judged on the host
        ct.run(self.host, "UPDATE char_stats SET mlvl = 33 WHERE charid = ?", (guest["charid"],))
        self.host.commit()
        final, _gen = pp.export_guest(self.host, "g1", final=True, save_dir=self.tmp)
        result = pp.come_home(self.home, final, backup_dir=self.tmp)
        self.assertFalse(result["already"])
        self.assertEqual(tt.rows(self.home, "SELECT accid FROM chars WHERE charid = ?", (CHAR,))[0][0], ACC)
        self.assertEqual(tt.token_of(self.home, CHAR), token)
        self.assertEqual(self.fence(self.home), [])
        self.assertEqual(self.count(self.home, 4112), 7)
        self.assertEqual(int(tt.rows(self.home, "SELECT SUM(quantity) FROM warehouse_item")[0][0]), 5)

    def test_o2_take_back_with_a_checkpoint_and_a_stale_return_file(self):
        tt.transfer(self.home, ACC, CHAR)
        _data, _nonce, guest = self.visit()
        check, _gen = pp.export_guest(self.host, "g1")
        pp.take_back(self.home, CHAR, checkpoint=check, backup_dir=self.tmp)
        self.assertEqual(self.fence(self.home), [])
        final, _gen = pp.export_guest(self.host, "g1", final=True, save_dir=self.tmp)
        self.assertTrue(pp.come_home(self.home, final)["already"])   # the stale return file changes nothing
        self.assertEqual(self.fence(self.home), [])

    def test_o3_the_home_backup_of_a_return_after_a_later_transfer(self):
        tt.transfer(self.home, ACC, CHAR, "put", 4112, 5)
        self.visit()
        final, _gen = pp.export_guest(self.host, "g1", final=True, save_dir=self.tmp)
        result = pp.come_home(self.home, final, backup_dir=self.tmp)
        with open(result["backup"], "rb") as handle:
            home_backup = handle.read()
        pp.restore_backup(self.home, home_backup)                    # no transfer since: allowed (the character as it left)
        tt.transfer(self.home, ACC, CHAR, "take", 4112, 5)
        before = tt.everything(self.home, CHAR, ACC)
        self.refused("stale", pp.restore_backup, self.home, home_backup)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)

    def test_a_return_whose_token_does_not_match_is_refused_and_the_character_stays_away(self):
        # cannot happen through the launcher (a visit cannot change the token); built by hand to show the guard is there
        tt.transfer(self.home, ACC, CHAR)
        self.visit()
        ct.run(self.home, "UPDATE warehouse_char SET gen = gen % 2000000000 + 1 WHERE charid = ?", (CHAR,))
        self.home.commit()
        final, _gen = pp.export_guest(self.host, "g1", final=True, save_dir=self.tmp)
        before = tt.everything(self.home, CHAR, ACC)
        self.refused("stale", pp.come_home, self.home, final, backup_dir=self.tmp)
        self.assertEqual(tt.everything(self.home, CHAR, ACC), before)
        self.assertEqual([a["name"] for a in pp.away_list(self.home)], ["Traveller"])
        self.assertFalse(any(n.startswith("home-") for n in os.listdir(self.tmp)))
        pp.take_back(self.home, CHAR)                                # without a checkpoint nothing is replaced: allowed
        self.assertEqual(tt.rows(self.home, "SELECT accid FROM chars WHERE charid = ?", (CHAR,))[0][0], ACC)


if __name__ == "__main__":
    unittest.main()
