"""XITrove M3, batch 5: the launcher's XITrove switch, what reaches settings/main.lua, the gate at PLAY, and how the
addon is distributed.

No launcher window is opened and no game or server is started: the settings functions run on temporary folders, the
gate runs against the disposable test database (worldtest.py), and the wiring inside launcher_gui.pyw - which needs a
window to run - is checked by reading its source. Run: python test_trove_launcher.py"""
import json, os, re, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import worldtest as wt
from worldtest import tt, ct, trove, WORLD, ACC, CHAR
import launcher_core as core
import launcher_setup

KIT_SOURCE = ct.KIT


def read(name):
    with open(os.path.join(KIT_SOURCE, name), encoding="utf-8") as handle:
        return handle.read()


class Settings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.server = os.path.join(self.tmp, "server")
        os.makedirs(os.path.join(self.server, "settings", "default"))
        self.write_default(True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_default(self, with_xitrove):
        lines = ["xi = xi or {}", "xi.settings = xi.settings or {}", "xi.settings.main =", "{", '    SERVER_NAME = "Test",',
                 "    START_INVENTORY = 30,"]
        if with_xitrove:
            lines += ["    XITROVE_ENABLED = false,", "    XITROVE_CAPACITY = 1000,"]
        lines += ["}", ""]
        with open(os.path.join(self.server, "settings", "default", "main.lua"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines))

    def apply(self, **rates):
        messages = core.apply_rates(self.server, dict(core.RATE_DEFAULTS, **rates))
        with open(os.path.join(self.server, "settings", "main.lua"), encoding="utf-8") as handle:
            text = handle.read()
        found = re.search(r"XITROVE_ENABLED\s*=\s*(true|false)", text)
        capacity = re.search(r"XITROVE_CAPACITY\s*=\s*(\d+)", text)
        return (found.group(1) if found else None), (int(capacity.group(1)) if capacity else None), messages

    def test_off_by_default(self):
        self.assertIs(core.RATE_DEFAULTS["xitrove"], False)
        self.assertEqual(self.apply()[:2], ("false", 1000))

    def test_on_only_with_the_switch_and_a_passed_check_of_this_launch(self):
        self.assertEqual(self.apply(xitrove=True)[0], "false")                        # the switch alone
        self.assertEqual(self.apply(xitrove=True, xitrove_ok=False)[0], "false")
        self.assertEqual(self.apply(xitrove=False, xitrove_ok=True)[0], "false")      # a passed check alone
        for almost in (1, "yes", "true", [1]):
            self.assertEqual(self.apply(xitrove=True, xitrove_ok=almost)[0], "false", almost)   # only the gate's own True
        self.assertEqual(self.apply(xitrove=True, xitrove_ok=True)[:2], ("true", 1000))
        self.assertEqual(self.apply(xitrove=True)[0], "false")                        # the next launch without a passed check: off again

    def test_a_hand_edit_does_not_survive_a_launch(self):
        self.apply()
        path = os.path.join(self.server, "settings", "main.lua")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text.replace("XITROVE_ENABLED = false", "XITROVE_ENABLED = true").replace('SERVER_NAME = "Test"', 'SERVER_NAME = "Mine"'))
        state, _capacity, messages = self.apply()
        self.assertEqual(state, "false")
        with open(path, encoding="utf-8") as handle:
            self.assertIn('SERVER_NAME = "Mine"', handle.read())                      # (other hand edits are still carried over)
        self.assertFalse(any("XITROVE" in m for m in messages), messages)

    def test_a_server_from_before_xitrove(self):
        self.write_default(False)
        state, capacity, messages = self.apply(xitrove=True, xitrove_ok=True)
        self.assertEqual((state, capacity), (None, None))                             # nothing is added to its settings
        self.assertFalse(any("XITROVE" in m for m in messages), messages)             # ...and nothing is reported about it

    def test_the_switch_is_saved_and_not_part_of_a_shared_profile(self):
        kit = os.path.join(self.tmp, "kit")
        os.makedirs(kit)
        self.assertIs(core.load_rates(kit).get("xitrove"), False)
        rates = dict(core.RATE_DEFAULTS, xitrove=True)
        core.save_rates(kit, rates)
        self.assertIs(core.load_rates(kit)["xitrove"], True)                          # survives a restart of the launcher
        self.assertTrue(trove.setting_on(kit))                                        # ...and launcher_trove reads the same file
        self.assertNotIn("xitrove", core.profile_text("Mine", rates))
        self.assertIn("xitrove", core.PROFILE_SKIP)
        # a preset keeps what this PC has: it neither switches XITrove on nor off
        self.assertIs(core.apply_preset(rates, "Relaxed solo")["xitrove"], True)
        self.assertIs(core.apply_preset(dict(rates, xitrove=False), "Relaxed solo")["xitrove"], False)
        import launcher_settings
        self.assertEqual(launcher_settings.missing_keys(rates), [])                   # it has its place on the RULES page
        entry = [e for e in launcher_settings.SETTINGS if e["key"] == "xitrove"][0]
        self.assertEqual((entry["page"], entry["kind"], entry["attr"]), ("rules", launcher_settings.SWITCH, "xitrove"))
        self.assertIs(core.load_rates(os.path.join(self.tmp, "nowhere"))["xitrove"], False)

    def squad_bags(self, **rates):
        """(2026-12-03 evening) level 3: what main.XITROVE_SQUAD_BAGS is written as (None = not written)."""
        core.apply_rates(self.server, dict(core.RATE_DEFAULTS, **rates))
        with open(os.path.join(self.server, "settings", "main.lua"), encoding="utf-8") as handle:
            found = re.search(r"XITROVE_SQUAD_BAGS\s*=\s*(true|false)", handle.read())
        return found.group(1) if found else None

    def test_squad_bags_only_together_with_the_trove(self):
        self.assertIs(core.RATE_DEFAULTS["xitrove_squad_bags"], False)
        self.assertIsNone(self.squad_bags(xitrove_squad_bags=True, xitrove=True, xitrove_ok=True))   # a server without the key
        path = os.path.join(self.server, "settings", "default", "main.lua")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text.replace("    XITROVE_CAPACITY = 1000,", "    XITROVE_CAPACITY = 1000,\n    XITROVE_SQUAD_BAGS = false,"))
        self.assertEqual(self.squad_bags(), "false")                                                  # off by default
        self.assertEqual(self.squad_bags(xitrove_squad_bags=True), "false")                           # no trove (level 1): off (D1)
        self.assertEqual(self.squad_bags(xitrove_squad_bags=True, xitrove=True), "false")             # trove check not passed
        self.assertEqual(self.squad_bags(xitrove_squad_bags=False, xitrove=True, xitrove_ok=True), "false")   # level 2
        self.assertEqual(self.squad_bags(xitrove_squad_bags=True, xitrove=True, xitrove_ok=True), "true")     # level 3
        kit = os.path.join(self.tmp, "kit2")
        os.makedirs(kit)
        rates = dict(core.RATE_DEFAULTS, xitrove_squad_bags=True)
        core.save_rates(kit, rates)
        self.assertIs(core.load_rates(kit)["xitrove_squad_bags"], True)                               # saved per PC
        self.assertIn("xitrove_squad_bags", core.PROFILE_SKIP)                                        # never in a shared profile
        self.assertIs(core.apply_preset(rates, "Relaxed solo")["xitrove_squad_bags"], True)           # a preset keeps it
        import launcher_settings
        entry = [e for e in launcher_settings.SETTINGS if e["key"] == "xitrove_squad_bags"][0]
        # (2026-12-04, step 7, the owner) shown to every install, marked as a preview that is not finished
        self.assertFalse(entry["dev"])
        self.assertIn("Preview - not finished", entry["label"])
        self.assertIn("level 3", entry["label"])
        shown = lambda **kw: any(e["key"] == "xitrove_squad_bags" for e in launcher_settings.section_entries("rules", "Comforts", **kw))
        self.assertTrue(shown(player=False))
        self.assertTrue(shown(player=True))
        for words in ("comes off", "kept", "NOTHING is free", "needs XITrove"):                     # D5, D5b / D6, D10, D1
            self.assertIn(words.lower(), (entry["tip"] + " " + entry["note"]).lower())
        trove_entry = [e for e in launcher_settings.SETTINGS if e["key"] == "xitrove"][0]
        self.assertIn("level 2", trove_entry["label"])
        # D10: the settings that would make items free say they are not used at level 3, and the Rules page greys them
        self.assertEqual(set(launcher_settings.LEVEL3_UNUSED), {"squad_all_gear", "main.SQUAD_UNLIMITED_JUICE"})
        for key in launcher_settings.LEVEL3_UNUSED:
            unused = [e for e in launcher_settings.SETTINGS if e["key"] == key][0]
            self.assertIn("not used at squad bags level 3", unused["note"].lower())
        with open(os.path.join(os.path.dirname(launcher_settings.__file__), "launcher_pages.py"), encoding="utf-8") as handle:
            self.assertIn("LEVEL3_UNUSED", handle.read())

    def test_force_setting_off(self):
        self.apply(xitrove=True, xitrove_ok=True)
        cfg = {"server_dir": self.server}
        self.assertTrue(trove.force_setting_off(cfg))
        with open(os.path.join(self.server, "settings", "main.lua"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("XITROVE_ENABLED = false", text)
        self.assertIn('SERVER_NAME = "Test"', text)
        self.assertFalse(trove.force_setting_off(cfg))                                # already off: nothing to do
        self.assertFalse(trove.force_setting_off({"server_dir": os.path.join(self.tmp, "nowhere")}))


class Wiring(unittest.TestCase):
    """What needs a launcher window to run is checked in the source."""

    def test_the_gate_runs_before_anything_touches_the_database_at_play(self):
        source = read("launcher_gui.pyw")
        body = source[source.index("    def launch(self):"):]
        body = body[:body.index("\n    def ", 10)]
        gate = body.index("self.xitrove_gate(cfg)")
        self.assertLess(body.index("launcher_setup.start_portable(cfg)"), gate)       # the database is up...
        # ...and BEFORE it was started, the journal and the guard of a whole-world restore were asked for (files only):
        # such a restore exchanges the database's folder, so nothing may start it while one is unfinished
        self.assertLess(body.index("self.xitrove_before_database(cfg)"), body.index("launcher_setup.start_portable(cfg)"))
        before_fn = source[source.index("    def xitrove_before_database(self, cfg):"):source.index("    def xitrove_gate(self, cfg):")]
        self.assertIn("launcher_trove.gate_before_database(cfg, HERE)", before_fn)
        self.assertIn("raise RuntimeError(gate[\"message\"])", before_fn)
        for later in ("launcher_setup.ensure_triggers(", "launcher_setup.ensure_module_tables(", "core.apply_rates(",
                      'self.run_char_sync("sync-in")', 'self.run_conquest("tick")'):
            self.assertLess(gate, body.index(later), later)                           # ...and nothing has used it yet
        self.assertEqual(body.count("self.xitrove_gate(cfg)"), 2)                     # the kit's database and a database service
        self.assertIn('xitrove_ok=getattr(self, "xitrove_ok", False)', body)
        gate_fn = source[source.index("    def xitrove_gate(self, cfg):"):source.index("    def launch(self):")]
        self.assertIn("self.xitrove_ok = False", gate_fn)
        self.assertIn("raise RuntimeError(gate[\"message\"])", gate_fn)

    def test_the_switch_is_on_the_rules_page_and_not_in_the_profiles(self):
        source = read("launcher_gui.pyw")
        self.assertIn('self.xitrove = tk.BooleanVar(value=bool(rates.get("xitrove", False)))', source)
        self.assertIn('rates["xitrove"] = bool(self.xitrove.get())', source)
        keys = source[source.index("    BOOL_KEYS = ("):source.index("    TEXT_KEYS = (")]
        self.assertNotIn("xitrove", keys)

    def test_triggers_and_module_tables_are_left_alone_during_an_unfinished_restore(self):
        tmp = tempfile.mkdtemp()
        was = trove.KIT_DIR
        try:
            trove.KIT_DIR = tmp
            server = os.path.join(tmp, "server")
            os.makedirs(os.path.join(server, "sql"))
            with open(os.path.join(server, "sql", "triggers.sql"), "w") as handle:
                handle.write("CREATE TRIGGER char_delete BEFORE DELETE ON chars FOR EACH ROW BEGIN END;")
            os.makedirs(os.path.join(tmp, "backups"))
            with open(trove.journal_path(tmp), "w") as handle:
                handle.write("{}")

            def run(*a, **k):
                raise AssertionError("the database was used during an unfinished restore")
            cfg = {"mariadb_dir": tmp, "db_port": 1, "db_pass": "x"}
            self.assertEqual(launcher_setup.ensure_triggers(cfg, server, run=run), [])
            real = launcher_setup.module_tables
            launcher_setup.module_tables = lambda server_dir: ["squad_mate"]
            try:
                self.assertEqual(launcher_setup.ensure_module_tables(cfg, server, run=run), [])
            finally:
                launcher_setup.module_tables = real
        finally:
            trove.KIT_DIR = was
            shutil.rmtree(tmp, ignore_errors=True)

    def test_every_backup_path_uses_the_one_dump_function(self):
        for name in ("setup_gm.py", "server_update.py", "launcher_update.py", "launcher_coop.py"):
            source = read(name)
            self.assertIn("launcher_trove.dump_database(", source, name)
            self.assertNotIn('"--single-transaction"', source, name)                  # no dump command of its own is left
        self.assertNotIn("mysqldump", read("server_update.py").split("def default_backup_db")[1].split("def import_dump")[0])
        self.assertIn("launcher_trove.restore_dump(", read("server_update.py"))

    def test_the_guard_is_inside_the_functions_that_write(self):
        source = read("launcher_passport.py")
        for fn, first_write in (("def restore_backup(", "_put_squad(cur, squad, charid, passport.get(\"squad\"), keep_ids=True)"),
                                ("def come_home(", "handle.write(pack(_make(\"backup\"")):
            body = source[source.index(fn):]
            body = body[:body.index("\ndef ", 10)]
            self.assertLess(body.index("_trove_guard("), body.index(first_write), fn)
        body = source[source.index("def load_carry("):]
        body = body[:body.index("\ndef ", 10)]
        self.assertEqual(body.count("_trove_guard("), 3)                              # before the backup file, before replacing, before a new character
        self.assertLess(body.index("_trove_guard("), body.index("backup_character(conn, charid)"))
        self.assertLess(body.rindex("_trove_guard("), body.index("INSERT INTO chars"))

    def test_review_no_password_on_a_command_line_in_the_new_code(self):
        source = read("launcher_trove.py")
        self.assertNotIn('--password', source.replace('"--password" option', ''))
        self.assertNotIn('f"-p{', source)
        self.assertIn('out["MYSQL_PWD"]', source)
        cfg = {"db_user": "xi", "db_pass": "s3cret-value", "db_port": 3306}
        self.assertFalse(any("s3cret-value" in part for part in trove._client_args(cfg)))
        self.assertEqual(trove._client_env(cfg, env={"PATH": "x"}), {"PATH": "x", "MYSQL_PWD": "s3cret-value"})

    def test_review_the_undo_window_asks_with_the_numbers(self):
        source = read("launcher_gui.pyw")
        body = source[source.index("    def undo(self):"):]
        body = body[:body.index("\n    def ", 10)]
        self.assertIn("server_update.undo_consequences(self.app.cfg)", body)
        self.assertLess(body.index("undo_consequences"), body.index("self.start(args)"))          # judged before anything runs
        self.assertIn('key != "0:0" and not messagebox.askyesno(', body)                          # asked only when XITrove loses something
        self.assertIn('args += ["--accept-loss", key]', body)                                      # the undo is told what was agreed to
        refusal = body[body.index("except launcher_trove.TroveRefusal"):]
        self.assertLess(refusal.index("return"), refusal.index("self.start(args)"))                # a backup that cannot be restored: no undo
        update = read("server_update.py")
        self.assertIn("confirm=lambda info: confirm_restore(info, accept=ACCEPT_LOSS, ask=ask)", update)
        self.assertNotIn("True)[1]", update)                                                       # the always-yes callback is gone

    def test_packaging(self):
        self.assertIn('"launcher_trove"', read("build_release.ps1"))
        self.assertIn("launcher_trove", read("build_release.sh"))
        ignore = read(".gitignore")
        self.assertIn("!/launcher_trove.py", ignore)
        self.assertIn("!/addons-src/XITrove/", ignore)


class Addon(unittest.TestCase):
    def test_the_addon_is_copied_and_never_loaded_by_the_launcher(self):
        self.assertIn("XITrove", launcher_setup.OWN_ADDONS)
        self.assertNotIn("XITrove", launcher_setup.START_ADDONS)
        self.assertIn("xitrove", core.OWN_ADDONS)
        tmp = tempfile.mkdtemp()
        try:
            ashita = os.path.join(tmp, "ashita")
            os.makedirs(os.path.join(ashita, "addons"))
            os.makedirs(os.path.join(ashita, "scripts"))
            boot = os.path.join(ashita, "scripts", "default.txt")
            with open(boot, "w") as handle:
                handle.write("/addon load servermenu\n")
            launcher_setup.install_own_addons(KIT_SOURCE, ashita)
            copied = sorted(os.listdir(os.path.join(ashita, "addons", "XITrove")))
            for name in ("XITrove.lua", "client.lua", "protocol.lua", "ui.lua", "theme.lua"):
                self.assertIn(name, copied)
            with open(os.path.join(ashita, "addons", "XITrove", "protocol.lua"), encoding="utf-8") as handle:
                self.assertIn("P.VERSION   = 2", handle.read())                       # the protocol the M3 server speaks
            with open(boot) as handle:
                self.assertEqual(handle.read(), "/addon load servermenu\n")           # copying does not load it
            # a second copy (an update) leaves the player's own files of the addon alone and loads nothing either
            launcher_setup.install_own_addons(KIT_SOURCE, ashita)
            with open(boot) as handle:
                self.assertNotIn("XITrove", handle.read())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        source = read("launcher_setup.py")
        enable = source[source.index("def enable_new_addons("):]
        enable = enable[:enable.index("\ndef ", 10)]
        self.assertNotIn("XITrove", enable)                                           # nothing switches it on after an update

    # (2026-12-05, the owner: "the Trove add-on should load by itself") PLAY: on while XITrove is on, out while it is off
    def make_ashita(self, tmp, with_addon=True):
        ashita = os.path.join(tmp, "ashita")
        os.makedirs(os.path.join(ashita, "scripts"))
        os.makedirs(os.path.join(ashita, "config", "boot"))
        if with_addon:
            os.makedirs(os.path.join(ashita, "addons", "XITrove"))
            with open(os.path.join(ashita, "addons", "XITrove", "XITrove.lua"), "w") as handle:
                handle.write("addon.name = 'XITrove'\n")
        with open(os.path.join(ashita, "config", "boot", "phoenixsolo.ini"), "w") as handle:
            handle.write("[ashita.boot]\nscript      = default.txt\n")
        with open(os.path.join(ashita, "scripts", "default.txt"), "w") as handle:
            handle.write("/load addons\n/addon load servermenu\n")
        manager = core.ScriptManager(ashita, "phoenixsolo.ini")
        manager.prepare()
        return ashita, manager

    def test_play_loads_the_addon_while_xitrove_is_on_and_not_while_off(self):
        tmp = tempfile.mkdtemp()
        try:
            ashita, manager = self.make_ashita(tmp)
            said = []
            self.assertIsNone(trove.sync_addon(manager, ashita, False, log=said.append))      # level 1: nothing to take out
            self.assertNotIn("xitrove", manager.enabled("addon"))
            self.assertEqual(trove.sync_addon(manager, ashita, True, log=said.append), "added")  # levels 2 and 3
            self.assertIn("xitrove", manager.enabled("addon"))
            self.assertIn("servermenu", manager.enabled("addon"))                             # the others stay
            with open(manager.path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertEqual(text.count("/addon load XITrove"), 1)
            self.assertIsNone(trove.sync_addon(manager, ashita, True, log=said.append))       # a second PLAY: no second line
            with open(manager.path, encoding="utf-8") as handle:
                self.assertEqual(handle.read().count("/addon load XITrove"), 1)
            self.assertEqual(trove.sync_addon(manager, ashita, False, log=said.append), "removed")  # back to level 1
            self.assertNotIn("xitrove", manager.enabled("addon"))
            self.assertIn("servermenu", manager.enabled("addon"))
            self.assertEqual(len(said), 2)                                                    # one line each time it changed
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_no_addon_folder_no_line_and_no_manager_nothing(self):
        tmp = tempfile.mkdtemp()
        try:
            ashita, manager = self.make_ashita(tmp, with_addon=False)
            self.assertIsNone(trove.sync_addon(manager, ashita, True, log=lambda line: None))
            self.assertNotIn("xitrove", manager.enabled("addon"))
            self.assertIsNone(trove.sync_addon(None, ashita, True, log=lambda line: None))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # (2026-12-12, Jaymz: "Trove generates a lot of spam") FancyChat shows XITrove's own chat lines when it loads before it
    def test_fancychat_is_kept_behind_xitrove(self):
        tmp = tempfile.mkdtemp()
        try:
            ashita, manager = self.make_ashita(tmp)

            def write(text):
                with open(manager.path, "w", encoding="utf-8") as handle:
                    handle.write(text)

            def loads():
                with open(manager.path, encoding="utf-8") as handle:
                    return handle.read().splitlines()

            said = []
            # Trove is switched on while FancyChat is already there: its line comes last, so FancyChat has to move
            write("/load addons\n/addon load FancyChat\n/addon load servermenu\n/wait 3\n/ambient\n")
            self.assertEqual(trove.sync_addon(manager, ashita, True, log=said.append), "added")
            right = ["/load addons", "/addon load servermenu", "/wait 3", "/ambient", "/addon load XITrove", "/addon load FancyChat"]
            self.assertEqual(loads(), right)
            self.assertEqual(len(said), 2)
            self.assertIsNone(trove.sync_addon(manager, ashita, True, log=said.append))       # a second PLAY: nothing to do
            self.assertEqual((loads(), len(said)), (right, 2))

            # both already on, in the wrong order, FancyChat twice: one line, right behind XITrove, the rest as it was
            write("/load addons\n/addon load fancychat\n/addon load fancychat\n/addon load XITrove\n/wait 3\n/addon load xiui\n")
            self.assertIsNone(trove.sync_addon(manager, ashita, True, log=said.append))
            self.assertEqual(loads(), ["/load addons", "/addon load XITrove", "/addon load fancychat", "/wait 3", "/addon load xiui"])

            # left alone: FancyChat further down, switched off (a comment), not there, or XITrove off
            for on, text in ((True, "/load addons\n/addon load XITrove\n/addon load xiui\n/addon load fancychat\n"),
                             (True, "/load addons\n# /addon load fancychat\n/addon load XITrove\n"),
                             (True, "/load addons\n/addon load XITrove\n"),
                             (False, "/load addons\n/addon load fancychat\n/addon load servermenu\n")):
                write(text)
                before = len(said)
                self.assertIsNone(trove.sync_addon(manager, ashita, on, log=said.append))
                self.assertEqual((loads(), len(said)), (text.splitlines(), before))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_broken_script_never_stops_play(self):
        class Broken:
            def enabled(self, kind):
                raise OSError("locked")
        said = []
        self.assertIsNone(trove.sync_addon(Broken(), "x", True, log=said.append))
        self.assertTrue(said and "could not be set" in said[0])

    def test_play_wiring(self):
        source = read("launcher_gui.pyw")
        body = source[source.index("    def launch(self):"):]
        body = body[:body.index("\n    def ", 10)]
        sync = body.index("launcher_trove.sync_addon(")
        self.assertLess(body.index("core.apply_rates("), sync)                     # after the gate and the rates
        self.assertLess(sync, body.index("for n in core.SERVERS:"))                # before anything starts
        self.assertIn('bool(self.rates.get("xitrove")) and getattr(self, "xitrove_ok", False) is True', body)


KIT = None


def setUpModule():
    global KIT
    try:
        KIT = wt.Kit()
        tt.no_endless_waits()
        KIT.build_pristine()
    except Exception as e:
        KIT = None
        print(f"(no disposable database server: the gate tests are skipped - {e})")


def tearDownModule():
    if KIT is not None:
        KIT.close()


class Gate(unittest.TestCase):
    """launcher_trove.start_gate against the disposable database (what PLAY asks once the database is up)."""

    def setUp(self):
        if KIT is None:
            self.skipTest("no disposable database server")
        KIT.fresh()
        self.kit, self.cfg, self.lines = KIT.kit, KIT.cfg, []
        self.was = trove.KIT_DIR
        trove.KIT_DIR = self.kit

    def tearDown(self):
        trove.KIT_DIR = self.was
        if os.path.exists(trove.journal_path(self.kit)):
            os.remove(trove.journal_path(self.kit))

    def gate(self, on=True, **kw):
        return trove.start_gate(self.cfg, self.kit, {"xitrove": on}, log=self.lines.append, **kw)

    def test_switch_off_the_database_is_not_even_read(self):
        def run(*a, **k):
            raise AssertionError("the database was read with the switch off")
        out = self.gate(False, run=run)
        self.assertEqual((out["start"], out["xitrove_ok"], self.lines), (True, False, []))

    def test_switch_on_and_a_consistent_world(self):
        before = KIT.checksums()
        out = self.gate(True)
        self.assertEqual((out["start"], out["xitrove_ok"]), (True, True))
        self.assertEqual(self.lines, ["XITrove: on for this session."])
        self.assertEqual(KIT.checksums(), before)                    # the check reads only

    def test_a_character_whose_trove_is_on_another_pc_keeps_it_off(self):
        KIT.root_sql(f"DELETE FROM warehouse_char WHERE charid = {CHAR};\n", database=WORLD)
        out = self.gate(True)
        self.assertEqual((out["start"], out["xitrove_ok"]), (True, False))
        self.assertTrue(any("another PC" in line and "Traveller" in line for line in self.lines), self.lines)
        self.assertEqual(self.lines[-1], "XITrove: off for this session.")

    def test_a_record_that_does_not_match_keeps_it_off(self):
        KIT.root_sql(f"UPDATE char_vars SET value = value % 2000000000 + 1 WHERE charid = {CHAR} AND varname = '[WH]gen';\n", database=WORLD)
        out = self.gate(True)
        self.assertEqual((out["start"], out["xitrove_ok"]), (True, False))
        self.assertTrue(any("do not match" in line for line in self.lines), self.lines)

    def test_a_locked_trove_is_named_and_does_not_stop_play(self):
        KIT.root_sql(f"UPDATE warehouse_account SET lock_state = 'restored' WHERE accid = {ACC};\n", database=WORLD)
        out = self.gate(True)
        self.assertEqual((out["start"], out["xitrove_ok"]), (True, True))
        self.assertTrue(any("locked" in line and str(ACC) in line for line in self.lines), self.lines)

    def test_an_unfinished_restore_stops_play_whatever_the_switch(self):
        with open(trove.journal_path(self.kit), "w") as handle:
            json.dump({"phase": "swap"}, handle)
        for on in (False, True):
            out = self.gate(on)
            self.assertEqual((out["start"], out["xitrove_ok"]), (False, False))
            self.assertIn("Finish the interrupted restore", out["message"])

    def test_a_database_that_cannot_be_read_keeps_it_off_and_does_not_stop_play(self):
        out = trove.start_gate(dict(self.cfg, db_port=1), self.kit, {"xitrove": True}, log=self.lines.append)
        self.assertEqual((out["start"], out["xitrove_ok"]), (True, False))
        self.assertTrue(any("could not be checked" in line for line in self.lines), self.lines)

    def test_missing_tables_keep_it_off(self):
        KIT.root_sql("SET foreign_key_checks = 0;\n" + "".join(f"DROP TABLE {t};\n" for t in trove.TABLES), database=WORLD)
        out = self.gate(True)
        self.assertEqual((out["start"], out["xitrove_ok"]), (True, False))

    def test_switching_off_deletes_nothing(self):
        before = KIT.checksums()
        self.gate(False)
        self.gate(True)
        self.gate(False)
        self.assertEqual(KIT.checksums(), before)


if __name__ == "__main__":
    unittest.main()
