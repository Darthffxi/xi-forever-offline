"""(2026-12-15) launcher_dialogs.py: the crystal-styled boxes give the same answers as tkinter.messagebox and
simpledialog, keep the launcher's own keys as they were, and the desktop's own box still comes when none can be drawn.
Needs a display; run it on a virtual one, so the boxes and the pointer it moves stay off your desktop:
    xvfb-run -a python dev/launcher-tests/test_dialogs.py"""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import launcher_dialogs as d   # noqa: E402
from tkinter import messagebox, simpledialog   # noqa: E402

passed = 0


def check(ok, label):
    global passed
    if not ok:
        raise SystemExit("FAIL: " + label)
    passed += 1
    print("ok  " + label)


def box_canvases(root):
    found, stack = [], [root]
    while stack:
        widget = stack.pop()
        if isinstance(widget, tk.Canvas) and any(t.startswith("button") for i in widget.find_all() for t in widget.gettags(i)):
            found.append(widget)
        stack.extend(widget.winfo_children())
    return [c for c in found if c.winfo_viewable()]


def when_up(root, act):
    """act(canvas) once a box is up."""
    def go():
        shown = box_canvases(root)
        if not shown:
            root.after(20, go)
            return
        shown[-1].update()
        act(shown[-1])
    root.after(50, go)


def button_at(canvas, label):
    item = next(i for i in canvas.find_all() if canvas.type(i) == "text" and canvas.itemcget(i, "text") == label)
    x, y = canvas.coords(item)
    return int(x), int(y)


def click(root, label, typed=None):
    def act(canvas):
        canvas = next((c for c in box_canvases(root) if any(
            c.type(i) == "text" and c.itemcget(i, "text") == label for i in c.find_all())), canvas)
        if typed is not None:
            field = next(c for c in canvas.winfo_children() if isinstance(c, tk.Entry))
            field.delete(0, "end")
            field.insert(0, typed)
        x, y = button_at(canvas, label)
        canvas.event_generate("<Motion>", x=x, y=y, warp=True)   # (the pointer goes there: the item is "current")
        canvas.update()
        canvas.event_generate("<ButtonRelease-1>", x=x, y=y)
    when_up(root, act)


def keys(root, *sequences, hover=None):
    """Send keys to the box (its focus widget); hover: first move the pointer over the button with this label."""
    def act(canvas):
        if hover is not None:
            x, y = button_at(canvas, hover)
            canvas.event_generate("<Motion>", x=x, y=y, warp=True)
            canvas.update()
        else:
            canvas.event_generate("<Motion>", x=2, y=2, warp=True)      # (the pointer off the buttons)
            canvas.update()
        target = canvas.focus_get() or canvas
        for sequence in sequences:
            target.event_generate(sequence)
            canvas.update()
    when_up(root, act)


root = tk.Tk()
root.geometry("700x500")
d.install()
check(messagebox.askyesno is d.askyesno and simpledialog.askstring is d.askstring, "install: messagebox's and simpledialog's boxes are ours")

# answers, as tkinter gives them
click(root, "Yes")
check(messagebox.askyesno("Delete", "Delete Ayame?") is True, "askyesno: Yes is True")
click(root, "No")
check(messagebox.askyesno("Delete", "Delete Ayame?") is False, "askyesno: No is False")
click(root, "Yes")
check(messagebox.askquestion("Delete", "Delete Ayame?") == "yes", "askquestion: 'yes'")
click(root, "Cancel")
check(messagebox.askyesnocancel("Save", "Save first?") is None, "askyesnocancel: Cancel is None")
click(root, "No")
check(messagebox.askyesnocancel("Save", "Save first?") is False, "askyesnocancel: No is False")
click(root, "OK")
check(messagebox.askokcancel("Go", "Go on?") is True, "askokcancel: OK is True")
click(root, "Retry")
check(messagebox.askretrycancel("Again", "Try again?") is True, "askretrycancel: Retry is True")
click(root, "OK")
check(messagebox.showinfo("Done", "Saved.") == "ok", "showinfo: 'ok'")
click(root, "OK")
check(messagebox.showerror("Oops", "It broke.", icon="warning") == "ok", "showerror with an icon: 'ok'")

# keys: Enter presses the default; the pointer lights a button but doesn't move the keys' choice
keys(root, "<Return>")
check(messagebox.askyesno("Delete", "Delete Ayame?", default="no") is False, "Enter presses the default (No)")
keys(root, "<Return>")
check(messagebox.askyesno("Delete", "Delete Ayame?", default="yes") is True, "Enter presses the default (Yes)")
keys(root, "<Return>", hover="Yes")
check(messagebox.askyesno("Delete", "Delete Ayame?", default="no") is False,
      "the pointer resting on Yes: Enter still presses the default No")
keys(root, "<Left>", "<Return>")
check(messagebox.askyesno("Delete", "Delete Ayame?") is False, "Left lights No, Enter presses it")
keys(root, "<Tab>", "<Return>")
check(messagebox.askyesno("Delete", "Delete Ayame?") is False, "Tab moves on (round to No), Enter presses it")
keys(root, "<Escape>")
check(messagebox.askyesno("Delete", "Delete Ayame?") is False, "Escape is No")


def close_window(canvas):
    box = canvas.winfo_toplevel()
    box.tk.call(box.protocol("WM_DELETE_WINDOW"))


when_up(root, close_window)
check(messagebox.askyesnocancel("Save", "Save first?") is None, "the window's close button cancels")
click(root, "Yes")
check(messagebox.askyesno("Odd default", "Still asked?", default="retry") is True,
      "a default no button has: the last button (tkinter would fail)")

# typing
click(root, "OK", typed="Ayame")
check(simpledialog.askstring("New squad mate", "Name:") == "Ayame", "askstring: what was typed")
click(root, "Cancel")
check(simpledialog.askstring("New squad mate", "Name:") is None, "askstring: Cancel is None")
shown_star = []
when_up(root, lambda c: (shown_star.append(next(f for f in c.winfo_children() if isinstance(f, tk.Entry)).cget("show")),
                         click(root, "OK", typed="secret")))
check(simpledialog.askstring("World password", "Password:", show="*") == "secret" and shown_star == ["*"],
      "askstring show='*': hidden as typed, answered as typed")
initial = []
when_up(root, lambda c: (initial.append(next(f for f in c.winfo_children() if isinstance(f, tk.Entry)).get()),
                         click(root, "Cancel")))
simpledialog.askinteger("Level", "Level:", initialvalue=0)
check(initial == ["0"], "askinteger initialvalue=0: the field shows 0")
refused = []


def refuse_then_fix(canvas):
    click(root, "OK", typed="120")
    root.after(300, lambda: (refused.append([canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]),
                             click(root, "OK", typed="40")))


when_up(root, refuse_then_fix)
check(simpledialog.askinteger("Level", "Starting level:", minvalue=1, maxvalue=75) == 40
      and any("The most is 75." in texts for texts in refused), "askinteger: over the most is refused in the box, then asked again")
click(root, "OK", typed="2.5")
check(simpledialog.askfloat("Rate", "Rate:") == 2.5, "askfloat: a number")

# the launcher's own keys and wheel
wheel_turns = []
root.bind_all("<MouseWheel>", lambda e: wheel_turns.append(1), add="+")
root.bind_all("<Button-5>", lambda e: wheel_turns.append(1), add="+")
root.bind("<Escape>", lambda e: None)
root.bind("<Tab>", lambda e: None)
root.bind("<Up>", lambda e: None)
before = {seq: root.bind(seq) for seq in ("<Escape>", "<Tab>", "<Up>", "<Down>", "<Return>", "<Left>")}


def wheel_then_close(canvas):
    canvas.event_generate("<Button-5>", x=40, y=40)
    canvas.event_generate("<MouseWheel>", delta=-120, x=40, y=40)
    canvas.update()
    click(root, "Update now")


when_up(root, wheel_then_close)
check(d.ask("Update available", "## What's new\n- a\n" + "- more\n" * 60, [("Not now", False), ("Update now", True)],
            parent=root, inside=True) is True
      and not [c for c in root.winfo_children() if isinstance(c, tk.Frame)], "inside the window (Game Mode): answers, then is gone")
check(wheel_turns == [], "the wheel over a box doesn't scroll the page under it")
check({seq: root.bind(seq) for seq in before} == before, "inside the window: the launcher's own key bindings are as they were")

# Game Mode: a box over a box; when the second is answered, the first has the keys again
order = []


def second_box(first):
    def ask_second():
        click(root, "OK")
        order.append(d.ask("Saved", "Done.", [("OK", "ok")], parent=root, inside=True))
        root.update()
        root.focus_get().event_generate("<Escape>")       # (to the first box, now that it has the keys back)
    root.after(10, ask_second)


when_up(root, second_box)
check(d.ask("Update available", "notes", [("Not now", False), ("Update now", True)], parent=root, inside=True,
            cancel=False) is False and order == ["ok"], "Game Mode, a box over a box: the first gets its keys back")

# odd cases
hidden = tk.Toplevel(root)
hidden.withdraw()
click(root, "OK")
check(messagebox.showinfo("Start-up", "Shown over a hidden window", parent=hidden) == "ok", "over a hidden window: still shown")
hidden.destroy()
waiting = tk.Toplevel(root)
waiting.grab_set()
click(root, "OK")
messagebox.showinfo("Over a modal window", "It gets its grab back")
check(root.grab_current() is waiting, "a waiting window of the launcher's gets its grab back")
waiting.destroy()
late = tk.Toplevel(root)
late.withdraw()


def launcher_comes_up(canvas):
    late.deiconify()                    # (the launcher shows itself and jumps on top, as bring_to_front does)
    late.lift()
    late.update()
    root.after(800, lambda: (on_top.append(str(canvas.winfo_toplevel().wm_transient()) == str(late)), click(root, "OK")))


on_top = []
when_up(root, launcher_comes_up)
messagebox.showerror("Squad", "Shown while the launcher starts", parent=late)
check(on_top == [True], "a box shown at start-up stays above the launcher once it shows itself")
late.destroy()
owner = tk.Toplevel(root)
when_up(root, lambda c: owner.destroy())
check(messagebox.askyesno("Closing", "The window goes away", parent=owner) is False, "its window closed under it: cancel")

fallback = []
real_draw, real_info = d._draw, d.ORIGINAL["showinfo"]
d._draw = lambda *a, **k: (_ for _ in ()).throw(ValueError("a fault of ours"))
d.ORIGINAL["showinfo"] = lambda title, message, **options: fallback.append(title) or "ok"
check(messagebox.showinfo("Fault", "Still told") == "ok" and fallback == ["Fault"]
      and not [c for c in root.winfo_children() if getattr(c, "_crystal_box", False)],
      "a fault while drawing: the half-made box is gone, the desktop's box asks")
typed_fallback = []
d.ORIGINAL_TYPED["askstring"] = lambda title, prompt, **options: typed_fallback.append(title) or "typed"
check(simpledialog.askstring("Fault", "Name:") == "typed" and typed_fallback == ["Fault"], "a fault in a typing box: the desktop's")
d._draw, d.ORIGINAL["showinfo"] = real_draw, real_info

called = []
d.ORIGINAL["askyesno"] = lambda title, message, **options: called.append(title) or True
root.destroy()
tk._default_root = None
check(messagebox.askyesno("No window", "Still asked?") is True and called == ["No window"],
      "no window to show it over: the desktop's own box")
print(f"{passed} checks passed")
