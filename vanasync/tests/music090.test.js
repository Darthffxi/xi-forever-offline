// (0.9.0) J's Battle Theme Organization and Resonance Album Release handoffs (2026-12-05)
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import { albumView, releaseNoticeText, remapReplaced, battleLabel, settings } from "../app/core.js";

const catalog = JSON.parse(readFileSync(new URL("../catalog.json", import.meta.url), "utf8"));
const pack = JSON.parse(readFileSync(new URL("../battle-pack.json", import.meta.url), "utf8"));
const sets = Object.fromEntries(catalog.sets.map(s => [s.id, s]));

// (0.10.0) 07 and 08 arrived since. (0.12.0, J's Complete Album handoff) 09 The Space Between, 10 Common Ground and
// 11 Resonance too: the album is complete, nothing is Upcoming
test("Resonance: 01-11 and the bonus are released, nothing Upcoming, bonus is 12 and not counted in the size", () => {
  const a = sets.A001;
  assert.equal(a.size, 11);
  assert.deepEqual(a.tracks.map(t => t.no), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  assert.deepEqual(a.tracks.slice(8, 11).map(t => t.title), ["The Space Between", "Common Ground", "Resonance"]);
  assert.equal(a.tracks.find(t => t.no === 12).title, "XP FARMING (Limit Break)");
  assert.equal(a.tracks.find(t => t.no === 12).bonus, true);
  assert.equal(a.tracks.filter(t => t.bonus).length, 1);
  const library = { tracks: Object.fromEntries(a.tracks.map(t => [t.id, { set: "A001", no: t.no, bonus: t.bonus,
    group: "album", role: "listening" }])) };
  const view = albumView({ ...a, id: "A001" }, library);
  assert.equal(view.progress, "11 of 11 main tracks available + 1 bonus track");
  assert.deepEqual(view.upcoming.map(p => p.no), []);
  assert.equal(library.tracks[view.playable.at(-1)].no, 12, "Play available tracks: 01-11, then the bonus");
  assert.deepEqual(view.bonus.length, 1);
});

test("every new bundled file is in battle-pack.json with its real hash", () => {
  const wanted = [...sets.A001.tracks.map(t => t.id), ...sets.G001.tracks.filter(t => t.variant).map(t => t.id)];
  for (const id of wanted) {
    const rec = pack.extras.find(e => e.sha256.startsWith(id));
    assert.ok(rec, "manifest has " + id);
    assert.equal(rec.slot, undefined, "an extra never takes a slot");
    const file = new URL("../battle-pack/" + rec.file, import.meta.url);
    assert.ok(existsSync(file), rec.file);
    assert.equal(createHash("sha256").update(readFileSync(file)).digest("hex"), rec.sha256);
  }
});

test("battle themes: one default and Alternative 01 per mode, labels in J's pattern", () => {
  const g = sets.G001.tracks;
  for (const mode of ["Solo", "Party", "Alliance"]) {
    assert.equal(g.filter(t => t.mode === mode && t.variant === 0).length, 1);
    assert.equal(g.filter(t => t.mode === mode && t.variant === 1).length, 1);
  }
  const solo = g.find(t => t.mode === "Solo" && t.variant === 0), alt = g.find(t => t.mode === "Solo" && t.variant === 1);
  assert.equal(solo.id, "78d5829eb5edc85aaea418f897e9e4bc", "the installed default is unchanged");
  // (0.13.0) labels name the Melodies of Forever volume
  assert.equal(battleLabel(solo), "Solo — Vol. 1 — Against the Odds — J-NULL × NOX");
  assert.equal(battleLabel(alt), "Solo — Vol. 2 — One Blade Drawn — J-NULL × NOX");
  assert.equal(battleLabel({ title: "Choose to Fight" }), "");
  assert.ok(g.every(t => !t.role || !t.role.startsWith("listening")), "battle themes never join Radio");
});

test("Roots: the album take replaces the launcher version in playlists, once, without duplicates", () => {
  const rep = catalog.replacements.find(r => r.launcher === "chronicle_roots");
  assert.equal(rep.by, sets.A001.tracks.find(t => t.no === 3).id);
  const old = "0456d0229c78cc5934c5945161ddee4a", albumRoots = rep.by, other = "a".repeat(32);
  const library = { tracks: { [old]: { replacedBy: albumRoots }, [albumRoots]: {}, [other]: {} } };
  const prefs = settings({ playlists: [{ id: "p1", name: "Mine", tracks: [other, old, albumRoots] },
    { id: "p2", name: "Two", tracks: [old] }] });
  assert.equal(remapReplaced(prefs, library), true);
  assert.deepEqual(prefs.playlists[0].tracks, [other, albumRoots]);
  assert.deepEqual(prefs.playlists[1].tracks, [albumRoots]);
  assert.equal(remapReplaced(prefs, library), false, "nothing left to move on the next start");
  assert.equal(remapReplaced(undefined, library), false);
});

test("release notice: a batch from one album names it", () => {
  const t = n => ({ group: "album", role: "listening", album: "Resonance of Vana’diel", title: "S" + n });
  const library = { tracks: Object.fromEntries([1, 2, 3, 4, 5, 6, 7].map(n => [String(n), t(n)])) };
  assert.equal(releaseNoticeText(["1", "2", "3", "4", "5", "6", "7"], library), "7 new songs available — Resonance of Vana’diel");
});
