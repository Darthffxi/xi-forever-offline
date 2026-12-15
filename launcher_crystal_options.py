"""(2026-12-12) OPTIONS in the crystal menu, like WORLD and RULES.

One page with nine categories: Display, Second window, Controller, Shaders, DLSS 5, Addons, Plugins, Downloads, Theme.
The old OPTIONS pages are still made exactly as before but never shown, and they keep doing all the work:
  - Display, Second window, Controller, Shaders and Theme are laid out here by hand and use those pages' own settings
    (their Tk variables) and their own methods (fill_preset, match_menu, check, restore, kind_changed, install, ...).
  - DLSS 5, the add-on and plugin lists, the downloads and the World monitor keep their settings inside their own code,
    so their rows are read from the real page and each crystal control works the real one (a switch invokes the real
    Checkbutton, a button the real Button, a link clicks the real link, a box shares the real box's variable).
Typing boxes are real tk.Entry boxes that share the setting's own variable. Dropdowns open inside the page (no extra
window). The page redraws when a setting changes, and every 1.5 seconds looks whether a read page changed on its own
(an install finished, a list was reloaded).

install() (from launcher_crystal.install) adds the Options page, points the OPTIONS button at it (no row of page
names) and sends app.go("Addons") and the like to the matching category."""
import os
import tkinter as tk
from tkinter import ttk

import launcher_crystal as cr
import launcher_pages as pages
import launcher_widgets as w

CATEGORIES = [   # (key, name, a few words, the old page it comes from)
    ("display", "Display", "Window, screen size, quality and draw distance. Applied when you press PLAY.", "Graphics"),
    ("second", "Second window", "The dualbox window's own size. Saved as you change it.", "Graphics"),
    ("controller", "Controller", "Your gamepad and what each button does. Applied when you press PLAY.", "Controller"),
    ("shaders", "Shaders", "Sharper, nicer-looking graphics with dgVoodoo and ReShade.", "Shaders"),
    ("dlss", "DLSS 5", "NVIDIA's DLSS anti-aliasing plus DLSS 5's AI relighting. Experimental, RTX cards only.", "DLSS 5"),
    ("addons", "Addons", "Lua addons loaded in the game, more to download, and the World monitor.", "Addons"),
    ("plugins", "Plugins", "Plugins loaded in the game, and more to download.", "Plugins"),
    ("mods", "Mods", "Mods made by other players: on or off, their own tools, and reapplying after an update.", "Mods"),
    ("downloads", "Downloads", "Tools and extras made by other people, each from its author's own release page.", "Other"),
    ("theme", "Theme", "The launcher's look. It changes right away, no restart.", "Theme"),
]
OPTION_PAGES = ("Graphics", "Shaders", "DLSS 5", "Controller", "Addons", "Plugins", "Mods", "Other", "Theme")
CHECKS = (tk.Checkbutton, ttk.Checkbutton)
RADIOS = (tk.Radiobutton, ttk.Radiobutton)
BUTTONS = (tk.Button, ttk.Button)


# ---------------------------------------------------------------- reading a real page (DLSS 5, lists, downloads)
def shown(widget):
    try:
        return widget.winfo_manager() != ""
    except tk.TclError:
        return False


def text_of(widget):
    try:
        return " ".join(str(widget.cget("text")).split())
    except tk.TclError:
        return ""


def label_words(widget):
    """A label's words, from its text or its textvariable."""
    words = text_of(widget)
    if not words:
        try:
            name = str(widget.cget("textvariable"))
            if name:
                words = " ".join(str(widget.getvar(name)).split())
        except tk.TclError:
            pass
    return words


def is_label(widget):
    return isinstance(widget, (tk.Label, ttk.Label))


def is_link(widget):
    try:
        return is_label(widget) and str(widget.cget("cursor")) in ("hand2", "hand1") and bool(label_words(widget))
    except tk.TclError:
        return False


def descendants(widget):
    try:
        kids = widget.winfo_children()
    except tk.TclError:
        return
    for kid in kids:
        if shown(kid):
            yield kid
            yield from descendants(kid)


def enabled(widget):
    try:
        return str(widget.cget("state")) != "disabled"
    except tk.TclError:
        return True


def checked(widget):
    try:
        name = str(widget.cget("variable"))
        return bool(name) and str(widget.getvar(name)) == str(widget.cget("onvalue"))
    except tk.TclError:
        return False


def is_item(frame):
    """A row of the add-on or plugin list: a Checkbutton with no words, beside the name."""
    try:
        return any(isinstance(k, tk.Checkbutton) and not text_of(k) and shown(k) for k in frame.winfo_children())
    except tk.TclError:
        return False


_TOOL = {}


def has_tool(frame):
    key = str(frame)
    if key not in _TOOL:
        inside = list(descendants(frame))
        by = any(is_label(k) and not is_link(k) and label_words(k).lower().startswith("by ") for k in inside)
        act = any(isinstance(k, BUTTONS) or is_link(k) for k in inside)
        _TOOL[key] = by and act
    return _TOOL[key]


def is_tool(frame):
    """A download: the smallest frame holding its 'by ...' line and its buttons."""
    return has_tool(frame) and not any(isinstance(k, (tk.Frame, ttk.Frame)) and has_tool(k) for k in descendants(frame))


def find_blocks(root):
    """The add-on / plugin rows and the downloads under root, in order."""
    _TOOL.clear()
    out = []

    def walk(widget):
        try:
            kids = [k for k in widget.winfo_children() if shown(k)]
        except tk.TclError:
            return
        for kid in kids:
            if isinstance(kid, (tk.Frame, ttk.Frame)):
                if is_item(kid):
                    out.append(item_block(kid))
                    continue
                if is_tool(kid):
                    out.append(tool_block(kid))
                    continue
            walk(kid)

    walk(root)
    return out


def item_block(frame):
    labels = [k for k in descendants(frame) if is_label(k) and label_words(k) and not is_link(k)]
    check = next(k for k in frame.winfo_children() if isinstance(k, tk.Checkbutton))
    bold = [k for k in labels if "bold" in str(k.cget("font"))]
    name = bold[0] if bold else (labels[0] if labels else None)
    rest = [label_words(k) for k in labels if k is not name]
    meta = [t for t in rest if t.startswith(("v", "by ")) and len(t) < 70]
    tags = [t for t in rest if len(t) <= 24 and t not in meta]
    desc = [t for t in rest if t not in meta and t not in tags]
    actions = [k for k in descendants(frame) if (isinstance(k, BUTTONS) or is_link(k)) and k is not check]
    return {"type": "item", "name": label_words(name) if name else "", "meta": "  ".join(meta), "tags": tags,
            "desc": " ".join(desc), "check": check, "actions": actions}


def tool_block(frame):
    labels = [k for k in descendants(frame) if is_label(k) and label_words(k) and not is_link(k)]
    name = labels[0] if labels else None
    words = [label_words(k) for k in labels[1:]]
    by = next((t for t in words if t.lower().startswith("by ")), "")
    state = next((t for t in words if "installed" in t.lower() and not t.lower().startswith("by ")), "")
    desc = " ".join(t for t in words if t not in (by, state))
    actions = [k for k in descendants(frame) if isinstance(k, BUTTONS + CHECKS) or is_link(k)]
    return {"type": "tool", "name": label_words(name) if name else "", "by": by, "state": state, "desc": desc, "actions": actions}


def text_box_words(widget, lines=10):
    """The last lines of a real Text box (the Shaders and DLSS 5 results)."""
    try:
        words = widget.get("1.0", "end").strip()
    except tk.TclError:
        return ""
    return "\n".join(words.splitlines()[-lines:])


# ---------------------------------------------------------------- the page
class CrystalOptionsPage(cr.CrystalPage):
    TITLE = "Options"
    LOGIC = None

    def __init__(self, parent, app):
        self.boxes, self.menu, self.sig, self.last_look, self.drawn = {}, None, "", 0.0, set()
        super().__init__(parent, app)
        self.sheet.bind("<Button-1>", self.click_anywhere, add="+")
        self.watch_options()

    # ----- which categories there are -----
    def real_pages(self):
        try:
            return {self.app.tabs.tab(t, "text").strip(): self.app.nametowidget(t) for t in self.app.tabs.tabs()}
        except tk.TclError:
            return {}

    def make_categories(self):
        real, out = self.real_pages(), []
        for key, name, blurb, page in CATEGORIES:
            if page not in real:
                continue
            if key == "second" and getattr(getattr(self.app, "graphics_tab", None), "second_row", None) is None:
                continue
            out.append((name, blurb, ["@" + key]))
        return out

    def special_count(self, part):
        return {"@display": 15, "@second": 4, "@controller": 28, "@shaders": 12, "@dlss": 9, "@theme": 3}.get(part, 0) or len(
            self.read_blocks(part[1:]))

    def show_page(self, page):
        """Opens the category of an old page name (app.go("Addons") and the like)."""
        keys = [k for k, _n, _b, p in CATEGORIES if p == page]
        names = [name for name, _b, parts in self.categories]
        for index, (_name, _blurb, parts) in enumerate(self.categories):
            if parts[0][1:] in keys:
                if self.size[0]:
                    self.pick(index)
                else:
                    self.cat = index
                return
        return names

    # ----- redrawing: a setting changed, or a read page changed on its own -----
    def watch_options(self):
        tabs = [getattr(self.app, name, None) for name in ("graphics_tab", "pad_tab", "gfx_tab")]
        second = getattr(tabs[0], "second_row", None) if tabs[0] is not None else None
        for holder in [t for t in tabs if t is not None] + ([second] if second is not None else []):
            for value in list(vars(holder).values()):
                found = value.values() if isinstance(value, dict) else [value]
                for var in found:
                    if isinstance(var, tk.Variable):
                        var.trace_add("write", self.changed)

    def changed(self, *_a):
        if self.menu is not None:
            self.dirty = True
            return
        super().changed()

    def frame(self, now):
        super().frame(now)
        if now - self.last_look > 1.5 and self.drag is None and self.menu is None:
            self.last_look = now
            part = self.categories[self.cat][2][0]
            sig = self.signature(part)
            if sig != self.sig:
                self.redraw_sheet()

    def signature(self, part):
        """What the category shows that the page cannot hear change: labels, Text boxes and the read rows."""
        words = []
        try:
            if part == "@shaders" and getattr(self.app, "gfx_tab", None) is not None:
                words.append(text_box_words(self.app.gfx_tab.log))
            if part == "@mods":                        # (2026-12-15) a mod added, switched or updated in the background
                page = self.real_pages().get("Mods")
                for widget in descendants(page) if page is not None else []:
                    if is_label(widget) or isinstance(widget, BUTTONS):
                        words.append(label_words(widget) + str(widget.cget("fg")))
                    elif isinstance(widget, tk.Text):
                        words.append(text_box_words(widget))
                    elif isinstance(widget, CHECKS):
                        words.append(str(checked(widget)))
            if part in ("@dlss", "@addons", "@plugins", "@downloads"):
                for block in self.read_blocks(part[1:]):
                    words.append(repr((block.get("name"), block.get("state"), block.get("desc"),
                                       [checked(a) if isinstance(a, CHECKS) else label_words(a) for a in block.get("actions", [])],
                                       checked(block["check"]) if block.get("check") is not None else None)))
                page = self.real_pages().get({"dlss": "DLSS 5", "addons": "Addons", "plugins": "Plugins", "downloads": "Other"}[part[1:]])
                if page is not None:
                    for widget in descendants(page):
                        if is_label(widget) and not is_link(widget):
                            words.append(label_words(widget))
                        elif isinstance(widget, tk.Text):
                            words.append(text_box_words(widget))
                        elif isinstance(widget, CHECKS + RADIOS):
                            words.append(str(checked(widget)) + str(enabled(widget)))
        except tk.TclError:
            pass
        return "\n".join(words)

    def redraw_sheet(self, enter=False):
        self.drawn = set()
        self.close_menu(redraw=False)
        try:                                           # (2026-12-13) a box being typed in keeps the keyboard through a redraw
            typing = self.focus_get()
        except (tk.TclError, KeyError):
            typing = None
        super().redraw_sheet(enter)
        if isinstance(typing, (tk.Entry, tk.Text)) and str(typing).startswith(str(self.sheet)):
            try:
                typing.focus_set()
            except tk.TclError:
                pass
        try:
            self.sig = self.signature(self.categories[self.cat][2][0])
        except Exception:
            self.sig = ""

    def after_action(self):
        for delay in (150, 1000, 2500):
            self.after(delay, self.redraw_quietly)

    def redraw_quietly(self):
        try:
            if self.winfo_exists() and self.drag is None and self.menu is None:
                self.redraw_sheet()
        except tk.TclError:
            pass

    def act(self, action):
        try:
            action()
        except Exception:
            import traceback
            traceback.print_exc()
        self.after_action()

    # ----- the categories -----
    def special_part(self, part, width):
        getattr(self, "part_" + part[1:])(width)

    def part_display(self, width):
        g = self.app.graphics_tab
        import launcher_core as core
        self.heading("Preset", width)
        self.r_dropdown("Preset", lambda: g.preset.get() or "Pick one", list(core.GRAPHICS_PRESETS),
                        lambda v: g.preset.set(v), "Presets only change quality, not your screen size.",
                        buttons=[("Fill in preset", lambda: g.fill_preset(), bool(g.preset.get()))])
        self.heading("Window and size", width)
        self.r_dropdown("Window", g.window.get, list(core.WINDOW_MODES.values()), g.window.set, "Fullscreen, a window, or a window without borders.")
        self.r_pair("Screen resolution", g.v["screen_w"], g.v["screen_h"], "The size of the game's window.", after=g.check)
        self.r_pair("Menu resolution", g.v["menu_w"], g.v["menu_h"], "The size the menus are drawn at.", after=g.check,
                    buttons=[("Match screen", g.match_menu, True)])
        self.r_pair("3D (background) resolution", g.v["bg_w"], g.v["bg_h"], "The size the world is drawn at; larger is sharper.", after=g.check)
        warning = g.warning.get()
        if warning:
            self.note(warning, width, colour=self.pal.GOLD)
        self.heading("Quality", width)
        self.r_slider("Mip mapping", g.v["mip"], 0, 6, 1, True, "", "0 = off, 6 = most.")
        self.r_dropdown("Textures", g.textures.get, list(core.TEXTURE_LEVELS.values()), g.textures.set, "How sharp the textures are.")
        self.r_dropdown("Fonts", g.fonts.get, list(core.FONT_LEVELS.values()), g.fonts.set, "How sharp the game's text is.")
        self.r_toggle("Bump mapping", g.bump, "Surfaces with depth.")
        self.r_toggle("Graphics stabilization", g.stab, "Steadier picture.")
        self.heading("Draw distance", width)
        lo, hi = core.DRAW_LIMITS
        self.r_slider("Scenery", g.draw_world, lo, hi, 0.5, False, "x", "0 = the game's own.")
        self.r_slider("Characters", g.draw_entity, lo, hi, 0.5, False, "x", "x the game's own; 2-4 is plenty, more costs speed.")
        self.heading("Sound", width)
        self.r_toggle("Keep playing sound when the window is in the background", g.bg_sound, "The game keeps its sound when you click away.")
        self.heading("Check and restore", width)
        self.r_buttons("Check the sizes, or put the game's own settings back",
                       [("Check", g.check, True), ("Restore original settings", g.restore, True)],
                       "Restore puts the boot file back to how it was before the launcher first changed it.")
        self.note("Not listed yet: Map Compression, Maintain Aspect Ratio, 3D LCD Mode and Environment. Which values control those "
                  "is not confirmed yet, so they are left alone.", width)

    def save_draw(self):
        try:
            import launcher_core as core
            core.save_draw(pages.G.HERE, self.app.graphics_tab.collect_draw())
        except Exception:
            pass

    def part_second(self, width):
        row = self.app.graphics_tab.second_row
        import launcher_core as core
        ready = bool(getattr(row, "path", None))
        self.heading("Second window (dualbox)", width)
        if row.status.get():
            self.note(row.status.get(), width, colour=self.pal.GOLD if not ready else self.pal.DIM)
        self.r_dropdown("Window", row.window.get, list(core.WINDOW_MODES.values()), lambda v: (row.window.set(v), row.save()),
                        "Fullscreen, a window, or a window without borders.", on=ready)
        self.r_pair("Screen", row.v["screen_w"], row.v["screen_h"], "The second window's size.", after=row.save, on=ready)
        self.r_pair("Menu", row.v["menu_w"], row.v["menu_h"], "The size its menus are drawn at.", after=row.save, on=ready,
                    buttons=[("Match screen", row.match_menu, ready)])

    def part_controller(self, width):
        pad = self.app.pad_tab
        import launcher_gamepad as gp
        self.heading("Set up", width)
        self.r_toggle("Set up my controller here", pad.managed, "Off = the game keeps what FFXI's own gamepad tool saved. "
                      "The dualbox window keeps its own.", command=pad.refresh)
        if not pad.managed.get():
            self.note("Switch it on to choose your controller and its buttons here.", width)
            self.r_buttons("FFXI's own gamepad tool", [("Open it", lambda: pages.G.GraphicsTab.open_pad_config(pad), True)],
                           "Opens FFXiPadConfig.exe from the game folder.")
            return
        self.heading("Your controller", width)
        self.r_dropdown("Controller", pad.kind.get, [n for _k, n in gp.CONTROLLERS], lambda v: (pad.kind.set(v), pad.kind_changed()),
                        pad.hint.cget("text"))
        self.r_toggle("Use a controller", pad.enabled, "Off: keyboard only, and no controller search, which can stutter.")
        self.r_toggle("PlayStation pad through Steam Input or DS4Windows", pad.steam, "For PlayStation pads only.",
                      command=pad.layout_changed, on=enabled(pad.steam_box))
        self.r_toggle("Confirm with the right face button (Nintendo's A, Japanese style)", pad.confirm_right, "", command=pad.layout_changed)
        self.r_toggle("Vibration", pad.vibration, "")
        self.r_toggle("Controller works while the game is in the background", pad.background, "")
        self.r_toggle("Invert camera up / down", pad.invert, "")
        if pad.hint.cget("text"):
            self.note(pad.hint.cget("text"), self.L["sheet_w"] - 12)
        self.heading("Buttons", width)
        for slot, name in gp.ACTIONS:
            box = pad.boxes[slot]
            self.r_dropdown(name, pad.action_vars[slot].get, list(box.cget("values")),
                            lambda v, s=slot: (pad.action_vars[s].set(v), pad.button_changed(s)), "")
        self.note("Sticks and D-pad: left stick moves, right stick turns the camera, D-pad moves in menus.", width)
        self.r_buttons("Start over, or use FFXI's own tool", [("Reset buttons", pad.reset_buttons, True),
                       ("FFXI's own gamepad tool", lambda: pages.G.GraphicsTab.open_pad_config(pad), True)], "")

    def part_shaders(self, width):
        g = self.app.gfx_tab
        self.heading("Status", width)
        self.r_status(g.status.get().replace("Status: ", ""), g.api.get())
        self.heading("Your files", width)
        self.note("Point these at the files you already use. The launcher copies them next to the game, keeps a backup of "
                  "anything of yours it would replace, and can switch them off or remove them again.", width)
        self.r_path("dgVoodoo folder", g.dg_var, lambda: g.browse(g.dg_var), "Has D3D8.dll and dgVoodoo.conf (the official download works too).")
        self.r_path("ReShade folder", g.rs_var, lambda: g.browse(g.rs_var), "Has dxgi.dll, ReShade.ini and your preset, and ideally a reshade-shaders folder.")
        self.r_path("Loader folder", g.target_var, lambda: g.browse(g.target_var), "Where the files go: the folder with xiloader.exe. Found automatically.")
        self.heading("Manage", width)
        self.r_buttons("Install, switch on or off", [("Install / update", g.install, True), ("Turn ON", lambda: g.toggle(True), True),
                                                    ("Turn OFF", lambda: g.toggle(False), True)], "Install / update keeps your current ReShade and dgVoodoo settings.")
        self.r_buttons("Reset or remove", [("Reset settings", g.reset, True), ("Uninstall", g.uninstall, True)],
                       "Reset settings replaces your settings with the source files.")
        self.r_buttons("Shaders", [("Add shaders...", g.add_shaders, True), ("Check shaders", g.check_shaders, True),
                                   ("Fix search paths", g.fix_paths, True)], "Find, check and fix ReShade's shader folders.")
        self.r_buttons("More", [("dgVoodoo settings", g.open_cpl, True), ("Open folder", g.open_target, True)], "")
        results = text_box_words(g.log)
        if results:
            self.heading("Results", width)
            self.note(results, width, colour=self.pal.FG, mono=True)
        self.note("Close the game before installing, switching or removing (Windows locks the files while it runs). If another "
                  "launcher also manages these files, use only one launcher at a time.", width)

    def part_dlss(self, width):
        page = self.real_pages().get("DLSS 5")
        self.real_widgets(page, width)

    def part_mods(self, width):
        """(2026-12-15) the MODS page (launcher_mods.py) laid out by hand: its explanations, the "Hold updates" switch,
        a glass card for each mod (its coloured light, name, status, what it does, an ON/OFF switch for Turn on / Turn
        off, its other buttons), the messages, then the page's own buttons. Everything is read from the real page and
        every click is that page's own button, so the mods work exactly as they do there."""
        page = self.real_pages().get("Mods")
        if page is None:
            return
        kids = [k for k in page.winfo_children() if shown(k)]
        rows = next((k for k in kids if isinstance(k, tk.Frame) and not any(isinstance(b, BUTTONS) for b in k.winfo_children())), None)
        bottom = next((k for k in reversed(kids) if isinstance(k, tk.Frame) and any(isinstance(b, BUTTONS) for b in k.winfo_children())), None)
        for kid in kids:
            if is_label(kid) and label_words(kid):
                self.note(label_words(kid), width)
            elif isinstance(kid, CHECKS) and text_of(kid):
                self.r_real(text_of(kid), [kid], "")
        self.heading("Your mods", width)
        cards = [b for b in (rows.winfo_children() if rows is not None else []) if shown(b) and isinstance(b, tk.Frame)]
        for box in cards:
            self.r_mod(box, width)
        if rows is not None and not cards:
            for label in rows.winfo_children():
                if is_label(label) and label_words(label):
                    self.note(label_words(label), width, colour=self.pal.FG)
        for kid in kids:
            if isinstance(kid, tk.Text):
                words = text_box_words(kid)
                if words:
                    self.heading("Messages", width)
                    self.note(words, width, colour=self.pal.FG, mono=True)
        if bottom is not None:
            self.heading("Add and update", width)
            buttons = [b for b in bottom.winfo_children() if isinstance(b, BUTTONS) and shown(b)]
            adding = [b for b in buttons if text_of(b).startswith("Add")]
            rest = [b for b in buttons if b not in adding]
            if adding:
                self.r_buttons("Add a mod", [(text_of(b), b.invoke, enabled(b)) for b in adding], "A mod.json or a .zip with one in it, or a mod's GitHub repo.")
            if rest:
                self.r_buttons("Updates", [(text_of(b), b.invoke, enabled(b)) for b in rest], "")

    def r_mod(self, box, width):
        """One mod as a glass card, from its box on the real page (head: light + title; status; description; buttons)."""
        s, pal = self.sheet, self.pal
        parts = [k for k in box.winfo_children() if shown(k)]
        head = next((k for k in parts if isinstance(k, tk.Frame) and any(is_label(x) for x in k.winfo_children())), None)
        bar = next((k for k in parts if isinstance(k, tk.Frame) and any(isinstance(x, BUTTONS) for x in k.winfo_children())), None)
        head_labels = [x for x in (head.winfo_children() if head is not None else []) if is_label(x)]
        light = head_labels[0] if head_labels and label_words(head_labels[0]) in ("\u25cf", "●") else None
        title = " ".join(label_words(x) for x in head_labels if x is not light)
        lines = [k for k in parts if is_label(k) and label_words(k)]
        status, desc = (lines[0], lines[1:]) if lines else (None, [])
        buttons = [b for b in (bar.winfo_children() if bar is not None else []) if isinstance(b, BUTTONS) and shown(b)]
        switch = next((b for b in buttons if text_of(b) in ("Turn on", "Turn off")), None)
        others = [b for b in buttons if b is not switch]
        text_w = width - 28 - (80 if switch is not None else 0)
        words = "\n".join(label_words(k) for k in desc)
        probe = s.create_text(0, 0, text=words, font=self.f[9], width=text_w, anchor="nw")
        desc_h = s.bbox(probe)[3] + 4 if words else 0
        s.delete(probe)
        height = 34 + 20 + desc_h + (40 if others else 8)
        key = f"o{len(self.rows_art)}"
        y = self.y + 4
        normal = self.photo(("orow", width, height), lambda: cr.glass((width, height), pal.PANEL, 205, 128, edge=pal.FG, edge_alpha=16), master=s)
        lit = self.photo(("orowlit", width, height), lambda: cr.glass((width, height), cr.mix(pal.PANEL, pal.GLOW, 0.22), 225, 150,
                                                                       edge=pal.GLOW, edge_alpha=140), master=s)
        tag = f"row:{key}"
        art = s.create_image(0, y, image=lit if self.hover == key else normal, anchor="nw", tags=("content", tag))
        s.tag_bind(tag, "<Enter>", lambda e: (self.set_hover(key), self.say(words or title)))
        self.rows_art[key] = (art, normal, lit)
        colour = str(light.cget("fg")) if light is not None else pal.DIM
        s.create_oval(14, y + 12, 26, y + 24, fill=colour, outline=cr.mix(colour, pal.FG, 0.35), tags=("content", tag))
        s.create_oval(11, y + 9, 29, y + 27, fill="", outline=cr.mix(pal.PANEL, colour, 0.45), tags=("content", tag))
        s.create_text(36, y + 18, text=title, anchor="w", fill=pal.FG, font=(pal.font, 11, "bold"), width=text_w - 24, tags=("content", tag))
        if switch is not None:
            self.drawn.add(str(switch))
            self.toggle(width - 12, y + 18, text_of(switch) == "Turn off", lambda b=switch: self.act(b.invoke), enabled=enabled(switch), tag=tag)
        if status is not None:
            fg = str(status.cget("fg"))
            s.create_text(36, y + 36, text=label_words(status), anchor="nw", width=text_w - 24, font=self.f[9],
                          fill=fg if fg.lower() != str(w.DIM).lower() else pal.DIM, tags=("content", tag))
        if words:
            s.create_text(36, y + 56, text=words, anchor="nw", width=text_w - 24, fill=pal.DIM, font=self.f[9], tags=("content", tag))
        x = 36
        for b in others:
            self.drawn.add(str(b))
            bw = self.f_bold.measure(text_of(b)) + 30
            if x + bw > width - 12:
                break
            self.button(x + bw, y + height - 22, text_of(b), lambda b=b: self.act(b.invoke), enabled(b), tag)
            x += bw + 8
        self.y = y + height

    def part_addons(self, width):
        self.list_part("Addons", width)

    def part_plugins(self, width):
        self.list_part("Plugins", width)

    def part_downloads(self, width):
        """(2026-12-12, the user: Downloads was "all over the place") the old Other page lays every tool out in ONE grid, two
        grid rows a tool (name, status, buttons, home page / credits, more buttons), so it cannot be read as boxes: the
        tools are taken from that grid by their grid rows, and each one is drawn as its own row, in three groups."""
        app = self.app
        page = self.real_pages().get("Other")
        bar = [k for k in descendants(page) if isinstance(k, BUTTONS) and text_of(k) in ("Refresh", "Check for newer versions")] \
            if page is not None else []
        if bar:
            self.r_real("The list", bar, "Check for newer versions looks at each author's release page; nothing is installed without you.")
        tools = self.grid_tools(getattr(app, "dl_rows", None))
        groups = [("Always kept up to date", lambda t: "always kept" in t["state"].lower() or "missing" in t["state"].lower()),
                  ("Local AI", lambda t: "ollama" in t["name"].lower() or "ai model" in t["name"].lower()),
                  ("Optional", lambda t: True)]
        placed = set()
        for title, belongs in groups:
            mine = [t for t in tools if t["name"] not in placed and belongs(t)]
            if not mine:
                continue
            self.heading(title, width)
            for tool in mine:
                placed.add(tool["name"])
                self.r_download(tool, width)
        if not tools:
            self.note("Nothing to list: thirdparty.json could not be read, or there is nothing to download.", width)

    def grid_tools(self, rows):
        """The tools of the old Other page's grid: [{name, state, info, buttons, link}] in order."""
        if rows is None:
            return []
        found = {}
        try:
            kids = [k for k in rows.winfo_children() if shown(k) and k.winfo_manager() == "grid"]
        except tk.TclError:
            return []
        for kid in kids:
            info = kid.grid_info()
            r, c = int(info.get("row", 0)), int(info.get("column", 0))
            found.setdefault(r // 2, []).append((r % 2, c, kid))
        tools = []
        for number in sorted(found):
            cells = sorted(found[number], key=lambda x: (x[0], x[1]))
            name = next((k for half, c, k in cells if half == 0 and c == 0 and is_label(k)), None)
            state = next((k for half, c, k in cells if half == 0 and c == 1 and is_label(k)), None)
            info = next((k for half, c, k in cells if half == 1 and c == 0 and is_label(k)), None)
            link = next((k for half, c, k in cells if is_link(k)), None)
            buttons = [k for half, c, k in cells if isinstance(k, BUTTONS)]
            if name is None:
                continue
            tools.append({"name": label_words(name), "state": label_words(state) if state is not None else "",
                          "info": label_words(info) if info is not None else "", "buttons": buttons, "link": link})
        return tools

    def r_download(self, tool, width):
        """One tool: its name and a status tag, who made it and its note under them; its buttons in the same column on
        every row (two lines when it has more than two), its home page always in the same place at the right."""
        s, pal = self.sheet, self.pal
        link_w = self.f[9].measure("home page") + 8
        column = 330                                           # the buttons' column, the same on every row
        text_w = width - 28 - column - 16
        sizes = [self.f_bold.measure(text_of(b)) + 30 for b in tool["buttons"]]
        lines, x, place = 1, 0, []
        room = column - link_w - 12
        for button, size in zip(tool["buttons"], sizes):
            if x and x + size > room:
                lines, x = lines + 1, 0
            place.append((lines - 1, x, size, button))
            x += size + 8
        state = tool["state"]
        installed = state.lower().startswith("installed")
        import re
        state = state.replace("  -  always kept installed and up to date", "  ·  always kept up to date")
        state = re.sub(r"\b([0-9a-f]{7})[0-9a-f]{25,}\b", r"\1", state)          # a 40-letter version code: its first 7, as git shows it
        words = tool["info"]
        probe = s.create_text(0, 0, text=words, font=self.f[9], width=text_w, anchor="nw")
        words_h = s.bbox(probe)[3] if words else 0
        s.delete(probe)
        probe = s.create_text(0, 0, text=state.upper(), font=(pal.font, 7, "bold"), width=text_w, anchor="nw")
        state_h = s.bbox(probe)[3] if state else 0
        s.delete(probe)
        height = max(48, 10 + 18 + state_h + 4 + words_h + 10, lines * 36 + 14)
        key = f"o{len(self.rows_art)}"
        y = self.y + 3
        normal = self.photo(("orow", width, height), lambda: cr.glass((width, height), pal.PANEL, 205, 128, edge=pal.FG, edge_alpha=16), master=s)
        lit = self.photo(("orowlit", width, height), lambda: cr.glass((width, height), cr.mix(pal.PANEL, pal.GLOW, 0.22), 225, 150,
                                                                       edge=pal.GLOW, edge_alpha=140), master=s)
        tag = f"row:{key}"
        art = s.create_image(0, y, image=lit if self.hover == key else normal, anchor="nw", tags=("content", tag))
        s.tag_bind(tag, "<Enter>", lambda e: (self.set_hover(key), self.say(words or tool["name"])))
        self.rows_art[key] = (art, normal, lit)
        s.create_text(14, y + 10, text=tool["name"], anchor="nw", fill=pal.FG, font=(pal.font, 10, "bold"), width=text_w, tags=("content", tag))
        top = y + 10 + 18
        if state:
            s.create_text(14, top, text=state.upper(), anchor="nw", fill=pal.GLOW if installed else pal.OFF, font=(pal.font, 7, "bold"),
                          width=text_w, tags=("content", tag))
            top += state_h + 4
        if words:
            s.create_text(14, top, text=words, anchor="nw", width=text_w, fill=pal.DIM, font=self.f[9], tags=("content", tag))
        right = width - 12
        first_mid = y + 24
        if tool["link"] is not None:
            self.real_control("one", tool["link"], right, first_mid, link_w, tag)
        right -= link_w + 12
        for line, x, size, button in place:
            self.real_control("one", button, right - x, first_mid + line * 36, size, tag)
        self.y = y + height

    def read_blocks(self, key):
        page = self.real_pages().get({"addons": "Addons", "plugins": "Plugins", "downloads": "Other", "dlss": "DLSS 5"}.get(key, key))
        return find_blocks(page) if page is not None else []

    def list_part(self, page_name, width):
        """Addons, Plugins, Downloads: their own controls in order, then the rows read from them, grouped as they come."""
        page = self.real_pages().get(page_name)
        if page is None:
            return
        self.real_widgets(page, width)

    # ----- a real page, read in order: labels, controls, rows (DLSS 5, lists, downloads) -----
    def real_widgets(self, page, width, skip=()):
        if page is None:
            return
        _TOOL.clear()
        pending = {"label": "", "inputs": [], "hints": []}
        group = [None]

        def flush():
            if pending["inputs"]:
                self.r_real(pending["label"], pending["inputs"], " ".join(pending["hints"]))
            elif pending["label"]:
                self.note(pending["label"], width)
            pending.update(label="", inputs=[], hints=[])

        consumed = set(skip)

        def light_cell(frame):
            labels = [k for k in frame.winfo_children() if shown(k)] if isinstance(frame, (tk.Frame, ttk.Frame)) else []
            return len(labels) == 2 and all(is_label(k) for k in labels) and label_words(labels[0]) in ("\u25cf", "●")

        def pair_cell(frame):
            labels = [k for k in frame.winfo_children() if shown(k)] if isinstance(frame, (tk.Frame, ttk.Frame)) else []
            return (len(labels) == 2 and all(is_label(k) and not is_link(k) and k not in consumed for k in labels) and not light_cell(frame)
                    and 0 < len(label_words(labels[1])) <= 25 and label_words(labels[0]))

        def walk(widget):
            try:
                kids = [k for k in widget.winfo_children() if shown(k)]
            except tk.TclError:
                return
            try:
                if any(k.winfo_manager() == "grid" for k in kids):
                    kids.sort(key=lambda k: (int(k.grid_info().get("row", 0)), int(k.grid_info().get("column", 0)))
                              if k.winfo_manager() == "grid" else (0, 0))
            except tk.TclError:
                pass
            # (2026-12-15) a row of status lights ("●" + a name, e.g. the Logs page's game servers): one row of dots
            if sum(1 for k in kids if is_label(k) and label_words(k) in ("\u25cf", "●")) >= 2:
                flush()
                self.r_lights(kids)
                return
            for index, kid in enumerate(kids):
                if kid in consumed:
                    continue
                if light_cell(kid):                    # (2026-12-15) "●" + a name, side by side: one row of lights
                    flush()
                    cells = [k for k in kids if light_cell(k)]
                    consumed.update(cells)
                    self.r_lights([x for c in cells for x in c.winfo_children() if shown(x)])
                    continue
                if pair_cell(kid):                     # (2026-12-15) a value and its caption (About): one row
                    flush()
                    value, caption = [k for k in kid.winfo_children() if shown(k)]
                    self.r_value(label_words(caption), label_words(value))
                    continue
                # (2026-12-15) the launcher's own ON/OFF switch (launcher_widgets.Switch): a toggle, its label beside it
                if isinstance(kid, w.Switch):
                    flush()
                    near = [k for k in kids[index + 1:] + kids[:index] if is_label(k) and label_words(k) and k not in consumed]
                    if near:
                        consumed.add(near[0])
                    self.drawn.add(str(kid))
                    self.r_toggle(label_words(near[0]) if near else " ", kid.variable, "", command=kid.command, on=kid.enabled)
                    continue
                if isinstance(kid, (tk.Frame, ttk.Frame)) and is_item(kid):
                    flush()
                    self.r_item(item_block(kid), width)
                    continue
                if isinstance(kid, (tk.Frame, ttk.Frame)) and is_tool(kid):
                    flush()
                    if group[0] != "tools":
                        group[0] = "tools"
                    self.r_tool(tool_block(kid), width)
                    continue
                if isinstance(kid, tk.Text):
                    flush()
                    words = text_box_words(kid)
                    if words:
                        if getattr(self, "_heading_at", -999) < self.y - 4:
                            self.heading("Results", width)
                        self.note(words, width, colour=self.pal.FG, mono=True)
                    continue
                if isinstance(kid, CHECKS) and text_of(kid):
                    flush()
                    self.r_real(text_of(kid), [kid], "")
                    continue
                if isinstance(kid, RADIOS + BUTTONS + (ttk.Combobox, tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox)) or is_link(kid):
                    pending["inputs"].append(kid)
                    continue
                if is_label(kid):
                    words = label_words(kid)
                    if not words:
                        continue
                    nxt = next((k for k in kids[index + 1:] if not (is_label(k) and not is_link(k) and not label_words(k))), None)
                    takes = nxt is not None and (isinstance(nxt, RADIOS + BUTTONS + (ttk.Combobox, tk.Entry, ttk.Entry)) or is_link(nxt)) \
                        and not (isinstance(nxt, CHECKS) and text_of(nxt))
                    bold = "bold" in str(kid.cget("font"))
                    if takes:
                        flush()
                        pending["label"] = words.rstrip(":")
                    elif pending["inputs"]:
                        pending["hints"].append(words)
                    else:
                        flush()
                        if bold and len(words) <= 40 and not words.endswith("."):
                            self.heading(words, width)
                        else:
                            self.note(words, width, colour=self.pal.GLOW if str(kid.cget("fg")).lower() in (str(w.GOLD).lower(),) else None)
                    continue
                flush()
                walk(kid)
            flush()

        walk(page)

    def r_value(self, label, value):
        """(2026-12-15) a caption on the left, its value on the right (About: Launcher and kit ... v0.4.28)."""
        y, mid, tag, right = self.row(label, "", min(420, self.f_bold.measure(value) + 10))
        self.sheet.create_text(right, mid, text=value, anchor="e", fill=self.pal.FG, font=(self.pal.font, 10, "bold"),
                               tags=("content", tag))

    def r_lights(self, kids):
        """(2026-12-15) status lights in one row: a coloured dot and its name, as the real page colours them."""
        s, pal = self.sheet, self.pal
        lights, pending = [], None
        for kid in kids:
            words = label_words(kid) if is_label(kid) else ""
            if words in ("\u25cf", "●"):
                pending = str(kid.cget("fg"))
            elif words and pending is not None:
                lights.append((pending, words))
                pending = None
        y, mid, tag, right = self.row(" ", "", 10)
        x = 16
        for colour, name in lights:
            s.create_oval(x, mid - 6, x + 12, mid + 6, fill=colour, outline=cr.mix(colour, pal.FG, 0.3), tags=("content", tag))
            item = s.create_text(x + 18, mid, text=name, anchor="w", fill=pal.FG, font=self.f[9], tags=("content", tag))
            x = s.bbox(item)[2] + 22

    # ----- rows -----
    def note(self, text, width=None, colour=None, mono=False):
        width = width or (self.L["sheet_w"] - 12)
        font = ("Consolas", 9) if mono else self.f[9]
        item = self.sheet.create_text(12, self.y + 4, text=text, anchor="nw", fill=colour or self.pal.DIM, font=font,
                                      width=width - 24, tags="content")
        self.y = self.sheet.bbox(item)[3] + 4

    def heading(self, text, width):
        s, pal = self.sheet, self.pal
        self.y += 10
        bar = self.photo(("gtitle", width), lambda: cr.glass((width, 30), pal.GLOW, 52, 0, bottom=(pal.GLOW, 82)), master=s)
        s.create_image(0, self.y, image=bar, anchor="nw", tags="content")
        s.create_text(12, self.y + 15, text=text.upper(), anchor="w", fill=cr.mix(pal.FG, pal.BG, 0.2), font=self.f_bold, tags="content")
        self.y += 32
        self._heading_at = self.y

    def row(self, label, tip, controls_w, on=True, lines=1, extra_h=0):
        """A row panel: the label on the left (wrapped beside the controls), its hint under it; returns (y, mid, tag)."""
        s, pal = self.sheet, self.pal
        width = self.L["sheet_w"] - 12
        label_w = max(140, width - 28 - controls_w - 16)
        probe = s.create_text(0, 0, text=label, font=self.f[10], width=label_w, anchor="nw")
        label_h = s.bbox(probe)[3]
        s.delete(probe)
        hint_h = 0
        if tip:
            probe = s.create_text(0, 0, text=tip, font=self.f[9], width=label_w, anchor="nw")
            hint_h = s.bbox(probe)[3] + 2
            s.delete(probe)
        height = max(40, 14 + label_h + hint_h + 10, lines * 36 + 8) + extra_h
        key = f"o{len(self.rows_art)}"
        y = self.y + 3
        normal = self.photo(("orow", width, height), lambda: cr.glass((width, height), pal.PANEL, 205, 128, edge=pal.FG, edge_alpha=16), master=s)
        lit = self.photo(("orowlit", width, height), lambda: cr.glass((width, height), cr.mix(pal.PANEL, pal.GLOW, 0.22), 225, 150,
                                                                       edge=pal.GLOW, edge_alpha=140), master=s)
        tag = f"row:{key}"
        item = s.create_image(0, y, image=lit if self.hover == key else normal, anchor="nw", tags=("content", tag))
        s.tag_bind(tag, "<Enter>", lambda e: (self.set_hover(key), self.say(tip or label)))
        self.rows_art[key] = (item, normal, lit)
        block_h = label_h + hint_h
        top = y + max(10, (height - block_h) // 2) if lines == 1 else y + 12
        s.create_text(14, top, text=label, anchor="nw", width=label_w, fill=pal.FG if on else cr.mix(pal.FG, pal.BG, 0.5),
                      font=self.f[10], tags=("content", tag))
        if tip:
            s.create_text(14, top + label_h + 2, text=tip, anchor="nw", width=label_w, fill=pal.DIM, font=self.f[9], tags=("content", tag))
        self.y = y + height
        return y, y + (height // 2 if lines == 1 else 22), tag, width - 12

    def r_toggle(self, label, var, tip, command=None, on=True):
        y, mid, tag, right = self.row(label, tip, 80, on)
        value = w.is_on(var.get())

        def flip():
            var.set(not value if isinstance(var, tk.BooleanVar) else ("0" if value else "1"))
            if command is not None:
                command()

        self.toggle(right, mid, value, lambda: self.act(flip), enabled=on, tag=tag)

    def r_slider(self, label, var, lo, hi, step, integer, unit, tip, save=None):
        y, mid, tag, right = self.row(label, tip, 270)
        if save is not None and not getattr(var, "_crystal_saving", False):
            var.trace_add("write", lambda *_a: save())
            var._crystal_saving = True
        self.slider(right, mid, var, {"kind": "plain", "lo": lo, "hi": hi, "step": step, "integer": integer, "unit": unit, "key": str(var)}, True, tag)

    def r_dropdown(self, label, get, values, pick, tip, buttons=(), on=True):
        widths = [self.f_bold.measure(t) + 30 for t, _c, _e in buttons]
        dd_w = min(300, max(170, max((self.f[9].measure(str(v)) for v in values), default=100) + 46))
        y, mid, tag, right = self.row(label, tip, dd_w + sum(b + 8 for b in widths), on)
        for (text, command, ok), bw in zip(reversed(list(buttons)), reversed(widths)):
            self.button(right, mid, text, lambda c=command: self.act(c), ok and on, tag)
            right -= bw + 8
        self.dropdown(right, mid, dd_w, str(get()), list(values), pick, on, tag)

    def r_pair(self, label, var_a, var_b, tip, after=None, buttons=(), on=True):
        widths = [self.f_bold.measure(t) + 30 for t, _c, _e in buttons]
        y, mid, tag, right = self.row(label, tip, 70 * 2 + 24 + sum(b + 8 for b in widths), on)
        for (text, command, ok), bw in zip(reversed(list(buttons)), reversed(widths)):
            self.button(right, mid, text, lambda c=command: self.act(c), ok and on, tag)
            right -= bw + 8
        self.box(right - 70, mid, var_b, 70, on, after, tag)
        self.sheet.create_text(right - 70 - 12, mid, text="×", fill=self.pal.DIM, font=self.f[10], tags=("content", tag))
        self.box(right - 70 - 24 - 70, mid, var_a, 70, on, after, tag)

    def r_path(self, label, var, browse, tip):
        bw = self.f_bold.measure("Browse...") + 30
        y, mid, tag, right = self.row(label, tip, 250 + 8 + bw)
        self.button(right, mid, "Browse...", lambda: self.act(browse), True, tag)
        self.box(right - bw - 8 - 250, mid, var, 250, True, None, tag)

    def r_buttons(self, label, buttons, tip):
        widths = [self.f_bold.measure(t) + 30 for t, _c, _e in buttons]
        room = int((self.L["sheet_w"] - 12) * 0.62)
        lines, x = 1, 0
        for bw in widths:
            if x and x + bw > room:
                lines, x = lines + 1, 0
            x += bw + 8
        y, mid, tag, right = self.row(label, tip, min(room, sum(b + 8 for b in widths)), True, lines=lines)
        line, x = 0, 0
        for (text, command, ok), bw in zip(reversed(list(buttons)), reversed(widths)):
            if x and x + bw > room:
                line, x = line + 1, 0
            self.button(right - x, y + 22 + line * 36 if lines > 1 else mid, text, lambda c=command: self.act(c), ok, tag)
            x += bw + 8

    def r_status(self, text, tip):
        y, mid, tag, right = self.row("Status", tip, min(360, self.f_bold.measure(text) + 10))
        self.sheet.create_text(right, mid, text=text, anchor="e", fill=self.pal.GLOW, font=(self.pal.font, 10, "bold"), tags=("content", tag))

    def r_real(self, label, inputs, tip):
        """A row of real controls (DLSS 5, the lists' own choices, the World monitor): each crystal control works the real one."""
        groups, seen = [], set()
        for widget in inputs:
            if isinstance(widget, RADIOS):
                var = str(widget.cget("variable"))
                if var in seen:
                    continue
                seen.add(var)
                groups.append(("radio", [r for r in inputs if isinstance(r, RADIOS) and str(r.cget("variable")) == var]))
            else:
                groups.append(("one", widget))
        sizes = [self.real_size(kind, item) for kind, item in groups]
        room = int((self.L["sheet_w"] - 12) * 0.66)
        lines, line, used = [], [], 0                  # (2026-12-15) a row that does not fit wraps onto more lines
        for group, size in zip(groups, sizes):
            if line and used + size + 8 > (room if not lines else self.L["sheet_w"] - 40):
                lines.append(line)
                line, used = [], 0
            line.append((group, size))
            used += size + 8
        lines.append(line)
        for n, line in enumerate(lines):
            y, mid, tag, right = self.row((label or " ") if n == 0 else " ", tip if n == 0 else "",
                                          min(room if n == 0 else self.L["sheet_w"] - 40, sum(s + 8 for _g, s in line)))
            for ((kind, item), size) in reversed(line):
                self.real_control(kind, item, right, mid, size, tag)
                right -= size + 8

    def real_size(self, kind, item):
        if kind == "radio":
            return sum(self.f_bold.measure(text_of(r)) + 24 for r in item) + 6
        if isinstance(item, CHECKS):
            return 80
        if isinstance(item, ttk.Combobox):
            return min(300, max(170, max((self.f[9].measure(str(v)) for v in item.cget("values")), default=100) + 46))
        if isinstance(item, (tk.Spinbox, ttk.Spinbox)):
            return 70
        if isinstance(item, (tk.Entry, ttk.Entry)):
            return 250
        if is_link(item):
            return self.f[9].measure(label_words(item)) + 10
        return self.f_bold.measure(text_of(item) or "Open") + 30

    def real_control(self, kind, item, right, mid, size, tag):
        s, pal = self.sheet, self.pal
        self.drawn.update(str(x) for x in (item if kind == "radio" else [item]))     # the tests look at what was drawn
        if kind == "radio":
            var = tk.StringVar(self, value=str(item[0].getvar(str(item[0].cget("variable")))))
            options = [(str(r.cget("value")), text_of(r)) for r in item]
            var.trace_add("write", lambda *_a, g=item, v=var: self.pick_radio(g, v.get()))
            self.choice(right, mid, var, options, all(enabled(r) for r in item), tag)
            return
        on = enabled(item)
        if isinstance(item, CHECKS):
            self.toggle(right, mid, checked(item), lambda: self.act(item.invoke), enabled=on, tag=tag)
        elif isinstance(item, ttk.Combobox):
            self.dropdown(right, mid, size, item.get() or "Pick one", [str(v) for v in item.cget("values")],
                          lambda v: (item.set(v), item.event_generate("<<ComboboxSelected>>")), on, tag)
        elif isinstance(item, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox)):
            name = str(item.cget("textvariable"))
            if name:
                # (2026-12-12, Hurami: the DLSS 5 Install button stayed off with both files picked) a second Python
                # variable under the real one's name must never be thrown away: when Python frees it, Tk unsets the
                # variable and the real page stops hearing its changes. One per name, kept for the page's life.
                kept = self.__dict__.setdefault("_real_vars", {})
                if name not in kept:
                    kept[name] = tk.StringVar(self, name=name)
                self.box(right - size, mid, kept[name], size, on, None, tag)
        elif is_link(item):
            words = label_words(item)
            link = s.create_text(right, mid, text=words, anchor="e", fill=pal.GLOW if on else pal.DIM, font=(pal.font, 9, "underline"),
                                 tags=("content", tag))
            s.tag_bind(link, "<Button-1>", lambda e: self.act(lambda: item.event_generate("<Button-1>")))
            s.tag_bind(link, "<Enter>", lambda e: s.configure(cursor="hand2"))
            s.tag_bind(link, "<Leave>", lambda e: s.configure(cursor=""))
        else:
            self.button(right, mid, text_of(item) or "Open", lambda: self.act(item.invoke), on, tag)

    def pick_radio(self, group, value):
        for radio in group:
            if str(radio.cget("value")) == value:
                self.act(radio.invoke)
                return

    def r_item(self, block, width):
        """An add-on or plugin: name, version and author, what it does; its links and buttons; its switch."""
        s, pal = self.sheet, self.pal
        actions = block["actions"]
        sizes = [self.real_size("one", a) for a in actions]
        right_w = 80 + sum(z + 8 for z in sizes)
        text_w = width - 28 - right_w
        place = [(0, 52 + sum(z + 8 for z in sizes[:i]), z, a) for i, (a, z) in enumerate(zip(actions, sizes))]
        narrow = text_w < 160 and len(actions) > 1
        if narrow:      # (2026-12-15) a narrow window or large text: the buttons on more lines, the words keep their room
            room = int(width * 0.55)
            place, line, x = [], 0, 52
            for action, size in zip(actions, sizes):
                if x > (52 if line == 0 else 0) and x + size > room:
                    line, x = line + 1, 0
                place.append((line, x, size, action))
                x += size + 8
            right_w = max(x + z for _l, x, z, _a in place) + 16
            text_w = width - 28 - right_w
        desc = block["desc"]
        meta_line = "  ".join(filter(None, [block["meta"]] + block["tags"]))
        name_w = self.sheet_font_bold_w(block["name"])
        meta_under = narrow and meta_line and text_w - name_w - 10 < 110
        meta_h = 0
        if meta_under:
            probe = s.create_text(0, 0, text=meta_line, font=self.f[9], width=text_w, anchor="nw")
            meta_h = s.bbox(probe)[3] + 2
            s.delete(probe)
        probe = s.create_text(0, 0, text=desc, font=self.f[9], width=text_w, anchor="nw")
        desc_h = s.bbox(probe)[3] if desc else 0
        s.delete(probe)
        height = max(44, 28 + meta_h + desc_h + 8, (max(l for l, *_r in place) + 1) * 36 + 12 if narrow else 0)
        key = f"o{len(self.rows_art)}"
        y = self.y + 3
        normal = self.photo(("orow", width, height), lambda: cr.glass((width, height), pal.PANEL, 205, 128, edge=pal.FG, edge_alpha=16), master=s)
        lit = self.photo(("orowlit", width, height), lambda: cr.glass((width, height), cr.mix(pal.PANEL, pal.GLOW, 0.22), 225, 150,
                                                                       edge=pal.GLOW, edge_alpha=140), master=s)
        tag = f"row:{key}"
        art = s.create_image(0, y, image=lit if self.hover == key else normal, anchor="nw", tags=("content", tag))
        s.tag_bind(tag, "<Enter>", lambda e: (self.set_hover(key), self.say(desc or block["name"])))
        self.rows_art[key] = (art, normal, lit)
        name = s.create_text(14, y + 8, text=block["name"], anchor="nw", fill=pal.FG, font=(pal.font, 10, "bold"), tags=("content", tag))
        if meta_under:
            s.create_text(14, y + 28, text=meta_line, anchor="nw", fill=pal.DIM, font=self.f[9], width=text_w, tags=("content", tag))
        elif meta_line:
            s.create_text(s.bbox(name)[2] + 10, y + 10, text=meta_line, anchor="nw", fill=pal.DIM, font=self.f[9], width=max(60, text_w - s.bbox(name)[2]),
                          tags=("content", tag))
        if desc:
            s.create_text(14, y + 28 + meta_h, text=desc, anchor="nw", width=text_w, fill=pal.DIM, font=self.f[9], tags=("content", tag))
        mid = y + 22
        right = width - 12
        check = block["check"]
        self.drawn.add(str(check))
        self.toggle(right, mid, checked(check), lambda: self.act(check.invoke), enabled=enabled(check), tag=tag, word=False)
        for line, x, size, action in place:
            self.real_control("one", action, right - x, mid + line * 36, size, tag)
        self.y = y + height

    def sheet_font_bold_w(self, words):
        """How wide words are in the add-on name's lettering (bold, 10)."""
        probe = self.sheet.create_text(0, 0, text=words, font=(self.pal.font, 10, "bold"), anchor="nw")
        width = self.sheet.bbox(probe)[2]
        self.sheet.delete(probe)
        return width

    def r_tool(self, block, width):
        """A download: name and state, who made it, what it does; its buttons and links (on two lines when needed)."""
        s, pal = self.sheet, self.pal
        actions = block["actions"]
        sizes = [self.real_size("one", a) for a in actions]
        room = int(width * 0.46)
        lines, x, place = 1, 0, []
        for action, size in zip(reversed(actions), reversed(sizes)):
            if x and x + size > room:
                lines, x = lines + 1, 0
            place.append((lines - 1, x, size, action))
            x += size + 8
        right_w = max((x + z for _l, x, z, _a in place), default=0) + 16
        text_w = width - 28 - right_w
        words = " ".join(filter(None, [block["desc"], block["by"]]))
        probe = s.create_text(0, 0, text=words, font=self.f[9], width=text_w, anchor="nw")
        words_h = s.bbox(probe)[3] if words else 0
        s.delete(probe)
        height = max(48, 28 + words_h + 8, lines * 36 + 12)
        key = f"o{len(self.rows_art)}"
        y = self.y + 3
        normal = self.photo(("orow", width, height), lambda: cr.glass((width, height), pal.PANEL, 205, 128, edge=pal.FG, edge_alpha=16), master=s)
        lit = self.photo(("orowlit", width, height), lambda: cr.glass((width, height), cr.mix(pal.PANEL, pal.GLOW, 0.22), 225, 150,
                                                                       edge=pal.GLOW, edge_alpha=140), master=s)
        tag = f"row:{key}"
        art = s.create_image(0, y, image=lit if self.hover == key else normal, anchor="nw", tags=("content", tag))
        s.tag_bind(tag, "<Enter>", lambda e: (self.set_hover(key), self.say(block["desc"] or block["name"])))
        self.rows_art[key] = (art, normal, lit)
        name = s.create_text(14, y + 8, text=block["name"], anchor="nw", fill=pal.FG, font=(pal.font, 10, "bold"), width=text_w, tags=("content", tag))
        if block["state"]:
            ok = "not installed" not in block["state"].lower()
            s.create_text(min(s.bbox(name)[2] + 10, 14 + text_w), y + 11, text=block["state"].upper(), anchor="nw",
                          fill=pal.GLOW if ok else pal.OFF, font=(pal.font, 7, "bold"), width=max(80, text_w - (s.bbox(name)[2] - 14) - 10),
                          tags=("content", tag))
        if words:
            s.create_text(14, y + 28, text=words, anchor="nw", width=text_w, fill=pal.DIM, font=self.f[9], tags=("content", tag))
        for line, x, size, action in place:
            self.real_control("one", action, width - 12 - x, y + 6 + line * 36 + 18, size, tag)
        self.y = y + height

    # ----- typing boxes: a real tk.Entry sharing the setting's own variable, kept between drawings (it keeps the cursor) -----
    def box(self, x, mid, var, width, on, after, tag):
        s, pal = self.sheet, self.pal
        key = str(var)
        entry = self.boxes.get(key)
        if entry is None or not entry.winfo_exists():
            entry = tk.Entry(s, textvariable=var)
            for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):     # the wheel over a box scrolls the page too
                entry.bind(wheel, self.wheel)
            if after is not None:
                entry.bind("<FocusOut>", lambda e: self.act(after))
                entry.bind("<Return>", lambda e: self.act(after))
            self.boxes[key] = entry
        entry.configure(bg=cr.mix(pal.BG, pal.PANEL, 0.35), fg=pal.FG, insertbackground=pal.FG, relief="flat", bd=0,
                        highlightthickness=1, highlightbackground=cr.mix(pal.BG, pal.FG, 0.25), highlightcolor=pal.GLOW,
                        disabledbackground=cr.mix(pal.BG, pal.PANEL, 0.35), disabledforeground=pal.DIM, font=self.f[9],
                        justify="center" if width <= 80 else "left", state="normal" if on else "disabled")
        s.create_window(x, mid, window=entry, anchor="w", width=width, height=24, tags=("content", tag))

    # ----- dropdowns: a pill; its list opens inside the page, under it (or above it near the bottom) -----
    def dropdown(self, right, mid, width, now, values, pick, on, tag):
        s, pal = self.sheet, self.pal
        h = 28
        art = self.photo(("dd", width, on), lambda: cr.rounded((width, h), h // 2, pal.BG, 175, outline=pal.FG, outline_alpha=60 if on else 30), master=s)
        x = right - width
        items = [s.create_image(x, mid - h // 2, image=art, anchor="nw", tags=("content", tag)),
                 s.create_text(x + 14, mid, text=now, anchor="w", fill=pal.FG if on else pal.DIM, font=self.f[9], width=width - 40,
                               tags=("content", tag)),
                 s.create_text(right - 14, mid, text="▾", anchor="e", fill=pal.GLOW if on else pal.DIM, font=self.f[10], tags=("content", tag))]
        if not on or not values:
            return
        for item in items:
            s.tag_bind(item, "<Button-1>", lambda e: self.open_menu(x, mid + h // 2 + 2, width, now, values, pick))
            s.tag_bind(item, "<Enter>", lambda e: s.configure(cursor="hand2"))
            s.tag_bind(item, "<Leave>", lambda e: s.configure(cursor=""))

    def open_menu(self, x, y, width, now, values, pick):
        s, pal = self.sheet, self.pal
        self.close_menu(redraw=False)
        row_h, pad = 26, 4
        width = max(width, max(self.f[9].measure(str(v)) for v in values) + 40)
        height = len(values) * row_h + pad * 2
        top = y
        view_bottom = s.canvasy(0) + self.L["sheet_h"]
        if top + height > view_bottom - 4:                        # no room below: open above the pill
            top = max(s.canvasy(0) + 4, y - 32 - height)
        x = min(x, self.L["sheet_w"] - 16 - width)
        panel = self.photo(("ddmenu", width, height), lambda: cr.rounded((width, height), 10, cr.mix(pal.PANEL2, pal.BG, 0.2), 248,
                                                                       outline=pal.GLOW, outline_alpha=150), master=s)
        s.create_image(x, top, image=panel, anchor="nw", tags=("menu",))
        lit = self.photo(("ddlit", width - 8), lambda: cr.rounded((width - 8, row_h - 2), 7, pal.GLOW, 70), master=s)
        for i, value in enumerate(values):
            ry = top + pad + i * row_h
            tag = f"menu:{i}"
            mark = s.create_image(x + 4, ry + 1, image=lit, anchor="nw", tags=("menu", tag), state="hidden")
            chosen = str(value) == str(now)
            s.create_text(x + 14, ry + row_h // 2, text=str(value), anchor="w", fill=pal.GLOW if chosen else pal.FG,
                          font=(pal.font, 9, "bold" if chosen else "normal"), tags=("menu", tag))
            s.tag_bind(tag, "<Enter>", lambda e, m=mark: s.itemconfigure(m, state="normal"))
            s.tag_bind(tag, "<Leave>", lambda e, m=mark: s.itemconfigure(m, state="hidden"))
            s.tag_bind(tag, "<Button-1>", lambda e, v=value: self.choose(pick, v))
        s.tag_raise("menu")
        # (2026-12-14, lilibun) a typing box (Screen resolution's two boxes under Window) is a real widget on the page,
        # and Tk always draws those above the page's own drawings, so the open list showed behind the boxes. Boxes
        # under the list are hidden while it is open and come back when it closes.
        hidden = []
        for item in s.find_overlapping(x, top, x + width, top + height):
            if s.type(item) == "window" and s.itemcget(item, "state") != "hidden":
                s.itemconfigure(item, state="hidden")
                hidden.append(item)
        self.menu = {"opened": self.clock(), "hidden": hidden}

    def show_hidden(self, menu):
        """Brings back the typing boxes an open list had hidden."""
        for item in (menu or {}).get("hidden", ()):
            try:
                self.sheet.itemconfigure(item, state="normal")
            except tk.TclError:
                pass

    def choose(self, pick, value):
        menu, self.menu = self.menu, None
        self.show_hidden(menu)
        self.sheet.delete("menu")
        self.act(lambda: pick(value))

    def close_menu(self, redraw=True):
        if self.menu is None:
            return
        menu, self.menu = self.menu, None
        self.show_hidden(menu)
        try:
            self.sheet.delete("menu")
        except tk.TclError:
            pass
        if redraw and self.dirty:
            self.dirty = False
            self.changed()

    def click_anywhere(self, event):
        """A click outside an open list closes it."""
        if self.menu is None or self.clock() - self.menu["opened"] < 0.15:
            return
        hit = self.sheet.find_overlapping(self.sheet.canvasx(event.x), self.sheet.canvasy(event.y),
                                          self.sheet.canvasx(event.x), self.sheet.canvasy(event.y))
        if not any("menu" in self.sheet.gettags(item) for item in hit):
            self.close_menu()

    # ----- Theme: the theme cards and the opening song (launcher_theme's own controls) -----
    def part_theme(self, width):
        import launcher_theme as theme
        s, pal = self.sheet, self.pal
        c = theme.controls(self.app)
        self.heading("Themes", width)
        cols, gap = 4, 10
        cw = (width - gap * (cols - 1)) // cols
        ch = 74
        for index, look in enumerate(c.themes):
            x, y = (index % cols) * (cw + gap), self.y + 4 + (index // cols) * (ch + gap)
            worn = look["key"] == c.worn
            shades = theme.shades_of(look)
            art = self.photo(("tcard", cw, worn), lambda worn=worn: cr.glass((cw, ch), cr.mix(pal.PANEL2, pal.GLOW, 0.25) if worn else pal.PANEL2,
                                                                       220, 160, edge=pal.GLOW if worn else pal.FG,
                                                                       edge_alpha=220 if worn else 34), master=s)
            tag = f"theme:{look['key']}"
            s.create_image(x, y, image=art, anchor="nw", tags=("content", tag))
            s.create_rectangle(x + 8, y + 8, x + cw - 8, y + 40, fill=shades["BG"], outline=shades["BORDER"], tags=("content", tag))
            s.create_rectangle(x + 14, y + 13, x + int(cw * 0.55), y + 35, fill=shades["PANEL2"], outline="", tags=("content", tag))
            s.create_rectangle(x + 20, y + 18, x + int(cw * 0.40), y + 21, fill=shades["FG"], outline="", tags=("content", tag))
            s.create_rectangle(x + 20, y + 26, x + int(cw * 0.33), y + 29, fill=shades["DIM"], outline="", tags=("content", tag))
            s.create_rectangle(x + cw - 50, y + 26, x + cw - 14, y + 35, fill=shades["GOLD"], outline="", tags=("content", tag))
            s.create_text(x + 10, y + 57, text=look["name"], anchor="w", fill=pal.FG, font=(pal.font, 9, "bold" if worn else "normal"),
                          width=cw - 20, tags=("content", tag))
            s.tag_bind(tag, "<Button-1>", lambda e, k=look["key"]: self.after(10, lambda: c.set_theme(k)))
            s.tag_bind(tag, "<Enter>", lambda e, n=look["name"]: (s.configure(cursor="hand2"), self.say(f"Click to wear {n}: the whole launcher changes right away.")))
            s.tag_bind(tag, "<Leave>", lambda e: s.configure(cursor=""))
        self.y += 4 + ((len(c.themes) + cols - 1) // cols) * (ch + gap)
        # a limited-time theme: until when it is here (as the usual Theme page says)
        try:
            event = c.event
            last = theme.last_day_text(event["until"]) if event is not None else ""
            song_last = theme.last_day_text(theme.until(os.path.basename(c.sound))) if c.sound else ""
        except Exception:
            event, last, song_last = None, "", ""
        if last:
            self.note(f"{event['name']} is here until {last}. " +
                      (f"After {last} {event['name']} goes away by itself." if len(c.themes) > 2
                       else "After that the launcher goes back to normal by itself."))
        elif song_last and len(c.themes) <= 1:
            self.note(f"The opening theme is here until {song_last}.")
        if not c.sound:
            return
        self.heading("Opening theme", width)
        try:
            notes = theme.music_notes()
            song, credit = theme.song_line(c.sound, notes), theme.music_credit(notes)
        except Exception:
            song = credit = ""
        if song:
            self.r_status(song, "The song of the theme you wear.")
        if credit:                                     # who made the song (music.json)
            self.note(credit, colour=self.pal.FG)
        vanasync = (getattr(theme, "LOOK", None) or {}).get("vanasync")   # where else the song plays (a VSR theme)
        if isinstance(vanasync, str) and vanasync.strip():
            self.r_buttons(theme._words(vanasync, 200), [("Addons", lambda: self.app.go("Addons"), True)], "")
        music = tk.BooleanVar(self, value=c.music_on)
        music.trace_add("write", lambda *_a: c.set_music(music.get()))
        self.r_toggle("Play it when the launcher opens", music, "It plays once when the launcher opens and stops when the game starts.")
        volume = tk.StringVar(self, value=str(int(round(theme.volume_now() * 100))))

        def moved(*_a):
            try:
                level = max(0.0, min(1.0, float(volume.get()) / 100.0))
            except ValueError:
                return
            c.volume_moved(level)
            c.volume_set(level)

        volume.trace_add("write", moved)
        self._volume = volume
        self.r_slider("Volume", volume, 0, 100, 5, True, "%", "How loud the opening theme plays.")
        self.r_buttons("Listen", [("Play it now", lambda: c.play(asked=True), True), ("Stop", c.stop, True)], "")


# ---------------------------------------------------------------- putting it in place
def install():
    if getattr(pages, "_crystal_options", False):
        return
    pages._crystal_options = True
    pages.NAV_BUTTONS = tuple((image, title, ("Options",) + tuple(names)) if title == "OPTIONS" else (image, title, names)
                              for image, title, names in pages.NAV_BUTTONS)
    usual_subnav = pages.show_subnav

    def show_subnav(app, group, index):
        if group is not None and group["title"] == "OPTIONS":    # the categories are on the page itself
            for child in app.subnav.winfo_children():
                child.destroy()
            app.subnav.pack_forget()
            return
        usual_subnav(app, group, index)

    pages.show_subnav = show_subnav
    usual_build = pages.build

    def build(app, tabs):
        usual_build(app, tabs)
        try:
            page = CrystalOptionsPage(tabs, app)
            tabs.add(page, text="  Options  ")
            app.options_page = page
        except Exception:
            import traceback
            traceback.print_exc()
            app.options_page = None

    pages.build = build


def redirect(app, name):
    """app.go("Addons") and the like: the Options page, on that category. Returns the page name to open."""
    page = getattr(app, "options_page", None)
    if page is not None and name in OPTION_PAGES:
        page.show_page(name)
        return "Options"
    return name
