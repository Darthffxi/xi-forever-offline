// (0.8.0, J's Growing Album Library and Radio handoff, revision 3) Radio's shuffle on every launch, the album view
// (progress, Upcoming titles), album shuffle, Radio auto-inclusion and the one-time release notice text.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { settings, Radio, radioPool, queueOf, albumView, offerNewAlbums, releaseNoticeText } from "../app/core.js";

function seeded(seed = 1) {
  return () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
}
const id = n => n.toString(16).padStart(32, "0");
const song = (set, no, extra = {}) => ({ set, no, group: "album", role: "listening", origin: "bundled", title: "Song " + no,
  artist: "J-NULL × NOX", album: "Album " + set, ...extra });
const pool = Array.from({ length: 10 }, (_, i) => id(i + 1));

test("a fresh launch's Radio round is shuffled, not the pool's sorted order", () => {
  const firsts = new Set();
  let sortedRounds = 0;
  for (let seed = 1; seed <= 30; seed++) {
    const radio = new Radio();
    radio.sync(pool, seeded(seed));            // what syncRadio() does at start, before anything else
    assert.equal(radio.round.length, pool.length);
    assert.deepEqual([...radio.round].sort(), [...pool].sort());
    firsts.add(radio.current());
    if (radio.round.join() === pool.join()) sortedRounds++;
  }
  assert.ok(firsts.size >= 5, "the first song changes from launch to launch (" + firsts.size + " different)");
  assert.equal(sortedRounds, 0, "no launch plays the songs in their sorted order");
});

test("each song plays once per round, and a new round never starts with the song that just played", () => {
  const radio = new Radio();
  const random = seeded(7);
  radio.sync(pool, random);
  let previous = null;
  for (let round = 0; round < 20; round++) {
    const heard = [];
    for (let i = 0; i < pool.length; i++) {
      const now = i === 0 && round === 0 ? radio.current() : radio.next(pool, random);
      assert.notEqual(now, previous, "no song twice in a row");
      heard.push(now);
      previous = now;
    }
    assert.equal(new Set(heard).size, pool.length, "round " + round + ": every song once");
  }
});

test("one song and no songs: no endless loop, nothing to play", () => {
  const one = new Radio();
  one.sync([pool[0]], seeded(3));
  assert.equal(one.current(), pool[0]);
  assert.equal(one.next([pool[0]], seeded(3)), pool[0]);
  const none = new Radio();
  none.sync([], seeded(3));
  assert.equal(none.current(), null);
  assert.equal(none.next([], seeded(3)), null);
});

test("a song that arrives while Radio plays joins later in the round; the current song stays", () => {
  const radio = new Radio();
  const random = seeded(11);
  radio.sync(pool.slice(0, 5), random);
  radio.next(pool.slice(0, 5), random);
  const playing = radio.current();
  radio.sync([...pool.slice(0, 5), pool[9]], random);
  assert.equal(radio.current(), playing);
  assert.ok(radio.round.indexOf(pool[9]) > radio.index, "the new song comes after the current one");
  radio.sync(pool.slice(0, 5).filter(x => x !== radio.round[radio.index + 1]), random);   // a hidden song leaves at once
  assert.equal(radio.current(), playing);
});

const library = {
  sets: [
    { id: "A001", group: "album", name: "Resonance of Vana'diel", size: 11, planned:
      [{ no: 1, title: "A World Unwritten" }, { no: 2, title: "The Weight of a Crown" }] },
    { id: "A003", group: "album", name: "Chains of Creation", project: "DISSØNANCE", size: 8,
      planned: [{ no: 2, title: "The Lost City" }] }
  ],
  tracks: {
    [id(1)]: song("A003", 1, { title: "Faded Memories", album: "Chains of Creation", isNew: true }),
    [id(2)]: song("A001", 3, { title: "Roots" }),
    [id(3)]: song("A001", 4, { title: "Built, Not Born", removed: true })
  }
};

test("album view: progress, Upcoming titles, and only playable songs to play", () => {
  const view = albumView(library.sets[0], library);
  assert.deepEqual(view.playable, [id(2)]);
  assert.deepEqual(view.missing, [id(3)]);
  assert.deepEqual(view.upcoming.map(p => p.title), ["A World Unwritten", "The Weight of a Crown"]);
  assert.equal(view.progress, "1 of 11 tracks available");
  const coc = albumView(library.sets[1], library);
  assert.equal(coc.progress, "1 of 8 tracks available");
});

test("Shuffle available tracks keeps its order; a song that came since goes after it", () => {
  const prefs = settings({ active: "set:A001", albumOrder: { A001: [id(2)] } });
  const lib = { sets: [], tracks: { [id(2)]: song("A001", 3), [id(4)]: song("A001", 1) } };
  assert.deepEqual(queueOf(prefs, lib), [id(2), id(4)]);
  const plain = settings({ active: "set:A001" });
  assert.deepEqual(queueOf(plain, lib), [id(4), id(2)]);
  assert.deepEqual(settings({ albumOrder: { A001: ["../x", id(2)], bad: [id(2)] } }).albumOrder, { A001: [id(2)] });
});

test("a released album joins Radio once; unticking it later sticks", () => {
  const prefs = settings({});
  assert.equal(offerNewAlbums(prefs, library), true);
  assert.deepEqual(prefs.radio.sort(), ["A001", "A003"]);
  assert.ok(radioPool(prefs, library).includes(id(1)));
  assert.ok(!radioPool(prefs, library).includes(id(3)), "a hidden song never comes back");
  prefs.radio = prefs.radio.filter(s => s !== "A003");
  assert.equal(offerNewAlbums(prefs, library), false);
  assert.ok(!prefs.radio.includes("A003"), "the player's choice stays");
  const kept = settings(JSON.parse(JSON.stringify(prefs)));
  assert.deepEqual(kept.radioKnown.sort(), ["A001", "A003"], "remembered across restarts");
});

test("an album with no playable song is not offered yet", () => {
  const prefs = settings({});
  const empty = { sets: [{ id: "A002", group: "album", name: "Straight Outta Vana'diel", planned: [{ no: 3, title: "x" }] }],
    tracks: {} };
  assert.equal(offerNewAlbums(prefs, empty), false);
  assert.deepEqual(prefs.radioKnown, []);
});

test("release notice text: one song, several songs, nothing", () => {
  assert.equal(releaseNoticeText([id(1)], library),
    "New on VanaSync: Faded Memories — J-NULL × NOX (Chains of Creation · Available in Albums and Radio)");
  assert.equal(releaseNoticeText([id(1), id(2)], library), "2 new songs are available in VanaSync.");
  assert.equal(releaseNoticeText([id(3)], library), "", "a hidden song is not announced");
  assert.equal(releaseNoticeText(["f".repeat(32)], library), "");
  assert.equal(settings({}).releaseNotice, true);
  assert.equal(settings({ releaseNotice: false }).releaseNotice, false);
});

test("catalog: the 29 locked titles in their albums and order", () => {
  const catalog = JSON.parse(readFileSync(new URL("../catalog.json", import.meta.url), "utf8"));
  const albums = Object.fromEntries(catalog.sets.filter(s => s.group === "album").map(s => [s.id, s]));
  // (0.9.0) main tracks only: Resonance's bonus track (12) is not one of the locked main titles
  const titles = set => [...(set.tracks ?? []).filter(t => !t.bonus).map(t => [t.no, t.title]), ...(set.planned ?? []).map(t => [t.no, t.title])]
    .sort((a, b) => a[0] - b[0]).map(([, t]) => t);
  assert.deepEqual(titles(albums.A001), ["A World Unwritten", "The Weight of a Crown", "Roots", "Built, Not Born",
    "Against the Grain", "Wonder", "No Wrong Notes", "Somewhere to Belong", "The Space Between", "Common Ground", "Resonance"]);
  assert.deepEqual(titles(albums.A002), ["Straight Outta Vana’diel", "Chocobo Drift", "No Gil, No Problem",
    "Moogle Frequency", "Aggro Magnet", "Home Point Hijack", "Too Cool to Warp", "Linkshell After Dark",
    "Ballista Bounce", "Don’t Touch That Dial"]);
  assert.deepEqual(titles(albums.A003), ["Faded Memories", "The Lost City", "Empty Salvation", "Divine Error",
    "Three Paths", "The Last Verse", "Chains of Creation", "Silence"]);
  // (0.13.0, J's Chains of Creation Complete handoff) the album artist of Chains of Creation is DISSØNANCE
  assert.equal(albums.A003.artist, "DISSØNANCE");
  for (const set of [albums.A001, albums.A002]) {
    assert.equal(set.artist, "J-NULL × NOX");
    assert.equal(titles(set).length, set.size);
  }
  assert.equal(albums.A003.project, "DISSØNANCE");
  assert.equal(albums.A003.tracks[0].id, "ce91505732fbf4e4c694b5f4c819bf4a");
});
