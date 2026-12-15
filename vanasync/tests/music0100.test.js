// (0.10.0) J's Songs 7 and 8 and Alternate Battle Theme Selection handoffs (2026-12-06)
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { settings, CombatState, select, battleTheme, altBattleTrack, altBattleGaps } from "../app/core.js";

const catalog = JSON.parse(readFileSync(new URL("../catalog.json", import.meta.url), "utf8"));
const sets = Object.fromEntries(catalog.sets.map(s => [s.id, s]));
const g = sets.G001.tracks;
// the library as the host builds it: battle themes carry mode and variant
const library = { tracks: Object.fromEntries(g.map(t => [t.id, { title: t.title, mode: t.mode, variant: t.variant ?? 0,
  role: t.role }])) };
const of = (mode, variant) => g.find(t => t.mode === mode && t.variant === variant).id;
const slots = { solo: of("Solo", 0), party: of("Party", 0), alliance: of("Alliance", 0) };
const fight = members => {
  const state = new CombatState();
  state.update({ ...state.game, engaged: true, members, alliance: members > 6 }, 1);
  return state;
};

test("Resonance 07 and 08: in order, titled, not duplicated, 08 is the quality update", () => {
  const a = sets.A001;
  const titles = a.tracks.filter(t => !t.bonus).map(t => [t.no, t.title]);
  // (0.12.0) 09-11 arrived with J's Complete Album handoff: 07 and 08 keep their places
  assert.deepEqual(titles.slice(6, 8), [[7, "No Wrong Notes"], [8, "Somewhere to Belong"]]);
  assert.equal(new Set(a.tracks.map(t => t.id)).size, a.tracks.length, "no track twice");
  assert.equal(new Set(a.tracks.map(t => t.no)).size, a.tracks.length, "no number twice");
  assert.ok(!a.planned.some(p => p.no === 7 || p.no === 8), "07 and 08 are no longer Upcoming");
  assert.equal(a.tracks.find(t => t.no === 8).id, "e0d96a3544715624" + a.tracks.find(t => t.no === 8).id.slice(16));
  assert.equal(a.aliases["resonance-of-vanadiel-07"], a.tracks.find(t => t.no === 7).id);
});

test("the battle set is saved: main by default and for old settings, alt when picked", () => {
  assert.equal(settings().battleSet, "main");
  assert.equal(settings({ mode: "Resonance" }).battleSet, "main", "an existing player's choice is unchanged");
  assert.equal(settings({ battleSet: "alt" }).battleSet, "alt");
  assert.equal(settings(JSON.parse(JSON.stringify(settings({ battleSet: "alt" })))).battleSet, "alt", "survives a restart");
  assert.equal(settings({ battleSet: "weird" }).battleSet, "main");
});

test("the Alt set maps each group size to its Alternative 01, with no gaps", () => {
  assert.equal(altBattleTrack(library, "solo"), of("Solo", 1));
  assert.equal(altBattleTrack(library, "party"), of("Party", 1));
  assert.equal(altBattleTrack(library, "alliance"), of("Alliance", 1));
  assert.deepEqual(altBattleGaps(library), []);
});

test("Battle Sync plays the chosen set for solo, party and alliance", () => {
  for (const [members, mode, kind] of [[1, "Solo", "solo"], [3, "Party", "party"], [12, "Alliance", "alliance"]]) {
    const main = select(settings({ mode: "Resonance", slots }), fight(members), 1, false, { library });
    assert.equal(main.stack[0].key, kind);
    assert.equal(main.stack[0].id, of(mode, 0), mode + " main set");
    const alt = select(settings({ mode: "Resonance", battleSet: "alt", slots }), fight(members), 1, false, { library });
    assert.equal(alt.stack[0].key, kind, "same trigger and slot key, so transitions and stop timers are unchanged");
    assert.equal(alt.stack[0].id, of(mode, 1), mode + " Alt set");
    assert.equal(alt.stack[1].key, main.stack[1].key, "the game's own music stays the fallback");
  }
});

test("Alt never replaces the game's own or None, and a missing Alt theme plays the slot's own, said aloud", () => {
  const prefs = settings({ mode: "Vanilla", battleSet: "alt", slots });
  assert.equal(select(prefs, fight(1), 1, false, { library }).stack[0].key, "nativeSolo");
  assert.deepEqual(select({ ...prefs, mode: "Off" }, fight(1), 1, false, { library }).stack, []);
  const partial = { tracks: { ...library.tracks, [of("Party", 1)]: { ...library.tracks[of("Party", 1)], removed: true } } };
  assert.deepEqual(altBattleGaps(partial), ["party"]);
  assert.equal(battleTheme(settings({ mode: "Resonance", battleSet: "alt", slots }), "party", { library: partial }),
    of("Party", 0));
});

test("the footer names this version (it said 0.6.0 until 0.10.0)", () => {
  const html = readFileSync(new URL("../app/index.html", import.meta.url), "utf8");
  const pkg = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
  assert.match(html, new RegExp("<footer>VanaSync · " + pkg.version.replace(/\\./g, "\\.") + " <span>"));
});

test("the Battle music menu offers the six Melodies of Forever sets, the game's own and none (0.13.0)", () => {
  const html = readFileSync(new URL("../app/index.html", import.meta.url), "utf8");
  const menu = html.match(/<select id="mode"[^>]*>(.*?)<\/select>/)[1];
  assert.deepEqual([...menu.matchAll(/<option value="([^"]+)">([^<]+)</g)].map(m => m[1] + "=" + m[2]),
    ["Resonance=Melodies of Forever Battle Themes Vol. 1", "Resonance:alt=Melodies of Forever Battle Themes Vol. 2",
     "Resonance:v3=Melodies of Forever Battle Themes Vol. 3", "Resonance:v4=Melodies of Forever Battle Themes Vol. 4",
     "Resonance:v5=Melodies of Forever Battle Themes Vol. 5", "Resonance:vxx=Melodies of Forever Battle Themes Vol. XX",
     "Vanilla=The game’s own", "Off=None"]);
});
