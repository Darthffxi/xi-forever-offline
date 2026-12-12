"""(2026-12-11, Yurial and cablemonkey) A visitor whose own world had not started since the update was told the two worlds
are on different versions: the map server adds squad_mate.call_order and squad_mate.uid when it starts, so an updated
world that had not run yet stored squads differently from an updated host. The launcher now adds them itself before
comparing (launcher_passport.finish_server_columns, launcher_coop.start_visit).

  python test_server_columns.py        (the database settings as in cooptest.py)
"""
import unittest

import cooptest as ct
import launcher_coop as co
import launcher_passport as pp


def columns(conn, table):
    cur = conn.cursor()
    try:
        return pp.table_columns(cur, table)
    finally:
        cur.close()
        conn.rollback()


class ServerColumns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.home = ct.make_world(ct.HOME_DB)
            cls.host = ct.make_world(ct.HOST_DB)
        except Exception as problem:            # (no database to test with)
            raise unittest.SkipTest(f"no test database: {problem}")

    @classmethod
    def tearDownClass(cls):
        for conn in (cls.home, cls.host):
            conn.close()
        ct.drop_worlds()

    def test_1_the_columns_are_added_once_in_the_servers_order(self):
        # the host's own server has run: it has both columns, in the order squad_body.cpp adds them
        self.assertEqual(pp.finish_server_columns(self.host), ["squad_mate.call_order", "squad_mate.uid"])
        self.assertEqual(columns(self.host, "squad_mate")[-2:], ["call_order", "uid"])
        self.assertEqual(pp.finish_server_columns(self.host), [], "a second time adds nothing")

    def test_2_an_updated_visitor_that_never_started_matches_after_it(self):
        ct.make_account(self.home, 7001, "visitor")
        ct.make_character(self.home, 7001, 7101, "Visitor")
        ct.make_squad(self.home, 7101, [(1, "Kade", 1, 30), (2, "Rino", 3, 28)])
        pp.finish_server_columns(self.host)
        self.assertNotEqual(pp.schema_signature(self.home), pp.schema_signature(self.host), "before: the layouts differ")
        self.assertEqual(pp.finish_server_columns(self.home), ["squad_mate.call_order", "squad_mate.uid"])
        self.assertEqual(pp.schema_signature(self.home), pp.schema_signature(self.host), "after: the same")
        uids = [r[0] for r in ct.run(self.home, "SELECT uid FROM squad_mate WHERE charid = 7101")]
        self.home.rollback()
        self.assertEqual(len(uids), 2)
        self.assertTrue(all(len(u) == 32 for u in uids), uids)
        self.assertEqual(len(set(uids)), 2, "each mate its own id")

    def test_3_start_visit_gets_past_the_check(self):
        """start_visit with a host greeting from an up-to-date world: the visitor's tables are finished and the check
        passes (the invite here names the visitor's own world, so the next check stops it: proof it got that far)."""
        home_db = ct.HOME_DB
        ct.run(self.home, "ALTER TABLE squad_mate DROP COLUMN IF EXISTS uid")
        ct.run(self.home, "ALTER TABLE squad_mate DROP COLUMN IF EXISTS call_order")
        self.home.commit()
        pp.finish_server_columns(self.host)
        own = pp.world_identity(ct.connect(home_db))
        greeting = {"ok": True, "open": True, "world": own, "versions": {"kit": "v1", "server": "v1"},
                    "schema": pp.schema_signature(self.host)}
        logs = []
        original = co.hello
        co.hello = lambda invite, post=None: greeting
        try:
            with self.assertRaises(co.Refused) as said:
                co.start_visit({"server_dir": None}, ".", {"address": "x", "port": 1, "secret": "s"}, 7101, log=logs.append,
                               connect=lambda: ct.connect(home_db))
        finally:
            co.hello = original
        self.assertIn("your own world", str(said.exception))
        self.assertTrue(any("finished this world's tables" in line for line in logs), logs)

    def test_4_a_real_difference_still_stops_with_the_hint(self):
        greeting = {"ok": True, "open": True, "world": {"id": "elsewhere", "name": "There"},
                    "versions": {"kit": "v1", "server": "v1"}, "schema": "not-the-same"}
        original = co.hello
        co.hello = lambda invite, post=None: greeting
        try:
            with self.assertRaises(co.Refused) as said:
                co.start_visit({"server_dir": None}, ".", {"address": "x", "port": 1, "secret": "s"}, 7101, log=lambda m: None,
                               connect=lambda: ct.connect(ct.HOME_DB))
        finally:
            co.hello = original
        self.assertIn("different versions", str(said.exception))
        self.assertIn("start your own world once", str(said.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
