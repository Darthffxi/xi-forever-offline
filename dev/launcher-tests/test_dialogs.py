"""(2026-12-15) launcher_dialogs.py: the launcher-styled boxes give the same answers as tkinter.messagebox, and the
desktop's own box still comes when none can be drawn. Needs a display (on Linux without one: xvfb-run).
    python dev/launcher-tests/test_dialogs.py"""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import launcher_dialogs as d   # noqa: E402
from tkinter import messagebox   # noqa: E402

passed = 0


def check(ok, label):
    global passed
    if not ok:
        raise SystemExit("FAIL: " + label)
    passed += 1
    print("ok  " + label)


def press(root, label=None, key=None, typed=None, then=None):
    """Once the box is up: type into its field, then press its button with this label, or send it a key."""
    def boxes():
        found, stack = [], [root]
        while stack:
            widget = stack.pop()
            if isinstance(widget, tk.Canvas) and any(t.startswith("button") for i in widget.find_all() for t in widget.gettags(i)):
                found.append(widget)
            stack.extend(widget.winfo_children())
        return [c for c in found if c.winfo_viewable()]

    def go():
        shown = boxes()
        if not shown:
            root.after(20, go)
            return
        canvas = shown[-1]
        canvas.update()
        if typed is not None:
            field = next(c for c in canvas.winfo_children() if isinstance(c, tk.Entry))
            field.delete(0, "end")
            field.insert(0, typed)
        if key is not None:
            canvas.focus_force()
            canvas.event_generate(key)          # (a key goes to a widget in the box: the box's own binding answers)
        else:
            item = next(i for i in canvas.find_all() if canvas.type(i) == "text" and canvas.itemcget(i, "text") == label)
            x, y = canvas.coords(item)
            canvas.event_generate("<Motion>", x=int(x), y=int(y), warp=True)   # (the pointer goes there: "current")
            canvas.update()
            canvas.event_generate("<ButtonRelease-1>", x=int(x), y=int(y))
        if then is not None:
            root.after(30, lambda: then(canvas))
    root.after(50, go)


root = tk.Tk()
d.install()
check(messagebox.askyesno is d.askyesno and messagebox.showerror is d.showerror, "install: messagebox's boxes are ours")

press(root, "Yes")
check(messagebox.askyesno("Delete", "Delete Ayame?") is True, "askyesno: Yes is True")
press(root, "No")
check(messagebox.askyesno("Delete", "Delete Ayame?") is False, "askyesno: No is False")
press(root, key="<Escape>")
check(messagebox.askyesno("Delete", "Delete Ayame?") is False, "askyesno: Escape is No")
press(root, key="<Return>")
check(messagebox.askyesno("Delete", "Delete Ayame?", default="no") is False, "askyesno: Enter takes the default button")
press(root, "Cancel")
check(messagebox.askyesnocancel("Save", "Save first?") is None, "askyesnocancel: Cancel is None")
press(root, "No")
check(messagebox.askyesnocancel("Save", "Save first?") is False, "askyesnocancel: No is False")
press(root, "OK")
check(messagebox.showinfo("Done", "Saved.") == "ok", "showinfo: ok")
press(root, "OK")
check(messagebox.showwarning("Careful", "## Heading\n- a point\n" + "a long line " * 400) == "ok",
      "a long Markdown text: the box still opens and answers")
press(root, "Update now")
check(d.ask("Update available", "notes", [("Not now", False), ("Update now", True)], kind="question", cancel=False,
            heading="XI: Forever Offline v9 is out", note="Download: about 1 MB") is True, "ask: its own buttons and answers")

from tkinter import simpledialog   # noqa: E402
press(root, "OK", typed="Ayame")
check(simpledialog.askstring("New squad mate", "Name:") == "Ayame", "askstring: what was typed")
press(root, "Cancel")
check(simpledialog.askstring("New squad mate", "Name:") is None, "askstring: Cancel is None")
refused = []


def then_fix(canvas):
    refused.append([canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"])
    press(root, "OK", typed="40")


press(root, "OK", typed="120", then=then_fix)
check(simpledialog.askinteger("Level", "Starting level:", minvalue=1, maxvalue=75) == 40
      and any("The most is 75." in texts for texts in refused), "askinteger: a level over the most is refused in the box")
press(root, key="<Left>", then=lambda c: press(root, key="<Return>"))
check(messagebox.askyesno("Delete", "Delete Ayame?") is False, "the Left key lights No, Enter presses it")
root.geometry("700x500")
root.update()
press(root, "Update now")
check(d.ask("Update available", "notes", [("Not now", False), ("Update now", True)], parent=root, inside=True) is True
      and not [c for c in root.winfo_children() if isinstance(c, tk.Frame)], "inside the window (Game Mode): answers, then is gone")

press(root, "Yes")
check(messagebox.askyesno("Odd default", "Still asked?", default="retry") is True, "a default no button has: the last is gold")

hidden = tk.Toplevel(root)
hidden.withdraw()
press(root, "OK")
check(messagebox.showinfo("Start-up", "Shown over a hidden window", parent=hidden) == "ok", "over a hidden window: still shown")
hidden.destroy()

waiting = tk.Toplevel(root)
waiting.grab_set()
press(root, "OK")
messagebox.showinfo("Over a modal window", "It gets its grab back")
check(root.grab_current() is waiting, "a waiting window of the launcher's gets its grab back")
waiting.destroy()

fallback = []
real_ask, real_info = d.ask, d.ORIGINAL["showinfo"]
d.ask = lambda *a, **k: (_ for _ in ()).throw(ValueError("a fault of ours"))
d.ORIGINAL["showinfo"] = lambda title, message, **options: fallback.append(title) or "ok"
check(messagebox.showinfo("Fault", "Still told") == "ok" and fallback == ["Fault"], "a fault while drawing: the desktop's box")
d.ask, d.ORIGINAL["showinfo"] = real_ask, real_info

called = []
d.ORIGINAL["askyesno"] = lambda title, message, **options: called.append(title) or True
root.destroy()
tk._default_root = None
check(messagebox.askyesno("No window", "Still asked?") is True and called == ["No window"],
      "no window to show it over: the desktop's own box")
print(f"{passed} checks passed")
