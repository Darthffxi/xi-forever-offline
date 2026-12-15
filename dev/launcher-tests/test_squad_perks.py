"""The squad mates' perks (2026-12-14: one switch each, rates keys squad_perk_<name> -> modules/custom/lua/perks_config.lua,
read by the server's modules/custom/v2/member.lua). They were one choice before (squad_perks: comforts / normal): an older
rates.json and an older saved build come out the same as they were. Needs a screen (real Tk) for the Rates tab.
Run:  python -I dev\\launcher-tests\\test_squad_perks.py [server's modules\\custom\\v2\\member.lua]"""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import tkinter as tk

KIT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, KIT)
loader = importlib.machinery.SourceFileLoader("launcher_gui_under_test", os.path.join(KIT, "launcher_gui.pyw"))
gui = importlib.util.module_from_spec(importlib.util.spec_from_loader("launcher_gui_under_test", loader))
loader.exec_module(gui)
import launcher_core as core
import launcher_crystal as crystal
import launcher_hardcore as hardcore
import launcher_pages as pages
import launcher_settings as st

checks = 0
KEYS = list(core.SQUAD_PERK_KEYS)


def ok(condition, what):
    global checks
    checks += 1
    if not condition:
        raise AssertionError(what)


def written(rates):
    root = tempfile.mkdtemp(prefix="squad-perks-")
    try:
        core.write_crowds_config(root, rates)
        with open(os.path.join(root, "modules", "custom", "lua", "perks_config.lua"), encoding="utf-8") as f:
            text = f.read()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    ok(text.startswith("-- Written by the XI: Forever Offline launcher"), "the file says the launcher writes it")
    found = re.search(r"^return \{ preset = '(\w+)', notice = (\w+), perks = \{ (.*) \} \}$", text, re.M)
    ok(found is not None, f"the file's form: {text!r}")
    perks = dict(part.split(" = ") for part in found.group(3).split(", "))
    return found.group(1), found.group(2) == "true", {name: value == "true" for name, value in perks.items()}


def loaded(saved):
    here = tempfile.mkdtemp(prefix="squad-perks-rates-")
    try:
        with open(core.rates_path(here), "w", encoding="utf-8") as f:
            json.dump(saved, f)
        return core.load_rates(here)
    finally:
        shutil.rmtree(here, ignore_errors=True)


def switches(rates):
    return {key: rates[key] for key in KEYS}


ALL_ON, ALL_OFF = dict.fromkeys(KEYS, True), dict.fromkeys(KEYS, False)
defaults = dict(core.RATE_DEFAULTS)

# the file for the server
ok(len(KEYS) == 12 and switches(defaults) == ALL_ON and "squad_perks" not in defaults, "twelve perks, all on by default")
ok(written(defaults) == ("comforts", False, dict.fromkeys(core.SQUAD_PERKS, True)), "a new install: all on")
ok(written(dict(defaults, **ALL_OFF)) == ("normal", False, dict.fromkeys(core.SQUAD_PERKS, False)), "all off (an older server: Normal rules)")
ok(written(dict(defaults, squad_aggro=True))[1] is True, "monsters notice them: its own switch")
for key, name in core.SQUAD_PERK_KEYS.items():
    preset, _notice, perks = written(dict(defaults, **{key: False}))
    ok(preset == "comforts" and perks == {n: n != name for n in core.SQUAD_PERKS}, f"{key} off turns off {name} alone")
if len(sys.argv) > 1:
    with open(sys.argv[1], encoding="utf-8") as f:
        block = re.search(r"M\.PERKS =\n\{\n(.*?)\n\}", f.read(), re.S).group(1)
    ok(set(re.findall(r"^    (\w+) +=", block, re.M)) == set(core.SQUAD_PERKS) | {"sharedGear", "unseen"}, "the server's perks are these, and the two with a choice of their own")

# rates.json: kept, and an older one comes out as it was
for key in KEYS:
    ok(switches(loaded(dict(defaults, **{key: False}))) == dict(ALL_ON, **{key: False}), f"rates.json keeps {key} off")
old = {k: v for k, v in defaults.items() if k not in KEYS}
got = loaded(dict(old, squad_perks="comforts"))
ok(switches(got) == ALL_ON and got["squad_aggro"] is False, "Squadmate comforts of before: all on")
got = loaded(dict(old, squad_perks="normal", squad_aggro=False))
ok(switches(got) == ALL_OFF and got["squad_aggro"] is True, "Normal rules of before: all off, and monsters notice them as they did")
ok(switches(loaded(old)) == ALL_ON and switches(loaded(dict(old, squad_perks="x"))) == ALL_ON, "no choice, or a broken one: all on")
ok(switches(loaded(dict(defaults, squad_perks="normal"))) == ALL_ON, "the switches go before a word left from before")
for key in ("squad_aggro", "squad_chat_written"):
    ok(loaded(dict(defaults, **{key: True}))[key] is True, f"rates.json keeps {key} (it was never read back)")

# saved builds and presets
mine = dict(defaults, squad_aggro=True, squad_perk_spells=False, squad_perk_noShare=False)
name, back = core.parse_profile(core.profile_text("Mine", mine))
ok(all(back[k] == mine[k] for k in KEYS + ["squad_aggro"]), "a saved build carries every switch")
back = core.parse_profile(json.dumps({"name": "Old", "rates": {"squad_perks": "normal"}}))[1]
ok(back == dict(ALL_OFF, squad_aggro=True), "a build from before: Normal rules")
ok(core.parse_profile(json.dumps({"name": "Old", "rates": {"main.SQUAD_UNLIMITED_JUICE": 1}}))[1] == {}, "its Unlimited juice is passed over")
for preset in core.PLAYER_RATE_PRESETS:
    got = core.apply_preset(mine, preset)
    ok(switches(got) == switches(mine) and got["squad_aggro"] is True, f"{preset} leaves the perks as they are")
    ok(st.preset_now(core, got, [preset]) == preset, f"{preset} is still shown as the one in use")

# hardcore: every perk on in every mode, as before
for mode in hardcore.MODES:
    got = hardcore.session_rates(KIT, dict(defaults, **ALL_OFF), mode)
    ok(switches(got) == ALL_ON, f"hardcore mode {mode}: all on whatever the world has")

# the Rates tab and the pages
root = tk.Tk()
root.withdraw()
pages.prepare(None, vars(gui))
tab = gui.RatesTab(root, dict(mine))
ok({k: tab.collect()[k] for k in KEYS + ["squad_aggro"]} == {k: mine[k] for k in KEYS + ["squad_aggro"]}, "the tab shows and saves what is set")
entries = [e for e in st.SETTINGS if e["key"] in KEYS]
ok([e["key"] for e in entries] == KEYS, "a line each, in the same order")
for entry in entries:
    ok(entry["page"] == "rules" and entry["kind"] == st.SWITCH and entry["label"] and "Off = " in entry["tip"], f"{entry['key']}: a switch, and what off means")
    pages.variable_of(tab, entry).set(True)
    ok(tab.collect()[entry["key"]] is True, f"{entry['key']} on")
    pages.variable_of(tab, entry).set(False)
    ok(tab.collect()[entry["key"]] is False, f"{entry['key']} off")
pages.set_squad_perks(tab, True)
ok(switches(tab.collect()) == ALL_ON, "All on")
before = tab.collect()
pages.set_squad_perks(tab, False)
ok(tab.collect() == dict(before, **ALL_OFF), "All off, and nothing else changes")
tab.apply_values(back)
ok(tab.collect()["squad_aggro"] is True, "a loaded build sets Monsters notice squad mates")
tab.apply_values(dict(mine))
ok(switches(tab.collect()) == switches(mine), "a loaded build sets each switch")
placed = [key for _n, _b, groups in crystal.RULES for g in groups if g != "@presets" for key in g[1]]
ok(all(placed.count(key) == 1 for key in KEYS) and "squad_perks" not in placed, "the Rules page shows each once")
ok("main.SQUAD_UNLIMITED_JUICE" not in placed and "main.SQUAD_UNLIMITED_JUICE" not in core.RATE_DEFAULTS
   and not [e for e in st.SETTINGS if "JUICE" in e["key"]], "Unlimited juice is gone")
root.destroy()
print(f"test_squad_perks: {checks} checks passed")
