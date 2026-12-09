// (0.10.1) J's Post-Patch Diagnostics and Game Sync Verification handoffs (2026-12-08): the mount and fishing holds.
// The player passes a game snapshot on only when it changes, exactly as pollGame() does here.
import test from "node:test";
import assert from "node:assert/strict";
import { CombatState, MOUNT_HOLD, FISHING_HOLD } from "../app/core.js";

const S = 1000;
// feed a timeline of snapshots the way the player does: only a change reaches update()
function run(timeline) {
  const state = new CombatState();
  let last = "";
  return (snapshot, now) => {
    const key = JSON.stringify(snapshot);
    if (key !== last) { last = key; state.update({ ...state.game, ...snapshot }, now); }
    return state;
  };
}

test("mount: a long ride keeps Mount Music for the full hold after dismounting", () => {
  const feed = run();
  let state = feed({ mount: true }, 0);
  for (let t = 1; t <= 30; t++) state = feed({ mount: true }, t * S);       // 30 s on the chocobo, same snapshot
  state = feed({ mount: false }, 30 * S);                                  // dismount
  assert.equal(state.activity(30 * S + 1), "mount", "right after dismounting");
  assert.equal(state.activity(30 * S + (MOUNT_HOLD - 0.5) * S), "mount", "still inside the hold");
  assert.equal(state.activity(30 * S + (MOUNT_HOLD + 0.5) * S), "", "the hold is over");
});

test("mount: a zone line during a long ride does not end Mount Music", () => {
  const feed = run();
  feed({ mount: true, zone: 100 }, 0);
  let state = feed({ mount: false, zone: 101 }, 20 * S);                   // the zone change: not riding for a moment
  assert.equal(state.activity(21.5 * S), "mount");
  state = feed({ mount: true, zone: 101 }, 22 * S);
  assert.equal(state.activity(40 * S), "mount");
});

test("mount: a fight right after dismounting ends the hold (battle music, never Mount Music)", () => {
  const feed = run();
  feed({ mount: true }, 0);
  const state = feed({ mount: false, engaged: true }, 10 * S);
  assert.equal(state.activity(11 * S), "", "no Mount Music during the fight");
});

test("fishing: a long fishing spell keeps Fishing Music between casts", () => {
  const feed = run();
  feed({ fishing: true }, 0);
  let state = feed({ fishing: false }, 60 * S);                            // the line comes in after a minute
  assert.equal(state.activity(60 * S + (FISHING_HOLD - 1) * S), "fishing");
  state = feed({ fishing: true }, 70 * S);                                 // cast again
  state = feed({ fishing: false }, 130 * S);
  assert.equal(state.activity(131 * S), "fishing");
  assert.equal(state.activity(130 * S + (FISHING_HOLD + 1) * S), "");
});
