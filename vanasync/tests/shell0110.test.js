// (0.11.0, JØ's Theme-Shaped Window handoff) the themed window's sizes and its switch
import test from "node:test";
import assert from "node:assert/strict";
import { fitSize, cleanSizes, themedRequested } from "../app/shell.js";
import { settings } from "../app/core.js";

test("only ?shell=themed makes the themed window", () => {
  assert.equal(themedRequested("?live=1&shell=themed"), true);
  assert.equal(themedRequested("?live=1"), false);
  assert.equal(themedRequested("?shell=standard"), false);
});

test("a size is never below the look's minimum or above the screen", () => {
  assert.deepEqual(fitSize("musicbox", [100, 100]), [440, 600]);
  assert.deepEqual(fitSize("musicbox", [3000, 3000], [1280, 720]), [1280, 720]);
  assert.deepEqual(fitSize("vsr", null), [480, 700]);                 // nothing remembered: the look's usual size
  assert.deepEqual(fitSize("musicbox", [500, 800], [1920, 1080]), [500, 800]);
  assert.deepEqual(fitSize("crystal", ["x", 2]), [420, 700]);         // nonsense: the usual size
  assert.deepEqual(fitSize("musicbox", [900, 900], [300, 300]), [440, 600]);  // a tiny screen: the minimum still
});

test("remembered sizes are cleaned, per look", () => {
  assert.deepEqual(cleanSizes({ musicbox: [500, 800], vsr: [1, -2], other: [3, 4], crystal: "big" }),
    { musicbox: [500, 800] });
  assert.deepEqual(cleanSizes(null), {});
});

test("the settings keep a size per look and drop the rest", () => {
  const s = settings({ windowSizes: { musicbox: [512.4, 801], nox: [0, 5], junk: [1, 1] } });
  assert.deepEqual(s.windowSizes, { musicbox: [512, 801] });
  assert.deepEqual(settings({}).windowSizes, {});
});
