"""(2026-12-10, Dexee's controller thread) Ashita's Sandbox on Windows: only the setup's own game download gets it (or a
game that gave up once); the "copy of my FFXI" install, which v0.4.20 switched on by mistake, gets it taken back at PLAY.
A Sandbox the player set up himself (no block of ours) is never touched."""
import os
import sys
import tempfile
import unittest

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)
import launcher_core as core  # noqa: E402
import launcher_game as lg  # noqa: E402

BOOT = "[ashita.boot]\nfile = .\\bootloader\\pol.exe\n\n[ashita.polplugins]\nsandbox = 0\npivot = 1\n\n[ffxi.registry]\npadmode000 = 1,0,1,0,1,1\n"


class WindowsSandbox(unittest.TestCase):
    def setUp(self):
        self.kit = tempfile.mkdtemp()
        self.boot = os.path.join(self.kit, "boot.ini")
        with open(self.boot, "w", encoding="utf-8") as handle:
            handle.write(BOOT)
        self.copy = {"ffxi_client_dir": os.path.join(self.kit, "Game", "SquareEnix", "FINAL FANTASY XI"), "game_copy": True}
        self.own = dict(self.copy, game_copy=False, game_own_install=True)

    def read(self):
        with open(self.boot, encoding="utf-8") as handle:
            return handle.read()

    def test_who_wants_it(self):
        self.assertFalse(lg.windows_sandbox_wanted(self.kit, self.copy))          # the copy in <kit>\Game: no
        self.assertTrue(lg.windows_sandbox_wanted(self.kit, self.own))            # our own download: yes
        self.assertTrue(lg.windows_sandbox_wanted(self.kit, dict(self.copy, windows_sandbox=True)))   # gave up once: yes
        self.assertFalse(lg.windows_sandbox_wanted(self.kit, {"ffxi_client_dir": r"C:\Program Files (x86)\PlayOnline\SquareEnix\FINAL FANTASY XI"}))

    def test_undo_ours(self):
        lg.set_windows_sandbox(self.boot, self.copy)                              # what v0.4.20 did
        self.assertTrue(core.polplugin_on(self.boot, "sandbox"))
        self.assertTrue(lg.undo_windows_sandbox(self.boot))
        self.assertFalse(core.polplugin_on(self.boot, "sandbox"))
        text = self.read()
        self.assertNotIn(lg.WIN_SANDBOX_BEGIN, text)
        self.assertNotIn("[sandbox.paths]", text)
        self.assertIn("pivot = 1", text)
        self.assertIn("padmode000 = 1,0,1,0,1,1", text)                          # the launcher's controller page kept
        self.assertFalse(lg.undo_windows_sandbox(self.boot))                      # nothing more to take back

    def test_players_own_left_alone(self):
        with open(self.boot, "w", encoding="utf-8") as handle:
            handle.write(BOOT.replace("sandbox = 0", "sandbox = 1") + "\n[sandbox.paths]\nffxi = D:\\Games\\FFXI\n")
        self.assertFalse(lg.undo_windows_sandbox(self.boot))
        self.assertTrue(core.polplugin_on(self.boot, "sandbox"))
        self.assertIn("ffxi = D:\\Games\\FFXI", self.read())


if __name__ == "__main__":
    unittest.main()
