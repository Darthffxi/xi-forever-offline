// (0.12.0, J's report of 12 Dec: "the music of the player is paused by speaking to certain NPCs and interacting with
// chests, survival guides and crystals") The game reports one state for all of those and for real cutscenes. Only
// Game Sync hands the music to the game in that state; music chosen by hand plays on.
import test from "node:test";
import assert from "node:assert/strict";
import { settings, select, CombatState, handsOver } from "../app/core.js";

const S = "a".repeat(32), E = "e".repeat(32);
const event = (extra = {}) => { const state = new CombatState();
  state.update({ engaged: false, members: 1, alliance: false, zone: 100, cutscene: true, ...extra }, 0); return state; };
const ctx = { queue: [S], radio: { id: S, index: 0, position: 3, paused: false },
  podcast: { queue: [E], cursor: 0, position: 5, paused: false }, library: { tracks: {}, sets: [] } };
const top = (prefs, state = event()) => select(settings(prefs), state, 100000, false, ctx).stack[0];

test("Game Sync still gives the music to the game in a cutscene or a conversation", () => {
  assert.equal(handsOver(settings({ listen: "game" }), { cutscene: true }), true);
  assert.equal(handsOver(settings({ listen: "game" }), { cutscene: false }), false);
  const t = top({ listen: "game", mode: "Resonance", slots: { moghouse: S, mount: S } }, event({ mog: true, mount: true }));
  assert.equal(t.key, "cutscene");
  assert.equal(t.ownership, "native");
});

test("music chosen by hand plays on through it: Playlist, Radio, Podcasts, and the hand-picked activities", () => {
  for (const listen of ["playlist", "radio", "podcast", "fishing", "venture", "mount"])
    assert.equal(handsOver(settings({ listen }), { cutscene: true }), false, listen);
  assert.equal(top({ listen: "playlist", active: "pl:x", playlists: [{ id: "x", name: "x", tracks: [S] }] }).key, "album/0");
  assert.deepEqual([top({ listen: "radio" }).key, top({ listen: "radio" }).position], ["radio/0", 3]);
  assert.deepEqual([top({ listen: "podcast" }).key, top({ listen: "podcast" }).position], ["podcast/0", 5]);
  assert.equal(top({ listen: "fishing", slots: { fishing: S } }).key, "activity/fishing");
  // the target is the very same one as outside the event, so the mixer leaves the track playing (no restart)
  const calm = new CombatState();
  calm.update({ engaged: false, members: 1, alliance: false, zone: 100, cutscene: false }, 0);
  assert.deepEqual(top({ listen: "radio" }), select(settings({ listen: "radio" }), calm, 100000, false, ctx).stack[0]);
});

test("paused by hand stays silent in an event (the game has its music), and the ambience follows the same rule", () => {
  assert.deepEqual(select(settings({ listen: "radio" }), event(), 100000, false,
    { ...ctx, radio: { ...ctx.radio, paused: true } }).stack, []);
  assert.equal(select(settings({ listen: "game", slots: { ambience: S } }), event(), 100000, false, ctx).ambience, null);
  assert.equal(select(settings({ listen: "radio", slots: { ambience: S } }), event(), 100000, false, ctx).ambience.id, S);
});
