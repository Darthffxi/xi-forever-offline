"""(2026-12-15, the user: "Can we make these pop up windows more sexy? Like the launcher?") The launcher's own question and
message boxes: the dark panel, the gold accent and the serif titles of the newer pages (launcher_widgets.py), in place of
the desktop's plain grey boxes.

install() puts them in place of tkinter.messagebox's functions, so every messagebox.askyesno / showinfo / showwarning /
showerror the launcher already has looks like the launcher, with nothing else to change. They take the same arguments
and give the same answers. If a box can't be drawn (no window yet, Tk trouble), the desktop's own box is shown instead.

Text in a box may use two bits of Markdown, as the release notes do: "## A heading" and "- a point". A long text
scrolls inside the box instead of making it taller than the screen."""
import re
import tkinter as tk
from tkinter import messagebox as _tk_messagebox

import launcher_widgets as w

ORIGINAL = {name: getattr(_tk_messagebox, name) for name in ("showinfo", "showwarning", "showerror", "askyesno",
                                                              "askyesnocancel", "askokcancel", "askquestion",
                                                              "askretrycancel")}
ICONS = {   # kind -> (the badge's colour, its sign)
    "info": (w.GOLD, "i"),
    "question": (w.GOLD, "?"),
    "warning": ("#e09a3c", "!"),
    "error": ("#d85a4f", "×"),
}
WIDTH = 470                 # the text's width, in pixels
MOST_LINES = 18             # a longer text scrolls
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*)$")
_POINT = re.compile(r"^(\s*)[-*]\s+(.*)$")


def _parent_of(options):
    parent = options.get("parent")
    if parent is not None:
        return parent
    return tk._default_root


def _badge(parent, kind):
    colour, sign = ICONS.get(kind, ICONS["info"])
    size = 40
    canvas = tk.Canvas(parent, width=size, height=size, bg=w.PANEL, highlightthickness=0)
    canvas.create_oval(2, 2, size - 2, size - 2, outline=colour, width=2)
    canvas.create_text(size / 2, size / 2 + 1, text=sign, fill=colour, font=(w.UI_FONT, 17, "bold"))
    return canvas


def _fill(text, message):
    """The message into a Text box: '## heading' lines in gold, '- point' lines as bullets."""
    text.tag_configure("body", foreground=w.FG, font=(w.UI_FONT, 10))
    text.tag_configure("heading", foreground=w.GOLD, font=(w.UI_FONT, 10, "bold"), spacing1=8, spacing3=3)
    text.tag_configure("point", foreground=w.FG, font=(w.UI_FONT, 10), lmargin1=6, lmargin2=20, spacing3=2)
    for line in str(message or "").split("\n"):
        heading = _HEADING.match(line)
        point = _POINT.match(line)
        if heading:
            text.insert("end", heading.group(1).strip() + "\n", "heading")
        elif point:
            text.insert("end", "•  " + point.group(2) + "\n", "point")
        else:
            text.insert("end", line + "\n", "body")
    text.delete("end-2c", "end-1c")      # (no empty line at the bottom)


def _measure(widget, words, bold=False):
    try:
        from tkinter import font as tkfont
        return max(1, tkfont.Font(widget, font=(w.UI_FONT, 10, "bold" if bold else "normal")).measure(words))
    except tk.TclError:
        return max(1, 7 * len(words))


def _lines(widget, message):
    """How many lines the message takes at WIDTH, wrapped as the Text box wraps it (a little room for headings)."""
    count = 0
    for line in str(message or "").split("\n"):
        heading = _HEADING.match(line)
        point = _POINT.match(line)
        if heading:
            count += 1 + (2 * _measure(widget, heading.group(1), bold=True)) // (WIDTH * 2) + 1
        elif point:
            count += 1 + _measure(widget, "\u2022  " + point.group(2)) // (WIDTH - 24)
        else:
            count += 1 + _measure(widget, line) // WIDTH
    return max(1, count + count // 10)   # (the room the headings and points take between lines)


def ask(title, message, buttons, kind="info", default=None, cancel=None, parent=None, heading=None, note=None):
    """A launcher-styled box. buttons: [(label, answer), ...], left to right; the last is the gold one unless default
    names another answer. cancel: the answer for Escape and the window's close button. heading: a line in large serif
    type above the message (the title when not given). note: a small framed line under it, such as a download size.
    Returns the answer of the button pressed."""
    master = parent if parent is not None else tk._default_root
    if master is None:
        raise tk.TclError("no window to show a box over")
    top = tk.Toplevel(master)
    top.withdraw()
    top.title(title or "XI: Forever Offline")
    top.configure(bg=w.GOLD_DIM)
    top.resizable(False, False)
    try:
        top.transient(master.winfo_toplevel())
    except tk.TclError:
        pass
    answer = {"value": cancel}

    def choose(value):
        answer["value"] = value
        top.destroy()

    frame = tk.Frame(top, bg=w.PANEL)
    frame.pack(fill="both", expand=True, padx=1, pady=1)
    tk.Frame(frame, bg=ICONS.get(kind, ICONS["info"])[0], height=3).pack(fill="x")
    head = tk.Frame(frame, bg=w.PANEL)
    head.pack(fill="x", padx=20, pady=(16, 6))
    _badge(head, kind).pack(side="left", anchor="n")
    words = tk.Frame(head, bg=w.PANEL)
    words.pack(side="left", fill="x", expand=True, padx=(14, 0))
    tk.Label(words, text=heading or title or "", bg=w.PANEL, fg=w.PARCH, font=w.head_font(top, 15), anchor="w",
             justify="left", wraplength=WIDTH - 60).pack(anchor="w")
    if note:
        w.chip(words, note, bg=w.PANEL).pack(anchor="w", pady=(6, 0))

    body = tk.Frame(frame, bg=w.PANEL)
    body.pack(fill="both", expand=True, padx=(20, 14), pady=(4, 0))
    text = tk.Text(body, bg=w.PANEL, fg=w.FG, font=(w.UI_FONT, 10), relief="flat", bd=0, highlightthickness=0, wrap="word",
                   width=1, height=1, cursor="arrow", padx=0, pady=4, selectbackground=w.LINE, insertwidth=0)
    _fill(text, message)
    text.configure(width=WIDTH // _measure(top, "0"))
    text.pack(side="left", fill="both", expand=True)
    lines = _lines(top, message)
    text.configure(height=max(1, min(lines, MOST_LINES)), state="disabled")
    if lines > MOST_LINES:
        bar = tk.Scrollbar(body, command=text.yview, bg=w.PANEL2, troughcolor=w.PANEL, activebackground=w.LINE,
                           highlightthickness=0, bd=0, relief="flat", width=10)
        text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", padx=(6, 0))

    tk.Frame(frame, bg=w.BORDER, height=1).pack(fill="x", padx=20, pady=(12, 0))
    bar = tk.Frame(frame, bg=w.PANEL)
    bar.pack(fill="x", padx=20, pady=(10, 16))
    primary = default if default is not None else buttons[-1][1]
    first = None
    for label, value in reversed(buttons):
        button = w.button(bar, label, lambda v=value: choose(v), primary=(value == primary))
        button.configure(padx=20, pady=6, highlightthickness=0)
        button.pack(side="right", padx=(8, 0))
        if value == primary:
            first = button
    top.protocol("WM_DELETE_WINDOW", lambda: choose(cancel))
    top.bind("<Escape>", lambda e: choose(cancel))
    top.bind("<Return>", lambda e: choose(primary))
    top.bind("<KP_Enter>", lambda e: choose(primary))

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
        top.grab_set()
    except tk.TclError:
        pass                    # (another window holds the grab: the box still waits for its answer)
    if first is not None:
        first.focus_set()
    master.wait_window(top)
    return answer["value"]


def _kind(options, fallback):
    icon = str(options.get("icon") or fallback)
    return icon if icon in ICONS else fallback


def _box(name, buttons, kind, cancel, answer=lambda got: got):
    """A box like tkinter.messagebox's function of this name, in the launcher's look. answer: our button's answer -> what
    that function returns. When no box can be drawn, the desktop's own box answers instead."""
    def box(title=None, message=None, **options):
        detail = options.get("detail")
        text = message if not detail else f"{message}\n\n{detail}"
        try:
            got = ask(title, text, buttons, kind=_kind(options, kind), default=options.get("default"), cancel=cancel,
                      parent=_parent_of(options))
        except tk.TclError:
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


def install():
    """Every tkinter.messagebox box the launcher shows from now on is drawn in the launcher's look."""
    for name in ORIGINAL:
        setattr(_tk_messagebox, name, globals()[name])
