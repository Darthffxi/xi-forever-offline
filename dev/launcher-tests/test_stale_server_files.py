"""launcher_update.remove_stale: files an older server release left behind (2026-11-30, Billy, Kroked: the old
scripts/enum/inventory_location.lua put the old names back into xi.inv). Run from the kit:
    python dev/launcher-tests/test_stale_server_files.py"""
import os
import sys
import tempfile
import unittest
import zipfile

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)
import launcher_update as up    # noqa: E402


def make(root, rel, text="x"):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class StaleFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = self.tmp.name
        for rel in ("scripts/enum/inv.codegen.lua", "scripts/enum/action.lua", "scripts/commands/additem.lua",
                    "modules/era/lua/globals/other.lua", "modules/custom/lua/squad.lua", "settings/main.lua"):
            make(self.server, rel)

    def tearDown(self):
        self.tmp.cleanup()

    def test_known_stale_files_are_moved_not_deleted(self):
        make(self.server, "scripts/enum/inventory_location.lua", "old enum")
        make(self.server, "sql/traits.sql")
        moved = up.remove_stale(self.server, log=lambda *_: None)
        self.assertEqual(sorted(moved), ["scripts/enum/inventory_location.lua", "sql/traits.sql"])
        self.assertFalse(os.path.exists(os.path.join(self.server, "scripts", "enum", "inventory_location.lua")))
        kept = os.path.join(self.server, "backups", "removed-files", "scripts", "enum", "inventory_location.lua")
        with open(kept, encoding="utf-8") as f:
            self.assertEqual(f.read(), "old enum")
        self.assertTrue(os.path.exists(os.path.join(self.server, "scripts", "enum", "inv.codegen.lua")))
        self.assertEqual(up.remove_stale(self.server, log=lambda *_: None), [])          # a second time: nothing

    def test_release_names_find_new_leftovers_only_in_loaded_folders(self):
        make(self.server, "scripts/commands/gone.lua")
        make(self.server, "modules/era/lua/globals/gone_too.lua")
        make(self.server, "modules/custom/lua/mine.lua")                                # not a load-whole folder: kept
        make(self.server, "scripts/enum/mount.lua.before-mounts")                       # not .lua: kept
        release = {"scripts/enum/inv.codegen.lua", "scripts/enum/action.lua", "scripts/commands/additem.lua",
                   "modules/era/lua/globals/other.lua", "modules/custom/lua/squad.lua"}
        moved = up.remove_stale(self.server, log=lambda *_: None, release_names=release)
        self.assertEqual(sorted(moved), ["modules/era/lua/globals/gone_too.lua", "scripts/commands/gone.lua"])
        self.assertTrue(os.path.exists(os.path.join(self.server, "modules", "custom", "lua", "mine.lua")))
        self.assertTrue(os.path.exists(os.path.join(self.server, "scripts", "enum", "mount.lua.before-mounts")))

    @unittest.skipUnless(os.name == "nt", "two spellings are one folder on Windows only")
    def test_a_folder_in_two_spellings_is_no_leftover(self):
        # (2026-12-11) the release has modules/phoenix/lua/Quests and modules/phoenix/lua/quests
        make(self.server, "modules/phoenix/lua/Quests/a.lua")
        make(self.server, "modules/phoenix/lua/quests/assault_limits.lua")
        make(self.server, "modules/phoenix/lua/Quests/gone.lua")
        release = {"scripts/enum/inv.codegen.lua", "scripts/enum/action.lua", "scripts/commands/additem.lua",
                   "modules/era/lua/globals/other.lua", "modules/phoenix/lua/Quests/a.lua",
                   "modules/phoenix/lua/quests/assault_limits.lua"}
        moved = up.remove_stale(self.server, log=lambda *_: None, release_names=release)
        self.assertEqual(moved, ["modules/phoenix/lua/Quests/gone.lua"])

    def test_wrongly_removed_files_come_back_once(self):
        rel = up.WRONGLY_REMOVED[0]
        live = os.path.join(self.server, *rel.split("/"))
        make(self.server, "backups/removed-files/" + rel, "limits")
        self.assertEqual(up.put_back_wrongly_removed(self.server, log=lambda *_: None), [rel])
        with open(live, encoding="utf-8") as f:
            self.assertEqual(f.read(), "limits")
        # a later release drops it: it stays away
        os.makedirs(os.path.join(self.server, "backups", "removed-files", *rel.split("/")[:-1]), exist_ok=True)
        os.replace(live, os.path.join(self.server, "backups", "removed-files", *rel.split("/")))
        self.assertEqual(up.put_back_wrongly_removed(self.server, log=lambda *_: None), [])
        self.assertFalse(os.path.exists(live))

    def test_nothing_to_put_back(self):
        self.assertEqual(up.put_back_wrongly_removed(self.server, log=lambda *_: None), [])

    def test_archive_names(self):
        path = os.path.join(self.server, "r.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xi-server/scripts/enum/inv.codegen.lua", "x")
            z.writestr("xi-server/sql/a.sql", "x")
        self.assertEqual(up._archive_names(path), {"scripts/enum/inv.codegen.lua", "sql/a.sql"})

    def test_not_a_server_folder(self):
        self.assertEqual(up.remove_stale(os.path.join(self.server, "nope"), log=lambda *_: None), [])
        self.assertEqual(up.remove_stale("", log=lambda *_: None), [])


if __name__ == "__main__":
    unittest.main()
