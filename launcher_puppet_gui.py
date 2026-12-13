"""The Squad tab's Automaton page: a squad Puppetmaster's frame, head, attachments and maneuvers (2026-12-03).

The rules and the database are in launcher_puppet.py (the same as the server's squad_puppet.lua, which is from Levi
Masterson's squad automatons). Every change is saved right away. The map server reads a mate's setup from the
database again every 20 seconds, so a mate who is out gets the new automaton by herself, after the fight when she is
fighting; the Squads menu in the game (Profile > Automaton) shows the same setup.

    page = launcher_puppet_gui.add_page(pages, squad_tab, theme, rates)     # beside Gear
    page.show()                                                            # when a mate is picked, or changed

The pictures are the Gear page's (launcher_icons: fetched once by item id, then kept in assets\\item-icons): an
attachment by the item you trade (2238 Strobe ...), a frame or a head by its own id (8224.., 8193..). Until a picture
is there, or without one, an attachment shows a square in its element's colour.

squad_tab gives: conn, charid(), mate, cfg, say(text), guard(fn), icon_loader, require_unlock, all_gear_var.
theme: the launcher's colours and fonts (BG, PANEL, PANEL2, FG, DIM, BORDER, GOLD, ACCENT, UI_FONT, MONO_FONT).
rates: a function that gives the launcher's rates (for "later expansions").
"""
import tkinter as tk
from tkinter import ttk

import launcher_puppet as pp
import launcher_squad as sq

# an element's colour as text, and darker as the fill of its capacity bar: fire, ice, wind, earth, thunder, water, light, dark
EL_TEXT = ["#f27a61", "#94d1f5", "#85d68a", "#d6b366", "#cc9ef5", "#709efa", "#f0ebb8", "#a899cc"]
EL_FILL = ["#a83d2e", "#427fa8", "#3d8547", "#8a6b2e", "#7a52a8", "#2e57ad", "#948c4d", "#524570"]
STATE_COLOUR = {"on": "GOLD", "fits": "FG", "cap": "DIM", "full": "DIM", "locked": "DIM"}
ICON = 24
BAR_W, BAR_H = 128, 18


def add_page(pages, tab, theme, rates=None):
    """Makes the page and adds it to the Squad tab's notebook. Returns it."""
    page = AutomatonPage(pages, tab, theme, rates)
    pages.add(page, text=" Automaton ")
    return page


class AutomatonPage(tk.Frame):
    def __init__(self, parent, tab, theme, rates=None):
        self.T = dict(theme)
        super().__init__(parent, bg=self.T["BG"])
        self.tab, self.rates = tab, rates
        self.rec = self.ctx = self.R = None
        self.setup_names, self.frame_names, self.head_names = [], [], []
        self.cells, self.bars, self.man_boxes = [], [], []
        self.picker = None
        self.build()

    # ----- layout -----
    def row(self, parent, label):
        T = self.T
        f = tk.Frame(parent, bg=T["BG"])
        f.pack(fill="x", padx=10, pady=3)
        tk.Label(f, text=label, bg=T["BG"], fg=T["FG"], width=11, anchor="w").pack(side="left")
        return f

    def icon_canvas(self, parent):
        """A small tile for an item's picture, as on the Gear page."""
        T = self.T
        return tk.Canvas(parent, width=ICON, height=ICON, bg=T["PANEL2"], highlightthickness=1,
                         highlightbackground=T["BORDER"], bd=0)

    def button(self, parent, text, command, main=False, padx=8):
        T = self.T
        return tk.Button(parent, text=text, command=command, bg=T["ACCENT"] if main else T["PANEL"],
                         fg="white" if main else T["FG"], relief="flat", padx=padx)

    def build(self):
        T = self.T
        BG, FG, DIM = T["BG"], T["FG"], T["DIM"]
        self.title = tk.Label(self, text="Automaton", bg=BG, fg=FG, font=(T["UI_FONT"], 10, "bold"))
        self.title.pack(anchor="w", padx=10, pady=(8, 2))
        self.info = tk.Label(self, text="", bg=BG, fg=DIM, wraplength=640, justify="left")
        self.info.pack(anchor="w", padx=10)
        self.body = tk.Frame(self, bg=BG)       # (shown only for a Puppetmaster)
        body = self.body

        f = self.row(body, "Setup")
        self.setup_box = ttk.Combobox(f, state="readonly", width=24)
        self.setup_box.pack(side="left")
        self.setup_box.bind("<<ComboboxSelected>>", lambda e: self.pick_setup())
        self.reset_btn = self.button(f, "Reset", lambda: self.change("reset"))
        self.reset_btn.pack(side="left", padx=6)
        self.on_var = tk.BooleanVar(value=True)
        tk.Checkbutton(f, text="Automatons on", variable=self.on_var, command=self.toggle_on, bg=BG, fg=FG,
                       selectcolor=T["PANEL"], activebackground=BG, activeforeground=FG).pack(side="left", padx=(14, 0))

        f = self.row(body, "Frame")
        self.frame_icon = self.icon_canvas(f)
        self.frame_icon.pack(side="left", padx=(0, 6))
        self.frame_box = ttk.Combobox(f, state="readonly", width=22)
        self.frame_box.pack(side="left")
        self.frame_box.bind("<<ComboboxSelected>>", lambda e: self.pick_part("frame"))
        tk.Label(f, text="Head", bg=BG, fg=FG).pack(side="left", padx=(14, 8))
        self.head_icon = self.icon_canvas(f)
        self.head_icon.pack(side="left", padx=(0, 6))
        self.head_box = ttk.Combobox(f, state="readonly", width=22)
        self.head_box.pack(side="left")
        self.head_box.bind("<<ComboboxSelected>>", lambda e: self.pick_part("head"))

        tk.Label(body, text="Element capacity: used / what the frame and head give", bg=BG, fg=DIM).pack(anchor="w", padx=10, pady=(6, 0))
        grid = tk.Frame(body, bg=BG)
        grid.pack(anchor="w", padx=10)
        for e in range(8):
            bar = tk.Canvas(grid, width=BAR_W, height=BAR_H, bg=T["PANEL2"], highlightthickness=1,
                            highlightbackground=T["BORDER"], bd=0)
            bar.grid(row=e // 4, column=e % 4, padx=(0, 6), pady=2)
            self.bars.append(bar)

        head = tk.Frame(body, bg=BG)
        head.pack(fill="x", padx=10, pady=(8, 2))
        self.att_title = tk.Label(head, text="Attachments (0/12)", bg=BG, fg=DIM, width=18, anchor="w")
        self.att_title.pack(side="left")
        self.button(head, "Add...", self.open_picker, main=True, padx=12).pack(side="left", padx=(0, 6))
        self.clear_btn = self.button(head, "Take all off", lambda: self.change("detach", "all"))
        self.clear_btn.pack(side="left")

        grid = tk.Frame(body, bg=BG)
        grid.pack(anchor="w", padx=10)
        for i in range(pp.SLOTS):
            cell = tk.Frame(grid, bg=BG)
            cell.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 14), pady=0)
            icon = self.icon_canvas(cell)
            icon.pack(side="left", padx=(0, 6))
            name = tk.Label(cell, text="-", bg=BG, fg=DIM, width=20, anchor="w", pady=3)
            name.pack(side="left")
            cost = tk.Label(cell, text="", bg=BG, fg=DIM, width=10, anchor="w")
            cost.pack(side="left")
            off = self.button(cell, "Off", lambda n=i: self.detach_slot(n), padx=6)
            off.configure(pady=0, font=(T["UI_FONT"], 8))
            self.cells.append({"icon": icon, "name": name, "cost": cost, "off": off, "item": 0})

        f = self.row(body, "Maneuvers")
        for i in range(3):
            box = ttk.Combobox(f, values=["None"] + pp.ELEMENT_LABELS, state="readonly", width=9)
            box.pack(side="left", padx=(0, 6))
            box.bind("<<ComboboxSelected>>", lambda e: self.pick_maneuvers())
            self.man_boxes.append(box)
        self.man_btn = self.button(f, "Preset's", lambda: self.change("maneuvers", "preset"))
        self.man_btn.pack(side="left", padx=6)

        self.note = tk.Label(body, text="", bg=BG, fg=DIM, wraplength=640, justify="left")
        self.note.pack(anchor="w", padx=10, pady=(4, 4))

    # ----- what the world allows -----
    def free(self):
        """"Squad gets all gear" (the Rules page), as the gear picker reads it: also right after it is ticked."""
        tab = self.tab
        live = getattr(tab, "all_gear_var", None)
        need_unlock = bool(getattr(tab, "require_unlock", True)) and not (live is not None and bool(live.get()))
        return not need_unlock

    def later(self):
        try:
            return pp.later_allowed(self.rates() if callable(self.rates) else {})
        except Exception:
            return False

    # ----- data -----
    def show(self):
        """Fills the page for the Squad tab's selected mate. Never raises: the other pages are filled after this one."""
        try:
            self._show()
        except Exception as problem:
            self.body.pack_forget()
            self.title.configure(text="Automaton")
            self.info.configure(text=f"This page could not be filled in: {problem}")

    def _show(self):
        tab, T = self.tab, self.T
        m = tab.mate
        if m is None or tab.conn is None:
            self.rec = None
            self.close_picker()
            self.body.pack_forget()
            self.title.configure(text="Automaton")
            self.info.configure(text="Pick a squad mate.")
            return
        if m["mjob"] != pp.JOB:
            self.rec = None
            self.close_picker()
            self.body.pack_forget()
            self.title.configure(text=f"{m['name']} has no automaton")
            self.info.configure(text=f"Only a Puppetmaster has one, and {m['name']}'s main job is {sq.JOBS[m['mjob'] - 1]}. "
                                     "Make Puppetmaster the main job on the Look & jobs page (the job has to be unlocked on "
                                     "your character first).")
            return
        charid = tab.charid()
        self.R = R = pp.rules(tab.cfg.get("server_dir", ""))
        self.ctx = ctx = pp.context(tab.conn, charid, m, self.free(), self.later())
        self.rec = rec = pp.record(tab.conn, charid, m, ctx, R)
        name = m["name"]

        self.title.configure(text=f"{name}'s automaton")
        if rec["custom"]:
            about = "her own setup"
        elif rec["chosen"]:
            about = f"follows the {rec['preset']} preset"
        else:
            about = f"uses the default: the {rec['preset']} preset"
        self.info.configure(text=f"Puppetmaster {rec['level']}, {about}.")

        self.setup_names = ["role"] + list(R["order"]) + (["own"] if rec["custom"] else [])
        labels = [f"Default ({pp.pretty(rec['role_preset'])})"] + [pp.pretty(n) for n in R["order"]] + (["Her own setup"] if rec["custom"] else [])
        self.setup_box.configure(values=labels)
        self.setup_box.current(self.setup_names.index("own" if rec["custom"] else rec["preset"] if rec["chosen"] else "role"))
        changed = rec["custom"] or rec["chosen"] or rec["man_from"] != "preset"
        self.reset_btn.configure(state="normal" if changed else "disabled")
        self.on_var.set(pp.is_on(tab.conn, charid))

        for box, order, current in ((self.frame_box, pp.FRAME_ORDER, rec["frame"]), (self.head_box, pp.HEAD_ORDER, rec["head"])):
            box.configure(values=[pp.pretty(n) + ("" if pp.part_allowed(n, ctx, R) else f" (level {R['part_level']})") for n in order])
            box.current(order.index(current))
        self.icon_into(self.frame_icon, pp.PART_ITEM + pp.FRAMES[rec["frame"]][0])
        self.icon_into(self.head_icon, pp.PART_ITEM + pp.HEADS[rec["head"]][0])

        have, room = pp.used(rec["attach"]), pp.capacity(rec["frame"], rec["head"])
        for e, bar in enumerate(self.bars):
            bar.delete("all")
            if room[e] > 0 and have[e] > 0:
                bar.create_rectangle(0, 0, int((BAR_W + 2) * min(1.0, have[e] / room[e])), BAR_H + 2, fill=EL_FILL[e], width=0)
            bar.create_text(7, BAR_H // 2 + 1, anchor="w", text=f"{pp.ELEMENT_LABELS[e]} {have[e]}/{room[e]}", fill=T["FG"],
                            font=(T["UI_FONT"], 9))

        self.att_title.configure(text=f"Attachments ({len(rec['attach'])}/{pp.SLOTS})")
        self.clear_btn.configure(state="normal" if rec["attach"] else "disabled")
        for i, cell in enumerate(self.cells):
            item_id = rec["attach"][i] if i < len(rec["attach"]) else 0
            cell["item"] = item_id
            if item_id:
                element, cost = pp.attach_element(item_id)
                cell["name"].configure(text=pp.part_name(item_id), fg=T["FG"])
                cell["cost"].configure(text=f"{pp.ELEMENT_LABELS[element - 1]} {cost}", fg=EL_TEXT[element - 1])
                cell["off"].pack(side="left")
            else:
                cell["name"].configure(text="Empty", fg=T["DIM"])
                cell["cost"].configure(text="")
                cell["off"].pack_forget()
            self._show_icon(i)

        for i, box in enumerate(self.man_boxes):
            box.current(rec["maneuvers"][i] if i < len(rec["maneuvers"]) else 0)
        self.man_btn.configure(state="disabled" if rec["man_from"] == "preset" else "normal")

        lines = []
        if rec["held"]:
            lines.append(f"{name} is level {rec['level']}: the other heads and frames are for level {R['part_level']} and up "
                         "(the Harlequin until then).")
        for item_id, _code, words in (rec["left"] if rec["custom"] else []):
            lines.append(f"Saved in her setup but left out: {pp.part_name(item_id)} ({words}).")
        lines.append('Squad gear is set to All gear: every attachment of this world is your squad\'s.' if ctx["free"] else
                     "Attachments are given to the squad like gear: in the game, trade one to a squad mate (or !squad give). "
                     "What your own character has unlocked counts too.")
        lines.append("A preset takes in the attachments your squad gets later; changing the frame, the head or an attachment "
                     "makes it her own setup." + ("" if ctx["later"] else " Attachments from after this world's era are left out."))
        lines.append(f"Saved right away. A mate who is out follows within about {R['live_seconds']} seconds, after the fight "
                     "when she is fighting.")
        if R["source"] != "server" and tab.cfg.get("server_dir"):
            lines.append("(The presets are the launcher's own list: the server's squad_puppet.lua could not be read.)")
        self.note.configure(text="\n".join(lines))
        self.body.pack(fill="both", expand=True)
        if self.picker is not None:
            self.picker.refresh()

    def icon_into(self, canvas, item_id, element=0):
        """Draws an item's picture on a tile, now or when it has been fetched. element (1..8): the square shown until
        then for an attachment. item_id 0 empties the tile."""
        canvas.wanted = item_id
        try:
            canvas.delete("all")
        except Exception:
            return
        if not item_id:
            return
        if element:
            canvas.create_rectangle(5, 5, ICON - 3, ICON - 3, fill=EL_FILL[element - 1], width=0)
        loader = getattr(self.tab, "icon_loader", None)
        if loader is None:
            return

        def paint(picture, tile=canvas, wanted=item_id):
            if picture is None or getattr(tile, "wanted", None) != wanted:
                return                              # (no picture, or the tile shows something else by now)
            try:
                tile.delete("all")
                tile.create_image(ICON // 2 + 1, ICON // 2 + 1, image=picture)
            except Exception:
                pass
        picture = loader.get(item_id, paint)
        if picture is not None:
            paint(picture)

    def _show_icon(self, index):
        cell = self.cells[index]
        item_id = cell["item"]
        if not item_id:
            self.icon_into(cell["icon"], 0)
            return
        element, _cost = pp.attach_element(item_id)
        self.icon_into(cell["icon"], pp.ATTACH[item_id][2], element)     # (the picture of the item you trade)

    # ----- changes -----
    def change(self, verb, value=None):
        """One change, saved right away. Returns (ok, the words), or None when nothing could be done."""
        tab = self.tab

        def go():
            if tab.mate is None or tab.mate["mjob"] != pp.JOB:
                return None
            self._show()                    # (from what is saved now: the game may have changed it a moment ago)
            answer = pp.change(tab.conn, tab.charid(), tab.mate, self.rec, self.ctx, self.R, verb, value)
            self._show()
            tab.say(answer[1])
            return answer
        return tab.guard(go)

    def pick_setup(self):
        index = self.setup_box.current()
        name = self.setup_names[index] if 0 <= index < len(self.setup_names) else "own"
        if name != "own":
            self.change("preset", name)

    def pick_part(self, verb):
        box, order = (self.frame_box, pp.FRAME_ORDER) if verb == "frame" else (self.head_box, pp.HEAD_ORDER)
        index = box.current()
        if 0 <= index < len(order) and self.rec is not None and order[index] != self.rec[verb]:
            self.change(verb, order[index])         # (one her level does not allow is refused, with the reason)

    def pick_maneuvers(self):
        elements = [box.current() for box in self.man_boxes if box.current() > 0]
        self.change("maneuvers", elements if elements else "off")

    def detach_slot(self, index):
        item_id = self.cells[index]["item"]
        if item_id:
            self.change("detach", item_id)

    def toggle_on(self):
        tab = self.tab

        def go():
            on = bool(self.on_var.get())
            pp.set_on(tab.conn, tab.charid(), on)
            tab.say("Your squad's Puppetmasters call their automatons." if on else
                    "Your squad's Puppetmasters fight without an automaton.")
        tab.guard(go)

    def open_picker(self):
        if self.rec is None:
            return
        if self.picker is not None:
            try:
                self.picker.lift()
                return
            except Exception:
                self.picker = None
        self.picker = PartPicker(self)

    def close_picker(self):
        if self.picker is not None:
            try:
                self.picker.destroy()
            except Exception:
                pass
            self.picker = None

    def destroy(self):
        self.close_picker()
        super().destroy()


class PartPicker(tk.Toplevel):
    """The list an attachment is added from. It stays open, so several can be added one after the other."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.T = page, page.T
        T = self.T
        BG, FG, DIM = T["BG"], T["FG"], T["DIM"]
        self.rows = []
        self.title("Add an attachment")
        self.configure(bg=BG)
        self.geometry("560x540")
        self.transient(page.winfo_toplevel())

        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="Search:", bg=BG, fg=FG).pack(side="left")
        self.search = tk.StringVar()
        entry = tk.Entry(top, textvariable=self.search, bg=T["PANEL"], fg=FG, insertbackground=FG, relief="flat")
        entry.pack(side="left", fill="x", expand=True, padx=6)
        entry.focus_set()
        self.search.trace_add("write", lambda *a: self.refresh())
        self.element = ttk.Combobox(top, values=["All elements"] + pp.ELEMENT_LABELS, state="readonly", width=13)
        self.element.current(0)
        self.element.pack(side="left")
        self.element.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        self.show_locked = tk.BooleanVar(value=True)
        tk.Checkbutton(self, text="Show the ones your squad has not been given yet", variable=self.show_locked,
                       command=self.refresh, bg=BG, fg=FG, selectcolor=T["PANEL"], activebackground=BG,
                       activeforeground=FG).pack(anchor="w", padx=10)
        preview = tk.Frame(self, bg=BG)
        preview.pack(fill="x", padx=10, pady=(6, 0))
        self.preview_icon = page.icon_canvas(preview)
        self.preview_icon.pack(side="left")
        self.preview_name = tk.Label(preview, text="Pick an attachment to see its picture.", bg=BG, fg=DIM, anchor="w")
        self.preview_name.pack(side="left", padx=8)
        # (a fixed height: the list below must not move under the mouse when these words change)
        self.info = tk.Label(self, text="", bg=BG, fg=FG, wraplength=520, justify="left", anchor="nw", height=3)
        self.info.pack(fill="x", padx=10, pady=(4, 0))
        self.count = tk.Label(self, text="", bg=BG, fg=DIM)
        self.count.pack(anchor="w", padx=10)
        self.listbox = tk.Listbox(self, bg=T["PANEL"], fg=FG, selectbackground=T["ACCENT"], relief="flat",
                                  exportselection=False, font=(T.get("MONO_FONT") or "Courier", 10))
        self.listbox.pack(fill="both", expand=True, padx=10, pady=4)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self.show_row())
        self.listbox.bind("<Double-Button-1>", lambda e: self.act())

        bar = tk.Frame(self, bg=BG)
        bar.pack(pady=8)
        self.act_btn = tk.Button(bar, text="Attach", command=self.act, bg=T["ACCENT"], fg="white", relief="flat", padx=16)
        self.act_btn.pack(side="left", padx=4)
        tk.Button(bar, text="Close", command=self.destroy, bg=T["PANEL"], fg=FG, relief="flat", padx=16).pack(side="left", padx=4)
        self.refresh()

    def refresh(self, keep=None):
        page, T = self.page, self.T
        if page.rec is None:
            self.destroy()
            return
        selected = keep if keep is not None else self.selected_id()
        rows = pp.part_rows(page.rec, page.ctx, self.element.current(), self.search.get())
        if not self.show_locked.get():
            rows = [r for r in rows if r[4] != "locked"]
        self.rows = rows
        self.listbox.delete(0, "end")
        for i, row in enumerate(rows):
            _id, name, element, cost, state = row
            self.listbox.insert("end", f" {name:<21}{pp.ELEMENT_LABELS[element - 1]:<8}{cost}   {pp.state_text(page.rec, row)}")
            self.listbox.itemconfig(i, fg=T[STATE_COLOUR[state]])
            if row[0] == selected:
                self.listbox.selection_set(i)
                self.listbox.see(i)
        have = sum(1 for r in rows if r[4] != "locked")
        self.count.configure(text=f"{len(rows)} attachment(s), {have} of them your squad's. {len(page.rec['attach'])} of {pp.SLOTS} slots used.")
        self.show_row()

    def selected_id(self):
        sel = self.listbox.curselection()
        return self.rows[sel[0]][0] if sel and sel[0] < len(self.rows) else None

    def selected_row(self):
        sel = self.listbox.curselection()
        return self.rows[sel[0]] if sel and sel[0] < len(self.rows) else None

    def show_row(self, words=None):
        row = self.selected_row()
        if row is None:
            self.info.configure(text=words or "Pick an attachment. A double click attaches it (or takes it off).")
            self.act_btn.configure(text="Attach")
            self.preview_name.configure(text="Pick an attachment to see its picture.", fg=self.T["DIM"])
            self.page.icon_into(self.preview_icon, 0)
            return
        item_id, name, element, cost, _state = row
        self.preview_name.configure(text=f"{name}   ({pp.ELEMENT_LABELS[element - 1]} {cost})", fg=self.T["FG"])
        self.page.icon_into(self.preview_icon, pp.ATTACH[item_id][2], element)
        who = self.page.tab.mate["name"] if self.page.tab.mate else "her"
        self.info.configure(text=words or pp.why_text(self.page.rec, row, who))
        self.act_btn.configure(text="Take off" if row[4] == "on" else "Attach")

    def act(self):
        row = self.selected_row()
        if row is None or row[4] not in ("on", "fits"):
            self.show_row()
            return
        answer = self.page.change("detach" if row[4] == "on" else "attach", row[0])       # (the page fills this list again)
        self.refresh(keep=row[0])
        if answer:
            self.show_row(answer[1])

    def destroy(self):
        if self.page.picker is self:
            self.page.picker = None
        super().destroy()
