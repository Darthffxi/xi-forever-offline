"""(2026-12-15, the user: "Can we make these pop up windows more sexy? Like the launcher?" and then "make it look like the
ffxi forever crystal gui") The launcher's own question and message boxes, drawn as the crystal pages are
(launcher_crystal.py): the chamfered frame with its glowing corners, glass section bars, gem bullets and chamfered glass
buttons, in the worn theme's colours (launcher_widgets.py), in place of the desktop's plain grey boxes.

install() puts them in place of tkinter.messagebox's functions, so every messagebox.askyesno / showinfo / showwarning /
showerror the launcher already has looks like the launcher, with nothing else to change. They take the same arguments
and give the same answers. If a box can't be drawn (no window yet, Tk trouble), the desktop's own box is shown instead.

Text in a box may use two bits of Markdown, as the release notes do: "## A heading" and "- a point" (or "* " or a
bullet). A long text
scrolls inside the box (wheel, or drag the gold bar) instead of making it taller than the screen. Ctrl+C copies it."""
import os
import re
import tkinter as tk
from tkinter import messagebox as _tk_messagebox

import launcher_widgets as w

ORIGINAL = {name: getattr(_tk_messagebox, name) for name in ("showinfo", "showwarning", "showerror", "askyesno",
                                                              "askyesnocancel", "askokcancel", "askquestion",
                                                              "askretrycancel")}
KINDS = {"info": None, "question": None, "warning": "#e09a3c", "error": "#d85a4f"}   # None = the theme's gold
WIDTH = 470                 # the text's width, in pixels
PAD = 30                    # from the frame to the text
MOST_HEIGHT = 360           # a taller text scrolls
_HEADING = re.compile(r"^\s*#{2,6}\s+(.*)$")      # ('## ': a lone '# ' is often a comment in an error's text)
_POINT = re.compile(r"^(\s*)[-*\u2022]\s+(.*)$")    # (PATCH-NOTES.md writes its points with a bullet)


def _rgb(colour):
    colour = colour.lstrip("#")
    return tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    """Colour a moved toward b by t (0..1), as #rrggbb (as launcher_crystal.mix)."""
    return "#" + "".join(f"{int(round(x + (y - x) * t)):02x}" for x, y in zip(_rgb(a), _rgb(b)))


class Art:
    """The crystal pages' glass (launcher_crystal.glass), drawn with canvas shapes so it needs no Pillow: a colour fading
    over the box's background from the left to the right, an optional edge, a line at the bottom, chamfered corners."""

    STRIPS = 28

    def __init__(self, base):
        self.base = base

    def draw(self, canvas, x, y, size, colour, a0, a1, edge=None, edge_alpha=0, bottom=None, chamfer=0):
        width, height = size
        items = []
        if chamfer:
            fill = mix(self.base, colour, (a0 + a1) / 510.0)
            c = chamfer
            points = (x + c, y, x + width, y, x + width, y + height - c, x + width - c, y + height, x, y + height, x, y + c)
            outline = mix(fill, edge, edge_alpha / 255.0) if edge else ""
            items.append(canvas.create_polygon(points, fill=fill, outline=outline))
            # (the glass's sheen: the top half a touch lighter)
            sheen = (x + c, y + 1, x + width - 1, y + 1, x + width - 1, y + height // 2, x + 1, y + height // 2, x + 1, y + c)
            items.append(canvas.create_polygon(sheen, fill=mix(fill, "#ffffff", 0.06), outline=""))
            return items
        strips = max(1, min(self.STRIPS, width))
        for i in range(strips):
            left = x + width * i // strips
            right = x + width * (i + 1) // strips
            alpha = a0 + (a1 - a0) * i / max(1, strips - 1)
            items.append(canvas.create_rectangle(left, y, right, y + height, outline="",
                                                 fill=mix(self.base, colour, alpha / 255.0)))
        if bottom is not None:
            for i in range(strips):
                left = x + width * i // strips
                right = x + width * (i + 1) // strips
                alpha = bottom[1] * (1 - i / max(1, strips - 1))
                items.append(canvas.create_line(left, y + height - 1, right, y + height - 1,
                                                fill=mix(self.base, bottom[0], alpha / 255.0)))
        if edge is not None and edge_alpha:
            items.append(canvas.create_rectangle(x, y, x + width - 1, y + height - 1,
                                                 outline=mix(self.base, edge, edge_alpha / 255.0)))
        return items


def _font(widget, size, bold=False):
    from tkinter import font as tkfont
    return tkfont.Font(widget, family=w.UI_FONT, size=size, weight="bold" if bold else "normal")


def _body(canvas, art, message, width, colours):
    """The message onto canvas: '## heading' lines on a glass bar, '- point' lines with a gem, the rest as text.
    Returns the height it takes."""
    fg, dim, glow = colours
    f_text, f_head = _font(canvas, 10), _font(canvas, 9, bold=True)
    y, after_heading = 4, False
    lines = str(message or "").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    for line in lines:
        heading = _HEADING.match(line)
        point = _POINT.match(line)
        if not line.strip():
            if not after_heading:
                y += 9
            continue
        after_heading = False
        if heading:
            y += 4
            art.draw(canvas, 0, y, (width, 26), glow, 60, 0, bottom=(glow, 90))
            item = canvas.create_text(10, y + 13, text=heading.group(1).strip().upper(), anchor="w", font=f_head,
                                      fill=mix(fg, glow, 0.25), width=width - 20)
            y = max(y + 34, canvas.bbox(item)[3] + 8)
            after_heading = True
        elif point:
            indent = min(4, len(point.group(1).expandtabs(4)) // 2) * 14     # (a point under a point)
            item = canvas.create_text(24 + indent, y, text=point.group(2), anchor="nw", font=f_text, fill=fg,
                                      width=width - 28 - indent)
            mid = y + f_text.metrics("linespace") // 2
            canvas.create_polygon(12 + indent, mid - 4, 16 + indent, mid, 12 + indent, mid + 4, 8 + indent, mid,
                                  fill=glow, outline="")
            y = canvas.bbox(item)[3] + 4
        else:
            item = canvas.create_text(2, y, text=line, anchor="nw", font=f_text, fill=fg, width=width - 4)
            y = canvas.bbox(item)[3] + 3
    return y + 4


_COUNT = {"boxes": 0}


def ask(title, message, buttons, kind="info", default=None, cancel=None, parent=None, heading=None, note=None,
        entry=None, inside=False):
    """A crystal-styled box. buttons: [(label, answer), ...], left to right; the last is the gold one unless default
    names another answer. cancel: the answer for Escape and the window's close button. heading: the large line at the
    top (the title when not given). note: a small framed line under it, such as a download size.
    entry: a typing field, {"initial": text, "show": "*" for a password, "check": f(text) -> (answer, None) or
    (None, why not)}; the gold button then answers what check gives, and a refusal is shown in the box.
    inside: drawn inside the launcher's own window instead of a window of its own (Game Mode on the Steam Deck shows one
    window at a time: launcher_linux.ask_in_window).
    Left / Right (or Tab) move between the buttons, Enter presses the lit one, Escape cancels. The pointer only lights a
    button while it is over it: Enter still presses the one the keys lit.
    Returns the answer of the button pressed."""
    master = parent if parent is not None else tk._default_root
    if master is None:
        raise tk.TclError("no window to show a box over")
    if inside:
        root = master.winfo_toplevel()
        top = tk.Frame(root, bg=w.BG)               # (a curtain over the whole window, the box in its middle)
        top.place(relx=0, rely=0, relwidth=1, relheight=1)
        holder = tk.Frame(top, bg=w.BG)
        holder.place(relx=0.5, rely=0.45, anchor="center")
    else:
        top = tk.Toplevel(master)
        top.withdraw()
        top.title(title or "XI: Forever Offline")
        top.configure(bg=w.BG)
        top.resizable(False, False)
        try:        # (a box made transient for a hidden window is hidden with it: a start-up error must still show)
            if master.winfo_toplevel().winfo_viewable():
                top.transient(master.winfo_toplevel())
        except tk.TclError:
            pass
        holder = top
    top._crystal_box = True
    # the box's keys and wheel are bound on a tag of its own, put first on its widgets: nothing of the launcher's is
    # changed (its keys and its page's wheel scrolling don't run while the box has them), and the tag goes with the box
    _COUNT["boxes"] += 1
    keys = f"CrystalBox{_COUNT['boxes']}"
    try:        # (where the keys were: back there afterwards, such as another box this one was opened over)
        focus_before = master.focus_get()
    except (tk.TclError, KeyError):
        focus_before = None
    funcs = []
    try:
        state = _draw(top, holder, keys, funcs, title, message, buttons, kind, default, cancel, heading, note, entry)
    except Exception:
        _forget(top, keys, funcs)
        raise
    try:
        held = _show(top, master, inside, state, cancel)
    except Exception:
        _forget(top, keys, funcs)
        raise
    if not inside:
        _keep_on_top(top, master, state["done"])
    top.wait_variable(state["done"])
    try:
        if held is not None and held.winfo_exists():
            held.grab_set()
    except tk.TclError:
        pass
    try:
        if focus_before is not None and focus_before.winfo_exists():
            focus_before.focus_set()
    except tk.TclError:
        pass
    return state["answer"]


def _keep_on_top(top, master, done):
    """While the box waits, it stays above the launcher's window: the launcher raises itself after start (bring_to_front
    makes it topmost for a moment), which put a start-up box behind it, where it held the grab out of sight and the
    window answered no clicks, not even its close button. A box first shown over a hidden window becomes its
    transient once that window shows."""
    def check():
        try:
            if done.get() or not top.winfo_exists():
                return
            owner = master.winfo_toplevel()
            if owner is not top and owner.winfo_viewable():
                if not top.wm_transient():
                    top.transient(owner)
                top.lift()
            top.after(500, check)
        except tk.TclError:
            pass
    top.after(500, check)


def _show(top, master, inside, state, cancel):
    """The drawn box shown, its keys given their first widget. Returns the window that held the grab before, if any."""
    # (the launcher closing while a box is open: the box is gone, and the call returns its cancel answer)
    top.bind("<Destroy>", lambda e: e.widget is top and not state["done"].get() and state["done"].set(True), add="+")
    if inside:
        top.lift()
        try:
            top.winfo_toplevel().deiconify()
            top.winfo_toplevel().lift()
            top.winfo_toplevel().focus_force()
        except tk.TclError:
            pass
        held = None
    else:
        top.protocol("WM_DELETE_WINDOW", lambda: state["choose"](cancel))
        top.update_idletasks()
        width, height = top.winfo_reqwidth(), top.winfo_reqheight()
        try:
            owner = master.winfo_toplevel()
            if owner.winfo_viewable():
                x = owner.winfo_rootx() + (owner.winfo_width() - width) // 2
                y = owner.winfo_rooty() + (owner.winfo_height() - height) // 3
            else:
                x = (top.winfo_screenwidth() - width) // 2
                y = (top.winfo_screenheight() - height) // 3
            top.geometry(f"+{max(0, x)}+{max(0, y)}")
        except tk.TclError:
            pass
        top.deiconify()
        top.lift()
        try:
            held = top.grab_current()               # (a window of the launcher's own that was waiting: it gets it back)
        except (tk.TclError, KeyError):
            held = None
        try:
            top.grab_set()
        except tk.TclError:
            pass                    # (another window holds the grab: the box still waits for its answer)
        top.focus_force()
    state["focus"].focus_set()
    return held


def _forget(top, keys, funcs=()):
    """The box and its key tag taken away, with the Tcl commands its keys used."""
    try:
        for sequence in top.bind_class(keys):
            top.unbind_class(keys, sequence)
        for name in funcs:
            top._root().deletecommand(name)     # (bind_class keeps them on the root, as its own to clean up)
    except tk.TclError:
        pass
    try:
        top.destroy()
    except tk.TclError:
        pass


def _draw(top, holder, keys, funcs, title, message, buttons, kind, default, cancel, heading, note, entry):
    """Everything inside the box, its keys on the tag keys. Returns its state: done (a variable set once it is
    answered), answer, choose(answer), focus (the widget the keys start on)."""
    bg, panel, fg, dim = w.BG, w.PANEL, w.FG, w.DIM
    glow = KINDS.get(kind) or w.GOLD
    core = "#ffffff"
    art = Art(bg)
    state = {"done": tk.BooleanVar(master=top, value=False), "answer": cancel}

    def choose(value):
        state["answer"] = value
        _forget(top, keys, funcs)
        state["done"].set(True)

    state["choose"] = choose

    def tagged(widget):
        widget.bindtags((keys,) + tuple(t for t in widget.bindtags() if t != keys))

    def bind(sequence, handler, stop=True):
        """handler on the box's tag; stop: nothing of the launcher's (its own keys, its page's wheel) runs as well."""
        def run(event):
            handler(event)
            return "break" if stop else None
        funcs.append(top.bind_class(keys, sequence, run))

    full = WIDTH + 2 * PAD
    cv = tk.Canvas(holder, width=full, height=200, bg=bg, highlightthickness=0, bd=0, takefocus=1)
    cv.pack()
    tagged(cv)
    state["focus"] = cv
    # the heading, with a gem in front
    y = PAD + 2
    f_title = _font(cv, 16)
    item = cv.create_text(PAD + 22, y, text=heading or title or "", anchor="nw", font=f_title, fill=fg,
                          width=WIDTH - 22)
    gem = (PAD + 6, y + f_title.metrics("linespace") // 2)
    cv.create_polygon(gem[0], gem[1] - 8, gem[0] + 6, gem[1], gem[0], gem[1] + 8, gem[0] - 6, gem[1], fill=glow,
                      outline=core)
    y = cv.bbox(item)[3] + 6
    if note:
        f_note = _font(cv, 8)
        nw = f_note.measure(note) + 18
        cv.create_rectangle(PAD + 22, y, PAD + 22 + nw, y + 20, outline=mix(bg, glow, 0.55), fill=mix(bg, glow, 0.08))
        cv.create_text(PAD + 22 + nw // 2, y + 10, text=note, font=f_note, fill=glow)
        y += 28
    y += 8

    # the message: on its own canvas, so a long one scrolls
    inner = WIDTH - 14
    body = tk.Canvas(cv, width=inner, height=10, bg=bg, highlightthickness=0, bd=0)
    tagged(body)
    tall = _body(body, art, message, inner, (fg, dim, glow))
    shown = min(tall, MOST_HEIGHT)
    body.configure(height=shown, scrollregion=(0, 0, inner, tall))
    cv.create_window(PAD, y, window=body, anchor="nw")
    if tall > shown:
        track_x = PAD + WIDTH - 4
        cv.create_line(track_x, y, track_x, y + shown, fill=mix(bg, glow, 0.18), width=2)
        thumb = cv.create_line(track_x, y, track_x, y + 20, fill=glow, width=4, capstyle="round")
        top_y = y

        def moved(first, last):
            first, last = float(first), float(last)
            cv.coords(thumb, track_x, top_y + 3 + first * (shown - 6), track_x, top_y + 3 + last * (shown - 6))

        body.configure(yscrollcommand=moved)
        moved(0, shown / tall)

        def wheel(event):
            step = -1 if (getattr(event, "num", 0) == 4 or getattr(event, "delta", 0) > 0) else 1
            body.yview_scroll(step * 3, "units")

        def drag(event):
            body.yview_moveto(max(0.0, min(1.0, (event.y - top_y) / float(shown) - (shown / tall) / 2)))

        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            bind(sequence, wheel)
        bind("<Up>", lambda e: body.yview_scroll(-2, "units"))
        bind("<Down>", lambda e: body.yview_scroll(2, "units"))
        cv.tag_bind(thumb, "<B1-Motion>", drag)
        cv.tag_bind(thumb, "<Enter>", lambda e: cv.configure(cursor="hand2"))
        cv.tag_bind(thumb, "<Leave>", lambda e: cv.configure(cursor=""))
    else:
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            bind(sequence, lambda e: None)          # (the page under the box stays still)
    y += shown + 12

    # a typing field (askstring, askinteger)
    field, refusal = None, None
    if entry is not None:
        field = tk.Entry(cv, bg=mix(bg, panel, 0.8), fg=fg, insertbackground=glow, relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=mix(bg, glow, 0.35), highlightcolor=glow,
                         font=_font(cv, 11), show=entry.get("show") or "", selectbackground=mix(bg, glow, 0.4))
        initial = entry.get("initial")
        field.insert(0, "" if initial is None else str(initial))
        field.select_range(0, "end")
        cv.create_window(PAD, y, window=field, anchor="nw", width=WIDTH, height=32)
        tagged(field)
        state["focus"] = field
        y += 38
        refusal = cv.create_text(PAD, y, text="", anchor="nw", font=_font(cv, 9), fill=KINDS["error"], width=WIDTH)
        y += 18

    # a light line, then the buttons, right to left
    art.draw(cv, PAD, y, (WIDTH, 1), glow, 0, 150)
    y += 16
    f_button = _font(cv, 10, bold=True)
    answers = [value for _label, value in buttons]
    primary = default if default is not None and default in answers else buttons[-1][1]   # (one no button has: the last)
    right = PAD + WIDTH
    order = []                                         # [(tag, answer)], left to right

    def press(value):
        if field is not None and value == primary:
            got, why = entry["check"](field.get())
            if why:
                cv.itemconfigure(refusal, text=why)
                field.focus_set()
                return
            value = got
        choose(value)

    for label, value in reversed(buttons):
        bw = max(86, f_button.measure(label) + 40)
        lit = value == primary
        tag = f"button{right}"
        for look, (colour, a0, a1, edge_alpha) in (("rest", (mix(panel, glow, 0.45 if lit else 0.12), 245, 215, 200 if lit else 70)),
                                                   ("hover", (mix(panel, glow, 0.65 if lit else 0.28), 250, 230, 230))):
            for part in art.draw(cv, right - bw, y, (bw, 32), colour, a0, a1, edge=glow, edge_alpha=edge_alpha, chamfer=8):
                cv.itemconfigure(part, tags=(tag, f"{tag}-{look}"), state="normal" if look == "rest" else "hidden")
        cv.create_text(right - bw // 2, y + 16, text=label, font=f_button, fill=fg if lit else mix(fg, bg, 0.15),
                       tags=(tag,))
        order.insert(0, (tag, value))
        right -= bw + 10
    lit_by = {"keys": next(i for i, (_t, v) in enumerate(order) if v == primary), "pointer": None}

    def show():
        """A button shows lit while the keys have it or the pointer is over it."""
        for i, (t, _v) in enumerate(order):
            on = i in (lit_by["keys"], lit_by["pointer"])
            cv.itemconfigure(f"{t}-rest", state="hidden" if on else "normal")
            cv.itemconfigure(f"{t}-hover", state="normal" if on else "hidden")

    def step(by):
        lit_by["keys"] = (lit_by["keys"] + by) % len(order)
        show()

    def over(index):
        lit_by["pointer"] = index
        show()
        cv.configure(cursor="hand2" if index is not None else "")

    for i, (tag, value) in enumerate(order):
        cv.tag_bind(tag, "<Enter>", lambda e, i=i: over(i))
        cv.tag_bind(tag, "<Leave>", lambda e: over(None))
        cv.tag_bind(tag, "<ButtonRelease-1>", lambda e, v=value: press(v))
    show()
    height = y + 32 + PAD - 4

    # the crystal frame: chamfered at the top left and bottom right, a glowing dot at each corner
    x0, y0, x1, y1, c = 10, 10, full - 10, height - 10, 14
    cv.create_line(x0 + c, y0, x1, y0, x1, y1 - c, x1 - c, y1, x0, y1, x0, y0 + c, x0 + c, y0,
                   fill=mix(bg, glow, 0.45))
    for x, yy in ((x0, y0 + 12), (x1, y0), (x1 - 12, y1), (x0, y1)):
        cv.create_oval(x - 4, yy - 4, x + 4, yy + 4, fill=mix(bg, glow, 0.40), outline="")
        cv.create_oval(x - 2, yy - 2, x + 2, yy + 2, fill=core, outline="")
    cv.configure(height=height)

    bind("<Escape>", lambda e: choose(cancel))
    bind("<Return>", lambda e: press(order[lit_by["keys"]][1]))
    bind("<KP_Enter>", lambda e: press(order[lit_by["keys"]][1]))
    if field is None:                                  # (in a typing field the arrows move the cursor)
        bind("<Left>", lambda e: step(-1))
        bind("<Right>", lambda e: step(1))
    for sequence in ("<Tab>", "<Shift-Tab>", "<ISO_Left_Tab>"):
        bind(sequence, lambda e, s=sequence: step(1 if s == "<Tab>" else -1))
    for sequence in ("<Prior>", "<Next>", "<Home>", "<End>"):
        bind(sequence, lambda e: None, stop=field is None)    # (the page under the box stays where it is)

    def copy(_event=None):
        top.clipboard_clear()
        top.clipboard_append(f"{heading or title or ''}\n\n{message or ''}".strip())

    if field is None:                                  # (in a typing field Ctrl+C copies what is selected)
        bind("<Control-c>", copy)
    return state


def _game_mode():
    """(Steam Deck Game Mode shows one window at a time: a box of its own would stay behind the launcher.)"""
    if os.name == "nt":
        return False
    try:
        import launcher_linux
        return launcher_linux.in_game_mode()
    except Exception:
        return False


def _parent_of(options):
    parent = options.get("parent")
    if parent is not None:
        return parent
    return tk._default_root


def _kind(options, fallback):
    icon = str(options.get("icon") or fallback)
    return icon if icon in KINDS else fallback


def _box(name, buttons, kind, cancel, answer=lambda got: got):
    """A box like tkinter.messagebox's function of this name, in the launcher's look. answer: our button's answer -> what
    that function returns. When no box can be drawn, the desktop's own box answers instead."""
    def box(title=None, message=None, **options):
        detail = options.get("detail")
        text = message if not detail else f"{message}\n\n{detail}"
        try:
            got = ask(title, text, buttons, kind=_kind(options, kind), default=options.get("default"), cancel=cancel,
                      parent=_parent_of(options), inside=_game_mode())
        except Exception:       # (no window, Tk trouble, or a fault of ours: the question still gets asked)
            return ORIGINAL[name](title, message, **options)
        return answer(got)
    box.__name__ = name
    return box


OK, YES_NO = [("OK", "ok")], [("No", "no"), ("Yes", "yes")]
showinfo = _box("showinfo", OK, "info", "ok")
showwarning = _box("showwarning", OK, "warning", "ok")
showerror = _box("showerror", OK, "error", "ok")
askquestion = _box("askquestion", YES_NO, "question", "no")
askyesno = _box("askyesno", YES_NO, "question", "no", lambda got: got == "yes")
askokcancel = _box("askokcancel", [("Cancel", "cancel"), ("OK", "ok")], "question", "cancel", lambda got: got == "ok")
askretrycancel = _box("askretrycancel", [("Cancel", "cancel"), ("Retry", "retry")], "warning", "cancel",
                      lambda got: got == "retry")
askyesnocancel = _box("askyesnocancel", [("Cancel", "cancel"), ("No", "no"), ("Yes", "yes")], "question", "cancel",
                      lambda got: None if got == "cancel" else got == "yes")


def _typed(name, convert, what):
    """A box like tkinter.simpledialog's function of this name: a typing field, OK and Cancel. Answers what was typed
    (converted), or None for Cancel. minvalue / maxvalue are kept to, as simpledialog keeps to them."""
    def box(title, prompt, **options):
        low, high = options.get("minvalue"), options.get("maxvalue")

        def check(text):
            try:
                value = convert(text.strip() if convert is not str else text)
            except ValueError:
                return None, f"That is not {what}."
            if low is not None and value < low:
                return None, f"The least is {low}."
            if high is not None and value > high:
                return None, f"The most is {high}."
            return value, None

        initial = options.get("initialvalue")
        try:
            return ask(title, prompt, [("Cancel", None), ("OK", "ok")], kind="question", cancel=None,
                       parent=_parent_of(options), inside=_game_mode(),
                       entry={"initial": "" if initial is None else initial, "show": options.get("show"), "check": check})
        except Exception:
            return ORIGINAL_TYPED[name](title, prompt, **options)
    box.__name__ = name
    return box


from tkinter import simpledialog as _tk_simpledialog   # noqa: E402
ORIGINAL_TYPED = {name: getattr(_tk_simpledialog, name) for name in ("askstring", "askinteger", "askfloat")}
askstring = _typed("askstring", str, "text")
askinteger = _typed("askinteger", int, "a whole number")
askfloat = _typed("askfloat", float, "a number")


def install():
    """Every tkinter.messagebox box and simpledialog question the launcher shows from now on is drawn in the launcher's
    look."""
    for name in ORIGINAL:
        setattr(_tk_messagebox, name, globals()[name])
    for name in ORIGINAL_TYPED:
        setattr(_tk_simpledialog, name, globals()[name])
