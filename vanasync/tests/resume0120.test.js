// (0.12.0, J's Resume Battle Music handoff) the setting, and what the mixer does with a saved place: it is set before
// the track is heard, a looping theme wraps it, and a file that will not seek plays from its start.
import test from "node:test";
import assert from "node:assert/strict";
import { Mixer } from "../app/audio.js";
import { settings, select, CombatState } from "../app/core.js";

globalThis.requestAnimationFrame = callback => setTimeout(() => callback(performance.now()), 4);
globalThis.cancelAnimationFrame = clearTimeout;
const audio = (extra = {}) => ({ currentTime: 0, duration: 200, volume: 0, paused: true, log: [],
  play() { this.log.push(["play", this.currentTime, this.volume]); this.paused = false; return Promise.resolve(); },
  pause() { this.paused = true; }, removeAttribute() {}, load() {}, ...extra });
const target = (key, id, options = {}) => ({ key, id, channel: "battle", loop: true, ownership: "custom",
  match: null, position: 0, ...options });

test("the setting is off unless chosen, and is kept", () => {
  assert.equal(settings().battleResume, false);
  assert.equal(settings({ battleResume: true }).battleResume, true);
  assert.equal(settings({ battleResume: "yes" }).battleResume, false);
  assert.equal(settings(JSON.parse(JSON.stringify(settings({ battleResume: true })))).battleResume, true);
  // the zone track's own "picks up where it was" setting is a different one and is not touched
  assert.equal(settings({ battleResume: true }).resume, true);
});

test("the battle theme's target is the same with the setting on: only where it starts changes", () => {
  const state = new CombatState();
  state.update({ engaged: true, members: 1, alliance: false, zone: 100, cutscene: false }, 0);
  const slots = { solo: "a".repeat(32) };
  const pick = prefs => select(settings({ mode: "Resonance", slots, ...prefs }), state, 10, false,
    { defaults: slots, library: { tracks: {}, sets: [] } }).stack[0];
  const off = pick({});
  const on = pick({ battleResume: true });
  assert.deepEqual(on, off);
  assert.equal(off.channel, "battle");
  assert.equal(off.position, 0);
});

test("a saved place is set before the track is heard", async () => {
  const made = [];
  const mixer = new Mixer({ changed() {}, error() {}, ended() {} }, async () => (made.push(audio()), made.at(-1)));
  await mixer.reconcile([target("solo", "x", { position: 73.5 })], { x: true }, 0.5);
  assert.deepEqual(made[0].log[0], ["play", 73.5, 0]);      // already there, and silent, when play() is called
  assert.equal(mixer.position("solo"), 73.5);
  mixer.stop();
});

test("a looping theme wraps a place beyond its length; no place means the start", async () => {
  const made = [];
  const mixer = new Mixer({ changed() {}, error() {}, ended() {} }, async () => (made.push(audio()), made.at(-1)));
  await mixer.reconcile([target("solo", "x", { position: 430 })], { x: true }, 0);
  assert.equal(made[0].currentTime, 30);
  await mixer.reconcile([target("party", "y")], { y: true }, 0);
  assert.equal(made[1].currentTime, 0);
  mixer.stop();
});

test("the same theme during the wait after a fight is left playing: no restart, no seek", async () => {
  const made = [];
  const mixer = new Mixer({ changed() {}, error() {}, ended() {} }, async () => (made.push(audio()), made.at(-1)));
  await mixer.reconcile([target("solo", "x", { position: 10 })], { x: true }, 0);
  made[0].currentTime = 42;
  // back in the fight before the wait ran out: the plan names the same theme, now with an older saved place
  await mixer.reconcile([target("solo", "x", { position: 10 })], { x: true }, 0);
  assert.equal(made.length, 1);
  assert.equal(made[0].currentTime, 42);
  mixer.stop();
});

test("a file that will not seek plays from its start and the player is told", async () => {
  const told = [];
  const broken = audio();
  let at = 0;
  Object.defineProperty(broken, "currentTime", { get: () => at, set() { throw new Error("no seek"); } });
  const mixer = new Mixer({ changed() {}, error(t, e) { told.push(["error", e]); }, ended() {},
    seekFailed(t, e) { told.push(["seekFailed", t.id, e.message]); } }, async () => broken);
  await mixer.reconcile([target("solo", "x", { position: 50 })], { x: true }, 0);
  assert.deepEqual(told, [["seekFailed", "x", "no seek"]]);
  assert.equal(mixer.live.audio, broken);
  assert.equal(broken.paused, false);
  mixer.stop();
});
