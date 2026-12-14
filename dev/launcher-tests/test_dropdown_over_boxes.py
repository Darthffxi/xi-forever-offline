"""OPTIONS > Display (crystal look): an open dropdown list must not sit behind the typing boxes under it
(2026-12-14, lilibun: the Window list opened behind Screen resolution's two boxes).

    python dev/launcher-tests/test_dropdown_over_boxes.py
Needs tkinter and a screen (on Linux: xvfb-run -a python3 ...); without them it is skipped."""
import os
import sys
import time
import unittest

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)

try:
    import tkinter as tk
    import tkinter.font as tkfont
    ROOT = tk.Tk()
    ROOT.withdraw()
except Exception:                       # no tkinter or no screen
    ROOT = None

if ROOT is not None:
    import launcher_crystal_options as CO   # noqa: E402


class Pal:
    PANEL2, BG, GLOW, FG, PANEL, DIM, font = "#223344", "#101820", "#88ccff", "#ffffff", "#203040", "#808080", "TkDefaultFont"


@unittest.skipIf(ROOT is None, "needs tkinter and a screen")
class DropdownOverBoxes(unittest.TestCase):
    def setUp(self):
        page = type("Page", (), {name: getattr(CO.CrystalOptionsPage, name)
                                 for name in ("open_menu", "close_menu", "choose", "show_hidden", "click_anywhere")})()
        page.sheet = tk.Canvas(ROOT, width=800, height=600)
        page.pal = Pal()
        font = tkfont.Font(root=ROOT, size=9)
        page.f = {9: font, 10: font}
        page.L = {"sheet_w": 800, "sheet_h": 600}
        page.images = []
        page.photo = lambda key, make, master=None: page.images.append(tk.PhotoImage(master=master, width=4, height=4)) or page.images[-1]
        page.clock = time.monotonic
        page.menu, page.dirty = None, False
        page.picked = []
        page.act = lambda action: action()
        self.page, s = page, page.sheet
        # the Display rows: the Window pill at y 100, then Screen resolution's two boxes and Menu resolution's two boxes
        self.boxes = []
        for mid in (140, 180):
            for x in (500, 594):
                self.boxes.append(s.create_window(x, mid, window=tk.Entry(s), anchor="w", width=70, height=24, tags=("content",)))
        self.far = s.create_window(20, 400, window=tk.Entry(s), anchor="w", width=70, height=24, tags=("content",))

    def tearDown(self):
        self.page.sheet.destroy()

    def state(self, item):
        return self.page.sheet.itemcget(item, "state")

    def open(self):
        self.page.open_menu(480, 116, 200, "Fullscreen", ["Fullscreen", "Windowed", "Borderless window"], self.page.picked.append)

    def test_boxes_under_the_list_are_hidden_while_it_is_open(self):
        self.open()
        self.assertTrue(self.page.sheet.find_withtag("menu"))
        self.assertEqual([self.state(b) for b in self.boxes[:2]], ["hidden", "hidden"])
        self.assertNotEqual(self.state(self.far), "hidden")

    def test_closing_brings_them_back(self):
        self.open()
        self.page.close_menu(redraw=False)
        self.assertFalse(self.page.sheet.find_withtag("menu"))
        self.assertTrue(all(self.state(b) != "hidden" for b in self.boxes + [self.far]))

    def test_choosing_brings_them_back(self):
        self.open()
        self.page.choose(self.page.picked.append, "Windowed")
        self.assertEqual(self.page.picked, ["Windowed"])
        self.assertTrue(all(self.state(b) != "hidden" for b in self.boxes))

    def test_a_second_list_starts_from_a_clean_page(self):
        self.open()
        self.open()
        self.page.close_menu(redraw=False)
        self.assertTrue(all(self.state(b) != "hidden" for b in self.boxes))

    def test_a_box_hidden_by_someone_else_stays_hidden(self):
        self.page.sheet.itemconfigure(self.boxes[0], state="hidden")
        self.open()
        self.page.close_menu(redraw=False)
        self.assertEqual(self.state(self.boxes[0]), "hidden")


if __name__ == "__main__":
    unittest.main()
