"""(2026-12-15) SYSTEM in the crystal menu, like WORLD, RULES, OPTIONS and SQUADS.

One page with a category for each SYSTEM page: Game & updates (Settings), Patch notes, Characters, Era (where it exists),
Logs and About. The usual pages are still made, never shown, and do all the work: their labels, buttons, boxes, lists and
switches are read in order and each crystal control works the real one (launcher_crystal_options.real_widgets). Patch
notes are drawn from PATCH-NOTES.md itself (the usual page makes some 1,900 labels from it): the latest three updates,
and all of them on request. Logs and the other pages are read again when they change (the page looks every 1.5 s).

install() (from launcher_crystal.install) adds the System page, points the SYSTEM button at it (no row of page names) and
sends app.go("Settings") and the like to the matching category."""
import os
import re
import tkinter as tk
from tkinter import ttk

import launcher_crystal as cr
import launcher_crystal_options as co
import launcher_pages as pages
import launcher_widgets as w

CATS = [   # (key, name, a few words, the usual page it comes from)
    ("settings", "Game & updates", "Your game folder, the game file check, setup again, and updates.", "Settings"),
    ("notes", "Patch notes", "What changed in each update.", "Patch notes"),
    ("characters", "Characters", "Back up a character, put one back, carry one to your other PC, character pages.", "Characters"),
    ("era", "Era", "The era's own files and choices.", "Era"),
    ("logs", "Logs", "What the launcher and your world are doing right now.", "Logs"),
    ("about", "About", "This install, its versions, and the credits.", "About"),
]
SYSTEM_PAGES = tuple(c[3] for c in CATS)
NOTES_SHOWN = 3
INPUTS = co.BUTTONS + co.CHECKS + co.RADIOS + (ttk.Combobox, tk.Entry, ttk.Entry, w.Switch)


class CrystalSystemPage(co.CrystalOptionsPage):
    TITLE = "System"

    def __init__(self, parent, app):
        self.all_notes = False
        super().__init__(parent, app)

    def watch_options(self):                       # (the OPTIONS page's own settings: nothing to hear here)
        pass

    # ----- the categories -----
    def make_categories(self):
        real = self.real_pages()
        return [(name, blurb, ["@" + key]) for key, name, blurb, page in CATS if page in real]

    def page_of(self, key):
        return self.real_pages().get(dict((k, p) for k, _n, _b, p in CATS).get(key, ""))

    def special_count(self, part):
        key = part[1:]
        if key == "notes":
            return len(self.notes_versions())
        page = self.page_of(key)
        return sum(1 for x in co.descendants(page) if isinstance(x, INPUTS)) if page is not None else 0

    def show_page(self, page):
        """Opens the category of a usual page name (app.go("Logs") and the like)."""
        keys = [k for k, _n, _b, p in CATS if p == page]
        for index, (_name, _blurb, parts) in enumerate(self.categories):
            if parts[0][1:] in keys:
                if self.size[0]:
                    self.pick(index)
                else:
                    self.cat = index
                return

    def special_part(self, part, width):
        key = part[1:]
        if key == "notes":
            self.part_notes(width)
            return
        page = self.page_of(key)
        if page is not None:
            self.real_widgets(page, width, skip=self.page_title(page))

    @staticmethod
    def page_title(page):
        """The usual page's own title and the line under it (the category's name and words say the same)."""
        labels = [x for x in co.descendants(page) if co.is_label(x) and co.label_words(x)][:2]
        if labels and any(size in str(labels[0].cget("font")) for size in (" 18", " 20", " 22", " 24")):
            return labels
        return []

    # ----- redrawn when the page underneath changes (the logs, a backup finished, an update found) -----
    def signature(self, part):
        if part == "@notes":
            return ""
        page = self.page_of(part[1:])
        words = []
        try:
            for x in co.descendants(page) if page is not None else []:
                if co.is_label(x) or isinstance(x, co.BUTTONS):
                    words.append(co.label_words(x) + str(x.cget("fg")))
                elif isinstance(x, tk.Text):
                    words.append(co.text_box_words(x))
                elif isinstance(x, co.CHECKS):
                    words.append(str(co.checked(x)) + str(co.enabled(x)))
                elif isinstance(x, w.Switch):
                    words.append(str(x.variable.get()) + str(x.enabled))
                elif isinstance(x, ttk.Combobox):
                    words.append(x.get() + repr(x.cget("values")))
        except tk.TclError:
            pass
        return "\n".join(words)

    # ----- patch notes, from PATCH-NOTES.md -----
    def notes_versions(self):
        """[(title, [lines])] newest first: one entry per "## " heading of PATCH-NOTES.md."""
        try:
            with open(os.path.join(pages.G.HERE, "PATCH-NOTES.md"), encoding="utf-8-sig") as f:
                text = f.read()
        except OSError:
            return []
        out = []
        for line in text.splitlines():
            if line.startswith("## "):
                out.append((line[3:].strip(), []))
            elif out:
                out[-1][1].append(line.rstrip())
        return out

    def part_notes(self, width):
        page = self.page_of("notes")
        links = [b for b in co.descendants(page) if isinstance(b, co.BUTTONS)] if page is not None else []
        if links:
            self.r_buttons("Every release", [(co.text_of(b), lambda b=b: b.invoke(), co.enabled(b)) for b in links], "")
        versions = self.notes_versions()
        if not versions:
            self.note("PATCH-NOTES.md could not be read.", width)
            return
        shown = versions if self.all_notes else versions[:NOTES_SHOWN]
        for title, lines in shown:
            self.heading(title, width)
            for line in lines:
                words = line.strip()
                if not words:
                    continue
                if words.startswith("### "):
                    self.y += 4
                    self.sheet.create_text(12, self.y + 4, text=words[4:].upper(), anchor="nw", fill=self.pal.GLOW,
                                           font=(self.pal.font, 8, "bold"), tags="content")
                    self.y += 20
                elif words[0] in "•-*":
                    self.note("•  " + words.lstrip("•-* ").strip(), width, colour=self.pal.FG)
                else:
                    self.note(re.sub(r"[*_`]", "", words), width)
        rest = len(versions) - NOTES_SHOWN
        if rest > 0:
            self.r_buttons("Show fewer updates" if self.all_notes else f"{rest} older updates",
                           [("Show fewer" if self.all_notes else "Show all", self.flip_notes, True)], "")

    def flip_notes(self):
        self.all_notes = not self.all_notes
        self.redraw_sheet()


# ---------------------------------------------------------------- putting it in place
def install():
    if getattr(pages, "_crystal_system", False):
        return
    pages._crystal_system = True
    pages.NAV_BUTTONS = tuple((image, title, ("System",) + tuple(names)) if title == "SYSTEM" else (image, title, names)
                              for image, title, names in pages.NAV_BUTTONS)
    usual_subnav = pages.show_subnav

    def show_subnav(app, group, index):
        if group is not None and group["title"] == "SYSTEM":      # the categories are on the page itself
            for child in app.subnav.winfo_children():
                child.destroy()
            app.subnav.pack_forget()
            return
        usual_subnav(app, group, index)

    pages.show_subnav = show_subnav
    usual_build = pages.build

    def build(app, tabs):
        usual_build(app, tabs)
        app.system_page = None
        try:
            page = CrystalSystemPage(tabs, app)
            tabs.add(page, text="  System  ")
            app.system_page = page
        except Exception:
            import traceback
            traceback.print_exc()

    pages.build = build


def redirect(app, name):
    """app.go("Settings") and the like: the System page, on that category."""
    page = getattr(app, "system_page", None)
    if page is not None and name in SYSTEM_PAGES:
        page.show_page(name)
        return "System"
    return name
