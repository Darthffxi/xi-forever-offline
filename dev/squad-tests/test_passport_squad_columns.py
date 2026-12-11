"""(2026-12-11, Squadmates V2) launcher_passport._put_squad takes only the squad_mate columns the world has.

A passport from a world with newer squad columns (call_order, uid) lands in an older world; an empty uid never
overwrites the one a row has here. A fake cursor stands in for MariaDB (the coop tests need a test database).
    python -m unittest test_passport_squad_columns   (from dev/squad-tests)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import launcher_passport as lp  # noqa: E402


class FakeCursor:
    def __init__(self, columns, here):
        self.columns, self.here, self.done, self.rows, self.lastrowid = columns, here, [], [], 500

    def execute(self, sql, params=()):
        self.done.append((sql, tuple(params)))
        if "information_schema.columns" in sql:
            self.rows = [(c,) for c in self.columns]
        elif sql.startswith("SELECT id, slot FROM squad_mate"):
            self.rows = [(mate_id, slot) for slot, mate_id in self.here.items()]
        else:
            self.rows = []
            if sql.startswith("INSERT INTO squad_mate"):
                self.lastrowid += 1

    def fetchall(self):
        return self.rows

    def mate_writes(self):
        return [(s, p) for s, p in self.done if s.startswith(("INSERT INTO squad_mate", "UPDATE squad_mate"))]


OLD = ["id", "charid", "slot", "name", "race", "face", "nation", "mjob", "sjob", "template"]
NEW = OLD + ["call_order", "uid"]


def passport(uid):
    cols = [c for c in NEW if c != "charid"]
    row = [7, 1, "Ayame", 2, 1, 0, 3, 0, 0, 2, uid]
    return {
        "squad_mate": {"cols": cols, "rows": [row]},
        "squad_job": {"cols": ["squad_id", "job", "level", "exp"], "rows": [[7, 3, 30, 0]]},
        "squad_equip": {"cols": ["squad_id", "job", "slot", "itemid"], "rows": []},
        "squad_unlock": {"cols": [], "rows": []},
    }


class PutSquadColumns(unittest.TestCase):
    def test_new_passport_into_an_older_world(self):
        cur = FakeCursor(OLD, {})
        mapping = lp._put_squad(cur, True, 21, passport("a" * 32), keep_ids=False)
        self.assertEqual(mapping, {7: 501})
        (sql, params), = cur.mate_writes()
        self.assertNotIn("call_order", sql)
        self.assertNotIn("uid", sql)
        self.assertEqual(params[0], 21)

    def test_new_passport_into_a_new_world_carries_uid(self):
        cur = FakeCursor(NEW, {})
        lp._put_squad(cur, True, 21, passport("b" * 32), keep_ids=False)
        (sql, params), = cur.mate_writes()
        self.assertIn("`uid`", sql)
        self.assertIn("b" * 32, params)
        self.assertIn("`call_order`", sql)

    def test_empty_uid_keeps_the_one_here(self):
        cur = FakeCursor(NEW, {1: 40})
        mapping = lp._put_squad(cur, True, 21, passport(""), keep_ids=True)
        self.assertEqual(mapping, {7: 40})
        (sql, params), = cur.mate_writes()
        self.assertTrue(sql.startswith("UPDATE squad_mate"))
        self.assertNotIn("uid", sql)
        self.assertEqual(params[-1], 40)

    def test_coming_home_keeps_its_uid(self):
        cur = FakeCursor(NEW, {1: 40})
        lp._put_squad(cur, True, 21, passport("c" * 32), keep_ids=True)
        (sql, params), = cur.mate_writes()
        self.assertIn("`uid` = ?", sql)
        self.assertIn("c" * 32, params)


if __name__ == "__main__":
    unittest.main()
