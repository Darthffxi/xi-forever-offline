"""(2026-12-12, kentutan85 and Aldroen) After the update to 18 squad slots every .xichar file and character backup made
before it was refused: "The two worlds are on different versions. Update both first." The map server had added
squad_mate.call_order and squad_mate.uid, so the file's squad columns no longer were exactly this world's. Such a file
is now taken, and so is a newer file in an updated world whose server has not started yet.

  python test_older_files.py        (the database settings as in cooptest.py)
"""
import os
import shutil
import tempfile
import unittest

import cooptest as ct
import launcher_passport as pp

ACC, CHAR = 1000, 21828
NEW = ("call_order", "uid")


def setUpModule():
    try:
        ct.drop_worlds()
    except Exception as problem:
        raise unittest.SkipTest(f"no test database: {problem}")


def tearDownModule():
    ct.drop_worlds()


class OlderFiles(unittest.TestCase):
    def setUp(self):
        self.pc, self.laptop = ct.make_world(ct.HOME_DB), ct.make_world(ct.HOST_DB)
        for conn in (self.pc, self.laptop):                 # both start as before the update, whatever the template has
            for column in NEW:
                ct.run(conn, f"ALTER TABLE squad_mate DROP COLUMN IF EXISTS {column}")
            conn.commit()
        ct.make_account(self.pc, ACC, "pcplayer")
        ct.make_character(self.pc, ACC, CHAR, "Traveller")
        ct.make_squad(self.pc, CHAR, [(1, "Momo", 3, 20), (2, "Kasumi", 6, 18)], unlocks=(16535,))
        ct.make_account(self.laptop, ACC, "laptopplayer")
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for conn in (self.pc, self.laptop):
            conn.rollback()
            conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def q(self, conn, sql, params=()):
        rows = ct.run(conn, sql, params)
        conn.rollback()
        return rows

    def mates(self, conn, charid, columns="name"):
        return self.q(conn, f"SELECT {columns} FROM squad_mate WHERE charid = ? ORDER BY slot", (charid,))

    def test_an_older_carry_file_loads_in_an_updated_world(self):
        data = pp.save_carry(self.pc, CHAR)
        pp.finish_server_columns(self.laptop)
        done = pp.load_carry(self.laptop, data, backup_dir=self.tmp)
        self.assertTrue(done["new"])
        # (an empty id: the map server gives the mate one, as it does for every row without)
        self.assertEqual(self.mates(self.laptop, done["charid"], "name, call_order, uid"), [("Momo", 0, ""), ("Kasumi", 0, "")])
        self.assertEqual(self.q(self.laptop, "SELECT COUNT(*) FROM squad_job j JOIN squad_mate m ON m.id = j.squad_id "
                                             "WHERE m.charid = ?", (done["charid"],))[0][0], 4)

    def test_an_older_file_goes_over_the_same_character(self):
        first = pp.load_carry(self.laptop, pp.save_carry(self.pc, CHAR), backup_dir=self.tmp)
        older = pp.save_carry(self.pc, CHAR)
        pp.finish_server_columns(self.laptop)
        uids = self.mates(self.laptop, first["charid"], "uid")
        done = pp.load_carry(self.laptop, older, backup_dir=self.tmp)
        self.assertFalse(done["new"])
        self.assertEqual(self.mates(self.laptop, first["charid"], "uid"), uids, "a mate keeps the id it has here")

    def test_an_older_backup_is_restored(self):
        ct.run(self.pc, "INSERT INTO char_vars (charid, varname, value) VALUES (?, 'SQUAD_ORDER', 21)", (CHAR,))
        self.pc.commit()
        backup = pp.backup_character(self.pc, CHAR)
        pp.finish_server_columns(self.pc)                   # the update: the server moves the order into the column
        ct.run(self.pc, "DELETE FROM char_vars WHERE charid = ? AND varname = 'SQUAD_ORDER'", (CHAR,))
        ct.run(self.pc, "UPDATE squad_mate SET call_order = slot, name = 'Changed' WHERE charid = ?", (CHAR,))
        self.pc.commit()
        before = self.mates(self.pc, CHAR, "id, uid")
        pp.restore_backup(self.pc, backup)
        self.assertEqual(self.mates(self.pc, CHAR, "name, call_order"), [("Momo", 0), ("Kasumi", 0)])
        self.assertEqual(self.mates(self.pc, CHAR, "id, uid"), before)
        self.assertEqual(self.q(self.pc, "SELECT value FROM char_vars WHERE charid = ? AND varname = 'SQUAD_ORDER'", (CHAR,)), [(21,)],
                         "the order as it was then: the server moves it into the column again")

    def test_a_newer_file_loads_in_an_updated_world_that_has_not_started(self):
        pp.finish_server_columns(self.pc)
        ct.run(self.pc, "UPDATE squad_mate SET call_order = 3 - slot WHERE charid = ?", (CHAR,))
        self.pc.commit()
        done = pp.load_carry(self.laptop, pp.save_carry(self.pc, CHAR), backup_dir=self.tmp)
        self.assertEqual(self.mates(self.laptop, done["charid"], "name, call_order, uid"), self.mates(self.pc, CHAR, "name, call_order, uid"))

    def test_the_character_folder_across_the_update(self):
        kits = [os.path.join(self.tmp, n) for n in ("pc", "laptop", "cloud")]
        for folder in kits:
            os.makedirs(folder)
        kit_pc, kit_laptop, cloud = kits
        lines = []
        self.assertEqual(pp.sync_out(self.pc, cloud, kit_pc, lines.append), 1)
        pp.finish_server_columns(self.laptop)
        self.assertEqual(pp.sync_in(self.laptop, cloud, kit_laptop, lines.append), 1, lines)
        # played on the laptop, then the PC: updated, PLAY pressed, its server not started yet
        ct.run(self.laptop, "UPDATE chars SET playtime = 9999 WHERE charname = 'Traveller'")
        ct.run(self.laptop, "UPDATE squad_mate SET uid = REPLACE(UUID(), '-', '')")
        self.laptop.commit()
        self.assertEqual(pp.sync_out(self.laptop, cloud, kit_laptop, lines.append), 1)
        self.assertEqual(pp.sync_in(self.pc, cloud, kit_pc, lines.append), 1, lines)
        self.assertEqual(self.q(self.pc, "SELECT playtime FROM chars WHERE charid = ?", (CHAR,))[0][0], 9999)

    def test_a_save_that_cannot_be_loaded_is_kept_before_it_is_replaced(self):
        kit, cloud = (os.path.join(self.tmp, n) for n in ("pc", "cloud"))
        os.makedirs(kit)
        os.makedirs(cloud)
        lines = []
        passport = pp.unpack(pp.save_carry(self.pc, CHAR))
        passport["schema"] = "0" * 24                       # (a version this world does not know)
        theirs = pp.pack(passport)
        path = os.path.join(cloud, "Traveller" + pp.CARRY_EXT)
        with open(path, "wb") as handle:
            handle.write(theirs)
        for _start in range(2):                             # at every start, kept once
            self.assertEqual(pp.sync_in(self.pc, cloud, kit, lines.append), 0)
        self.assertEqual(pp.sync_out(self.pc, cloud, kit, lines.append), 1)
        with open(path, "rb") as handle:
            self.assertNotEqual(handle.read(), theirs)
        kept = os.listdir(os.path.join(kit, "backups"))
        self.assertEqual(len(kept), 1, kept)
        with open(os.path.join(kit, "backups", kept[0]), "rb") as handle:
            self.assertEqual(handle.read(), theirs)
        self.assertTrue(any(kept[0] in line for line in lines), lines)

    def test_a_visit_that_began_before_the_update_comes_home(self):
        data, _nonce = pp.depart(self.pc, CHAR, {"name": "There"})
        pp.import_guest(self.laptop, data, "guest-1", "key", "guestlogin", "secret")
        back, _generation = pp.export_guest(self.laptop, "guest-1", final=True, save_dir=self.tmp)
        pp.finish_server_columns(self.pc)
        uids = self.mates(self.pc, CHAR, "uid")
        done = pp.come_home(self.pc, back)
        self.assertEqual(done["name"], "Traveller")
        self.assertEqual(self.mates(self.pc, CHAR, "name"), [("Momo",), ("Kasumi",)])
        self.assertEqual(self.mates(self.pc, CHAR, "uid"), uids)

    def test_other_differences_are_still_refused(self):
        def changed(change):
            passport = pp.unpack(pp.save_carry(self.pc, CHAR))
            change(passport)
            return pp.pack(passport)

        def sign(passport):                                 # (a file that is consistent in itself)
            passport["schema"] = pp.layout_signature({t: b["cols"] for t, b in passport["tables"].items()},
                                                     {t: b["cols"] for t, b in passport["squad"].items()})

        def without(table, column):
            def change(passport):
                block = passport["squad"][table]
                i = block["cols"].index(column)
                block["cols"].pop(i)
                for row in block["rows"]:
                    row.pop(i)
                sign(passport)
            return change

        def extra(passport):
            block = passport["squad"]["squad_mate"]
            block["cols"].append("something")
            for row in block["rows"]:
                row.append(1)
            sign(passport)

        def wrong_signature(passport):
            passport["schema"] = "0" * 24

        def short_row(passport):
            passport["squad"]["squad_mate"]["rows"][0].pop()

        pp.finish_server_columns(self.laptop)
        for why, change in (("a column this world needs is missing", without("squad_mate", "nation")),
                            ("another squad table differs", without("squad_job", "exp")),
                            ("a column this world does not know", extra), ("the signature is wrong", wrong_signature),
                            ("a row is too short", short_row)):
            with self.subTest(why):
                with self.assertRaises(pp.PassportError):
                    pp.load_carry(self.laptop, changed(change), backup_dir=self.tmp)
        self.assertEqual(self.q(self.laptop, "SELECT COUNT(*) FROM chars")[0][0], 0)

    def test_a_visit_still_needs_the_same_version(self):
        data, _nonce = pp.depart(self.pc, CHAR, {"name": "There"})
        pp.finish_server_columns(self.laptop)
        with self.assertRaises(pp.PassportError):           # (the way home would carry columns the visitor's world lacks)
            pp.import_guest(self.laptop, data, "guest-1", "key", "guestlogin", "secret")


if __name__ == "__main__":
    unittest.main(verbosity=2)
