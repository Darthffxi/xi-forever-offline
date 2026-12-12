"""Pankration's launcher switch (2026-12-12): on by default; the pankration line in modules/init.txt stays as it is when
on, is commented out only when the player turns it off, comes back when turned on again, and is added to an init.txt
that lacks it (git leaves a player's init.txt alone). The switch keeps the player's choice across rate presets.
No screen needed. Run:  python dev\\launcher-tests\\test_pankration_switch.py"""
import os
import sys
import tempfile

KIT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, KIT)
import launcher_core as core
import launcher_settings as st

count = 0


def check(condition, what):
    global count
    assert condition, what
    count += 1


BASE = "# Weddings\r\nwedding\r\n\r\n# Loaded LAST: overrides here win\r\ncustom/late\r\n"


def server(init_text, with_module=True):
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "modules", "custom", "late"))
    if with_module:
        os.makedirs(os.path.join(root, "modules", "pankration", "lua"))
    with open(os.path.join(root, "modules", "init.txt"), "w", encoding="utf-8", newline="") as f:
        f.write(init_text)
    return root


def init_lines(root):
    with open(os.path.join(root, "modules", "init.txt"), "r", encoding="utf-8", newline="") as f:
        return f.read()


check(core.RATE_DEFAULTS.get("pankration") is True, "on by default")
check(any("pankration" in entry["keys"] for entry in st.SETTINGS), "the switch has a place on the Rules page")

# an init.txt without the line gets it, above the Loaded LAST block, keeping CRLF
root = server(BASE)
note = core.ensure_pankration(root, True)
text = init_lines(root)
check(note == "pankration: added to modules/init.txt", note)
check("\r\npankration\r\n" in text, "line added")
check(text.index("pankration\r\n") < text.index("# Loaded LAST"), "before the Loaded LAST block")
check(core.PANKRATION_COMMENT in text, "with its comment")

# on again: nothing changes
check(core.ensure_pankration(root, True) is None, "already on: no change")
check(init_lines(root) == text, "file untouched")

# off: commented out, comment lines untouched
check(core.ensure_pankration(root, False) == "pankration: switched off", "switched off")
off = init_lines(root)
check("\r\n# pankration\r\n" in off and core.PANKRATION_COMMENT in off, "only the module line is commented out")

# back on
check(core.ensure_pankration(root, True) == "pankration: switched on", "switched on")
check(init_lines(root) == text, "back as it was")

# off on an init.txt without the line: nothing added
root = server(BASE)
check(core.ensure_pankration(root, False) is None, "off and missing: nothing to do")
check("pankration" not in init_lines(root), "not added when off")

# a server without the module folder: nothing touched
root = server(BASE, with_module=False)
check(core.ensure_pankration(root, True) is None, "no module folder: nothing switched")
check(init_lines(root) == BASE, "init.txt untouched")

# weddings still work through the shared helper
root = server("# Loaded LAST\r\ncustom/late\r\n")
os.makedirs(os.path.join(root, "modules", "wedding"))
check(core.ensure_weddings(root, True) == "wedding: added to modules/init.txt", "weddings added")
check(core.ensure_weddings(root, False) == "wedding: switched off", "weddings off")

# a preset keeps the player's choice
check(core.apply_preset({"pankration": False}, "Era+")["pankration"] is False, "a preset keeps Pankration off")
check(core.apply_preset({}, "Era+")["pankration"] is True, "a preset defaults it on")

print(f"test_pankration_switch: {count} checks passed")
