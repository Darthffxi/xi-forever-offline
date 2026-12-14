"""Rules > Squad > "Squad gear" (2026-12-13): one choice (all / given / bags) over the switches squad_all_gear,
xitrove_squad_bags and xitrove, which stay what rates.json keeps and the server reads. Needs a screen (real Tk).
Run:  python -I dev\\launcher-tests\\test_squad_gear.py"""
import importlib.machinery
import importlib.util
import itertools
import os
import sys

KIT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, KIT)
import tkinter as tk

loader = importlib.machinery.SourceFileLoader("launcher_gui_under_test", os.path.join(KIT, "launcher_gui.pyw"))
gui = importlib.util.module_from_spec(importlib.util.spec_from_loader("launcher_gui_under_test", loader))
loader.exec_module(gui)
import launcher_core as core
import launcher_pages as pages
import launcher_settings as st

ENTRY = [e for e in st.SETTINGS if e["key"] == "squad_gear"][0]
root = tk.Tk()
root.withdraw()
checks = 0


def ok(condition, what):
    global checks
    checks += 1
    if not condition:
        raise AssertionError(what)


def tab_of(**rates):
    tab = gui.RatesTab(root, dict(core.RATE_DEFAULTS, **rates))
    ok(not hasattr(tab, "squad_gear"), "launcher_gui (built into the exe) does not need to know the choice")
    ok(pages.variable_of(tab, ENTRY) is pages.variable_of(tab, ENTRY), "one variable per tab")
    return tab


def state(tab):
    got = tab.collect()
    return tab.squad_gear.get(), got["squad_all_gear"], got["xitrove_squad_bags"], got["xitrove"]


# what is saved is shown, and showing it changes nothing
for gear, bags, trove in itertools.product((False, True), repeat=3):
    tab = tab_of(squad_all_gear=gear, xitrove_squad_bags=bags, xitrove=trove)
    want = "bags" if bags and trove else "all" if gear else "given"
    ok(state(tab) == (want, gear, bags, trove), f"all {gear}, bags {bags}, trove {trove}: {state(tab)}")
    tab.destroy()

tab = tab_of()
ok(state(tab) == ("given", False, False, False), f"a new install: Gear you give ({state(tab)})")
for pick, want in (("all", ("all", True, False, False)), ("bags", ("bags", True, True, True)),
                   ("given", ("given", False, False, True)), ("bags", ("bags", False, True, True)),
                   ("all", ("all", True, False, True))):
    tab.squad_gear.set(pick)
    ok(state(tab) == want, f"picked {pick}: {state(tab)}")
tab.squad_gear.set("bags")
tab.xitrove.set(False)
ok(state(tab)[0] == "all", f"XITrove switched off: the choice shows what counts then ({state(tab)})")
tab.squad_all_gear.set(False)
ok(state(tab)[0] == "given", f"the classic list's box moves the choice ({state(tab)})")
tab.apply_values({"squad_all_gear": True})
ok(state(tab)[0] == "all", f"a loaded build moves the choice ({state(tab)})")

entry = [e for e in st.SETTINGS if e["key"] == "squad_gear"]
ok(len(entry) == 1 and [v for v, _t in entry[0]["options"]] == ["all", "given", "bags"], "the Rules page lists the choice once")
ok(st.missing_keys(tab.collect()) == [], f"every setting has a place ({st.missing_keys(tab.collect())})")
tab.destroy()
root.destroy()
print(f"test_squad_gear: {checks} checks passed")
