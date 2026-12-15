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


def press(root, label=None, key=None):
    """Once the box is up: press its button with this label, or send it a key."""
    def go():
        boxes = [c for c in root.winfo_children() if isinstance(c, tk.Toplevel)]
        if not boxes:
            root.after(20, go)
            return
        box = boxes[-1]
        if not box.winfo_viewable():
            root.after(20, go)
            return
        canvas = next(c for c in box.winfo_children() if isinstance(c, tk.Canvas))
        canvas.update()
        if key is not None:
            canvas.focus_force()
            canvas.event_generate(key)          # (a key goes to a widget in the box: the box's own binding answers)
            return
        item = next(i for i in canvas.find_all() if canvas.type(i) == "text" and canvas.itemcget(i, "text") == label)
        x, y = canvas.coords(item)
        canvas.event_generate("<Motion>", x=int(x), y=int(y), warp=True)   # (the pointer goes there: the item is "current")
        canvas.update()
        canvas.event_generate("<ButtonRelease-1>", x=int(x), y=int(y))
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

called = []
d.ORIGINAL["askyesno"] = lambda title, message, **options: called.append(title) or True
root.destroy()
tk._default_root = None
check(messagebox.askyesno("No window", "Still asked?") is True and called == ["No window"],
      "no window to show it over: the desktop's own box")
print(f"{passed} checks passed")
