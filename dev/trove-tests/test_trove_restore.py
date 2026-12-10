"""XITrove M3: verified backups, the lock that keeps backups, restores and PLAY apart, consent to what a restore
loses, and the operator's inspection and verified unlock. The whole-world restore itself (a new data folder, exchanged
by renaming) is tested in test_trove_dirrestore.py.

Runs the launcher's own functions (launcher_trove.py and the four backup paths) against a COMPLETE game database on a
MariaDB of the test run's own (see worldtest.py), with the kit's command-line tools - the same way a player's launcher
does. What is simulated: XITrove transfers are made by a stand-in for the server (trovetest.transfer); "the launcher
died here" is an exception raised at a named step (hooks stop_after), after which nothing is cleaned up; a crash of
the database is a real kill of the disposable MariaDB process. Not simulated here and NOT tested: a power loss, the
launcher's windows, a game client. Run: python test_trove_restore.py"""
import json, os, random, shutil, subprocess, sys, threading, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import worldtest as wt
import launcher_setup
from worldtest import tt, ct, trove, WORLD, ACC, CHAR, CHAR2
import launcher_passport as pp

KIT = None


def finish(process, seconds=30):
    """Waits for a client program whose server was killed; ends it if it does not end by itself."""
    try:
        return process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        return -9


def setUpModule():
    global KIT
    try:
        KIT = wt.Kit()
    except Exception as e:
        raise unittest.SkipTest(f"no disposable database server to test on ({e})")
    tt.no_endless_waits()
    KIT.build_pristine()


def tearDownModule():
    # (did a connection attempt time out and have to be made again during this run? when, and how often)
    sys.stderr.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] connection attempts that timed out and were made again in this run: "
                     f"{len(trove.connect_retried)} {trove.connect_retried[:20]}\n")
    if KIT is not None:
        KIT.close()


def moment():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def network_state():
    """For a test that went wrong: is the test server listening, and how many TCP connections of this PC are in which
    state (a connection that cannot be opened is otherwise impossible to tell from a server that is gone)."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "$c = Get-NetTCPConnection -ErrorAction SilentlyContinue; "
                              "($c | Group-Object State | ForEach-Object { $_.Name + '=' + $_.Count }) -join ' '; "
                              f"'to port {int(KIT.cfg['db_port'])}: ' + ($c | Where-Object {{ $_.RemotePort -eq {int(KIT.cfg['db_port'])} -or $_.LocalPort -eq {int(KIT.cfg['db_port'])} }} | Measure-Object).Count; "
                              "'dynamic ports: ' + ((netsh int ipv4 show dynamicport tcp | Select-String 'Port') -join ' ')"],
                             capture_output=True, text=True, timeout=60).stdout.strip().replace("\n", " | ")
    except Exception as e:
        out = f"(not available: {e})"
    return f"listening: {KIT.listening()}; TCP connections by state: {out}"


class World(unittest.TestCase):
    def run(self, result=None):
        # every test says when it began and ended; one that failed also says what the network looked like right then
        sys.stderr.write(f"[{moment()} begin] ")
        sys.stderr.flush()
        bad = (len(result.errors) + len(result.failures)) if result is not None else 0
        out = super().run(result)
        if result is not None and len(result.errors) + len(result.failures) > bad:
            sys.stderr.write(f"    [{moment()} FAILED: {self.id()}] {network_state()}\n")
        else:
            sys.stderr.write(f"    [{moment()} end]\n")
        sys.stderr.flush()
        return out

    def setUp(self):
        KIT.fresh()
        self.kit, self.cfg = KIT.kit, KIT.cfg
        self.was = trove.KIT_DIR
        trove.KIT_DIR = self.kit
        self.lines = []
        self.conn = None

    def tearDown(self):
        trove.KIT_DIR = self.was
        if self.conn is not None:
            try:
                self.conn.rollback()
                self.conn.close()
            except Exception:
                pass
        for name in (trove.JOURNAL, trove.JOURNAL + ".part"):
            path = os.path.join(self.kit, "backups", name)
            if os.path.exists(path):
                os.remove(path)

    def db(self):
        if self.conn is None:
            self.conn = KIT.connect()
        return self.conn

    def drop_db(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def log(self, line):
        self.lines.append(str(line))

    def play_on(self):
        """After the backup: two more transfers, a withdrawal and a cancellation, and a level."""
        conn = self.db()
        tt.transfer(conn, ACC, CHAR, "put", 4112, 3)
        tt.transfer(conn, ACC, CHAR2, "put", 4112, 4)
        tt.transfer(conn, ACC, CHAR, "take", 4112, 1)
        tt.void(conn, ACC, CHAR, "cancelled-after-backup")
        ct.run(conn, "UPDATE char_stats SET mlvl = 45 WHERE charid = ?", (CHAR,))
        conn.commit()

    def restore(self, dump=None, **kw):
        kw.setdefault("confirm", lambda info: True)
        kw.setdefault("running", False)
        self.drop_db()
        return trove.restore_world(self.cfg, dump or KIT.pristine, kit=self.kit, log=self.log, **kw)

    def recover(self, **kw):
        kw.setdefault("running", False)
        return trove.recover(self.cfg, kit=self.kit, log=self.log, **kw)

    def refused(self, code, fn, *args, **kw):
        with self.assertRaises(trove.TroveRefusal) as caught:
            fn(*args, **kw)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        return str(caught.exception)

    def journal(self):
        return trove.restore_pending(self.kit)

    def discard_previous(self):
        """The operator removes the database folder a finished restore set aside (needed before the next restore)."""
        for item in trove.previous_folders(self.cfg):
            trove.discard_previous(self.cfg, item["name"], kit=self.kit, log=self.log)

    def level(self):
        return int(KIT.root_rows("SELECT mlvl FROM char_stats WHERE charid = ?", (CHAR,), database=WORLD)[0][0])

    def is_the_backup(self, old_epoch=(111111, 222222)):
        """The live world is the pristine backup in everything but the epoch and the audit record."""
        s = KIT.summary()
        self.assertEqual((s["max_log_id"], s["items"]), (3, 2))
        self.assertEqual([(a["puts"], a["takes"], a["voids"], a["rev"]) for a in s["accounts"]], [(2, 0, 1, 2)])
        self.assertEqual(self.level(), 30)
        self.assertEqual(trove.fence_issues(trove.cli_runner(self.cfg, database=WORLD, root=True)), [])
        self.assertEqual(len(KIT.triggers()), 9)
        self.assertNotEqual(tuple(KIT.epoch()), tuple(old_epoch))
        in_bags = int(KIT.root_rows("SELECT COALESCE(SUM(quantity), 0) FROM char_inventory WHERE itemId = 4112", database=WORLD)[0][0])
        in_trove = int(KIT.root_rows("SELECT COALESCE(SUM(quantity), 0) FROM warehouse_item WHERE itemid = 4112", database=WORLD)[0][0])
        self.assertEqual((in_bags, in_trove), (17, 7))           # two characters with 12 each; 5 + 2 stored

    def is_untouched(self, before, triggers=9):
        self.assertEqual(KIT.checksums(), before)
        self.assertEqual(len(KIT.triggers()), triggers)
        self.assertEqual(self.level(), 45)


# ---------------------------------------------------------------------------------------------------------------------
class Backups(World):
    def test_b1_every_launcher_backup_path_writes_a_dump_and_its_manifest(self):
        import setup_gm, server_update, launcher_coop, launcher_update
        made = []
        was = (setup_gm.HERE, server_update.HERE)
        setup_gm.HERE = server_update.HERE = self.kit
        try:
            self.assertEqual(setup_gm.backup(self.cfg), 0)                                   # "Back up database now"
            made += [os.path.join(self.kit, "backups", n) for n in os.listdir(os.path.join(self.kit, "backups")) if n.startswith("db-manual-") and n.endswith(".sql")]
            path = os.path.join(self.kit, "backups", "db-before-update-test.sql")            # git update
            self.assertTrue(server_update.default_backup_db(self.cfg, path))
            made.append(path)
            made.append(launcher_coop.full_backup(self.cfg, self.kit, log=self.log))         # co-op switched on
            real = (launcher_update._download, launcher_update._unpack, launcher_update.update_database)
            launcher_update._download = lambda *a, **k: "nothing"
            launcher_update._unpack = lambda *a, **k: None
            launcher_update.update_database = lambda *a, **k: None
            try:
                launcher_update.update_server(self.kit, self.cfg, {"tag_name": "v9.9.9"}, fetch=None, log=self.log)   # release update
            finally:
                launcher_update._download, launcher_update._unpack, launcher_update.update_database = real
            made += [os.path.join(self.kit, "backups", n) for n in os.listdir(os.path.join(self.kit, "backups")) if n.startswith("db-before-v9.9.9") and n.endswith(".sql")]
        finally:
            setup_gm.HERE, server_update.HERE = was
        self.assertEqual(len(made), 4)
        live = KIT.summary()
        for path in made:
            manifest = trove.read_manifest(path)                     # size, hash and trailer agree with the file
            self.assertEqual(manifest["summary"], live, path)
            self.assertTrue(manifest["single_transaction"] and manifest["whole_schema"])
            self.assertEqual(len(manifest["triggers"]), 9)
            self.assertEqual(manifest["world_id"], trove.world_id(trove.cli_runner(self.cfg)))
            self.assertFalse(os.path.exists(path + ".part") or os.path.exists(trove.manifest_path(path) + ".part"))
            with open(path, "rb") as handle:
                head = handle.read(4000).decode("utf-8", "replace")
            self.assertNotIn("CREATE DATABASE", head)
        # the limited game user made them (no administrator needed for a backup)
        self.assertEqual(self.cfg["db_user"], wt.USER)

    def test_b1_the_manifest_summary_is_what_an_import_of_the_file_holds(self):
        path = os.path.join(self.kit, "backups", "db-test.sql")
        made = trove.dump_database(self.cfg, path, kit=self.kit, running=False)
        scratch = "m3_check"
        KIT.root_sql(f"DROP DATABASE IF EXISTS `{scratch}`;\nCREATE DATABASE `{scratch}`;\n")
        try:
            trove.run_sql(self.cfg, None, database=scratch, root=True, stdin_file=path)
            q = trove.cli_runner(self.cfg, database=scratch, root=True)
            self.assertEqual(trove.summary(q), made["summary"])
            self.assertEqual(trove.table_list(q), [list(t) for t in trove.read_manifest(path)["tables"]])
        finally:
            KIT.root_sql(f"SET foreign_key_checks = 0;\nDROP DATABASE IF EXISTS `{scratch}`;\n")

    def test_b2_a_dump_while_transfers_and_cancellations_run_holds_no_half_transfer(self):
        stop = threading.Event()
        counts = {"n": 0}

        def player():
            conn = KIT.connect()
            try:
                while not stop.is_set():
                    tt.transfer(conn, ACC, CHAR, "put", 4112, 1)
                    tt.transfer(conn, ACC, CHAR, "take", 4112, 1)
                    tt.void(conn, ACC, CHAR, "v%d" % counts["n"])
                    counts["n"] += 1
            finally:
                conn.close()

        worker = threading.Thread(target=player)
        worker.start()
        results = []
        try:
            time.sleep(0.3)
            for i in range(3):
                path = os.path.join(self.kit, "backups", f"db-live-{i}.sql")
                results.append((path, trove.dump_database(self.cfg, path, kit=self.kit, running=True)))
        finally:
            stop.set()
            worker.join()
        self.assertGreater(counts["n"], 3)
        before = KIT.checksums()
        self.assertIn("while the game servers were running", self.refused("backup", self.restore, results[0][0]))
        self.assertEqual(KIT.checksums(), before)                    # a backup made during play is kept, never restored
        self.assertIsNone(self.journal())
        for path, made in results:
            manifest = trove.read_manifest(path)
            self.assertTrue(manifest["servers_running"])
            scratch = "m3_check"
            KIT.root_sql(f"SET foreign_key_checks = 0;\nDROP DATABASE IF EXISTS `{scratch}`;\nCREATE DATABASE `{scratch}`;\n")
            try:
                trove.run_sql(self.cfg, None, database=scratch, root=True, stdin_file=path)
                q = trove.cli_runner(self.cfg, database=scratch, root=True)
                found = trove.summary(q)
                if made["summary"] is not None:              # (only kept when nothing committed during the dump)
                    self.assertEqual(found, made["summary"])
                self.assertEqual(trove.fence_issues(q), [])                                   # token = record
                bags = int(q("SELECT COALESCE(SUM(quantity), 0) FROM char_inventory WHERE itemId = 4112")[0][0])
                stored = int(q("SELECT COALESCE(SUM(quantity), 0) FROM warehouse_item WHERE itemid = 4112")[0][0])
                self.assertEqual(bags + stored, 24)                                            # every crystal in exactly one place
                account = found["accounts"][0]
                self.assertEqual(account["puts"] + account["takes"], account["rev"])           # one log row per transfer
                self.assertEqual(int(q("SELECT COUNT(*) FROM warehouse_log")[0][0]), account["puts"] + account["takes"] + account["voids"])
            finally:
                KIT.root_sql(f"SET foreign_key_checks = 0;\nDROP DATABASE IF EXISTS `{scratch}`;\n")

    def test_b3_a_backup_that_was_interrupted_leaves_no_usable_file(self):
        path = os.path.join(self.kit, "backups", "db-cut.sql")
        with self.assertRaises(trove.Interrupted):
            trove.dump_database(self.cfg, path, kit=self.kit, running=False, hooks={"stop_after": "dump-written"})
        self.assertTrue(os.path.exists(path + ".part"))
        self.assertFalse(os.path.exists(path) or os.path.exists(trove.manifest_path(path)))
        self.assertIn("does not exist", self.refused("backup", trove.read_manifest, path))
        # the dump program itself is killed part-way: no file with the final name, no manifest
        def killed(cmd, **kw):
            if any("mariadb-dump" in str(part) for part in cmd[:1]):
                process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=kw.get("env"))
                time.sleep(0.05)
                process.kill()
                process.wait()
                return subprocess.CompletedProcess(cmd, 1, b"", b"killed")
            return subprocess.run(cmd, **kw)
        with self.assertRaises(RuntimeError):
            trove.dump_database(self.cfg, path, kit=self.kit, running=False, run=killed)
        self.assertFalse(os.path.exists(path) or os.path.exists(path + ".part") or os.path.exists(trove.manifest_path(path)))
        # a later backup to the same name works and clears what was left
        trove.dump_database(self.cfg, path, kit=self.kit, running=False)
        trove.read_manifest(path)

    def test_b4_a_dump_without_its_manifest_is_incomplete(self):
        path = os.path.join(self.kit, "backups", "db-nomanifest.sql")
        with self.assertRaises(trove.Interrupted):
            trove.dump_database(self.cfg, path, kit=self.kit, running=False, hooks={"stop_after": "dump-published"})
        self.assertTrue(os.path.exists(path))
        self.assertFalse(os.path.exists(trove.manifest_path(path)))
        self.assertIn("no manifest", self.refused("backup", trove.read_manifest, path))
        self.assertIn("no manifest", self.refused("backup", self.restore, path))
        before = KIT.checksums()
        called = []
        self.refused("backup", trove.restore_dump, self.cfg, path, kit=self.kit, running=False, legacy=lambda c, p: called.append(p) or True)
        self.assertEqual((called, KIT.checksums()), ([], before))                            # this world has XITrove history: refused

    def test_b5_a_file_that_is_not_the_one_its_manifest_was_written_for(self):
        path = os.path.join(self.kit, "backups", "db-good.sql")
        trove.dump_database(self.cfg, path, kit=self.kit, running=False)
        good = open(path, "rb").read()
        before = KIT.checksums()
        cases = {"cut short": good[:len(good) // 2], "one byte changed": good[:5000] + bytes([good[5000] ^ 1]) + good[5001:],
                 "trailer cut off": good[:good.rindex(b"-- Dump completed")],
                 "another dump": open(KIT.pristine, "rb").read()}
        for name, data in cases.items():
            with open(path, "wb") as handle:
                handle.write(data)
            self.refused("backup", self.restore, path)
            self.assertEqual(KIT.checksums(), before, name)
            self.assertIsNone(self.journal(), name)
        with open(path, "wb") as handle:
            handle.write(good)
        trove.read_manifest(path)

    def test_b6_a_manifest_that_does_not_fit(self):
        path = os.path.join(self.kit, "backups", "db-m.sql")
        trove.dump_database(self.cfg, path, kit=self.kit, running=False)
        good = json.load(open(trove.manifest_path(path), encoding="utf-8"))
        before = KIT.checksums()

        def with_manifest(change):
            manifest = json.loads(json.dumps(good))
            change(manifest)
            with open(trove.manifest_path(path), "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)

        with_manifest(lambda m: m.update(world_id="another-world"))
        self.assertIn("not a backup of this world", self.refused("backup", self.restore, path))
        with_manifest(lambda m: m.update(world_id=None))
        self.refused("backup", self.restore, path)
        with_manifest(lambda m: m["summary"]["accounts"][0].update(rev=99))
        self.assertIn("does not match its manifest", self.refused("backup", self.restore, path))
        with_manifest(lambda m: m["tables"].append(["made_up", "InnoDB"]))
        self.refused("backup", self.restore, path)
        with_manifest(lambda m: m["triggers"].pop())
        self.refused("backup", self.restore, path)
        with_manifest(lambda m: m.update(format=99))
        self.refused("backup", self.restore, path)
        with_manifest(lambda m: m.update(single_transaction=False))
        self.refused("backup", self.restore, path)
        with open(trove.manifest_path(path), "w") as handle:
            handle.write("{ not json")
        self.refused("backup", self.restore, path)
        self.assertEqual(KIT.checksums(), before)
        self.assertIsNone(self.journal())
        self.assertEqual(launcher_setup.restore_folders(self.cfg["mariadb_dir"]), [])          # nothing is left behind
        self.assertEqual(trove.guard_state(self.cfg["mariadb_dir"], self.kit), "free")


# ---------------------------------------------------------------------------------------------------------------------
class Closed:
    """What "closed" means while a restore journal exists, and what "open again" means."""

    def closed(self):
        self.assertIsNotNone(self.journal())
        self.assertFalse(trove.gate_before_database(self.cfg, self.kit)["start"])          # asked before the database is started
        gate = trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lambda line: None)
        self.assertEqual((gate["start"], gate["xitrove_ok"]), (False, False))
        with self.assertRaises(RuntimeError):                                              # ...and MariaDB itself is not started
            launcher_setup.start_mariadb(self.cfg["mariadb_dir"], self.cfg["db_port"])
        self.refused("restore", trove.restore_world, self.cfg, KIT.pristine, kit=self.kit, running=False)
        self.refused("restore", trove.restore_dump, self.cfg, KIT.pristine, kit=self.kit, running=False)
        self.refused("restore", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=False)
        with self.assertRaises(RuntimeError):
            trove.dump_database(self.cfg, os.path.join(self.kit, "backups", "db-during.sql"), kit=self.kit, running=False)
        self.assertFalse(os.path.exists(os.path.join(self.kit, "backups", "db-during.sql")))
        self.refused("restore", trove.guard_replace, lambda *a: [], CHAR, None, None, kit=self.kit)
        self.refused("running", self.recover, running=True)
        self.refused("running", self.rollback, running=True)

    def open_again(self):
        self.assertIsNone(self.journal())
        self.assertEqual(trove.guard_state(self.cfg["mariadb_dir"], self.kit), "free")
        self.assertTrue(trove.gate_before_database(self.cfg, self.kit)["start"])
        self.assertTrue(trove.preflight(trove.cli_runner(self.cfg), self.kit)["start"])

    def rollback(self, **kw):
        kw.setdefault("running", False)
        return trove.rollback_world(self.cfg, kit=self.kit, log=self.log, **kw)

    def interrupted(self, step, **kw):
        with self.assertRaises(trove.Interrupted):
            self.restore(hooks={"stop_after": step}, **kw)

    def admin_rows(self):
        return KIT.root_rows("SELECT action, operator FROM warehouse_admin ORDER BY id", database=WORLD)


# ---------------------------------------------------------------------------------------------------------------------
class Operator(World):
    """Batch 4: inspection of a locked trove and the verified unlock."""

    def lock(self, state="restored", detail="test"):
        KIT.root_sql(f"UPDATE warehouse_account SET lock_state = '{state}', lock_detail = '{detail}', locked_at = NOW() WHERE accid = {ACC};\n", database=WORLD)

    def lock_state(self):
        return KIT.root_rows("SELECT lock_state FROM warehouse_account WHERE accid = ?", (ACC,), database=WORLD)[0][0]

    def test_inspect_reads_only_and_names_the_undone_transfers(self):
        conn = self.db()
        backup = pp.backup_character(conn, CHAR)                     # the copy that will be put back by hand
        token_then = tt.token_of(conn, CHAR)
        tt.transfer(conn, ACC, CHAR, "put", 4112, 3)                 # a deposit and a withdrawal after it
        tt.transfer(conn, ACC, CHAR, "take", 4112, 1)
        # an offending load done outside the launcher (the guard would refuse it): the old rows come back
        ct.run(conn, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (token_then, CHAR))
        conn.commit()
        self.lock("restored", "character 21828 has [WH]gen x but the trove expects y")
        before = KIT.checksums()
        info = trove.inspect(trove.cli_runner(self.cfg), ACC, self.kit)
        self.assertEqual(KIT.checksums(), before)
        self.assertEqual(info["account"]["lock"], "restored")
        self.assertTrue(info["binding"]["matches"])
        self.assertEqual([i["kind"] for i in info["issues"]], ["restored"])
        self.assertEqual([(u["op"], u["quantity"]) for u in info["undone"]], [("put", 3), ("take", 1)])   # in the order they happened
        self.assertIn("duplicate candidate", info["undone"][0]["means"])
        self.assertIn("loss candidate", info["undone"][1]["means"])
        text = trove.report(info)
        for part in ("lock: restored", "RESTORED - Traveller", "duplicate candidate", "loss candidate", "same account"):
            self.assertIn(part, text)
        self.assertTrue(backup)

    def test_unlock_is_refused_while_the_data_is_inconsistent_and_cannot_be_forced(self):
        conn = self.db()
        token = tt.token_of(conn, CHAR)
        ct.run(conn, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (token % 2000000000 + 1, CHAR))
        conn.commit()
        self.lock()
        before = KIT.checksums()
        self.assertIn("stays locked", self.refused("locked", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=False))
        self.refused("check", trove.verified_unlock, self.cfg, ACC, "", kit=self.kit, running=False)          # who is doing it?
        self.refused("running", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=True)
        self.assertEqual(KIT.checksums(), before)
        self.assertEqual(self.lock_state(), "restored")
        # a foreign token on another character of the account keeps it locked too
        ct.run(conn, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (token, CHAR))
        ct.run(conn, "DELETE FROM warehouse_char WHERE charid = ?", (CHAR2,))
        conn.commit()
        self.refused("locked", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=False)
        self.assertEqual(self.lock_state(), "restored")
        self.refused("check", trove.verified_unlock, self.cfg, ACC + 5, "tester", kit=self.kit, running=False)  # not locked / no such trove

    def test_unlock_after_the_undo_that_restores_consistency(self):
        conn = self.db()
        current = pp.backup_character(conn, CHAR)                    # the copy the trove knows
        token = tt.token_of(conn, CHAR)
        ct.run(conn, "DELETE FROM char_vars WHERE charid = ? AND varname = '[WH]gen'", (CHAR,))      # an offending load, by hand
        ct.run(conn, "UPDATE char_stats SET mlvl = 12 WHERE charid = ?", (CHAR,))
        conn.commit()
        self.lock("restored", "character 21828 has no [WH]gen but the trove expects x")
        self.refused("locked", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=False)
        with self.assertRaises(pp.TroveBlocked):
            pp.restore_backup(conn, current)                         # the launcher's normal restore: a locked trove refuses
        pp.restore_backup(conn, current, trove_operator=True)        # the operator's undo: only the matching copy
        self.assertEqual(tt.token_of(conn, CHAR), token)
        self.assertEqual(self.lock_state(), "restored")              # consistent again, still locked: unlocking is its own step
        items = KIT.checksums()["warehouse_item"], KIT.checksums()["char_inventory"]
        self.assertTrue(trove.verified_unlock(self.cfg, ACC, "tester", kit=self.kit, running=False))
        self.assertEqual(self.lock_state(), "")
        self.assertEqual((KIT.checksums()["warehouse_item"], KIT.checksums()["char_inventory"]), items)     # no item was touched
        self.assertEqual(tt.token_of(conn, CHAR), token)             # no token was touched
        audit = KIT.root_rows("SELECT accid, action, operator, detail, state_before FROM warehouse_admin", database=WORLD)
        self.assertEqual((audit[0][0], audit[0][1], audit[0][2]), (str(ACC), "unlock", "tester"))
        self.assertIn("restored", audit[0][3])
        self.assertIn("restored", audit[0][4])
        self.refused("check", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=False)  # not locked any more
        self.assertEqual(len(KIT.root_rows("SELECT id FROM warehouse_admin", database=WORLD)), 1)

    def test_an_owner_lock_is_not_cleared_for_another_account(self):
        KIT.root_sql(f"UPDATE accounts SET login = 'someoneelse' WHERE id = {ACC};\n", database=WORLD)
        self.lock("owner", "the account is not the one this trove is bound to")
        info = trove.inspect(trove.cli_runner(self.cfg), ACC, self.kit)
        self.assertFalse(info["binding"]["matches"])
        self.assertIn("NOT the same account", trove.report(info))
        self.refused("locked", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=False)
        self.assertEqual(self.lock_state(), "owner")

    def test_inspect_a_foreign_token(self):
        KIT.root_sql(f"DELETE FROM warehouse_char WHERE charid = {CHAR2};\n", database=WORLD)
        info = trove.inspect(trove.cli_runner(self.cfg), ACC, self.kit)
        self.assertEqual([(i["kind"], i["name"]) for i in info["issues"]], [("foreign", "Sibling")])
        self.assertIn("FOREIGN - Sibling", trove.report(info))

    def delete_sibling_and_lock(self):
        """Krellion's world (2026-12-09): Sibling used the trove, was deleted on the launcher's CHARACTERS page (renamed
        _<charid>, accid 0, its char_vars and '[WH]gen' gone, its record kept), and the server of before F1b locked the
        whole account for it at the next /trove."""
        import launcher_charcards as cc
        conn = self.db()
        name = KIT.root_rows("SELECT charname FROM chars WHERE charid = ?", (CHAR2,), database=WORLD)[0][0]
        login = KIT.root_rows("SELECT login FROM accounts WHERE id = ?", (ACC,), database=WORLD)[0][0]
        self.assertEqual(cc.delete_character(conn, CHAR2, [login]), name)
        self.assertEqual(KIT.root_rows("SELECT COUNT(*) FROM warehouse_char WHERE charid = ?", (CHAR2,), database=WORLD)[0][0], "1")
        self.lock("restored", f"character {CHAR2} has no [WH]gen but the trove expects 5")
        return name

    def test_f1b_a_deleted_character_does_not_keep_the_operator_from_unlocking(self):
        self.delete_sibling_and_lock()
        self.assertEqual(trove.inspect(trove.cli_runner(self.cfg), ACC, self.kit)["issues"], [])
        self.assertTrue(trove.verified_unlock(self.cfg, ACC, "tester", kit=self.kit, running=False))
        self.assertEqual(self.lock_state(), "")

    def test_f1c_play_lifts_a_lock_that_only_a_deleted_character_caused(self):
        name = self.delete_sibling_and_lock()
        items = KIT.checksums()["warehouse_item"], KIT.checksums()["char_inventory"]
        lines = []
        out = trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lines.append, running=False)
        self.assertEqual((out["start"], out["xitrove_ok"]), (True, True))
        self.assertEqual(self.lock_state(), "")
        self.assertTrue(any("deleted since" in line and "open again" in line for line in lines), lines)
        self.assertFalse(any("is locked" in line for line in lines), lines)
        self.assertEqual((KIT.checksums()["warehouse_item"], KIT.checksums()["char_inventory"]), items)       # no item was touched
        audit = KIT.root_rows("SELECT accid, action, operator, detail FROM warehouse_admin", database=WORLD)
        self.assertEqual((audit[0][0], audit[0][1], audit[0][2]), (str(ACC), "unlock", trove.DELETED_LOCK_OPERATOR))
        self.assertIn(f"character {CHAR2} (_{CHAR2}), deleted since", audit[0][3])         # (the delete renamed it; was {name})
        self.assertTrue(name)

    def test_f1c_any_other_lock_stays_for_the_operator(self):
        conn = self.db()
        # a lock that names a living character (still on its account): stays, even if its token matches again
        self.lock("restored", f"character {CHAR} has no [WH]gen but the trove expects 5")
        lines = []
        trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lines.append, running=False)
        self.assertEqual(self.lock_state(), "restored")
        self.assertTrue(any("is locked" in line for line in lines), lines)
        # a deleted character named, but another character of the account does not match: the fence fails, stays
        self.delete_sibling_and_lock()
        token = tt.token_of(conn, CHAR)
        ct.run(conn, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (token % 2000000000 + 1, CHAR))
        conn.commit()
        lines = []
        trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lines.append, running=False)
        self.assertEqual(self.lock_state(), "restored")
        self.assertTrue(any("stays locked" in line for line in lines), lines)
        # an owner lock, and the servers running: stays
        ct.run(conn, "UPDATE char_vars SET value = ? WHERE charid = ? AND varname = '[WH]gen'", (token, CHAR))
        conn.commit()
        trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lines.append, running=True)
        self.assertEqual(self.lock_state(), "restored")
        self.lock("owner", f"character {CHAR2} has no [WH]gen but the trove expects 5")
        trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lines.append, running=False)
        self.assertEqual(self.lock_state(), "owner")
        has_admin = KIT.root_rows("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = 'warehouse_admin'",
                                  (WORLD,), database=WORLD)[0][0] == "1"
        self.assertFalse(has_admin and KIT.root_rows("SELECT id FROM warehouse_admin", database=WORLD), "an unlock was written")

    def test_the_command_line(self):
        with open(os.path.join(self.kit, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(self.cfg, handle)
        self.assertEqual(trove.main(["launcher_trove.py", "status"]), 0)
        self.assertEqual(trove.main(["launcher_trove.py", "inspect", "Traveller"]), 0)
        self.assertEqual(trove.main(["launcher_trove.py", "inspect", str(ACC)]), 0)
        self.assertEqual(trove.main(["launcher_trove.py", "unlock", str(ACC), "--operator", "tester"]), 2)     # not locked: refused
        self.assertEqual(trove.main(["launcher_trove.py", "rollback"]), 2)                                     # no journal: refused
        self.assertEqual(trove.main(["launcher_trove.py", "nonsense"]), 1)


# ---------------------------------------------------------------------------------------------------------------------
class ReviewFollowUp(World):
    """The corrections of the consolidated independent code review (2026-11-23)."""

    def gate(self):
        return trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lambda line: None)

    def test_f2_the_launcher_starts_no_server_while_a_backup_is_made(self):
        seen = {}
        path = os.path.join(self.kit, "backups", "db-locked.sql")

        def at(step):
            seen[step] = self.gate()

        def run(cmd, **kw):
            if "mariadb-dump" in str(cmd[0]):
                seen["dump-running"] = self.gate()
            return subprocess.run(cmd, **kw)

        self.assertTrue(self.gate()["start"])
        trove.dump_database(self.cfg, path, kit=self.kit, running=False, run=run, hooks={"on": at})
        for step in ("dump-prepared", "dump-running", "dump-written", "dump-published"):       # preparation, execution, publication
            self.assertFalse(seen[step]["start"], step)
            self.assertFalse(seen[step]["xitrove_ok"], step)
            self.assertIn("being backed up", seen[step]["message"], step)
        self.assertTrue(os.path.exists(trove.manifest_path(path)))
        self.assertIsNone(trove.busy(self.kit))                      # released once the manifest is written
        self.assertTrue(self.gate()["start"])
        self.assertIs(trove.read_manifest(path)["servers_running"], False)
        self.assertEqual(trove.read_manifest(path)["servers_seen"], [False, False])

    def test_f2_a_server_seen_before_or_after_the_dump_makes_it_an_online_backup(self):
        live = KIT.checksums()
        for name, answers in (("started-during", [False, True]), ("stopped-during", [True, False]), ("running", [True, True])):
            path = os.path.join(self.kit, "backups", f"db-{name}.sql")
            left = list(answers)
            trove.dump_database(self.cfg, path, kit=self.kit, running=lambda: left.pop(0))
            self.assertEqual(left, [], name)                         # asked twice: before and after
            manifest = trove.read_manifest(path)                     # the backup is saved and complete...
            self.assertIs(manifest["servers_running"], True, name)
            self.assertEqual(manifest["servers_seen"], answers, name)
            self.assertIn("while the game servers were running", self.refused("backup", self.restore, path))   # ...and not restorable
            self.assertEqual(KIT.checksums(), live, name)
        # a manifest that does not say (an older or damaged one) is not taken as "offline" either
        path = os.path.join(self.kit, "backups", "db-unsaid.sql")
        trove.dump_database(self.cfg, path, kit=self.kit, running=False)
        manifest = json.load(open(trove.manifest_path(path), encoding="utf-8"))
        del manifest["servers_running"]
        json.dump(manifest, open(trove.manifest_path(path), "w", encoding="utf-8"))
        self.refused("backup", self.restore, path)

    def test_f2_the_lock_is_released_by_a_backup_that_dies_and_held_through_a_restore(self):
        path = os.path.join(self.kit, "backups", "db-second.sql")
        # (who holds the lock, stale locks, other processes: class ReviewLocks)
        trove.dump_database(self.cfg, path, kit=self.kit, running=False)
        # a backup that dies leaves no lock behind
        with self.assertRaises(trove.Interrupted):
            trove.dump_database(self.cfg, path, kit=self.kit, running=False, hooks={"stop_after": "dump-written"})
        self.assertIsNone(trove.busy(self.kit))
        # the restore holds the same lock from its first step (its own backup inside it included)
        self.play_on()
        seen = {}
        old_epoch = KIT.epoch()
        self.restore(hooks={"on": lambda step: seen.setdefault(step, self.gate())})
        for step in ("journal-written", "folder-created", "second-started", "imported", "validated", "confirmed", "finalized",
                     "marker-written", "ready", "old-stopped", "swap-1-intent", "renamed-1", "swap-2-intent", "renamed-2",
                     "started", "verified", "logged"):
            self.assertFalse(seen[step]["start"], step)
        self.assertIn("being restored", seen["imported"]["message"])
        self.is_the_backup(old_epoch)
        self.assertIsNone(trove.busy(self.kit))
        self.assertTrue(self.gate()["start"])

    # ----- Finding 3: consent to exactly what is rolled back -----
    def test_f3_confirm_restore(self):
        import server_update
        said = []
        real = server_update.say
        server_update.say = lambda *a: said.append(" ".join(str(x) for x in a))
        try:
            info = {"lost": {"put": 2, "take": 1, "void": 1}, "text": "This puts the whole world back ... 3 XITrove transfer(s) and 1 cancellation(s)."}
            none = {"lost": {"put": 0, "take": 0, "void": 0}, "text": "nothing of XITrove"}
            self.assertEqual(server_update.loss_key(info["lost"]), "3:1")
            self.assertTrue(server_update.confirm_restore(info, accept="3:1"))
            for wrong in ("3:0", "2:1", "0:0", "", "yes", "3:1 "):
                self.assertFalse(server_update.confirm_restore(info, accept=wrong), wrong)
            self.assertFalse(server_update.confirm_restore(info))                               # nobody agreed, nobody to ask
            self.assertIn("--accept-loss 3:1", said[-1])
            self.assertTrue(server_update.confirm_restore(none))                                # nothing of XITrove is lost
            self.assertFalse(server_update.confirm_restore(none, accept="3:1"))                 # ...but an agreement to something else does not fit
            asked = []
            self.assertTrue(server_update.confirm_restore(info, ask=lambda i: asked.append(i) or True))
            self.assertFalse(server_update.confirm_restore(info, ask=lambda i: False))
            self.assertEqual(asked, [info])
            said.clear()
            self.assertFalse(server_update.confirm_restore(info, ask=lambda i: None))           # asked, but nobody could answer
            self.assertIn("--accept-loss 3:1", said[-1])
            self.assertTrue(all(info["text"] in line or line.startswith("!!") or line == none["text"] for line in said))   # the consequences are always said
        finally:
            server_update.say = real

    def test_f3_undo_declined_accepted_and_changed_numbers(self):
        import server_update
        said = []
        was = (server_update.HERE, server_update.say, trove.servers_running, server_update.load_state, server_update.ACCEPT_LOSS)
        server_update.HERE = self.kit
        server_update.say = lambda *a: said.append(" ".join(str(x) for x in a))
        trove.servers_running = lambda: False
        try:
            path = os.path.join(self.kit, "backups", "db-before-update-y.sql")
            self.assertTrue(server_update.default_backup_db(self.cfg, path))
            server_update.load_state = lambda: {"db_backup": path}
            # nothing played since the backup: nothing of XITrove is lost, the Undo question itself is the consent
            self.assertEqual(server_update.undo_consequences(self.cfg)[1], "0:0")
            self.play_on()
            live = KIT.checksums()
            old_epoch = KIT.epoch()
            self.drop_db()
            # what the launcher window shows before it asks - reading only
            text, key = server_update.undo_consequences(self.cfg)
            self.assertEqual(key, "3:1")
            self.assertIn("3 XITrove transfer(s) and 1 cancellation(s)", text)
            self.assertEqual(KIT.checksums(), live)
            self.assertEqual(launcher_setup.restore_folders(self.cfg["mariadb_dir"]), [])     # the folder it was read into is gone
            self.assertIsNone(self.journal())
            # 1. nobody agreed (the command line without --accept-loss, not at a keyboard): not restored
            server_update.ACCEPT_LOSS = None
            self.assertFalse(server_update.default_restore_db(self.cfg, path))
            self.is_untouched(live)
            self.assertIsNone(self.journal())
            self.assertTrue(any("--accept-loss 3:1" in line for line in said), said)
            self.assertTrue(any("cancelled" in line for line in said), said)
            # 2. the player said no in the window: the undo is not even started with --restore-db (launcher_gui.undo
            #    returns); at the keyboard the answer is the same refusal
            real_isatty, real_ask = server_update.sys.stdin, server_update.ask_at_keyboard

            class Keyboard:
                def isatty(self):
                    return True
            server_update.sys.stdin = Keyboard()
            try:
                server_update.ask_at_keyboard = lambda info: False
                self.assertFalse(server_update.default_restore_db(self.cfg, path))
                self.is_untouched(live)
                # 3. agreed to other numbers than the restore finds (more was played after the question): not restored
                server_update.ACCEPT_LOSS = "2:1"
                self.assertFalse(server_update.default_restore_db(self.cfg, path))
                self.is_untouched(live)
                self.assertTrue(any("not what was agreed to" in line for line in said), said)
                # 4. agreed at the keyboard
                server_update.ACCEPT_LOSS = None
                server_update.ask_at_keyboard = lambda info: True
                self.assertTrue(server_update.default_restore_db(self.cfg, path))
            finally:
                server_update.sys.stdin, server_update.ask_at_keyboard = real_isatty, real_ask
            self.is_the_backup(old_epoch)
            # (the database folder of before that restore is kept; a further restore begins only when the operator removed it)
            self.assertFalse(server_update.default_restore_db(self.cfg, path))
            self.assertTrue(any("discard-previous" in line for line in said), said)
            self.discard_previous()
            # 5. agreed in the window to exactly the numbers
            self.play_on()
            old_epoch = KIT.epoch()
            self.drop_db()
            server_update.ACCEPT_LOSS = "3:1"
            self.assertTrue(server_update.default_restore_db(self.cfg, path))
            self.is_the_backup(old_epoch)
            # the command line carries the agreement to the function
            self.assertIn("--accept-loss", server_update.__doc__)
        finally:
            server_update.HERE, server_update.say, trove.servers_running, server_update.load_state, server_update.ACCEPT_LOSS = was

    # ----- Credentials are not on any command line -----
    def test_no_password_is_on_a_command_line(self):
        commands = []
        secrets = [self.cfg["db_pass"], KIT.keys["root"]]

        real_run = subprocess.run

        def run(cmd, **kw):
            commands.append(" ".join(str(part) for part in cmd))
            if "mariadb-install-db" not in commands[-1]:             # (that one has no connection, so no password at all)
                self.assertIn("MYSQL_PWD", kw.get("env", {}))
            return real_run(cmd, **kw)

        self.play_on()
        path = os.path.join(self.kit, "backups", "db-quiet.sql")
        trove.dump_database(self.cfg, path, kit=self.kit, running=False, run=run)
        self.drop_db()
        real_init = launcher_setup.init_mariadb                      # (mariadb-install-db for the new folder is recorded too)
        launcher_setup.init_mariadb = lambda *a, **k: real_init(*a, run=run, **k)
        try:
            trove.restore_world(self.cfg, path, kit=self.kit, confirm=lambda info: True, running=False, run=run, log=self.log)
        finally:
            launcher_setup.init_mariadb = real_init
        self.assertTrue(any("mariadb-install-db" in c for c in commands))
        self.assertTrue(any("mariadb" in c and "SHUTDOWN" not in c for c in commands))
        trove.inspect(trove.cli_runner(self.cfg, run=run), ACC, self.kit)
        self.assertGreater(len(commands), 40)
        for command in commands:
            self.assertNotIn("--password", command)
            self.assertFalse(any(secret and secret in command for secret in secrets), "a password is on a command line")
        self.assertEqual([a for a in trove._client_args(self.cfg, root=True) if "pass" in a.lower()], [])
        self.assertNotIn("MYSQL_PWD", os.environ)                    # this process's own environment is not changed
        with self.assertRaises(RuntimeError) as caught:              # an error message does not carry it either
            trove.run_sql(self.cfg, "SELECT * FROM no_such_table;\n", database=WORLD)
        self.assertFalse(any(secret in str(caught.exception) for secret in secrets))


# ---------------------------------------------------------------------------------------------------------------------
class OtherProcess:
    """A second process (trove_child.py) for the lock tests: REAL processes and the operating system's lock."""

    def child(self, job):
        process = subprocess.Popen([sys.executable, "-B", os.path.join(os.path.dirname(os.path.abspath(__file__)), "trove_child.py")],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write(json.dumps(dict(job, kit=self.kit)) + "\n")
        process.stdin.flush()
        self.addCleanup(self.end, process)
        return process

    def end(self, process):
        if process.poll() is None:
            process.kill()
        process.wait()
        for stream in (process.stdin, process.stdout, process.stderr):
            try:
                stream.close()
            except Exception:
                pass

    def holder(self, what, age=0):
        process = self.child({"do": "hold", "what": what, "age": age})
        self.assertEqual(process.stdout.readline().strip(), "held", process.stderr.read() if process.poll() is not None else "")
        return process

    def release(self, process):
        process.stdin.write("\n")
        process.stdin.flush()
        self.assertEqual(process.stdout.readline().strip(), "released")
        process.wait()

    def gate(self):
        return trove.start_gate(self.cfg, self.kit, {"xitrove": True}, log=lambda line: None)

    def folders(self):
        return sorted(n for n in os.listdir(self.cfg["mariadb_dir"]) if n.startswith("data"))


class ReviewLocks(OtherProcess, Closed, World):
    """One holder for every path that replaces the world, and a lock that is held exactly as long as its holder works -
    whatever its age, whatever a process id says (independent review of 2026-11-24, findings 1 and 4)."""

    def test_recover_and_the_way_back_refuse_while_another_process_holds_the_lock(self):
        self.play_on()
        self.drop_db()
        old_epoch = KIT.epoch()
        self.interrupted("ready")
        folders = self.folders()
        for what in ("backup", "restore"):
            other = self.holder(what)
            text = self.refused("busy", self.recover)
            self.assertIn("Nothing was changed", text)
            self.assertIn("a " + what, text)                         # the message says who holds it
            self.refused("busy", self.rollback)
            self.assertFalse(trove.finish_restore(self.cfg, self.kit, log=self.log))
            self.assertEqual(self.folders(), folders, what)          # no folder was renamed or removed
            self.assertEqual(self.journal()["phase"], "ready", what)
            self.release(other)
        self.assertEqual(self.recover()["outcome"], "restored")
        self.is_the_backup(old_epoch)
        self.open_again()

    def test_two_processes_finish_the_same_restore_at_the_same_moment(self):
        for pair in (("recover", "recover"), ("recover", "rollback"), ("rollback", "rollback")):
            KIT.fresh()
            self.conn = None
            self.play_on()
            played = KIT.summary()
            self.drop_db()
            old_epoch = KIT.epoch()
            self.interrupted("ready", operator="tester")
            journal = self.journal()
            go = os.path.join(self.kit, "go-" + "-".join(pair))
            children = [self.child({"do": do, "cfg": self.cfg, "go": go}) for do in pair]
            time.sleep(1.0)                                          # both are started and wait for the signal
            open(go, "w").close()
            answers = []
            for process in children:
                out, err = process.communicate(timeout=900)
                self.assertTrue(out.strip(), err)
                answers.append(json.loads(out.strip().splitlines()[-1]))
            done = [a["outcome"] for a in answers if "outcome" in a and a["outcome"] in ("restored", "not-restored")]
            self.assertEqual(len(done), 1, answers)                  # exactly one of them did the work...
            for a in answers:                                        # ...the other was refused, or came when it was over
                if a.get("outcome") not in ("restored", "not-restored"):
                    self.assertTrue(a.get("refused") in ("busy", "check") or a.get("outcome") == "nothing", answers)
            KIT.start_server()                                       # (after the way back nothing was started)
            self.assertEqual(KIT.broken(), [], pair)
            log = os.path.join(self.kit, "backups", trove.RESTORE_LOG)
            if done[0] == "restored":
                self.is_the_backup(old_epoch)
                self.assertEqual(KIT.epoch(), journal["new_epoch"], pair)
                self.assertEqual(self.admin_rows(), [("restore", "tester")], pair)
                self.assertEqual(len(open(log, encoding="utf-8").readlines()), 1, pair)      # one finished restore, written once
            else:
                self.assertEqual((KIT.summary(), self.level(), KIT.epoch()), (played, 45, old_epoch), pair)   # the world in use, untouched
                self.assertEqual(self.folders(), ["data"], pair)
                self.assertFalse(os.path.exists(log), pair)
            self.open_again()

    def test_another_thread_of_the_same_process_is_another_holder(self):
        self.play_on()
        self.drop_db()
        self.interrupted("ready")
        folders = self.folders()
        seen = []

        def other():
            try:
                self.recover()
                seen.append("WRONG: it ran")
            except trove.TroveRefusal as e:
                seen.append(e.code)
        with trove._Busy(self.kit, "backup"):
            thread = threading.Thread(target=other)
            thread.start()
            thread.join()
            with trove._Busy(self.kit, "restore"):                   # the holding thread itself may enter again
                self.assertEqual(trove.busy(self.kit)["what"], "backup")
        self.assertEqual(seen, ["busy"])
        self.assertEqual((self.folders(), self.journal()["phase"]), (folders, "ready"))
        self.assertIsNone(trove.busy(self.kit))

    def test_no_character_is_replaced_while_another_process_restores_the_world(self):
        # (a database that answers the one question the guards always ask - where it keeps its data - and nothing else)
        nothing = lambda sql, params=(): [(KIT.data,)] if "@@datadir" in sql else []
        other = self.holder("restore")
        self.assertIn("being restored", self.refused("busy", trove.guard_replace, nothing, CHAR, None, None, kit=self.kit))
        self.refused("busy", trove.guard_new, nothing, CHAR, ACC, None, None, kit=self.kit)
        self.refused("busy", trove.verified_unlock, self.cfg, ACC, "tester", kit=self.kit, running=False)
        self.refused("busy", trove.restore_dump, self.cfg, KIT.pristine, kit=self.kit, running=False)
        self.release(other)
        other = self.holder("backup")                                # a backup only reads: it is not in the way of those
        self.assertEqual(trove.guard_replace(nothing, CHAR, None, None, kit=self.kit), "no-xitrove")
        self.release(other)
        self.assertEqual(trove.guard_replace(nothing, CHAR, None, None, kit=self.kit), "no-xitrove")

    def test_a_lock_is_held_as_long_as_its_holder_works_however_old_it_is(self):
        live = KIT.checksums()
        other = self.holder("restore", age=13 * 3600)                # older than the former half-day limit
        held = trove.busy(self.kit)
        self.assertEqual(held["what"], "restore")
        self.assertLess(held["since"], time.time() - 12 * 3600)
        self.assertFalse(self.gate()["start"])
        self.refused("busy", self.restore)
        with self.assertRaises(RuntimeError) as caught:
            trove.dump_database(self.cfg, os.path.join(self.kit, "backups", "db-x.sql"), kit=self.kit, running=False)
        self.assertIn("Another backup", str(caught.exception))
        self.assertEqual(KIT.checksums(), live)
        self.assertIsNotNone(trove.busy(self.kit))                   # ...and asking did not take it away
        self.release(other)
        self.assertIsNone(trove.busy(self.kit))
        self.assertTrue(self.gate()["start"])

    def test_a_holder_that_dies_frees_the_lock_and_a_note_alone_holds_nothing(self):
        lock = os.path.join(self.kit, "backups", trove.BUSY_LOCK)
        other = self.holder("restore")
        self.assertFalse(self.gate()["start"])
        other.kill()                                                 # the process ends without releasing anything
        other.wait()
        for _ in range(100):                                         # (in a virtual environment the Python that held the lock is
            if trove.busy(self.kit) is None:                         #  a child of the killed one and ends a moment after it)
                break
            time.sleep(0.1)
        self.assertIsNone(trove.busy(self.kit))
        self.assertTrue(self.gate()["start"])
        self.assertEqual(json.load(open(lock, encoding="utf-8"))["what"], "restore")      # its note is still in the file
        # what is written in the file decides nothing: not a process id that is alive (a number given to another
        # program after the holder ended), not a recent time, not nonsense
        for note in ({"pid": os.getpid(), "what": "restore", "since": time.time()}, {"pid": os.getppid(), "what": "backup", "since": time.time()},
                     {"pid": 4, "what": "restore", "since": time.time() + 5}, "not json", ""):
            with open(lock, "w", encoding="utf-8") as handle:
                handle.write(note if isinstance(note, str) else json.dumps(note))
            self.assertIsNone(trove.busy(self.kit), note)
            self.assertTrue(self.gate()["start"], note)
        self.play_on()
        self.drop_db()
        old_epoch = KIT.epoch()
        self.restore()                                               # and the next restore simply takes the lock
        self.is_the_backup(old_epoch)
        self.assertIsNone(trove.busy(self.kit))


# ---------------------------------------------------------------------------------------------------------------------
class ReviewKept(OtherProcess, World):
    """Checks kept from the reviews of 2026-11-24 and 2026-11-30 that do not depend on how the restore is done."""

    def test_4_only_page_checksum_1_on_the_dumps_side_of_an_aria_table(self):
        def same(original, dump, side="b", engine="Aria", other=None):
            a, b = {"options": original, "engine": engine}, {"options": dump, "engine": other or engine}
            return trove._same_options(a, b, side) if side != "a" else trove._same_options(b, a, "a")
        # accepted: the measured case, in both argument orders
        self.assertTrue(same("transactional=0", "page_checksum=1 transactional=0"))
        self.assertTrue(same("transactional=0", "page_checksum=1 transactional=0", side="a"))
        self.assertTrue(same("avg_row_length=13 pack_keys=1 transactional=0", "avg_row_length=13 pack_keys=1 page_checksum=1 transactional=0"))
        self.assertTrue(same("", "page_checksum=1"))
        self.assertTrue(same("pack_keys=1 checksum=1", "checksum=1 pack_keys=1", side=None))            # equal sets, any order
        # not accepted
        self.assertFalse(same("transactional=0", "page_checksum=1 transactional=0", side=None))         # not a dump's import
        self.assertFalse(same("page_checksum=1 transactional=0", "transactional=0"))                    # the word on the ORIGINAL's side
        for value in ("0", "2", "", "ON", "01", "1;", "yes", "-1", "1x", "true"):                       # any other value
            self.assertFalse(same("transactional=0", f"page_checksum={value} transactional=0"), value)
        self.assertFalse(same("transactional=0", "page_checksum=0 transactional=0"))
        self.assertFalse(same("transactional=0", "page_checksum transactional=0"))
        self.assertFalse(same("transactional=0", "PAGE_CHECKSUM=1 transactional=0"))                    # not the word MariaDB reports
        self.assertFalse(same("transactional=0", "page_checksum=1 page_checksum=0 transactional=0"))
        self.assertFalse(same("page_checksum=0 transactional=0", "page_checksum=1 transactional=0"))    # a real difference
        self.assertFalse(same("page_checksum=0 transactional=0", "page_checksum=0 page_checksum=1 transactional=0"))
        self.assertFalse(same("transactional=0", "page_checksum=1 transactional=1"))                    # together with another difference
        self.assertFalse(same("pack_keys=1 transactional=0", "page_checksum=1 transactional=0"))
        self.assertFalse(same("transactional=0", "page_checksum=1 row_format=FIXED transactional=0"))
        self.assertFalse(same("", "page_checksum=1", engine="InnoDB"))                                  # not an Aria table
        self.assertFalse(same("", "page_checksum=1", engine="MyISAM"))
        self.assertFalse(same("", "page_checksum=1", engine="Aria", other="InnoDB"))
        self.assertFalse(same("", "page_checksum=1", engine="aria"))                                    # MariaDB reports 'Aria'
        with self.assertRaises(ValueError):
            trove._differences({"tables": {}, "triggers": {}}, {"tables": {}, "triggers": {}}, options="dump")

    def test_6_only_a_connection_attempt_that_timed_out_is_made_again(self):
        timed_out = b"ERROR 2002 (HY000): Can't connect to server on '127.0.0.1' (10060)"
        calls = []

        def flaky(failures, error):
            left = [failures]

            def run(cmd, **kw):
                calls.append(kw.get("input"))
                if left[0] > 0:
                    left[0] -= 1
                    return subprocess.CompletedProcess(cmd, 1, b"", error)
                return subprocess.run(cmd, **kw)
            return run
        KIT.root_sql("CREATE TABLE lab_once (id INT PRIMARY KEY AUTO_INCREMENT, v INT);\n", database=WORLD)
        insert = "INSERT INTO lab_once (v) VALUES (1);\n"
        count = lambda: int(KIT.root_rows("SELECT COUNT(*) FROM lab_once", database=WORLD)[0][0])
        noted = len(trove.connect_retried)
        # timed out once, timed out twice: the statement runs - exactly once
        for failures in (1, 2):
            calls.clear()
            before = count()
            trove.run_sql(self.cfg, insert, database=WORLD, root=True, run=flaky(failures, timed_out))
            self.assertEqual((len(calls), count() - before), (failures + 1, 1), failures)
        self.assertEqual(len(trove.connect_retried) - noted, 3)       # every further attempt is noted (when, database, which)
        self.assertEqual(trove.connect_retried[-1][1:], (WORLD, 2))
        # timed out three times: given up, with the error as it is
        calls.clear()
        before = count()
        with self.assertRaises(RuntimeError) as caught:
            trove.run_sql(self.cfg, insert, database=WORLD, root=True, run=flaky(3, timed_out))
        self.assertIn("10060", str(caught.exception))
        self.assertEqual((len(calls), count() - before), (1 + trove.CONNECT_RETRIES, 0))
        # everything else is NOT tried again: a database that is not running (refused), a lost connection, an SQL error
        for error in (b"ERROR 2002 (HY000): Can't connect to server on '127.0.0.1' (10061)",
                      b"ERROR 2013 (HY000) at line 1: Lost connection to server during query",
                      b"ERROR 2006 (HY000) at line 3: Server has gone away",
                      b"ERROR 1064 (42000) at line 1: You have an error in your SQL syntax",
                      b"ERROR 1045 (28000): Access denied for user"):
            calls.clear()
            before = count()
            with self.assertRaises(RuntimeError):
                trove.run_sql(self.cfg, insert, database=WORLD, root=True, run=flaky(1, error))
            self.assertEqual((len(calls), count() - before), (1, 0), error)
        # a time-out line that is not the whole story is not tried again either: output before it, more error text, or
        # "at line N" (the client adds that to every error once it has read input)
        for out, error in ((b"1\n", timed_out), (b"", b"Warning: something\n" + timed_out), (b"", timed_out + b"\nERROR 1064 (42000) at line 2: x"),
                           (b"", b"ERROR 2002 (HY000) at line 3: Can't connect to server on '192.0.2.1' (10060)"),
                           (b"", b"ERROR 2002 (HY000) at line 1 in file 'x.sql': Can't connect to server on '127.0.0.1' (10060)")):
            calls.clear()
            before = count()

            def once(cmd, out=out, error=error, **kw):
                calls.append(1)
                return subprocess.CompletedProcess(cmd, 1, out, error)
            with self.assertRaises(RuntimeError):
                trove.run_sql(self.cfg, insert, database=WORLD, root=True, run=once)
            self.assertEqual((len(calls), count() - before), (1, 0), error)
        # REAL client, real server: the only way a connection is opened in the middle of the input is the client's own
        # \r command. Sent after one statement, to an address where nothing answers: the statement ran once, the
        # client's error says "at line", and there is no second call
        real = []

        def watching(cmd, **kw):
            done = subprocess.run(cmd, **kw)
            real.append(trove._stderr(done))
            return done
        before = count()
        noted = len(trove.connect_retried)
        with self.assertRaises(RuntimeError) as caught:
            trove.run_sql(self.cfg, insert + "\\r information_schema 192.0.2.1\n" + insert, database=WORLD, root=True, run=watching)
        self.assertEqual((len(real), count() - before, len(trove.connect_retried) - noted), (1, 1, 0), real)
        self.assertIn(" at line 2", str(caught.exception))
        self.assertFalse(trove._connect_timed_out(subprocess.CompletedProcess([], 1, b"", real[0].encode())))
        # a file that is read in: the same rule
        path = os.path.join(self.kit, "one.sql")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(insert)
        before = count()
        trove.run_sql(self.cfg, None, database=WORLD, root=True, stdin_file=path, run=flaky(1, timed_out))
        self.assertEqual(count() - before, 1)

    # ----- 5. the folder MariaDB keeps its data in is a required place -----

if __name__ == "__main__":
    unittest.main()
