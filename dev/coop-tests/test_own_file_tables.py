"""The tables that go along only in the player's own files (launcher_passport.OWN_FILE_TABLES: the raised chocobo), on
a stand-in database cursor. Run: python test_own_file_tables.py   (the real-database tests are in test_carry.py)"""
import datetime, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")))
import launcher_passport as pp

COLS = ["charid", "first_name", "last_name", "sex", "created", "stage", "strength"]


class Cursor:
    """One table, char_chocobos, with rows as dicts. Understands exactly the statements the two functions send."""
    def __init__(self, cols=COLS, rows=(), fail_insert=False):
        self.cols, self.rows, self.fail_insert, self.log, self.saved, self.out = list(cols), [dict(r) for r in rows], fail_insert, [], None, []

    def execute(self, sql, params=()):
        self.log.append(sql.split()[0] + " " + (sql.split()[1] if len(sql.split()) > 1 else ""))
        if "information_schema.columns" in sql:
            self.out = [(c,) for c in self.cols] if params[0] == "char_chocobos" else []
        elif sql.startswith("SELECT"):
            names = [n.strip("` ") for n in sql[len("SELECT"):sql.index("FROM")].split(",")]
            self.out = [tuple(r[n] for n in names) for r in self.rows if r["charid"] == params[0]]
        elif sql.startswith("SAVEPOINT"):
            self.saved = [dict(r) for r in self.rows]
        elif sql.startswith("ROLLBACK TO"):
            self.rows = self.saved
        elif sql.startswith("RELEASE"):
            self.saved = None
        elif sql.startswith("DELETE"):
            self.rows = [r for r in self.rows if r["charid"] != params[0]]
        elif sql.startswith("INSERT"):
            if self.fail_insert:
                raise RuntimeError("the database said no")
            names = [n.strip("` ") for n in sql[sql.index("(") + 1:sql.index(")")].split(",")]
            self.rows.append(dict(zip(names, params)))
        else:
            raise AssertionError("unexpected statement: " + sql)

    def fetchall(self):
        return self.out

    def fetchone(self):
        return self.out[0] if self.out else None


BIRD = {"charid": 7, "first_name": "Swift", "last_name": "Wind", "sex": 1, "created": datetime.datetime(2026, 12, 1, 8, 30, 0),
        "stage": 3, "strength": 120}


class OwnFileTables(unittest.TestCase):
    def test_read_then_put_on_another_pc(self):
        own = pp._read_own(Cursor(rows=[BIRD, dict(BIRD, charid=8, first_name="Other")]), 7)
        self.assertEqual(own["char_chocobos"]["cols"], COLS[1:])
        self.assertEqual(own["char_chocobos"]["rows"], [["Swift", "Wind", 1, {"t": "2026-12-01 08:30:00"}, 3, 120]])
        laptop = Cursor(rows=[dict(BIRD, charid=21, first_name="Old", stage=1), dict(BIRD, charid=99, first_name="Keep")])
        notes = pp._put_own(laptop, 21, {"own": own})
        self.assertEqual(notes, [])
        mine = [r for r in laptop.rows if r["charid"] == 21]
        self.assertEqual((len(mine), mine[0]["first_name"], mine[0]["stage"], mine[0]["created"]), (1, "Swift", 3, "2026-12-01 08:30:00"))
        self.assertEqual([r["first_name"] for r in laptop.rows if r["charid"] == 99], ["Keep"])     # another character's is untouched

    def test_a_file_without_them_changes_nothing(self):
        for passport in ({}, {"own": None}, {"own": {}}, {"own": {"char_chocobos": "x"}}):
            cur = Cursor(rows=[dict(BIRD, charid=21)])
            self.assertEqual(pp._put_own(cur, 21, passport), [])
            self.assertEqual(len(cur.rows), 1)
            self.assertNotIn("DELETE FROM", cur.log)

    def test_no_chocobo_in_the_file_means_none_here(self):
        cur = Cursor(rows=[dict(BIRD, charid=21)])
        self.assertEqual(pp._put_own(cur, 21, {"own": {"char_chocobos": {"cols": COLS[1:], "rows": []}}}), [])
        self.assertEqual(cur.rows, [])

    def test_other_columns_or_no_table_leave_it_out(self):
        own = pp._read_own(Cursor(rows=[BIRD]), 7)
        other = Cursor(cols=COLS + ["new_column"], rows=[dict(BIRD, charid=21, new_column=0)])
        notes = pp._put_own(other, 21, {"own": own})
        self.assertEqual(len(notes), 1)
        self.assertEqual(len(other.rows), 1)
        none = Cursor(cols=[])
        self.assertEqual(pp._read_own(none, 7), {})
        self.assertEqual(len(pp._put_own(none, 21, {"own": own})), 1)

    def test_bad_rows_are_refused(self):
        for rows in ([["too", "short"]], "text", [[1, 2, 3, 4, 5, 6]] * (pp.OWN_FILE_ROWS + 1)):
            cur = Cursor(rows=[dict(BIRD, charid=21)])
            pp._put_own(cur, 21, {"own": {"char_chocobos": {"cols": COLS[1:], "rows": rows}}})
            self.assertEqual(len(cur.rows), 1)
            self.assertNotIn("DELETE FROM", cur.log)

    def test_a_failed_write_keeps_the_one_here(self):
        own = pp._read_own(Cursor(rows=[BIRD]), 7)
        cur = Cursor(rows=[dict(BIRD, charid=21, first_name="Here")], fail_insert=True)
        notes = pp._put_own(cur, 21, {"own": own})
        self.assertEqual(len(notes), 1)
        self.assertEqual([r["first_name"] for r in cur.rows], ["Here"])

    def test_reading_never_raises(self):
        class Broken(Cursor):
            def execute(self, sql, params=()):
                raise RuntimeError("no database")
        self.assertEqual(pp._read_own(Broken(), 7), {})


if __name__ == "__main__":
    unittest.main()
