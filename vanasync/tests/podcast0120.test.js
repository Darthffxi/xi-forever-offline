// (0.12.0, J's Podcasts / Out of Sync Launch handoff) the series in the shipped catalog, episode order, what plays
// while Podcasts is chosen (nothing of Game Sync takes over), the end of the last episode, and that episodes stay out
// of Radio, promos and the song notices.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import { LISTEN, settings, select, CombatState, radioEligible, radioPool, isEpisode, isCommercial, podcastSets,
  podcastQueue, podcastAdvance, playbackReason, releaseNoticeText, promoPool } from "../app/core.js";

const here = new URL("..", import.meta.url);
const catalog = JSON.parse(readFileSync(new URL("catalog.json", here), "utf8"));
const pack = JSON.parse(readFileSync(new URL("battle-pack.json", here), "utf8"));
const series = catalog.sets.filter(set => set.group === "podcast");
const E1 = "1".repeat(32), E2 = "2".repeat(32), E3 = "3".repeat(32), SONG = "a".repeat(32), AD = "c".repeat(32);
const library = { sets: [{ id: "P001", group: "podcast", name: "Out of Sync podcast" },
    { id: "A001", group: "album", name: "Album" }],
  tracks: { [E2]: { set: "P001", group: "podcast", role: "episode", no: 2, title: "Two" },
    [E1]: { set: "P001", group: "podcast", role: "episode", no: 1, title: "One" },
    [E3]: { set: "P001", group: "podcast", role: "episode", no: 10, title: "Ten" },
    [SONG]: { set: "A001", group: "album", role: "listening", no: 1, title: "Song" },
    [AD]: { set: "G006", group: "gameplay", role: "commercial", no: 1, title: "Promo" } } };

test("the shipped series: Out of Sync podcast, one Episode 01, the supplied file unchanged", () => {
  assert.equal(series.length, 1);
  const [show] = series;
  assert.equal(show.id, "P001");
  assert.equal(show.name, "Out of Sync podcast");
  assert.equal(show.tracks.length, 1);
  const [episode] = show.tracks;
  assert.equal(episode.no, 1);
  assert.equal(episode.role, "episode");
  assert.equal(episode.episode, "out-of-sync-ep01");
  assert.equal(episode.title, "OUT OF SYNC — EP. 01: Different Minds, Shared Melodies (v2.0 — Between the Notes)");
  assert.equal(episode.artist, "jnull");
  const sha = "e76ddb1ca5853b7706ed640cdac7eb7d5697955d132f3a6e78b78786ff728137";     // the handoff's SHA256SUMS.txt
  assert.equal(episode.id, sha.slice(0, 32));
  const files = pack.extras.filter(e => e.sha256 === sha);
  assert.equal(files.length, 1);
  const path = new URL("battle-pack/" + files[0].file, here);
  assert.ok(existsSync(path));
  assert.equal(createHash("sha256").update(readFileSync(path)).digest("hex"), sha);
  // an episode is in no other set
  assert.ok(catalog.sets.every(set => set === show || !(set.tracks ?? []).some(t => t.id === episode.id)));
});

test("Podcasts is a Listen-to choice with its own place, kept across restarts", () => {
  assert.ok(LISTEN.includes("podcast"));
  assert.deepEqual(settings().podcast, { set: "", cursor: 0, position: 0, paused: false });
  const kept = settings(JSON.parse(JSON.stringify(settings({ listen: "podcast",
    podcast: { set: "P001", cursor: 2, position: 61.5, paused: true } }))));
  assert.equal(kept.listen, "podcast");
  assert.deepEqual(kept.podcast, { set: "P001", cursor: 2, position: 61.5, paused: true });
  assert.deepEqual(settings({ podcast: { set: "A001", cursor: -4, position: "x" } }).podcast,
    { set: "", cursor: 0, position: 0, paused: false });
});

test("episodes come in episode order (10 after 2), only the playable ones", () => {
  assert.deepEqual(podcastSets(library).map(s => s.id), ["P001"]);
  assert.deepEqual(podcastQueue(library), [E1, E2, E3]);
  const gone = structuredClone(library);
  gone.tracks[E2].unavailable = true;
  assert.deepEqual(podcastQueue(gone, "P001"), [E1, E3]);
  assert.deepEqual(podcastQueue({ sets: [], tracks: {} }), []);
});

test("while Podcasts is chosen the episode plays through fights, mounts, fishing and zoning", () => {
  const prefs = settings({ listen: "podcast", mode: "Resonance", slots: { solo: SONG, mount: SONG, fishing: SONG } });
  const ctx = { defaults: prefs.slots, library, podcast: { queue: [E1, E2, E3], cursor: 1, position: 12, paused: false } };
  const state = new CombatState();
  const top = () => select(prefs, state, 100, false, ctx).stack[0];
  const want = { key: "podcast/1", id: E2, channel: "podcast", ownership: "custom", match: null, loop: false, position: 12 };
  assert.deepEqual(top(), want);
  state.update({ engaged: true, members: 6, alliance: false, zone: 100, cutscene: false }, 10);
  assert.deepEqual(top(), want);                                       // a fight
  state.update({ engaged: false, members: 1, alliance: false, zone: 101, cutscene: false, mount: true }, 20);
  assert.deepEqual(top(), want);                                       // another zone, riding
  state.update({ engaged: false, members: 1, alliance: false, zone: 101, cutscene: false, fishing: true, mog: true }, 30);
  assert.deepEqual(top(), want);                                       // fishing, a Mog House
  // paused: nothing of VanaSync's plays (the game has its music back), and Game Sync still does not take over
  assert.deepEqual(select(prefs, state, 100, false, { ...ctx, podcast: { ...ctx.podcast, paused: true } }).stack, []);
  // choosing Game Sync again gives the game its say back
  assert.equal(select(settings({ ...prefs, listen: "game" }), state, 100000, false, ctx).stack[0].channel, "activity");
});

test("the end of an episode: the next one, and after the last Podcasts stops instead of looping", () => {
  const state = { cursor: 0, position: 44, paused: false };
  assert.equal(podcastAdvance(state, 3), true);
  assert.deepEqual(state, { cursor: 1, position: 0, paused: false });
  state.cursor = 2;
  assert.equal(podcastAdvance(state, 3), false);
  assert.deepEqual(state, { cursor: 0, position: 0, paused: true });
  const single = { cursor: 0, position: 200, paused: false };              // one episode: it ends, nothing loops
  assert.equal(podcastAdvance(single, 1), false);
  assert.deepEqual(single, { cursor: 0, position: 0, paused: true });
  const back = { cursor: 0, position: 9, paused: false };
  assert.equal(podcastAdvance(back, 3, -1), true);
  assert.equal(back.cursor, 0);
});

test("episodes never reach Radio, the promo breaks or the new-song notice; songs never reach Podcasts", () => {
  assert.ok(isEpisode(library.tracks[E1]) && !isEpisode(library.tracks[SONG]) && !isCommercial(library.tracks[E1]));
  assert.equal(radioEligible(library.tracks[E1]), false);
  assert.deepEqual(radioPool(settings({ radio: ["A001", "P001", "mine"] }), library), [SONG]);
  assert.deepEqual(promoPool(library, { [E1]: "e.mp3", [AD]: "ad.mp3" }), [AD]);
  assert.equal(releaseNoticeText([E1, E2], library), "");
  assert.ok(!podcastQueue(library).includes(SONG));
  // Radio's promo setting is its own: Podcasts has no promo of any kind in what it plays
  const prefs = settings({ listen: "podcast", promos: true });
  const stack = select(prefs, new CombatState(), 0, false, { library, radio: { promo: AD, id: SONG, index: 0 },
    podcast: { queue: [E1], cursor: 0, position: 0, paused: false } }).stack;
  assert.deepEqual(stack.map(t => t.key), ["podcast/0", "exploration"]);
  assert.equal(prefs.promos, true);
});

test("why this plays: Podcasts, the series, and that it was chosen by hand", () => {
  assert.equal(playbackReason({ listen: "podcast", key: "podcast/0", channel: "podcast", live: true,
    listName: "Out of Sync podcast" }), "Podcasts • Out of Sync podcast • Manual selection");
  assert.equal(playbackReason({ listen: "podcast", paused: true, listName: "Out of Sync podcast" }),
    "Podcasts • Out of Sync podcast • Paused");
});
