"""The launcher puts the discordpresence add-on (Discord Rich Presence, /drp) into Ashita and switches it on ONCE: at
the first PLAY after the update that brings it, or the first PLAY of a new install. A player who switches it off
afterwards (OPTIONS > Addons) keeps it off. The add-on itself keeps one settings file for all characters and shows no
character name unless asked. On Linux the launcher shows Proton's container where the Discord app has its socket.
    python3 dev/discordpresence/test_discordpresence_install.py
"""
import os
import re
import shutil
import sys
import tempfile
import unittest

KIT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, KIT)
import launcher_core as core  # noqa: E402
import launcher_linux as ll  # noqa: E402
import launcher_setup as S  # noqa: E402

NAME = "discordpresence"
SOURCE = os.path.join(KIT, "addons-src", NAME, NAME + ".lua")


def write(path, text="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class Install(unittest.TestCase):
    def setUp(self):
        self.kit, self.ashita = tempfile.mkdtemp(), tempfile.mkdtemp()
        write(os.path.join(self.kit, "addons-src", NAME, NAME + ".lua"), "-- discordpresence")
        write(os.path.join(self.kit, "addons-src", NAME, NAME + ".lua.before-x"), "old")
        write(os.path.join(self.ashita, "config", "boot", "phoenixsolo.ini"), "[ashita.boot]\nscript      = default.txt\n")
        write(os.path.join(self.ashita, "scripts", "default.txt"), "/load addons\n/addon load servermenu\n")
        self.said = []

    def manager(self):
        m = core.ScriptManager(self.ashita, "phoenixsolo.ini")
        m.prepare()
        return m

    def enabled(self):
        return {a.lower() for a in self.manager().enabled("addon")}

    def marker(self):
        return os.path.join(self.ashita, "config", "addons", NAME, "enabled-once.txt")

    def play(self):
        """What PLAY does with the kit's own add-ons."""
        S.install_own_addons(self.kit, self.ashita)
        return S.enable_new_addons(self.kit, self.ashita, "phoenixsolo.ini", log=self.said.append)

    def test_listed_where_it_should_be(self):
        self.assertIn(NAME, S.OWN_ADDONS)
        self.assertIn(NAME, core.OWN_ADDONS)
        self.assertIn(NAME, [name for name, _, _ in S.ONCE_ADDONS])
        self.assertNotIn(NAME, S.START_ADDONS, "switched on once, so a player's choice is kept")
        with open(os.path.join(KIT, ".gitignore"), encoding="utf-8") as f:
            self.assertIn("!/addons-src/" + NAME + "/", f.read().split())
        self.assertIsNone(core.addon_warning("addon", NAME))

    def test_the_kit_has_it_and_the_addons_page_can_describe_it(self):
        self.assertTrue(os.path.isfile(SOURCE))
        ashita = tempfile.mkdtemp()
        shutil.copytree(os.path.dirname(SOURCE), os.path.join(ashita, "addons", NAME))
        info = core.addon_info(ashita, NAME)
        self.assertEqual(info["version"], "1.0")
        self.assertTrue(info["author"].startswith("XI: Forever Offline"))
        self.assertIn("Discord", info["desc"])
        self.assertEqual(core.item_origin("addon", NAME), "XI: Forever Offline")
        self.assertFalse(core.can_remove("addon", NAME, "XI: Forever Offline"), "one of ours: not removable")

    def test_copied_without_the_backups(self):
        S.install_own_addons(self.kit, self.ashita)
        dst = os.path.join(self.ashita, "addons", NAME)
        self.assertTrue(os.path.exists(os.path.join(dst, NAME + ".lua")))
        self.assertFalse(os.path.exists(os.path.join(dst, NAME + ".lua.before-x")))

    def test_switched_on_once_with_one_line(self):
        self.assertNotIn(NAME, self.enabled())
        self.assertTrue(self.play())
        self.assertIn(NAME, self.enabled())
        self.assertIn("servermenu", self.enabled(), "what else was on stays on")
        self.assertEqual(len(self.said), 1)
        self.assertIn("/drp", self.said[0])
        self.assertIn("OPTIONS > Addons", self.said[0])
        self.assertTrue(os.path.exists(self.marker()))
        self.assertFalse(self.play(), "the next PLAY does nothing more")
        self.assertEqual(len(self.said), 1)

    def test_a_player_who_switches_it_off_keeps_it_off(self):
        self.play()
        self.manager().set("addon", NAME, False)
        self.assertNotIn(NAME, self.enabled())
        self.assertFalse(self.play())
        self.assertNotIn(NAME, self.enabled())
        self.assertEqual(len(self.said), 1)

    def test_a_kit_without_it_changes_nothing(self):
        os.remove(os.path.join(self.kit, "addons-src", NAME, NAME + ".lua"))
        write(os.path.join(self.ashita, "addons", NAME, NAME + ".lua"), "-- an old copy")
        self.assertFalse(S.enable_new_addons(self.kit, self.ashita, "phoenixsolo.ini", log=self.said.append))
        self.assertNotIn(NAME, self.enabled())


class TheAddon(unittest.TestCase):
    """What the add-on's file promises, read as text (the game runs it; there is no Lua here)."""

    @classmethod
    def setUpClass(cls):
        with open(SOURCE, encoding="utf-8") as f:
            cls.lua = f.read()

    def test_the_name_is_hidden_until_asked_for(self):
        choices = re.search(r"^local S = \{(.*?)\};", self.lua, re.M).group(1)
        self.assertIn("name = false", choices)
        self.assertIn("enabled = true", choices)

    def test_one_settings_file_for_all_characters(self):
        self.assertIn("config\\\\addons\\\\discordpresence", self.lua)
        self.assertNotIn("require('settings')", self.lua, "Ashita's settings are per character: the ID would be lost at login")

    def test_no_application_id_means_idle(self):
        self.assertRegex(self.lua, r"refused ~= nil or client_id\(\) == '' then return; end")

    def test_every_command_in_the_header_is_handled(self):
        header = self.lua.split("]]", 1)[0]
        for word in re.findall(r"^  /drp (\w+)", header, re.M):
            self.assertIn("'" + word + "'", self.lua.split("]]", 1)[1], "/drp " + word)

    def test_unix_line_ends_and_no_tabs(self):
        with open(SOURCE, "rb") as f:
            raw = f.read()
        self.assertNotIn(b"\r", raw)
        self.assertNotIn(b"\t", raw)


class TheContainer(unittest.TestCase):
    """Linux: Proton's container must show the game where the Discord app has its socket, or GE-Proton's bridge
    finds no Discord (a Snap Discord: nothing on the profile, and /drp says the app is not answering)."""

    def kit(self, where):
        os.makedirs(os.path.join(where, "proton", "GE-Proton11-15"))
        write(os.path.join(where, "proton", "GE-Proton11-15", "proton"))
        return {"proton_version": "GE-Proton11-15"}

    def test_the_places_a_discord_app_keeps_its_socket(self):
        run = tempfile.mkdtemp()
        self.assertEqual(ll.discord_socket_paths({"XDG_RUNTIME_DIR": run}), [], "no Discord: nothing to share")
        self.assertEqual(ll.discord_socket_paths({}), [], "no XDG_RUNTIME_DIR: nothing to share")
        os.makedirs(os.path.join(run, "snap.discord"))
        write(os.path.join(run, "discord-ipc-0"))
        os.makedirs(os.path.join(run, ".flatpak", "dev.vencord.Vesktop", "xdg-run"))
        self.assertEqual(ll.discord_socket_paths({"XDG_RUNTIME_DIR": run}),
                         [os.path.join(run, "snap.discord"),
                          os.path.join(run, ".flatpak", "dev.vencord.Vesktop", "xdg-run"),
                          os.path.join(run, "discord-ipc-0")])

    def test_the_game_is_shown_them_beside_what_is_shared_already(self):
        with tempfile.TemporaryDirectory() as kit, tempfile.TemporaryDirectory() as run:
            cfg = self.kit(kit)
            try:
                env = ll.game_env(kit, cfg, base={"XDG_RUNTIME_DIR": run})
            except RuntimeError:
                self.skipTest("no Proton in this test kit")
            self.assertNotIn("PRESSURE_VESSEL_FILESYSTEMS_RW", env, "no Discord: the environment is as it was")
            os.makedirs(os.path.join(run, "snap.discord"))
            env = ll.game_env(kit, cfg, base={"XDG_RUNTIME_DIR": run, "PRESSURE_VESSEL_FILESYSTEMS_RW": "/mnt/games"})
            self.assertEqual(env["PRESSURE_VESSEL_FILESYSTEMS_RW"], "/mnt/games:" + os.path.join(run, "snap.discord"))
            env = ll.game_env(kit, dict(cfg, proton_env={"PRESSURE_VESSEL_FILESYSTEMS_RW": "/own"}),
                              base={"XDG_RUNTIME_DIR": run})
            self.assertEqual(env["PRESSURE_VESSEL_FILESYSTEMS_RW"], "/own", "a tester's own value in config.json wins")


if __name__ == "__main__":
    unittest.main(verbosity=1)
