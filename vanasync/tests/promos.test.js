// (2026-12-02, J's Radio Commercials handoff) station promos: the scheduler, the shuffle and the catalog entries.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { settings, select, CombatState, Promos, promoPool, promoText, radioPool, PROMO_SONGS, PROMO_MINUTES }
  from "../app/core.js";

const ids = ["a", "b", "c", "d"].map(c => c.repeat(32));
const prefs = settings();
// a seeded random source, so every run is the same
function seeded(seed = 1) {
  return () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
}

test("defaults: on, 8 songs, 25 minutes; settings are kept and clamped", () => {
  assert.equal(prefs.promos, true);
  assert.equal(prefs.promoSongs, 8);
  assert.equal(prefs.promoMinutes, 25);
  assert.equal(PROMO_SONGS, 8);
  assert.equal(PROMO_MINUTES, 25);
  const saved = settings({ promos: false, promoSongs: 12, promoMinutes: 40 });
  assert.deepEqual([saved.promos, saved.promoSongs, saved.promoMinutes], [false, 12, 40]);
  const wild = settings({ promoSongs: 99, promoMinutes: 1 });
  assert.deepEqual([wild.promoSongs, wild.promoMinutes], [20, 5]);
  assert.equal(promoText(prefs), "Play one station promo after at least 8 songs and 25 minutes.");
});

test("both limits must be reached, each one tested on its own", () => {
  const p = new Promos();
  for (let i = 0; i < 50; i++) p.song();
  assert.equal(p.due(prefs), false, "songs alone are not enough");
  p.listen(25 * 60 - 1);
  assert.equal(p.due(prefs), false, "a second short");
  p.listen(1);
  assert.equal(p.due(prefs), true);
  const q = new Promos();
  q.listen(3 * 3600);
  for (let i = 0; i < 7; i++) q.song();
  assert.equal(q.due(prefs), false, "time alone is not enough");
  q.song();
  assert.equal(q.due(prefs), true);
  assert.equal(q.due({ ...prefs, promos: false }), false, "switched off: never");
});

test("a promo uses the break up: never two in a row, nothing saved up", () => {
  const p = new Promos();
  for (let i = 0; i < 100; i++) p.song();
  p.listen(10 * 3600);
  assert.ok(p.take(ids, seeded()));
  assert.equal(p.due(prefs), false, "the counters start over at a promo");
  p.song();
  p.listen(26 * 60);
  assert.equal(p.due(prefs), false, "one song after a promo is not a break, whatever time went by");
});

test("three full cycles: each clip once per cycle, no repeat across a boundary, no cycle in the same order", () => {
  const p = new Promos();
  const random = seeded(7);
  const cycles = [];
  for (let c = 0; c < 6; c++) {
    const cycle = [];
    for (let i = 0; i < ids.length; i++) cycle.push(p.take(ids, random));
    cycles.push(cycle);
  }
  for (const [n, cycle] of cycles.entries()) {
    assert.deepEqual([...cycle].sort(), [...ids].sort(), "cycle " + n + " uses each clip once");
    if (n) {
      assert.notEqual(cycle[0], cycles[n - 1].at(-1), "no clip twice in a row at a boundary");
      assert.notDeepEqual(cycle, cycles[n - 1], "a cycle is not the one before it again");
    }
  }
  assert.ok(cycles.some(c => c.join() !== ids.join()), "not simply in file order");
});

test("even a random source that keeps repeating cannot repeat a cycle", () => {
  const p = new Promos();
  const stuck = () => 0;
  const first = ids.map(() => p.take(ids, stuck));
  const second = ids.map(() => p.take(ids, stuck));
  assert.notDeepEqual(second, first);
  assert.notEqual(second[0], first.at(-1));
});

test("the rotation survives a restart (saved and read back)", () => {
  const p = new Promos();
  const random = seeded(3);
  const played = [p.take(ids, random), p.take(ids, random)];
  const again = new Promos(JSON.parse(JSON.stringify(p.saved())));
  const rest = [again.take(ids, random), again.take(ids, random)];
  assert.deepEqual([...played, ...rest].sort(), [...ids].sort(), "the cycle goes on where it was");
  assert.equal(again.songs, 0, "the counters are not saved: a restart is a fresh interval");
  assert.deepEqual(new Promos({ bag: ["../x", 5], last: "nope" }).saved(), { bag: [], cycle: [], last: null });
});

test("failed, single and missing clips", () => {
  const p = new Promos();
  p.failed.add(ids[0]);
  const random = seeded(5);
  for (let i = 0; i < 12; i++) assert.notEqual(p.take(ids, random), ids[0], "a clip that failed is left out");
  const one = new Promos();
  assert.equal(one.take([ids[1]]), ids[1]);
  assert.equal(one.take([ids[1]]), ids[1], "one clip: it plays again (no variation possible)");
  assert.equal(new Promos().take([]), null, "no clips: nothing, the music goes on");
  const all = new Promos();
  for (const id of ids) all.failed.add(id);
  assert.equal(all.take(ids), null);
});

test("select: a due promo plays before the next Radio song, only on Radio and never while paused", () => {
  const state = new CombatState();
  const radioPrefs = { ...settings(), listen: "radio" };
  const ctx = promo => ({ radio: { id: ids[3], index: 2, position: 0, paused: false, promo } });
  const stack = select(radioPrefs, state, 0, false, ctx(ids[0])).stack;
  assert.equal(stack[0].key, "promo/" + ids[0]);
  assert.equal(stack[0].channel, "radio");
  assert.equal(stack[0].loop, false);
  assert.equal(select(radioPrefs, state, 0, false, ctx(null)).stack[0].key, "radio/2");
  const paused = { radio: { ...ctx(ids[0]).radio, paused: true } };
  assert.ok(!select(radioPrefs, state, 0, false, paused).stack.some(t => t.key.startsWith("promo/")));
  for (const listen of ["game", "playlist", "fishing", "venture", "mount"])
    assert.ok(!select({ ...radioPrefs, listen }, state, 0, false, ctx(ids[0])).stack.some(t => t.key.startsWith("promo/")),
      listen + " never plays a promo");
});

test("the catalog: four promos, labelled Commercial, credited, in their own set, never in Radio's shuffle", () => {
  const catalog = JSON.parse(readFileSync(new URL("../catalog.json", import.meta.url)));
  const pack = JSON.parse(readFileSync(new URL("../battle-pack.json", import.meta.url)));
  const set = catalog.sets.find(s => s.id === "G006");
  assert.equal(set.name, "VanaSync Radio — Station Promos");
  assert.equal(set.group, "gameplay");
  // (0.12.0, J's Radio Commercials Vol. 2 handoff) eight: 5-8 joined the same rotation, each once
  assert.equal(set.tracks.length, 8);
  assert.deepEqual(set.tracks.map(t => t.no), [1, 2, 3, 4, 5, 6, 7, 8]);
  assert.equal(new Set(set.tracks.map(t => t.id)).size, 8);
  assert.deepEqual(set.tracks.slice(4).map(t => t.title), ["VanaSync Radio — A Skill Issue (Commercial)",
    "VanaSync Radio — Identity Crisis (Commercial)", "VanaSync Radio — The Bastokan Economy (Commercial)",
    "VanaSync Radio — Offline, Together. (Commercial)"]);
  const hashes = new Set(pack.extras.map(e => e.sha256.slice(0, 32)));
  for (const track of set.tracks) {
    assert.match(track.title, /^VanaSync Radio — .+ \(Commercial\)$/);
    assert.equal(track.artist, "J-NULL & NOX");
    assert.equal(track.role, "commercial");
    assert.ok(hashes.has(track.id), track.title + " has its file in the pack");
  }
  // a library as the host gives it: the promos are gameplay tracks with role commercial
  const library = { tracks: Object.fromEntries(set.tracks.map(t => [t.id, { set: "G006", group: "gameplay",
    role: "commercial", title: t.title }])) };
  library.tracks["e".repeat(32)] = { set: "A002", group: "album", role: "listening" };
  const files = Object.fromEntries(Object.keys(library.tracks).map(id => [id, "/tracks/" + id]));
  assert.deepEqual(promoPool(library, files), set.tracks.map(t => t.id).sort());
  assert.deepEqual(radioPool({ ...settings(), radio: ["A002", "G006"] }, library), ["e".repeat(32)],
    "promos are never in Radio's shuffle, even with their set ticked");
  assert.deepEqual(promoPool(library, {}), [], "no file: not offered");
});
