"""XITrove M3 and the kit's OWN whole-database replacements (upstream: launcher_world_keep.py) - "Start the world over"
(erase_world), an open world's "put the database back from a copy" (restore: by hand and when an update is taken
back), and the open world's update, whose way back is that restore. For a world with XITrove history, and while a
restore of XITrove's is unfinished, they are refused before their first statement (launcher_trove.require_replaceable);
a world that never used XITrove keeps them as they were.

REAL here: a launcher installation of the test run's own (worldtest.py) with a real MariaDB; the upstream functions
are called unchanged, and in the "never used" tests they really drop, load and put back the database.
Every program the functions start goes through a recording stand-in for subprocess.run, so "nothing destructive was
sent" is read from what was started, and "nothing changed" from the checksum of every table.
NOT tested: the launcher's window (the button), a running open world, a real release download. Run:
python test_trove_replacements.py"""
import json, os, re, shutil, subprocess, sys, threading, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import worldtest as wt
from worldtest import tt, ct, trove, WORLD, ACC, CHAR, CHAR2
import launcher_world_keep as keep
import launcher_update as lu

KIT = None
KIT_FOLDER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SERVER_ZIP = "xi-forever-offline-server-v9-win64.zip"
CHANGING = re.compile(r"\b(DROP|CREATE|SOURCE|DELETE|REPLACE|INSERT|UPDATE|ALTER|TRUNCATE|RENAME|GRANT|SHUTDOWN)\b", re.I)


def setUpModule():
    global KIT
    try:
        KIT = wt.Kit()
    except Exception as e:
        raise unittest.SkipTest(f"no MariaDB package to test with ({e})")
    KIT.build_pristine()
    # the server's own SQL, as "Start the world over" loads it: here one file, the schema the test world came from
    os.makedirs(os.path.join(KIT.server, "sql"), exist_ok=True)
    # (a dump names who made its triggers; the server's own SQL files do not, and the game's database user loads them)
    with open(KIT.template_sql(), "rb") as handle:
        text = re.sub(rb"DEFINER=`[^`]*`@`[^`]*`", b"", handle.read())
    with open(os.path.join(KIT.server, "sql", "world.sql"), "wb") as handle:
        handle.write(text)


def tearDownModule():
    sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] connection attempts that timed out and were made again in this run: "
                     f"{len(trove.connect_retried)} {trove.connect_retried[:20]}\n")
    if KIT is not None:
        KIT.close()


class Watch:
    """subprocess.run, with a record of what was started (passwords left out of the record)."""

    def __init__(self, answer=None):
        self.calls, self.answer = [], answer

    def __call__(self, cmd, **kw):
        text = " ".join(str(part) for part in cmd)
        self.calls.append(re.sub(r"(?<=\s)(-p|--password=)\S+", r"\1***", text))
        if self.answer is not None:
            return self.answer(cmd, kw)
        return subprocess.run(cmd, **kw)

    def changing(self):
        """What was started that changes or copies the database: a statement that writes, or the dump program."""
        return [c for c in self.calls if "mariadb-dump" in c or CHANGING.search(c.split(" -e ", 1)[1] if " -e " in c else "")]


class Replacements(unittest.TestCase):
    def run(self, result=None):
        sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] ")
        sys.stderr.flush()
        return super().run(result)

    def setUp(self):
        KIT.fresh()
        self.kit, self.cfg, self.mdb, self.server = KIT.kit, KIT.cfg, KIT.mariadb, KIT.server
        self.was = trove.KIT_DIR
        trove.KIT_DIR = self.kit
        shutil.rmtree(os.path.join(self.kit, "backups", "world"), ignore_errors=True)
        for name in ("xitrove-restore.journal", "xitrove-restore.journal.part"):
            path = os.path.join(self.kit, "backups", name)
            if os.path.exists(path):
                os.remove(path)
        tt.set_switch(self.kit, True)
        self.lines = []

    def tearDown(self):
        trove.KIT_DIR = self.was

    # ----- the world in different states -----
    def sql(self, text):
        KIT.root_sql("SET foreign_key_checks = 0;\n" + text, database=WORLD)

    def never_used(self, tables=True):
        """This world as one that never used XITrove: its tables empty (or not there at all), no epoch, no audit row."""
        self.sql("".join(f"DELETE FROM {t};\n" for t in trove.TABLES)
                 + f"DELETE FROM {trove.ADMIN_TABLE};\nDELETE FROM server_variables WHERE name LIKE '[XITrove]%';\n"
                 + "DELETE FROM char_vars WHERE varname = '[WH]gen';\n")
        if not tables:
            self.sql("".join(f"DROP TABLE IF EXISTS {t};\n" for t in trove.TABLES + (trove.ADMIN_TABLE,)))
        self.assertEqual(trove.world_history(trove.cli_runner(self.cfg)), [])

    def level(self):
        return int(KIT.root_rows("SELECT mlvl FROM char_stats WHERE charid = ?", (CHAR,), database=WORLD)[0][0])

    def count(self, table):
        return int(KIT.root_rows(f"SELECT COUNT(*) FROM {table}", database=WORLD)[0][0])

    def a_copy(self):
        """A copy of the world as the open world makes them (backups/world/db-by-hand-*.sql.gz), made for real."""
        path = keep.backup_now(self.cfg, self.kit, "by-hand", log=self.lines.append)
        keep.check_backup(path)
        return path

    def world_files(self):
        folder = keep.backup_folder(self.kit)
        return sorted(n for n in os.listdir(folder) if n != "update") if os.path.isdir(folder) else []

    def update_state(self):
        """An update that is ready to go in: a server release whose download is there."""
        self.assertTrue(re.search(lu.SERVER_ASSET, SERVER_ZIP))
        package = os.path.join(self.kit, "downloads", SERVER_ZIP)
        os.makedirs(os.path.dirname(package), exist_ok=True)
        import zipfile
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("server/README.txt", "x")
        url = "https://example.invalid/" + SERVER_ZIP
        state = {"state": "pending", "kit": None, "files": {url: package}, "texts": {}, "at": int(time.time()),
                 "server": {"tag_name": "v9", "from": "v8", "assets": [{"name": SERVER_ZIP, "browser_download_url": url}]}}
        keep.save_state(self.kit, state)
        return state

    # ----- what a refusal has to look like -----
    def all_refused(self, word, copy, codes=("history",), instead=True, sums=True):
        """Every entry point says no, with `word` in what it says, before anything was started that changes or copies
        the database; no table changed, nothing was saved or written beside the database."""
        look = (lambda: KIT.checksums()) if sums else (lambda: None)       # (sums=False: a table is broken on purpose)
        before, epoch, files = look(), self.epoch_rows() if sums else None, self.world_files()
        said = {}
        # (2026-12-07) a history alone no longer stops "Start the world over": it goes the XITrove way (test_8);
        # every other refusal still stops it
        erase = "history" not in codes
        for action in (("erase",) if erase else ()) + ("restore", "update"):   # the one check, asked directly
            with self.assertRaises(trove.TroveRefusal) as caught:
                trove.require_replaceable(self.cfg, self.kit, action)
            self.assertIn(caught.exception.code, codes, str(caught.exception))
            self.assertIn(word, str(caught.exception))
        if not erase:
            self.assertTrue(trove.require_replaceable(self.cfg, self.kit, "erase"))    # (the history is returned)
        # "Start the world over"
        if erase:
            watch = Watch()
            with self.assertRaises(keep.KeepError) as caught:
                keep.erase_world(self.cfg, self.kit, self.server, log=self.lines.append, run=watch, running=False)
            said["erase"] = str(caught.exception)
            self.assertEqual(watch.changing(), [])
        # put the database back from a copy, by hand
        watch = Watch()
        with self.assertRaises(keep.KeepError) as caught:
            keep.restore(self.cfg, self.kit, copy, log=self.lines.append, run=watch)
        said["restore"] = str(caught.exception)
        self.assertEqual(watch.changing(), [])
        # ...and by itself: an update is taken back. The files' part is done, the database's part is refused, and the
        # world waits for a person (Stuck) - nothing is tried instead
        state = {"state": "applied", "db": copy, "server": {"tag_name": "v9"}, "kit": None}
        keep.save_state(self.kit, state)
        watch = Watch()
        with self.assertRaises(keep.Stuck) as caught:
            keep.roll_back(self.kit, self.cfg, state, "the world did not get ready", log=self.lines.append, run=watch)
        said["take back"] = str(caught.exception)
        self.assertEqual(watch.changing(), [])
        self.assertEqual(keep.load_state(self.kit)["state"], "applying")
        self.assertIn("stuck", keep.load_state(self.kit))
        keep.clear_state(self.kit)
        keep._remove(keep.skip_path(self.kit))
        # the update itself is not begun
        said["update"] = self.update_refused()
        for what, text in said.items():
            self.assertIn(word, text, what)
            self.assertIn("refused", text, what)
        if erase:
            self.assertIn("Nothing was erased", said["erase"])
            self.assertIn("then start the world over again", said["erase"])     # (E2: what to do, not "no way")
            self.assertNotIn("no way", said["erase"])
        if instead:
            for what in ("restore", "take back"):
                self.assertIn("XITrove's own restore", said[what])
                self.assertIn("python launcher_trove.py restore backups", said[what])
                self.assertIn("OPERATOR-RECOVERY.md", said[what])
                self.assertIn("Nothing was changed", said[what])
            self.assertIn("is not started either", said["update"])
        self.assertEqual((look(), self.epoch_rows() if sums else None, self.world_files()), (before, epoch, files))
        self.assertIsNone(trove.busy(self.kit))                             # (the lock is free again)
        return said

    def update_refused(self):
        state = self.update_state()
        watch, went_in = Watch(), []
        real = lu.update_server
        lu.update_server = lambda *a, **k: went_in.append(a)
        try:
            with self.assertRaises(keep.KeepError) as caught:
                keep.apply(self.kit, self.cfg, state, log=self.lines.append, run=watch, check=lambda kit: None)
        finally:
            lu.update_server = real
        self.assertEqual((went_in, watch.changing()), ([], []))             # no save, no file, no table
        self.assertIsNone(keep.load_state(self.kit))                        # nothing is pending: no take-back will be tried
        self.assertEqual(keep.load_skip(self.kit).get("server"), "v9")      # ...and this release is not tried again by itself
        self.assertFalse(os.path.isdir(os.path.join(keep.update_folder(self.kit), "server")))
        self.assertIn("Not updated to v9", str(caught.exception))
        keep._remove(keep.skip_path(self.kit))
        return str(caught.exception)

    def epoch_rows(self):
        return KIT.root_rows("SELECT name, value FROM server_variables WHERE name LIKE '[XITrove]%' ORDER BY name", database=WORLD)

    # ------------------------------------------------------------------------------------------------------------------
    def test_1_a_world_with_items_in_the_trove(self):
        self.assertGreater(self.count("warehouse_item"), 0)
        copy = self.a_copy()
        said = self.all_refused("XITrove history", copy)
        self.assertIn("stored stack(s)", said["restore"])
        self.assertIn("whether or not XITrove is switched on now and whether or not anything is stored", said["restore"])
        self.assertIn("stored stack(s)", ", ".join(trove.require_replaceable(self.cfg, self.kit, "erase")))

    def test_2_history_with_an_empty_trove_and_with_xitrove_switched_off(self):
        copy = self.a_copy()
        # everything was taken out again: the log, the account and the tokens are history
        self.sql("DELETE FROM warehouse_item;\n")
        self.assertEqual(self.count("warehouse_item"), 0)
        said = self.all_refused("XITrove history", copy)
        self.assertNotIn("stored stack", said["restore"])
        self.assertIn("transfer log row(s)", said["restore"])
        # XITrove switched off, in the launcher and in the server's settings: the same answer
        tt.set_switch(self.kit, False)
        KIT.write_settings(False)
        self.assertFalse(trove.setting_on(self.kit) or KIT.setting_in_file())
        self.all_refused("XITrove history", copy)
        # one trace at a time is enough: only the account, only a token, only the log, only an audit record, only the epoch
        epoch = self.epoch_rows()
        self.sql("CREATE TABLE keep_account AS SELECT * FROM warehouse_account;\nCREATE TABLE keep_char AS SELECT * FROM warehouse_char;\n"
                 "CREATE TABLE keep_log AS SELECT * FROM warehouse_log;\n")
        empty = "".join(f"DELETE FROM {t};\n" for t in trove.TABLES) + f"DELETE FROM {trove.ADMIN_TABLE};\nDELETE FROM server_variables WHERE name LIKE '[XITrove]%';\n"
        for trace, word in (("INSERT INTO warehouse_account SELECT * FROM keep_account;\n", "trove account(s)"),
                            ("INSERT INTO warehouse_char SELECT * FROM keep_char;\n", "character token(s)"),
                            ("INSERT INTO warehouse_log SELECT * FROM keep_log;\n", "transfer log row(s)"),
                            (f"INSERT INTO {trove.ADMIN_TABLE} (action, detail) VALUES ('restore', 'an earlier restore');\n", "audit record(s)"),
                            ("INSERT INTO server_variables (name, value) VALUES " + ", ".join(f"('{n}', {v})" for n, v in epoch) + ";\n", "a world epoch")):
            with self.subTest(only=word):
                self.sql(empty + trace)
                found = trove.world_history(trove.cli_runner(self.cfg))
                self.assertEqual(len(found), 1, found)
                self.assertIn(word, found[0])
                with self.assertRaises(trove.TroveRefusal) as caught:
                    trove.require_replaceable(self.cfg, self.kit, "restore")
                self.assertEqual(caught.exception.code, "history")
                self.assertEqual(trove.require_replaceable(self.cfg, self.kit, "erase"), found)   # (erase: returned, not refused)
        self.sql("DROP TABLE keep_account;\nDROP TABLE keep_char;\nDROP TABLE keep_log;\n")
        self.all_refused("XITrove history", copy)                           # (the last trace, through every entry point)

    def test_3_a_world_that_never_used_xitrove_keeps_everything_as_it_was(self):
        self.never_used()
        for action in ("erase", "restore", "update"):
            trove.require_replaceable(self.cfg, self.kit, action)           # (no refusal)
        # put back from a copy, for real
        copy = self.a_copy()
        self.sql("UPDATE char_stats SET mlvl = 61;\n")
        watch = Watch()
        keep.restore(self.cfg, self.kit, copy, log=self.lines.append, run=watch)
        self.assertTrue(any("DROP DATABASE" in c for c in watch.changing()))
        self.assertEqual((self.level(), KIT.broken()), (30, []))
        self.assertIsNone(trove.busy(self.kit))
        # an update goes in (here: one with nothing in it), the database is saved first as before
        state = {"state": "pending", "kit": None, "server": None, "files": {}, "texts": {}}
        keep.save_state(self.kit, state)
        self.assertFalse(keep.apply(self.kit, self.cfg, state, log=self.lines.append, check=lambda kit: None))
        self.assertEqual(keep.load_state(self.kit)["state"], "applied")
        self.assertTrue(any(name.startswith("db-before-update-") for name in self.world_files()))
        # ...and is taken back with the database, as before
        self.sql("UPDATE char_stats SET mlvl = 62;\n")
        keep.roll_back(self.kit, self.cfg, keep.load_state(self.kit), "the world did not get ready", log=self.lines.append)
        self.assertEqual((self.level(), keep.load_state(self.kit)), (30, None))
        keep._remove(keep.skip_path(self.kit))
        # "Start the world over", for real: everything goes, the login stays
        self.assertGreater(self.count("chars"), 0)
        watch = Watch()
        saved = keep.erase_world(self.cfg, self.kit, self.server, log=self.lines.append, run=watch)
        self.assertTrue(os.path.basename(saved).startswith("db-before-erase-") and os.path.isfile(saved))
        self.assertTrue(any("DROP DATABASE" in c for c in watch.changing()))
        self.assertEqual((self.count("chars"), self.count("accounts WHERE login = 'worldplayer'"), KIT.broken()), (0, 1, []))
        self.assertIsNone(trove.busy(self.kit))
        # a database without XITrove's tables at all (a server from before XITrove): the same
        self.never_used(tables=False)
        for action in ("erase", "restore", "update"):
            trove.require_replaceable(self.cfg, self.kit, action)
        keep.restore(self.cfg, self.kit, copy, log=self.lines.append)
        self.assertEqual(self.level(), 30)

    def test_4_an_unfinished_or_guarded_restore_of_xitrove(self):
        self.never_used()                                                   # (so that every refusal below is about the restore)
        copy = self.a_copy()
        guard = os.path.join(self.mdb, trove.GUARD)
        # the guard of another launcher folder's restore
        with open(guard, "w", encoding="utf-8") as handle:
            json.dump({"id": "20261202-010101-0a0b0c0d", "kit": r"C:\another\launcher", "made": "2026-12-02T01:01:01"}, handle)
        self.all_refused("mark of a whole-world restore", copy, codes=("marked",), instead=False)
        # a guard this folder left behind, and one that cannot be read
        with open(guard, "w", encoding="utf-8") as handle:
            json.dump({"id": "20261202-010101-0a0b0c0d", "kit": os.path.abspath(self.kit), "made": "2026-12-02T01:01:01"}, handle)
        self.all_refused("mark of a whole-world restore", copy, codes=("restore",), instead=False)
        with open(guard, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.all_refused("mark of a whole-world restore", copy, codes=("marked",), instead=False)
        os.remove(guard)
        # folders of a restore beside the database: the one a finished restore keeps, and one that was being built
        for name in (trove.OLD_PREFIX + "20261201-120000-0a0b0c0d", trove.NEW_PREFIX + "20261201-120000-0a0b0c0d"):
            os.mkdir(os.path.join(self.mdb, name))
            self.all_refused("folders of a whole-world restore", copy, codes=("previous",), instead=False)
            os.rmdir(os.path.join(self.mdb, name))
        # a backup or restore of XITrove's is running (its lock is held by someone else)
        held, done = threading.Event(), threading.Event()

        def holder():
            with trove._Busy(self.kit, "restore"):
                held.set()
                done.wait(120)
        thread = threading.Thread(target=holder)
        thread.start()
        try:
            self.assertTrue(held.wait(30))
            for call in (lambda w: keep.erase_world(self.cfg, self.kit, self.server, run=w), lambda w: keep.restore(self.cfg, self.kit, copy, run=w)):
                watch = Watch()
                with self.assertRaises(keep.KeepError) as caught:
                    call(watch)
                self.assertIn("is running", str(caught.exception))
                self.assertEqual(watch.calls, [])                           # (the database was not even asked)
            with self.assertRaises(trove.TroveRefusal) as caught:
                trove.require_replaceable(self.cfg, self.kit, "update")
            self.assertEqual(caught.exception.code, "busy")
        finally:
            done.set()
            thread.join(30)
        # a restore of XITrove's that stopped right after it wrote its journal: journal and guard are there
        with self.assertRaises(trove.Interrupted):
            trove.restore_world(self.cfg, KIT.pristine, kit=self.kit, log=self.lines.append, confirm=lambda info: True, running=False,
                                hooks={"stop_after": "journal-written"})
        self.assertIsNotNone(trove.restore_pending(self.kit))
        self.all_refused("was interrupted and has to be finished first", copy, codes=("restore",), instead=False)
        # a journal that cannot be read counts as one
        with open(trove.journal_path(self.kit), "w", encoding="utf-8") as handle:
            handle.write("{")
        self.all_refused("was interrupted and has to be finished first", copy, codes=("restore",), instead=False)

    def test_5_history_that_cannot_be_established(self):
        self.never_used()
        copy = self.a_copy()
        # only some of XITrove's tables are there
        self.sql("RENAME TABLE warehouse_log TO warehouse_log_aside;\n")
        self.all_refused("only some of XITrove's tables", copy, instead=False)
        self.sql("RENAME TABLE warehouse_log_aside TO warehouse_log;\n")
        # a table of XITrove's that cannot be opened (its file is gone)
        self.sql("FLUSH TABLES;\n")
        victim = os.path.join(KIT.data, WORLD, "warehouse_char.ibd")
        self.assertTrue(os.path.isfile(victim))
        KIT.stop_server()
        os.rename(victim, victim + ".aside")
        KIT.start_server()
        self.all_refused("could not be established", copy, codes=("check",), instead=False, sums=False)
        KIT.stop_server()
        os.rename(victim + ".aside", victim)
        KIT.start_server()
        # where the world epoch is kept cannot be read
        self.sql("RENAME TABLE server_variables TO server_variables_aside;\n")
        self.all_refused("could not be established", copy, codes=("check",), instead=False, sums=False)
        self.sql("RENAME TABLE server_variables_aside TO server_variables;\n")
        trove.require_replaceable(self.cfg, self.kit, "erase")              # (all back: no refusal)

        # answers that are no answers: nothing, text where a number belongs, a client that fails, no program at all
        class Answer:
            def __init__(self, code=0, out=b"", err=b""):
                self.returncode, self.stdout, self.stderr = code, out, err

        def no_program(cmd, kw):
            raise OSError("no such program")
        for name, answer in (("nothing", lambda cmd, kw: Answer()), ("text", lambda cmd, kw: Answer(out=b"many\n")),
                             ("fails", lambda cmd, kw: Answer(1, err=b"ERROR 1045 (28000): Access denied")), ("no program", no_program)):
            with self.subTest(answer=name):
                for call in (lambda w: keep.erase_world(self.cfg, self.kit, self.server, run=w), lambda w: keep.restore(self.cfg, self.kit, copy, run=w)):
                    watch = Watch(answer)
                    with self.assertRaises(keep.KeepError) as caught:
                        call(watch)
                    self.assertIn("refused", str(caught.exception))
                    self.assertEqual(watch.changing(), [])
                with self.assertRaises(trove.TroveRefusal) as caught:
                    trove.require_replaceable(self.cfg, self.kit, "update", run=Watch(answer))
                self.assertEqual(caught.exception.code, "check")
        # a database that does not answer at all
        away = dict(self.cfg, db_port=1)
        for action in ("erase", "restore", "update"):
            with self.assertRaises(trove.TroveRefusal) as caught:
                trove.require_replaceable(away, self.kit, action)
            self.assertEqual(caught.exception.code, "check")
        self.assertEqual(self.count("chars"), 2)

    def test_6_the_running_world_does_not_plan_an_update_it_could_not_take_back(self):
        class World:
            kit, cfg, logs = self.kit, self.cfg, os.path.join(self.kit, "logs")
            said = []

            def say(self, text):
                self.said.append(text)

            def clock(self):
                return time.time()
        found = {"kit": None, "waiting": [], "server": {"tag_name": "v9", "from": "v8", "assets": []}}
        real = (keep.find_update, keep.download)
        fetched = []

        class Files:
            files, texts = {}, {}
        keep.find_update = lambda kit, cfg, fetch: dict(found)
        keep.download = lambda kit, what, fetch, log=print: fetched.append(what) or Files()
        try:
            keeper = keep.Keeper(World(), fetch=lambda *a, **k: b"")
            keeper.look()                                                   # a world with XITrove history
            self.assertEqual((fetched, keeper.results, keeper.plan), ([], [], None))
            self.assertIn("Not updated to v9", keeper.update_problem)
            self.assertIn("XITrove history", keeper.update_problem)
            self.assertEqual(keep.load_skip(self.kit).get("server"), "v9")  # (left alone from now on: not asked at every look)
            keep._remove(keep.skip_path(self.kit))
            self.never_used()
            keeper = keep.Keeper(World(), fetch=lambda *a, **k: b"")
            keeper.look()                                                   # a world that never used it: planned as before
            self.assertEqual((len(fetched), len(keeper.results), keeper.update_problem), (1, 1, ""))
        finally:
            keep.find_update, keep.download = real

    def test_7_every_way_in_goes_through_the_two_functions_and_the_check_comes_first(self):
        read = lambda name: open(os.path.join(KIT_FOLDER, name), encoding="utf-8", errors="replace").read()
        source = read("launcher_world_keep.py")
        body = lambda name: source[source.index(f"def {name}("):source.index("\ndef ", source.index(f"def {name}(") + 10)]
        # the two functions ask before anything else of theirs, and do their work inside the lock
        for name, action, work in (("restore", "restore", "_restore"), ("erase_world", "erase", "_erase_world")):
            fn = body(name)
            self.assertIn(f'with _xitrove_held(cfg, kit, "{action}", run)', fn)
            for later in ("setup.sql(", "backup_now(", "check_backup(", "dump_command(", "import_order("):
                self.assertNotIn(later, fn, (name, later))
            self.assertIn(f"return {work}(", fn)
            self.assertEqual(source.count(f"{work}("), 2, work)             # (its definition and that one call)
        # nothing else in the kit drops or loads a whole database of the game's (launcher_trove's own restore builds a new folder)
        for name in os.listdir(KIT_FOLDER):
            if name.endswith((".py", ".pyw")) and name not in ("launcher_world_keep.py", "launcher_trove.py") and not name.startswith("test_"):
                self.assertNotIn("DROP DATABASE", read(name), name)
        self.assertEqual(source.count("DROP DATABASE IF EXISTS"), 2)
        self.assertIn("DROP DATABASE IF EXISTS", body("_restore"))
        self.assertIn("DROP DATABASE IF EXISTS", body("_erase_world"))
        # (2026-12-07) a world with history: XITrove's backup before the drop, the first record right after it, before
        # the server's tables are loaded, and the epoch after the logins are back
        fn = body("_erase_world")
        at = lambda text: fn.index(text)
        self.assertLess(at("trove.start_over_backup("), at("DROP DATABASE IF EXISTS"))
        self.assertLess(at("DROP DATABASE IF EXISTS"), at("trove.start_over_begun("))
        self.assertLess(at("trove.start_over_begun("), at("for index, path in enumerate(files, 1)"))
        self.assertLess(at("SOURCE {accounts."), at("trove.start_over_done("))
        self.assertIn("held.history", body("erase_world"))
        # the ways in: the button, the command, the take-back of an update
        self.assertIn("wk.erase_world(cfg, HERE, cfg[\"server_dir\"]", read("launcher_gui.pyw"))
        self.assertEqual(sum(read(n).count("erase_world(") for n in ("launcher_gui.pyw", "launcher_world.py", "launcher_pages.py", "launcher_coop_gui.py")), 1)
        self.assertIn("keep.restore(cfg, kit, path, log=say)", read("launcher_world.py"))
        self.assertIn('restore(cfg, kit, state["db"], log=log, run=run)', body("roll_back"))
        self.assertEqual(source.count("roll_back("), 3)                     # its definition, apply() and Keeper.back()
        # the update asks before it saves the database, marks itself as begun, copies files aside or runs the updater
        fn = body("apply")
        asked = fn.index('_xitrove(cfg, kit, "update", run)')
        for later in ('backup_now(cfg, kit, "before-update"', 'state["state"] = "applying"', "snapshot(path", "lu.update_server(", "lu.update_kit("):
            self.assertLess(asked, fn.index(later), later)
        look = source[source.index("    def look(self):"):source.index("    def countdown(self, now):")]
        self.assertLess(look.index('_xitrove(self.cfg, self.kit, "update", self.run)'), look.index("download(self.kit, found"))

    # ------------------------------------------------------------------------------------------------------------------
    def admin(self, action):
        return KIT.root_rows(f"SELECT detail, state_before, state_after FROM {trove.ADMIN_TABLE} WHERE accid = 0 AND action = ? ORDER BY id",
                             (action,), database=WORLD)

    def test_8_start_over_a_world_with_history_and_put_it_back(self):
        """(2026-12-07) "Start the world over" for a world with items in the trove, for real, and the way back."""
        self.assertGreater(self.count("warehouse_item"), 0)
        old_epoch, old_world = KIT.epoch(), trove.world_id(trove.cli_runner(self.cfg, database=WORLD, root=True))
        backups = os.path.join(self.kit, "backups")
        # the game servers running: refused before anything was saved or dropped
        listing = lambda: sorted(n for n in os.listdir(backups) if n != trove.BUSY_LOCK)     # (the lock's file stays, by design)
        before, made = KIT.checksums(), listing()
        watch = Watch()
        with self.assertRaises(keep.KeepError) as caught:
            keep.erase_world(self.cfg, self.kit, self.server, log=self.lines.append, run=watch, running=True)
        self.assertIn("servers are running", str(caught.exception))
        self.assertIn("Nothing was erased", str(caught.exception))
        self.assertEqual((watch.changing(), KIT.checksums(), listing(), self.world_files()), ([], before, made, []))
        self.assertIsNone(trove.busy(self.kit))
        # started over, for real
        watch = Watch()
        saved = keep.erase_world(self.cfg, self.kit, self.server, log=self.lines.append, run=watch, running=False)
        self.assertEqual(os.path.dirname(saved), os.path.abspath(backups))
        self.assertTrue(re.fullmatch(r"db-before-erase-\d{8}-\d{6}\.sql", os.path.basename(saved)), saved)
        manifest = trove.read_manifest(saved)
        self.assertEqual((manifest["reason"], manifest["servers_running"], manifest["world_id"]), ("before-erase", False, old_world))
        self.assertEqual(self.world_files(), [])                            # (no plain copy: it could only be put back in place)
        self.assertTrue(any("DROP DATABASE" in c for c in watch.changing()))
        # everything went, the trove with it; the login stayed
        self.assertEqual((self.count("chars"), self.count("warehouse_item"), self.count("warehouse_account"), self.count("warehouse_log"),
                          self.count("warehouse_char"), self.count("accounts WHERE login = 'worldplayer'"), KIT.broken()), (0, 0, 0, 0, 0, 1, []))
        # the records and the new epoch
        begun, done = self.admin(trove.START_OVER), self.admin(trove.START_OVER_DONE)
        self.assertEqual((len(begun), len(done)), (1, 1))
        record = json.loads(begun[0][1])
        self.assertEqual((record["world_id"], record["sha256"], record["file"]), (old_world, manifest["sha256"], os.path.basename(saved)))
        self.assertEqual(record["old_epoch"], old_epoch)
        self.assertIn("stored stack(s)", ", ".join(record["history"]))
        new_epoch = KIT.epoch()
        self.assertIsNotNone(new_epoch)
        self.assertNotEqual(new_epoch, old_epoch)
        self.assertEqual(json.loads(done[0][2]), {"epoch": new_epoch})
        with open(os.path.join(backups, trove.EPOCH_LOG), encoding="utf-8") as handle:
            self.assertIn(f"{new_epoch[0]}/{new_epoch[1]} after starting the world over", handle.read())
        self.assertTrue(any("XITrove" in line and "launcher_trove.py restore" in line for line in self.lines))
        self.assertIsNone(trove.busy(self.kit))
        # the new world has history from its first moment: the in-place ways stay closed...
        found = trove.world_history(trove.cli_runner(self.cfg))
        self.assertTrue(any("audit record" in f for f in found) and "a world epoch" in found, found)
        with self.assertRaises(trove.TroveRefusal) as caught:
            trove.require_replaceable(self.cfg, self.kit, "restore")
        self.assertEqual(caught.exception.code, "history")
        # ...and only THAT backup is accepted as one of this world: not another backup of the world before
        q = trove.cli_runner(self.cfg, database=WORLD, root=True)
        self.assertTrue(trove._started_over_from(q, manifest))
        self.assertFalse(trove._started_over_from(q, dict(manifest, sha256="0" * 64)))
        self.assertFalse(trove._started_over_from(q, dict(manifest, world_id="another")))
        pristine = trove.read_manifest(KIT.pristine)
        self.assertEqual(pristine["world_id"], old_world)
        with self.assertRaises(trove.TroveRefusal) as caught:
            trove.restore_world(self.cfg, KIT.pristine, kit=self.kit, confirm=lambda info: True, running=False, log=self.lines.append)
        self.assertIn("not a backup of this world", str(caught.exception))
        # starting over again (the second time the world has history through the records alone) works too
        again = keep.erase_world(self.cfg, self.kit, self.server, log=self.lines.append, running=False)
        self.assertNotEqual(again, saved)
        self.assertEqual(len(self.admin(trove.START_OVER)), 1)               # (the records of the first start-over went with that world)
        self.assertEqual(json.loads(self.admin(trove.START_OVER)[0][1])["sha256"], trove.read_manifest(again)["sha256"])
        # the way back: XITrove's restore of the backup the LAST start-over made (the world of the first is in it)
        self.assertNotEqual(KIT.epoch(), new_epoch)
        trove.restore_world(self.cfg, again, kit=self.kit, confirm=lambda info: True, running=False, log=self.lines.append)
        self.assertEqual((self.count("chars"), self.count("warehouse_item"), KIT.broken()), (0, 0, []))
        self.assertEqual(len(self.admin(trove.START_OVER)), 1)               # (the world of the first start-over is back)
        self.assertEqual(json.loads(self.admin(trove.START_OVER)[0][1])["sha256"], manifest["sha256"])
        self.assertIsNone(trove.restore_pending(self.kit))
        # ...and from there, the world of before the first start-over: its items are back
        trove.discard_previous(self.cfg, trove.previous_folders(self.cfg)[0]["name"], self.kit)
        trove.restore_world(self.cfg, saved, kit=self.kit, confirm=lambda info: True, running=False, log=self.lines.append)
        self.assertEqual((self.count("chars"), KIT.broken()), (2, []))
        self.assertGreater(self.count("warehouse_item"), 0)
        self.assertEqual(trove.world_id(trove.cli_runner(self.cfg, database=WORLD, root=True)), old_world)
        self.assertEqual(self.admin(trove.START_OVER), [])

    def test_9_a_start_over_that_stops_part_way(self):
        """The server's SQL fails to load after the database was emptied: the world has history (the first record), so
        the in-place ways stay closed, and the message names XITrove's restore of the backup, which this world accepts."""
        def failing(cmd, kw):
            if any("world.sql" in str(part) for part in cmd) or "world.sql" in str(kw.get("input") or ""):
                class Failed:
                    returncode, stdout, stderr = 1, "", "ERROR 1064 (42000): a broken file"
                return Failed()
            return subprocess.run(cmd, **kw)
        watch = Watch(failing)
        with self.assertRaises(keep.KeepError) as caught:
            keep.erase_world(self.cfg, self.kit, self.server, log=self.lines.append, run=watch, running=False)
        said = str(caught.exception)
        self.assertIn("stopped part way", said)
        self.assertIn("python launcher_trove.py restore backups\\db-before-erase-", said)
        self.assertNotIn("SYSTEM > the world's copies", said)
        self.assertIsNone(trove.busy(self.kit))
        self.assertEqual(len(self.admin(trove.START_OVER)), 1)
        self.assertEqual(self.admin(trove.START_OVER_DONE), [])
        # the half-loaded world: its history cannot even be read in full (no server_variables yet), and the in-place
        # ways refuse either way - as 'check' here, as 'history' once the tables are there
        for action in ("restore", "update"):
            with self.assertRaises(trove.TroveRefusal) as caught:
                trove.require_replaceable(self.cfg, self.kit, action)
            self.assertIn(caught.exception.code, ("check", "history"))
        dump = os.path.join(self.kit, "backups", re.search(r"db-before-erase-[\d-]+\.sql", said).group(0))
        self.assertTrue(trove._started_over_from(trove.cli_runner(self.cfg, database=WORLD, root=True), trove.read_manifest(dump)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
