"""(2026-12-12) SQUADS in the crystal menu, like WORLD, RULES and OPTIONS.

The mates are the categories on the left (their face, name and jobs); under them the character and the squad's own
buttons (New, Delete, Back up squad, Restore, Recruits' merits). The sheet shows the chosen mate: a portrait, the name and
jobs, and the seven tabs of the Squad page (Look & jobs, Job levels, Gear, Automaton, Behavior, Greetings, Personality).

The usual Squad page (launcher_gui.SquadTab) is still made, never shown, and does all the work: every button here calls
its own method, every box and list here sets its own widget first (the name, the race and face boxes, the job boxes, the
greeting and personality text, the automaton's boxes). Its methods end by filling its widgets again (on_select, say,
show_greetings, _pers_fill); this page listens to those and redraws from them, so it always shows what the database
holds. Greetings and personality are typed in boxes of this page, copied into the Squad page's boxes before a save.

install() (from launcher_crystal.install) adds the page, points the SQUADS button at it and sends app.go("Squad") here."""
import os
import tkinter as tk

import launcher_crystal as cr
import launcher_crystal_options as co
import launcher_pages as pages
import launcher_squad as sq
import launcher_widgets as w

try:
    from PIL import Image, ImageTk
except ImportError:                     # pragma: no cover (the kit always has Pillow)
    Image = ImageTk = None

TABS = ("Look & jobs", "Job levels", "Gear", "Automaton", "Behavior", "Greetings", "Personality")
PERS_ROWS = (("personality", "Personality", 2), ("voice", "Voice", 1), ("quirk", "Quirk", 1), ("goal", "Goal", 1),
             ("fear", "Fear", 1), ("backstory", "Backstory", 5), ("hooks", "Story hooks", 2), ("chat_examples", "How they sound", 3))
FACE_FILES = {1: "Hm", 2: "Hf", 3: "Em", 4: "Ef", 5: "Tm", 6: "Tf", 7: "M", 8: "G"}


def text_of(widget):
    try:
        return str(widget.cget("text"))
    except (tk.TclError, AttributeError):
        return ""


def state_of(widget):
    try:
        return str(widget.cget("state")) != "disabled"
    except (tk.TclError, AttributeError):
        return False


class CrystalSquadPage(co.CrystalOptionsPage):
    TITLE = "Squads"
    CATS_FOOT = 170                     # (2026-12-13) room under the mates for the character and the squad's buttons

    def __init__(self, parent, app):
        self.squad = app.squad_tab
        self.view, self.slot, self.known, self.texts, self.text_mate = 0, None, None, {}, None
        self.picked_at, self.sync_job, self.talk = 0.0, None, tk.DoubleVar(app, value=1.0)
        self.levels = {}
        super().__init__(parent, app)
        self.hook_squad()

    # ----- the mates are the categories -----
    def make_categories(self):
        tab = getattr(self, "squad", None)
        mates = list(getattr(tab, "mates", []) or []) if tab is not None else []
        if not mates:
            return [("No squad mates", "Press New under the list to make one.", ["@empty"])]
        return [(m["name"], self.job_words(m), [f"@mate:{i}"]) for i, m in enumerate(mates)]

    def special_count(self, part):
        if part.startswith("@mate:"):
            try:
                return self.squad.mates[int(part[6:])]["slot"]
            except (IndexError, AttributeError, KeyError, ValueError):
                return 0
        return 0

    @staticmethod
    def job_words(m):
        main, sub, sub_level = sq.effective_levels(m)
        words = f"{sq.JOBS[m['mjob'] - 1]} {main}"
        return words + (f" / {sq.JOBS[sub - 1]} {sub_level}" if sub else "")

    def special_part(self, part, width):
        if part == "@empty":
            self.note("No squad mates yet. Press New (under the list on the left) to make one." if self.squad is not None
                      else "The Squad page needs the database.", colour=self.pal.FG)
            self.status_line()
            return
        self.mate_part(width)

    # ----- the Squad page's own work: listen and redraw -----
    def hook_squad(self):
        tab = self.squad
        if tab is None:
            return
        for name in ("on_select", "say", "load_squad", "refresh_gear", "show_cipher", "show_face_picture"):
            usual = getattr(tab, name, None)
            if callable(usual):
                setattr(tab, name, self.wrapped(usual))
        for name, pull in (("show_greetings", self.pull_greetings), ("_pers_fill", self.pull_personality)):
            usual = getattr(tab, name, None)
            if callable(usual):
                def both(*a, _usual=usual, _pull=pull, **k):
                    result = _usual(*a, **k)
                    try:
                        _pull()
                    except Exception:
                        pass
                    return result
                setattr(tab, name, both)
        self.after(400, self.sync)

    def wrapped(self, usual):
        def run(*a, **k):
            result = usual(*a, **k)
            self.soon()
            return result
        return run

    def soon(self):
        try:
            if self.sync_job is None and self.winfo_exists():
                self.sync_job = self.after(80, self.sync)
        except tk.TclError:
            pass

    def sync(self):
        """The Squad page changed: the mates list again when it changed, then the chosen mate's sheet."""
        self.sync_job = None
        tab = self.squad
        if tab is None:
            return
        try:
            known = [(m["id"], m["name"], self.job_words(m), m["slot"]) for m in tab.mates]
            sel = tab.listbox.curselection()
            index = sel[0] if sel else 0
        except (tk.TclError, AttributeError, KeyError, IndexError):
            return
        if known != self.known:
            self.known = known
            self.categories = self.make_categories()
            self.cat = min(index, len(self.categories) - 1)
            if self.size[0]:
                self.size = (0, 0)
                self.layout()
            return
        if index != self.cat and index < len(self.categories):
            self.cat = index
            if not self.cat_shown(index):
                self.cats_scroll(index - self.cat_room // 2)
            self.glide = {"from": self.hl_y, "to": self.cat_y(index), "born": self.clock()}
            self.mark_cats()
        if self.clock() - self.picked_at > 0.35:
            self.redraw_quietly()

    def pick(self, index):
        tab = self.squad
        if index == self.cat or tab is None:
            return
        self.push_texts()
        self.slot = None
        try:
            tab.listbox.selection_clear(0, "end")
            tab.listbox.selection_set(index)
            tab.on_select()
        except Exception as problem:            # (a database error shows as on the Squad page)
            try:
                tab.say(f"Error: {problem}")
            except Exception:
                pass
        self.picked_at = self.clock()
        super().pick(index)

    def act(self, action):
        self.push_texts()
        super().act(action)

    # ----- under the mates: the character and the squad's buttons -----
    def draw_frame(self):
        super().draw_frame()
        cv, pal, L, tab = self.cv, self.pal, self.L, self.squad
        if tab is None:
            return
        y = L["cats_y"] + min(len(self.categories), self.cat_room) * (self.slab_h + self.SLAB_GAP) + 18
        x, right = L["cats_x"], L["cats_x"] + L["cats_w"]
        who = tab.char_var.get() or "(no character)"
        cv.create_text(x + 2, y, text="CHARACTER", anchor="w", fill=pal.DIM, font=(pal.font, 8, "bold"), tags="chrome")
        cv.create_text(x + 2, y + 18, text=who.split(" (#")[0], anchor="w", fill=pal.FG, font=(pal.font, 11), tags="chrome")
        if len(getattr(tab, "chars", []) or []) > 1:
            self.cv_button(right, y + 18, "Next", self.next_character)
        # (2026-12-15) the squad's buttons: a neat grid of 3 x 2, every button the same size, each with its small sign
        cells = [("+", "New", "New mate", tab.new_mate, "gold"), ("✕", "Delete", "Delete the picked mate", tab.delete_mate, "warn"),
                 ("↻", "Refresh", "Refresh the characters and the squad", tab.load_characters, ""),
                 ("⬇", "Back up", "Back up squad", tab.backup_squad, ""), ("⬆", "Restore", "Restore a backup", tab.restore_squad, "")]
        if callable(getattr(tab, "recruit_merits", None)) and getattr(pages.G, "recmeritsgui", None) is not None:
            cells.append(("★", "Merits", "Recruits' merits", tab.recruit_merits, ""))
        gap = 6
        cw = (L["cats_w"] - 2 * gap) // 3
        for i, (sign, text, tip, command, kind) in enumerate(cells):
            self.grid_button(x + (i % 3) * (cw + gap), y + 42 + (i // 3) * (32 + gap), cw, sign, text, tip,
                             lambda c=command: self.act(c), kind)

    def grid_button(self, left, top, width, sign, text, tip, command, kind=""):
        """One button of the grid under the mates: a sign and a word, centred."""
        cv, pal = self.cv, self.pal
        tint = cr.mix(pal.PANEL, pal.GOLD, 0.55) if kind == "gold" else cr.mix(pal.PANEL, pal.GLOW, 0.32)
        art = self.photo(("gridbtn", width, kind), lambda: cr.glass((width, 32), tint, 240, 200, edge=pal.GOLD if kind == "gold" else pal.GLOW,
                                                                    edge_alpha=110 if kind == "gold" else 90, chamfer=7))
        tag = f"cvb:{text}"
        cv.create_image(left, top, image=art, anchor="nw", tags=("chrome", tag))
        word_w = self.f_bold.measure(text)
        sign_font = ("Segoe UI Symbol", 10)
        sx = left + (width - word_w - 18) // 2
        cv.create_text(sx + 6, top + 16, text=sign, fill="#e88a7a" if kind == "warn" else (pal.GOLD if kind == "gold" else pal.GLOW),
                       font=sign_font, tags=("chrome", tag))
        cv.create_text(sx + 18, top + 16, text=text, anchor="w", fill=pal.FG, font=self.f_bold, tags=("chrome", tag))
        cv.tag_bind(tag, "<Button-1>", lambda e: command())
        cv.tag_bind(tag, "<Enter>", lambda e: (cv.configure(cursor="hand2"), self.say(tip)))
        cv.tag_bind(tag, "<Leave>", lambda e: cv.configure(cursor=""))

    def cv_button(self, edge, mid, text, command, anchor="e"):
        """A button on the left side (under the mates); returns its other edge."""
        cv, pal = self.cv, self.pal
        bw = self.f_bold.measure(text) + 26
        art = self.photo(("cvbtn", bw), lambda: cr.glass((bw, 26), cr.mix(pal.PANEL, pal.GLOW, 0.32), 240, 200, edge=pal.GLOW,
                                                          edge_alpha=90, chamfer=7))
        x = edge - bw if anchor == "e" else edge
        tag = f"cvb:{text}"
        cv.create_image(x, mid - 13, image=art, anchor="nw", tags=("chrome", tag))
        cv.create_text(x + bw // 2, mid, text=text, fill=pal.FG, font=self.f_bold, tags=("chrome", tag))
        cv.tag_bind(tag, "<Button-1>", lambda e: command())
        cv.tag_bind(tag, "<Enter>", lambda e: (cv.configure(cursor="hand2"), self.say(text)))
        cv.tag_bind(tag, "<Leave>", lambda e: cv.configure(cursor=""))
        return x if anchor == "e" else x + bw

    def next_character(self):
        tab = self.squad
        try:
            i = (tab.char_box.current() + 1) % len(tab.chars)
            tab.char_box.current(i)
            self.act(tab.load_squad)
        except (tk.TclError, ZeroDivisionError, AttributeError):
            pass

    # ----- the chosen mate -----
    def portrait(self, size):
        tab = self.squad
        try:
            race, face = tab.race_box.current() + 1, max(0, tab.face_box.current())
        except (tk.TclError, AttributeError):
            return None
        key = ("face", race, face, size)
        if key not in self.photos and Image is not None:
            path = os.path.join(pages.G.ASSETS, "faces", f"{FACE_FILES.get(race, 'Hm')}{face // 2 + 1}{'ab'[face % 2]}.jpg")
            try:
                pic = Image.open(path).convert("RGBA").resize(size, Image.LANCZOS)
                frame = cr.glass(size, self.pal.GLOW, 0, 0, edge=self.pal.GLOW, edge_alpha=150, chamfer=10)
                pic.alpha_composite(frame)
                self.photos[key] = ImageTk.PhotoImage(pic, master=self.sheet)
            except Exception:
                self.photos[key] = None
        return self.photos.get(key)

    def status_line(self):
        words = text_of(getattr(self.squad, "msg", None))
        if words:
            self.note(words, colour=self.pal.GLOW)

    def mate_part(self, width):
        s, pal, tab = self.sheet, self.pal, self.squad
        m = tab.mate
        if m is None:
            self.note("Loading the squad...")
            return
        # the portrait, the name and the jobs (the base page drew the name and jobs as the title: take them away)
        s.delete("content")
        self.y = 0
        photo = self.portrait((96, 90))
        if photo is not None:
            s.create_image(0, 4, image=photo, anchor="nw", tags="content")
        x = 112
        s.create_text(x, 6, text=m["name"], anchor="nw", fill=pal.FG, font=(pal.font, 22), tags="content")
        race = tab.race_box.get() or sq.RACES[(m["race"] or 1) - 1]
        s.create_text(x, 44, text=f"{race}  ·  face {tab.face_box.get()}  ·  slot {m['slot']}", anchor="nw", fill=pal.DIM,
                      font=self.f[9], tags="content")
        s.create_text(x, 64, text=text_of(tab.summary).replace("  /  ", " / ") or self.job_words(m), anchor="nw", fill=pal.FG,
                      font=(pal.font, 11, "bold"), width=width - x, tags="content")
        self.y = 100
        self.status_line()
        self.tab_strip(width)
        getattr(self, ("pane_look", "pane_levels", "pane_gear", "pane_automaton", "pane_behavior", "pane_greetings",
                       "pane_personality")[self.view])(width)

    def tab_strip(self, width):
        s, pal = self.sheet, self.pal
        y = self.y + 8
        x = 4
        pup = self.has_automaton()
        for i, name in enumerate(TABS):
            on = i == self.view
            colour = pal.FG if on else (pal.DIM if (i != 3 or pup) else cr.mix(pal.DIM, pal.BG, 0.45))
            tw = self.f_bold.measure(name.upper())
            if x > 4 and x + tw + 28 > width:     # (2026-12-15) a narrow window or large text: the tabs go on two lines
                x, y = 4, y + 34
            tag = f"tab:{i}"
            s.create_text(x + 8, y + 12, text=name.upper(), anchor="w", fill=colour, font=self.f_bold, tags=("content", tag))
            s.create_rectangle(x, y, x + tw + 16, y + 26, outline="", fill="", tags=("content", tag))
            if on:
                line = s.create_image(x - 12, y + 28, anchor="w", tags="content")
                self.anim.append({"kind": "line", "canvas": s, "item": line, "w": tw + 40, "h": 12, "born": self.clock(), "x": x - 12})
            s.tag_bind(tag, "<Button-1>", lambda e, i=i: self.show_view(i))
            s.tag_bind(tag, "<Enter>", lambda e, n=name: (s.configure(cursor="hand2"), self.say(n)))
            s.tag_bind(tag, "<Leave>", lambda e: s.configure(cursor=""))
            x += tw + 26
        s.create_line(0, y + 30, width, y + 30, fill=cr.mix(pal.BG, pal.GLOW, 0.3), tags="content")
        self.y = y + 34

    def show_view(self, index):
        if index != self.view:
            self.push_texts()
            self.view = index
            self.redraw_sheet()

    def has_automaton(self):
        m = self.squad.mate
        return m is not None and 18 in (m["mjob"], m["sjob"])

    # ----- Look & jobs -----
    def combo_row(self, label, box, tip, buttons=(), after=None):
        """A dropdown that sets one of the Squad page's boxes (it keeps working them, as a pick there would)."""
        values = list(box.cget("values") or ())
        on = state_of(box)

        def pick(value):
            box.set(value)
            if after is not None:
                after()

        self.r_dropdown(label, box.get, values, pick, tip, buttons, on)

    def pane_look(self, width):
        tab = self.squad
        bw = self.f_bold.measure("Rename") + 30
        y, mid, tag, right = self.row("Name", "3 to 15 letters. Rename keeps the greetings and the personality.", 180 + 8 + bw)
        self.button(right, mid, "Rename", lambda: self.act(tab.apply_name), True, tag)
        self.box(right - bw - 8 - 180, mid, tab.name_var, 180, True, None, tag)
        note = text_of(tab.look_note)
        if note:
            self.note(note, colour=self.pal.GOLD)
        self.combo_row("Race", tab.race_box, "The picture above shows the look.", after=tab.show_face_picture)
        self.combo_row("Face", tab.face_box, "Sixteen faces per race.",
                       [("See all faces", tab.show_faces, state_of(tab.faces_button)),
                        ("Apply look", tab.apply_look, state_of(tab.look_button))], after=tab.show_face_picture)
        if getattr(tab, "cipher_looks", None) and getattr(tab, "cipher_box", None) is not None:
            more = getattr(tab, "cipher_more", None)
            buttons = [("Apply", tab.apply_cipher, True)]
            if more is not None and text_of(more):
                buttons.append((text_of(more), tab.show_cipher_locked, state_of(more)))
            self.combo_row("Cipher look", tab.cipher_box, "A story character's look, of the mate's own race and gender.", buttons)
        self.combo_row("Main job", tab.mjob_box, "Only the jobs this character has unlocked.")
        self.combo_row("Sub job", tab.sjob_box, "", [("Apply jobs", tab.apply_jobs, True)])
        self.note("Sub jobs unlock at main level 18. The sub level is half the main level, but never higher than the sub "
                  "job's own level. Changes apply next time you call the mate in game.")

    # ----- Job levels -----
    def pane_levels(self, width):
        s, pal, tab = self.sheet, self.pal, self.squad
        cols, gap, h = 3, 8, 40
        cw = (width - gap * (cols - 1)) // cols
        m = tab.mate
        y0 = self.y + 6
        for i, job in enumerate(sq.JOBS, start=1):
            x, y = ((i - 1) % cols) * (cw + gap), y0 + ((i - 1) // cols) * (h + 4)
            try:
                level = int(tab.level_vars[i].get())
            except (tk.TclError, ValueError, KeyError):
                level = 1
            exp = text_of(tab.level_vars.get(("exp", i)))
            locked = exp == "locked"
            main, sub = i == m["mjob"], i == m["sjob"]
            art = self.photo(("lv", cw, main), lambda main=main: cr.glass((cw, h), cr.mix(pal.PANEL, pal.GLOW, 0.18) if main else pal.PANEL,
                                                                       210, 130, edge=pal.GLOW if main else pal.FG,
                                                                       edge_alpha=150 if main else 16), master=s)
            tag = f"lv:{i}"
            s.create_image(x, y, image=art, anchor="nw", tags=("content", tag))
            colour = cr.mix(pal.FG, pal.BG, 0.55) if locked else pal.FG
            s.create_text(x + 12, y + h // 2, text=job, anchor="w", fill=colour, font=self.f_bold, tags=("content", tag))
            bar_x, bar_w = x + 52, cw - 52 - 44
            s.create_rectangle(bar_x, y + h // 2 - 3, bar_x + bar_w, y + h // 2 + 3, fill=cr.mix(pal.BG, pal.LINE, 0.8), outline="",
                               tags=("content", tag))
            if not locked:
                fill = max(2, int(bar_w * level / max(1, sq.MAX_LEVEL)))
                s.create_rectangle(bar_x, y + h // 2 - 3, bar_x + fill, y + h // 2 + 3, fill=pal.GLOW, outline="", tags=("content", tag))
            if self.player or locked:
                s.create_text(x + cw - 12, y + h // 2, text="-" if locked else str(level), anchor="e", fill=colour,
                              font=(pal.font, 11, "bold"), tags=("content", tag))
            else:
                self.box(x + cw - 40, y + h // 2, tab.level_vars[i], 32, True, None, tag)
            if main or sub:
                s.create_text(x + cw - 6, y + 7, text="MAIN" if main else "SUB", anchor="e", fill=pal.GLOW, font=(pal.font, 6, "bold"),
                              tags=("content", tag))
            words = f"{job}: level {level}" + (f", {exp}" if exp and not locked else "") + (" (locked: not unlocked by this character)" if locked else "")
            s.tag_bind(tag, "<Enter>", lambda e, t=words: self.say(t))
        self.y = y0 + ((len(sq.JOBS) + cols - 1) // cols) * (h + 4) + 4
        if not self.player:
            self.r_buttons("Levels typed above", [("Save levels", tab.apply_levels, True)], "")
        self.note("Squad mates start at level 1 and level up by fighting with you, one job at a time." if self.player else
                  "Each job levels on its own in game.")

    # ----- Gear -----
    def icon(self, item_id, size=32):
        key = ("icon", item_id, size)
        if key not in self.photos:
            self.photos[key] = None
            path = os.path.join(pages.G.ASSETS, "item-icons", f"{item_id}.png")
            if item_id and Image is not None and os.path.exists(path):
                try:
                    self.photos[key] = ImageTk.PhotoImage(Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS), master=self.sheet)
                except Exception:
                    pass
        return self.photos[key]

    def pane_gear(self, width):
        s, pal, tab = self.sheet, self.pal, self.squad
        self.note(text_of(tab.gear_title) + ". Gear is saved per job. Items must fit the slot, the job and the mate's level.")
        cell, gap = 50, 6
        y0, x0 = self.y + 6, 0
        grid_w = 4 * cell + 3 * gap + 20
        back = self.photo(("gearback", grid_w), lambda: cr.glass((grid_w, grid_w), pal.PANEL2, 215, 150, edge=pal.GLOW, edge_alpha=70, chamfer=10), master=s)
        s.create_image(x0, y0, image=back, anchor="nw", tags="content")
        for n, (slot, label) in enumerate(sq.EQUIP_SLOTS):
            x, y = x0 + 10 + (n % 4) * (cell + gap), y0 + 10 + (n // 4) * (cell + gap)
            item = tab.gear_items.get(slot, 0)
            on = slot == self.slot
            art = self.photo(("gslot", cell, on), lambda on=on: cr.glass((cell, cell), cr.mix(pal.BG, pal.GLOW, 0.25) if on else pal.BG, 190, 150,
                                                                       edge=pal.GLOW if on else pal.FG, edge_alpha=220 if on else 40), master=s)
            tag = f"slot:{slot}"
            s.create_image(x, y, image=art, anchor="nw", tags=("content", tag))
            pic = self.icon(item)
            if pic is not None:
                s.create_image(x + cell // 2, y + cell // 2, image=pic, tags=("content", tag))
            else:
                s.create_text(x + cell // 2, y + cell // 2, text=label if not item else "?", fill=pal.OFF, font=(pal.font, 7), tags=("content", tag))
            name = tab.gear_vars[slot].get()
            s.tag_bind(tag, "<Button-1>", lambda e, sl=slot: self.pick_slot(sl))
            s.tag_bind(tag, "<Enter>", lambda e, t=f"{label}: {name if name != '-' else 'nothing'}": (s.configure(cursor="hand2"), self.say(t)))
            s.tag_bind(tag, "<Leave>", lambda e: s.configure(cursor=""))
        # the names beside the grid
        lx, ly = x0 + grid_w + 16, y0
        for n, (slot, label) in enumerate(sq.EQUIP_SLOTS):
            name = tab.gear_vars[slot].get()
            tag = f"gname:{slot}"
            on = slot == self.slot
            s.create_text(lx, ly + n * 15 + 6, text=label, anchor="w", fill=pal.DIM, font=(pal.font, 8), tags=("content", tag))
            s.create_text(lx + 52, ly + n * 15 + 6, text=name, anchor="w", width=width - lx - 56, font=(pal.font, 8, "bold" if on else "normal"),
                          fill=pal.GLOW if on else (pal.FG if name != "-" else pal.OFF), tags=("content", tag))
            s.tag_bind(tag, "<Button-1>", lambda e, sl=slot: self.pick_slot(sl))
        self.y = y0 + max(grid_w, 16 * 15 + 6) + 6
        if self.slot is None:
            self.note("Click a slot to change or clear it.")
            return
        label = dict(sq.EQUIP_SLOTS)[self.slot]
        name = tab.gear_vars[self.slot].get()
        stats = None
        try:
            stats = tab.gear_stats(self.slot)
        except Exception:
            stats = None
        words = "\n".join(stats.splitlines()[1:]) if stats else ""
        self.r_buttons(f"{label}: {name if name != '-' else 'nothing'}",
                       [("Change...", lambda: tab.pick_item(self.slot, label), True),
                        ("Clear", lambda: tab.clear_item(self.slot), name != "-")], words)

    def pick_slot(self, slot):
        self.slot = slot
        self.redraw_sheet()

    # ----- Automaton -----
    def pane_automaton(self, width):
        page = getattr(self.squad, "automaton_page", None)
        if page is None:
            self.note("The Automaton tab is not available on this install.")
            return
        info = text_of(page.info)
        if not self.has_automaton() or not page.body.winfo_manager():
            m = self.squad.mate
            self.note(info or f"The Automaton tab is for a Puppetmaster. {m['name']} is {self.job_words(m)}: pick PUP as main or sub "
                      "job to set up an automaton (frame, head, attachments, maneuvers).", colour=self.pal.FG)
            return
        if info:
            self.note(info)
        self.combo_row("Setup", page.setup_box, "A saved automaton setup.", [("Reset", lambda: page.change("reset"), state_of(page.reset_btn))],
                       after=page.pick_setup)
        self.r_toggle("Automatons on", page.on_var, "", command=page.toggle_on)
        self.combo_row("Frame", page.frame_box, "", after=lambda: page.pick_part("frame"))
        self.combo_row("Head", page.head_box, "", after=lambda: page.pick_part("head"))
        caps = []
        for bar in page.bars:
            try:
                caps.append(" ".join(bar.itemcget(i, "text") for i in bar.find_all() if bar.type(i) == "text"))
            except tk.TclError:
                pass
        if any(caps):
            self.note("Element capacity: used / what the frame and head give.   " + "   ".join(c for c in caps if c))
        self.r_buttons(text_of(page.att_title), [("Add...", page.open_picker, True),
                                                  ("Take all off", lambda: page.change("detach", "all"), state_of(page.clear_btn))], "")
        for i, cell in enumerate(page.cells):
            name = text_of(cell["name"])
            if name and name != "-":
                self.r_buttons(f"{name}   {text_of(cell['cost'])}", [("Off", lambda n=i: page.detach_slot(n), state_of(cell["off"]))], "")
        for i, box in enumerate(page.man_boxes):
            buttons = [("Preset's", lambda: page.change("maneuvers", "preset"), state_of(page.man_btn))] if i == len(page.man_boxes) - 1 else []
            self.combo_row(f"Maneuver {i + 1}", box, "", buttons, after=page.pick_maneuvers)
        note = text_of(page.note)
        if note:
            self.note(note)

    # ----- Behavior -----
    def pane_behavior(self, width):
        self.note(text_of(getattr(self.squad, "beh_title", None)), colour=self.pal.FG)
        self.note(sq.BEHAVIOR_TEXT, colour=self.pal.FG)

    # ----- typed text: greetings and personality, in boxes of this page -----
    def text_box(self, key, height_lines, width):
        s, pal = self.sheet, self.pal
        box = self.texts.get(key)
        if box is None or not box.winfo_exists():
            box = tk.Text(s, wrap="word", undo=True)
            for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                box.bind(wheel, self.wheel)
            self.texts[key] = box
        box.configure(bg=cr.mix(pal.BG, pal.PANEL, 0.35), fg=pal.FG, insertbackground=pal.FG, relief="flat", bd=0, padx=8, pady=6,
                      highlightthickness=1, highlightbackground=cr.mix(pal.BG, pal.FG, 0.22), highlightcolor=pal.GLOW,
                      font=self.f[9], selectbackground=cr.mix(pal.PANEL, pal.GLOW, 0.5))
        h = height_lines * 17 + 14
        s.create_window(12, self.y + 2, window=box, anchor="nw", width=width - 24, height=h, tags="content")
        self.y += h + 6
        return box

    def set_text(self, key, words):
        box = self.texts.get(key)
        if box is None:
            box = tk.Text(self.sheet, wrap="word", undo=True)
            self.texts[key] = box
        box.delete("1.0", "end")
        box.insert("1.0", words)

    def pull_greetings(self):
        for event, real in getattr(self.squad, "greeting_boxes", {}).items():
            self.set_text("greet:" + event, real.get("1.0", "end-1c"))
        self.text_mate = self.squad.mate["id"] if self.squad.mate else None

    def pull_personality(self):
        tab = self.squad
        for key, real in getattr(tab, "pers_fields", {}).items():
            self.set_text("pers:" + key, real.get("1.0", "end-1c"))
        try:
            self.talk.set(float(tab.pers_talk.get()))
        except (tk.TclError, AttributeError, ValueError):
            pass

    def push_texts(self):
        """This page's boxes into the Squad page's own, before anything of it reads or saves them."""
        tab = self.squad
        if tab is None or tab.mate is None:
            return
        try:
            for event, real in getattr(tab, "greeting_boxes", {}).items():
                mine = self.texts.get("greet:" + event)
                if mine is not None:
                    real.delete("1.0", "end")
                    real.insert("1.0", mine.get("1.0", "end-1c"))
            for key, real in getattr(tab, "pers_fields", {}).items():
                mine = self.texts.get("pers:" + key)
                if mine is not None:
                    real.delete("1.0", "end")
                    real.insert("1.0", mine.get("1.0", "end-1c"))
            if getattr(tab, "pers_talk", None) is not None:
                tab.pers_talk.set(round(float(self.talk.get()), 1))
        except (tk.TclError, ValueError):
            pass

    def pane_greetings(self, width):
        tab = self.squad
        if not getattr(tab, "greeting_boxes", None):
            self.note("Greetings are not available on this install.")
            return
        self.note("What this mate says when called, when they level up, when knocked out, and on a weaponskill.", colour=self.pal.FG)
        self.note(sq.GREETING_HELP)
        for event in sq.GREETING_EVENTS:
            self.y += 4
            self.sheet.create_text(14, self.y + 6, text=sq.GREETING_LABELS[event], anchor="w", fill=self.pal.FG, font=self.f[10], tags="content")
            self.y += 16
            self.text_box("greet:" + event, 3, width)
        self.note("The server reads these when it starts, so save here and press PLAY again to hear them.")
        self.r_buttons(" ", [("Save greetings", tab.save_greetings, True), ("Reset to built-in", tab.reset_greetings, True)], "")

    def pane_personality(self, width):
        tab = self.squad
        if not getattr(tab, "pers_fields", None):
            self.note("Personalities are not available on this install.")
            return
        self.note(text_of(tab.pers_title), colour=self.pal.FG)
        self.note("Who this mate is when they talk in party chat (squad chat, part of Living world + AI chat). Write it yourself, "
                  "start from an example, or let the AI write one. Name, race and job come from Look & jobs.")
        self.combo_row("Start from", tab.pers_example, "An example sheet to start from.", [("Use example", tab.use_personality_example, True)])
        for key, label, lines in PERS_ROWS:
            if key not in tab.pers_fields:
                continue
            self.y += 4
            hint = "  (one per line)" if key in ("hooks", "chat_examples") else ""
            self.sheet.create_text(14, self.y + 6, text=label + hint, anchor="w", fill=self.pal.FG, font=self.f[10], tags="content")
            self.y += 16
            self.text_box("pers:" + key, lines, width)
        self.r_slider("Talkativeness", self.talk, 0.2, 3.0, 0.1, False, "", "quiet ... chatty")
        self.r_buttons(" ", [("Save personality", tab.save_personality, True), ("Let the AI write it", tab.ai_personality, True),
                             ("Bring back my version", tab.mine_personality, True)], "")
        note = text_of(tab.pers_note)
        if note:
            self.note(note)

    # ----- the base page's title is the mate's name, drawn by mate_part -----
    def redraw_sheet(self, enter=False):
        tab = self.squad
        if tab is not None and tab.mate is not None and self.text_mate != tab.mate["id"]:
            try:
                self.pull_greetings()
                self.pull_personality()
            except Exception:
                pass
            self.text_mate = tab.mate["id"]
        super().redraw_sheet(enter)


# ---------------------------------------------------------------- putting it in place
def install():
    if getattr(pages, "_crystal_squad", False):
        return
    pages._crystal_squad = True
    pages.NAV_BUTTONS = tuple((image, title, ("Squads",) + tuple(names)) if title == "SQUADS" else (image, title, names)
                              for image, title, names in pages.NAV_BUTTONS)
    usual_subnav = pages.show_subnav

    def show_subnav(app, group, index):
        if group is not None and group["title"] == "SQUADS":     # the mates and tabs are on the page itself
            for child in app.subnav.winfo_children():
                child.destroy()
            app.subnav.pack_forget()
            return
        usual_subnav(app, group, index)

    pages.show_subnav = show_subnav
    usual_build = pages.build

    def build(app, tabs):
        usual_build(app, tabs)
        app.squad_page = None
        if getattr(app, "squad_tab", None) is None:
            return
        try:
            page = CrystalSquadPage(tabs, app)
            tabs.add(page, text="  Squads  ")
            app.squad_page = page
        except Exception:
            import traceback
            traceback.print_exc()

    pages.build = build


def redirect(app, name):
    """app.go("Squad"): the crystal page."""
    return "Squads" if name == "Squad" and getattr(app, "squad_page", None) is not None else name
