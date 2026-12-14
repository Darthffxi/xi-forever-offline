"""launcher_setup.repair_guild_points: shrunk guild point caps (the pre-v0.4.24 import bug, shandi235) are put back
once; an install with the right caps is left alone. Run: python dev/launcher-tests/test_guild_points_repair.py"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import launcher_setup as ls
import launcher_trove


class Repair(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "sql"))
        with open(os.path.join(self.dir, "sql", "guild_item_points.sql"), "w") as f:
            f.write("INSERT INTO `guild_item_points` VALUES (1,92,2,246,8160,2); -- Tarutaru Stool\n")
        self.calls = []
        self.keep = (ls.sql, ls.import_sql, ls.module_sql_files, launcher_trove.restore_pending)
        launcher_trove.restore_pending = lambda: None
        ls.import_sql = lambda mdb, port, pw, files, log=None, run=None: self.calls.append([os.path.relpath(f, self.dir) for f in files])

    def tearDown(self):
        ls.sql, ls.import_sql, ls.module_sql_files, launcher_trove.restore_pending = self.keep

    def run_with(self, cap, era):
        era_file = os.path.join(self.dir, ls.GUILD_ERA_SQL)
        ls.module_sql_files = lambda d: [era_file] if era else []
        ls.sql = lambda *a, **k: cap
        return ls.repair_guild_points({"mariadb_dir": "x", "db_pass": "p"}, self.dir, log=lambda m: None)

    def test_shrunk_era_caps_are_put_back(self):
        self.assertTrue(self.run_with("11", True))
        self.assertEqual(self.calls, [[os.path.join("sql", "guild_item_points.sql"), ls.GUILD_ERA_SQL]])

    def test_right_era_caps_are_left_alone(self):
        self.assertFalse(self.run_with("2720", True))
        self.assertEqual(self.calls, [])

    def test_without_the_era_module_the_full_cap_is_expected(self):
        self.assertTrue(self.run_with("2720", False))
        self.assertEqual(self.calls, [[os.path.join("sql", "guild_item_points.sql")]])
        self.calls.clear()
        self.assertFalse(self.run_with("8160", False))

    def test_unknown_answers_change_nothing(self):
        self.assertFalse(self.run_with("", True))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
