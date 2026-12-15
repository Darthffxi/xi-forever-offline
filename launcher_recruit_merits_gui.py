"""The Squad tab's "Recruits' merits" window (2026-12-10).

A recruit is a bot player that belongs to one of your characters. It earns merit points like a player; here you spend
them for it, also while the game is closed. The window shows what the game last wrote down for each recruit and sends
your changes as wishes; the game carries a wish out the next time that recruit is with you (within a few seconds when
it is with you now) and checks it as its own merit menu would. The files and the rules: launcher_recruit_merits.py.

    launcher_recruit_merits_gui.open_dialog(squad_tab, theme, server_dir, charid, "Hurami")

theme: the launcher's colours and fonts (BG, PANEL, PANEL2, FG, DIM, GOLD, ACCENT, UI_FONT).
"""
import tkinter as tk
from tkinter import ttk, messagebox

import launcher_recruit_merits as rm

REFRESH_MS = 3000


# (2026-12-14, Discord tealeah: "merits don't seem to work") the window let you spend points that did nothing
NOT_USED = ("Not used now: \"Your merits replace theirs\" is on (Rules > Squad > Squad perks), so your squad fights with yours. "
            "What you set here is kept, and counts when you turn that off.")


def open_dialog(tab, theme, server_dir, owner_id, owner_name="", own_used=None):
    """own_used: asked at every look, does a mate's own merit count (False = yours replace them)."""
    return MeritsDialog(tab, theme, server_dir, owner_id, owner_name, own_used)


class MeritsDialog(tk.Toplevel):
    def __init__(self, tab, theme, server_dir, owner_id, owner_name="", own_used=None):
        super().__init__(tab)
        self.t = theme
        self.own_used, self.unused_shown = own_used, False
        self.server_dir, self.owner_id, self.owner_name = server_dir, owner_id, owner_name
        self.data, self.shown = {"complete": True, "recruits": []}, None
        self.recruit_id, self.group, self.timer = None, "hp", None
        self.title("Recruits' merits" + (" - " + owner_name if owner_name else ""))
        self.configure(bg=theme["BG"])
        try:
            self.geometry("640x660")
        except tk.TclError:
            pass
        self.build()
        self.refresh(force=True)
        self.timer = self.after(REFRESH_MS, self.tick)

    # ----- layout -----
    def build(self):
        t = self.t
        top = tk.Frame(self, bg=t["BG"])
        top.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(top, text="Recruit:", bg=t["BG"], fg=t["FG"]).pack(side="left")
        self.pick_var = tk.StringVar()
        self.pick = ttk.Combobox(top, textvariable=self.pick_var, state="readonly", width=30)
        self.pick.pack(side="left", padx=6)
        self.pick.bind("<<ComboboxSelected>>", lambda e: self.on_pick())
        tk.Button(top, text="Refresh", command=lambda: self.refresh(force=True), bg=t["PANEL"], fg=t["FG"], relief="flat",
                  padx=8).pack(side="left")
        self.status = tk.Label(self, text="", bg=t["BG"], fg=t["GOLD"], wraplength=530, justify="left",
                               font=(t["UI_FONT"], 10, "bold"))
        self.status.pack(anchor="w", padx=12, pady=(4, 2))
        self.unused = tk.Label(self, text=NOT_USED, bg=t["BG"], fg=t["GOLD"], wraplength=530, justify="left")
        self.groupbar = tk.Frame(self, bg=t["BG"])
        self.groupbar.pack(fill="x", padx=12, pady=4)
        self.group_buttons = {}
        for key, name in rm.GROUPS:
            b = tk.Button(self.groupbar, text=name, command=lambda k=key: self.on_group(k), bg=t["PANEL"], fg=t["FG"],
                          relief="flat", padx=6)
            b.pack(side="left", padx=2)
            self.group_buttons[key] = b
        self.rows = tk.Frame(self, bg=t["BG"])
        self.rows.pack(fill="both", expand=True, padx=12, pady=4)
        self.msg = tk.Label(self, text="", bg=t["BG"], fg=t["FG"], wraplength=530, justify="left")
        self.msg.pack(anchor="w", padx=12)
        self.results = tk.Label(self, text="", bg=t["BG"], fg=t["DIM"], wraplength=530, justify="left")
        self.results.pack(anchor="w", padx=12, pady=(2, 4))
        tk.Label(self, bg=t["BG"], fg=t["DIM"], wraplength=530, justify="left",
                 text="The game carries a change out the next time the recruit is with you (within a few seconds when it "
                      "is with you now), and checks it as its own merit menu does: merit points, the merit's maximum and "
                      "its group's limit. Lowering a merit does not give the points back.").pack(anchor="w", padx=12, pady=(0, 12))

    # ----- data -----
    def recruit(self):
        for r in self.data["recruits"]:
            if r["id"] == self.recruit_id:
                return r
        return None

    def show_unused(self):
        show = self.own_used is not None and not self.own_used()
        if show and not self.unused_shown:
            self.unused.pack(anchor="w", padx=12, pady=(0, 4), before=self.groupbar)
        elif self.unused_shown and not show:
            self.unused.pack_forget()
        self.unused_shown = show

    def refresh(self, force=False):
        self.show_unused()
        data = rm.view(self.server_dir, self.owner_id)
        if not data["complete"] and self.data["recruits"]:
            return                      # (caught half written: what is shown stays until the next look)
        key = repr(data)
        if key == self.shown and not force:
            return
        self.data, self.shown = data, key
        self.draw()

    def tick(self):
        self.timer = None
        try:
            self.refresh()
        finally:
            self.timer = self.after(REFRESH_MS, self.tick)

    def destroy(self):
        if self.timer is not None:
            try:
                self.after_cancel(self.timer)
            except Exception:
                pass
            self.timer = None
        super().destroy()

    # ----- drawing -----
    def draw(self):
        t = self.t
        recruits = self.data["recruits"]
        self.pick["values"] = ["%s  (%s %d)" % (r["name"], r["job"], r["level"]) for r in recruits]
        for child in list(self.rows.winfo_children()):
            child.destroy()
        if not recruits:
            self.recruit_id = None
            self.pick_var.set("")
            self.status.config(text="No recruits are written down for this character yet.")
            self.results.config(text="")
            tk.Label(self.rows, bg=t["BG"], fg=t["DIM"], wraplength=520, justify="left",
                     text="A recruit shows up here once it has been with you in the game: the Squads menu's Bots tab, "
                          "the Recruit button on a bot player in your party, or !recruit add <Name>.").grid(row=0, column=0, sticky="w")
            return
        r = self.recruit()
        if r is None:
            r = recruits[0]
            self.recruit_id = r["id"]
        self.pick_var.set("%s  (%s %d)" % (r["name"], r["job"], r["level"]))
        waiting = r["waiting"]
        self.status.config(text=r["status"] + ("   (%d change%s waiting for the game)" % (waiting, "" if waiting == 1 else "s")
                                               if waiting else ""))
        for key, b in self.group_buttons.items():
            b.config(bg=t["ACCENT"] if key == self.group else t["PANEL"], fg="white" if key == self.group else t["FG"])
        merits = next((g["merits"] for g in r["groups"] if g["key"] == self.group), [])
        if not merits:
            tk.Label(self.rows, text="None in this group for its job in this world.", bg=t["BG"], fg=t["DIM"]).grid(row=0, column=0, sticky="w")
        for row, it in enumerate(merits):
            tk.Label(self.rows, text=it["label"], bg=t["BG"], fg=t["FG"], anchor="w", width=26).grid(row=row, column=0, sticky="w", pady=1)
            tk.Label(self.rows, text="%d / %d" % (it["count"], it["max"]), bg=t["BG"], fg=t["FG"], width=8).grid(row=row, column=1)
            tk.Button(self.rows, text="-", width=3, command=lambda m=it: self.change(m, -1), bg=t["PANEL"], fg=t["FG"],
                      relief="flat").grid(row=row, column=2, padx=2)
            tk.Button(self.rows, text="+", width=3, command=lambda m=it: self.change(m, 1), bg=t["PANEL"], fg=t["FG"],
                      relief="flat").grid(row=row, column=3, padx=2)
            note = ""
            if it["queued"]:
                note = "%+d waiting" % it["queued"]
            elif it["count"] < it["max"]:
                note = "next: %d point%s" % (it["next"], "" if it["next"] == 1 else "s")
            tk.Label(self.rows, text=note, bg=t["BG"], fg=t["GOLD"] if it["queued"] else t["DIM"], anchor="w",
                     width=18).grid(row=row, column=4, sticky="w", padx=6)
        self.results.config(text=("Last changes:\n" + "\n".join(r["results"])) if r["results"] else "")

    # ----- actions -----
    def on_pick(self):
        i = self.pick.current()
        if 0 <= i < len(self.data["recruits"]):
            self.recruit_id = self.data["recruits"][i]["id"]
            self.msg.config(text="")
            self.draw()

    def on_group(self, key):
        self.group = key
        self.draw()

    def change(self, merit, delta):
        r = self.recruit()
        if r is None:
            return
        if delta < 0 and merit["count"] + merit["queued"] > 0:
            if not messagebox.askyesno("Lower a merit", "Lower %s's %s by one?\n\nThe merit points are NOT given back, as in the "
                                       "game's own merit menu." % (r["name"], merit["label"]), parent=self):
                return
        wish_id, why = rm.wish(self.server_dir, r["id"], self.owner_id, merit["id"], delta)
        if wish_id is None:
            self.msg.config(text=why, fg=self.t["GOLD"])
        else:
            self.msg.config(text="%s: %s %s. The game does it the next time %s is with you." % (
                r["name"], merit["label"], "one up" if delta > 0 else "one down", r["name"]), fg=self.t["FG"])
        self.refresh(force=True)
