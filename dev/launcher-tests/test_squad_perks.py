"""The Squadmate perks option (Squadmates V2 step 5; rates key squad_perks -> modules/custom/lua/perks_config.lua, read
by the server's modules/custom/v2/member.lua), no screen needed: both presets are written, anything else is written as
comforts, rates.json keeps the value, presets keep it, and the Rules page lists it.
Run:  python -I dev\\launcher-tests\\test_squad_perks.py"""
import json
import os
import shutil
import sys
import tempfile

KIT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, KIT)
import launcher_core as core
import launcher_settings as st

checks = 0


def ok(condition, what):
    global checks
    checks += 1
    if not condition:
        raise AssertionError(what)


def written(value):
    root = tempfile.mkdtemp(prefix="squad-perks-")
    try:
        rates = dict(core.RATE_DEFAULTS)
        if value is not None:
            rates["squad_perks"] = value
        core.write_crowds_config(root, rates)
        with open(os.path.join(root, "modules", "custom", "lua", "perks_config.lua"), encoding="utf-8") as f:
            return f.read()
    finally:
        shutil.rmtree(root, ignore_errors=True)


for value, wanted in (("comforts", "comforts"), ("normal", "normal"), (None, "comforts"), ("bogus", "comforts"),
                      ("normal'; os.execute('x", "comforts")):
    text = written(value)
    ok("return { preset = '%s', notice = false }\n" % wanted in text, f"squad_perks {value!r}: preset {wanted} in perks_config.lua ({text!r})")
    ok(text.startswith("-- Written by the XI: Forever Offline launcher"), "the file says the launcher writes it")

ok(core.RATE_DEFAULTS["squad_perks"] == "comforts", "the default is Squadmate comforts (design 3.3)")
here = tempfile.mkdtemp(prefix="squad-perks-rates-")
try:
    for value in core.SQUAD_PERKS:
        with open(core.rates_path(here), "w", encoding="utf-8") as f:
            json.dump(dict(core.RATE_DEFAULTS, squad_perks=value), f)
        ok(core.load_rates(here)["squad_perks"] == value, f"rates.json keeps {value}")
    with open(core.rates_path(here), "w", encoding="utf-8") as f:
        json.dump(dict(core.RATE_DEFAULTS, squad_perks="everything"), f)
    ok(core.load_rates(here)["squad_perks"] == "comforts", "an unknown value in rates.json loads as comforts")
finally:
    shutil.rmtree(here, ignore_errors=True)

for name in core.PLAYER_RATE_PRESETS:
    ok(core.apply_preset({"squad_perks": "normal"}, name)["squad_perks"] == "normal", f"{name} keeps Normal rules")
    ok(core.apply_preset({}, name)["squad_perks"] == "comforts", f"{name} without a choice is comforts")
    ok(core.apply_preset({"squad_perks": "x"}, name)["squad_perks"] == "comforts", f"{name} cleans a bad value")

entry = [e for e in st.SETTINGS if e["key"] == "squad_perks"]
ok(len(entry) == 1 and entry[0]["page"] == "rules" and entry[0]["section"] == "Squad" and entry[0]["kind"] == st.CHOICE,
   "the Rules page lists it in the Squad card, as a choice")
ok([v for v, _label in entry[0]["options"]] == list(core.SQUAD_PERKS), "its options are the two presets")
print(f"test_squad_perks: {checks} checks passed")
