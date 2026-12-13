// (0.12.0, J's Straight Outta Vana'diel Complete Album handoff + display standard) the shipped catalog: the album is
// complete, every song has a bundled file whose hash is its id, nothing is listed twice, and the quiet album line.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import { albumLine, albumView, radioEligible } from "../app/core.js";

const here = new URL("..", import.meta.url);
const catalog = JSON.parse(readFileSync(new URL("catalog.json", here), "utf8"));
const pack = JSON.parse(readFileSync(new URL("battle-pack.json", here), "utf8"));
const album = catalog.sets.find(set => set.id === "A002");

test("Straight Outta Vana'diel is complete: ten songs in order, no Upcoming titles", () => {
  assert.equal(album.name, "Straight Outta Vana'diel");
  assert.equal(album.size, 10);
  assert.deepEqual(album.tracks.map(t => t.no), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  assert.deepEqual(album.tracks.map(t => t.title), ["Straight Outta Vana’diel", "Chocobo Drift", "No Gil, No Problem",
    "Moogle Frequency", "Aggro Magnet", "Home Point Hijack", "Too Cool to Warp", "Linkshell After Dark",
    "Ballista Bounce", "Don’t Touch That Dial"]);
  assert.ok(album.tracks.every(t => t.artist === "J-NULL × NOX"));
  assert.ok(!(album.planned ?? []).length);
  assert.deepEqual(album.tracks[0].aliases, ["Straight Outta Jeuno", "VSR 01 — Straight Outta Jeuno"]);
});

test("every song of the album is one bundled file, and the file is the one its id names", () => {
  const files = new Map(pack.extras.map(e => [e.sha256.slice(0, 32), e]));
  for (const track of album.tracks) {
    const entry = files.get(track.id);
    assert.ok(entry, "no bundled file for " + track.title);
    assert.equal(pack.extras.filter(e => e.sha256 === entry.sha256).length, 1, track.title + " is bundled twice");
    if (entry.from === "launcher") continue;        // 01 is the launcher's own file (assets/press), kept once
    const path = new URL("battle-pack/" + entry.file, here);
    assert.ok(existsSync(path), entry.file + " is missing");
    assert.equal(createHash("sha256").update(readFileSync(path)).digest("hex"), entry.sha256, entry.file);
  }
  // no recording appears in two sets
  const ids = catalog.sets.flatMap(set => (set.tracks ?? []).map(t => t.id));
  assert.equal(new Set(ids).size, ids.length);
});

test("the album as the library shows it, and its place on Radio", () => {
  const tracks = Object.fromEntries(album.tracks.map(t => [t.id, { set: "A002", group: "album", role: "listening",
    origin: "bundled", no: t.no, title: t.title, artist: t.artist }]));
  const library = { tracks, sets: [{ id: "A002", group: "album", name: album.name, size: album.size, planned: [] }] };
  const view = albumView(library.sets[0], library);
  assert.equal(view.progress, "10 of 10 tracks available");
  assert.deepEqual(view.upcoming, []);
  assert.deepEqual(view.playable, album.tracks.map(t => t.id));     // 10 follows 09
  assert.ok(Object.values(tracks).every(radioEligible));
  assert.equal(albumLine(album.tracks[6].id, library), "Straight Outta Vana'diel  ·  07 / 10");
  assert.equal(albumLine(album.tracks[9].id, library), "Straight Outta Vana'diel  ·  10 / 10");
});

test("the album line is only for numbered songs of a bundled album", () => {
  const library = { sets: [{ id: "A001", group: "album", name: "Resonance of Vana'diel", size: 11 },
      { id: "G001", group: "gameplay", name: "Battle Themes" }],
    tracks: { a: { set: "A001", group: "album", no: 3 }, b: { set: "A001", group: "album", no: 12, bonus: true },
      c: { set: "G001", group: "gameplay", no: 1 }, d: { set: "", group: "album", no: 0 },
      e: { set: "A001", group: "album", no: 2, origin: "launcher" } } };
  assert.equal(albumLine("a", library), "Resonance of Vana'diel  ·  03 / 11");
  assert.equal(albumLine("b", library), "Resonance of Vana'diel  ·  Bonus");
  for (const id of ["c", "d", "e", "nope"]) assert.equal(albumLine(id, library), "");
});
