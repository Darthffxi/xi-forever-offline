# VanaSync 0.10.1: Post-Patch Diagnostics and Game Sync Verification, 2026-12-08

For J. Your two handoffs (VanaSync_Post_Patch_Diagnostics_Handoff, VanaSync_Game_Sync_Verification_Handoff), on top of
0.10.0. **Status: two confirmed faults found and fixed; the general "not responding" could not be reproduced; the real
in-game checks are still to do (Hurami).** Everything below was run on the real host (`server.py`), the real player
(`app/`, headless Chrome on Linux) and the real add-on (`vanasync.lua` in a Lua stand-in of the game). Nothing here was
seen in the real game or on Windows.

## 1. What changed in the latest patches
- **v0.4.16 / v0.4.17 (players' latest):** VanaSync 0.10.0 (Resonance 07-08, the Alt battle set, layout pass). The
  add-on is 0.7.1 in both (unchanged since 1 Dec). Launcher side of VanaSync unchanged.
- **Kit after v0.4.17 (dev PC only, not released yet), 8 Dec 17:47:** the launcher's theme songs ship as WAV too:
  15 `.wav` files beside the `.mp3` files in `assets\press`. VanaSync reads that folder for the Launcher Collection.

## 2. Symptoms and how they were reproduced
| Area | Observed (0.10.0) |
|---|---|
| Start-up, Start music, all six Listen-to modes, Battle music menu, settings after reopening | Normal: every mode switches in under 3 s, no console errors, settings (incl. the Alt set) kept. |
| Launcher Collection with the WAV build | Every check swaps each song between its MP3 and WAV and copies 26 files again (measured: "updated 26" on every run). |
| Mount Music on dismount | After a ride longer than 8 s the music stops **the instant** you dismount; after a 3 s ride it stays 5 s. Meant: 8 s. |
| Mount Music at a zone line while riding | Same cause: after 8 s of riding, the brief "not riding" at a zone line ends it. |
| Combat | Correct in the player (see section 5). |

## 3. Causes (confirmed)
1. **Mount / Fishing holds.** `CombatState.update()` sets `rodeAt` (and `fishedAt`) whenever a snapshot says riding
   (fishing). But `pollGame()` in `app.js` only passes a snapshot on **when it changes**, so the hold ran from the moment
   you got on, not from the last riding state. Evidence: the timings in section 2 match exactly (10 s ride → 0 s hold;
   3 s ride → 5 s). Not new in this patch: it has been there since Mount Music (0.3.0); Fishing Music's 20 s hold had it
   since 0.2.0.
2. **WAV twins.** `LauncherCollection` groups songs by name without extension: `default.mp3` and `default.wav` both
   became source "default", so the two files fought over one entry on every check. On Windows, a song in use can't be
   swapped, which marks the check for a retry every 5 seconds (re-reading ~180 MB of audio each time). The retry loop is
   inferred from the code, **not seen on Windows**. This only affects the dev PC until the WAV change is released.

The general "VanaSync is no longer responding" was **not reproduced** on 0.10.0. If you saw it on v0.4.17 (no WAV
files there), please send what's below in section 8.

## 4. Changes (backups `*.before-vanasync0101` on the PC)
- `app/core.js`: `CombatState.update()` starts the mount hold when riding stops, and the fishing hold when fishing stops
  (two lines + note). Nothing else in the state machine changed.
- `server.py`: `LauncherCollection.files()` leaves out the `.wav` twin of an `.mp3`; `credit()` gives a WAV-only song
  its MP3 line from `music.json`. A profile the WAV build already churned settles back on the MP3 at the next check
  (one copy per song), then copies nothing.
- `package.json` 0.10.1, footer 0.10.1, `CHANGELOG.md`.
- New tests: `tests/gamesync0101.test.js` (4), `tests/test_launcher_wav_0101.py` (4). Both fail on 0.10.0 and pass now.
- Not changed: the add-on, battle detection, battle sets, any setting, any music file, the library.

## 5. Game Sync scenarios (headless player + UDP snapshots exactly as the add-on sends them, every 0.25 s)
"SIM" = simulated; the in-game column is for Hurami.

| Scenario | SIM before | SIM after | In game |
|---|---|---|---|
| Mount (status 5 or 85) → Mount Music starts | PASS | PASS | NOT TESTED |
| Repeated identical snapshots while riding don't restart the track | PASS | PASS | NOT TESTED |
| Dismount → Mount Music for 8 s, then back to the game's music | **FAIL** (cut at once after a long ride) | PASS (8-9 s) | NOT TESTED |
| Zone line while riding (brief "not riding") | **FAIL** (after 8 s of riding) | PASS | NOT TESTED |
| Mount/dismount 3× quickly: no restart | PASS | PASS (track continues from its place) | NOT TESTED |
| Engage → battle theme (Solo: Against the Odds) | PASS | PASS | NOT TESTED |
| Same fight, repeated snapshots / target swap: no restart | PASS | PASS | NOT TESTED |
| Fight over → 5 s grace, then game music | PASS | PASS | NOT TESTED |
| Re-engage during the grace: same track carries on | PASS | PASS | NOT TESTED |
| Alt set: One Blade Drawn | PASS | — | NOT TESTED |
| Party of 3: Beyond the Veil | PASS | — | NOT TESTED |
| Dismount straight into a fight: battle theme takes over | PASS | PASS | NOT TESTED |

Add-on (real `vanasync.lua`, Lua stand-in game): status 5 and 85 → `mount:true`; zone line → a short `mount:false`;
drawn on an unclaimed monster → `battle:true` at once; first hit / target swap → no change; battle ends 1.0-1.25 s after
the last threat. **Hate before drawing:** implemented as `/vanasync battle aggro`, **off by default**, so by default
battle music waits until you draw (the game's own music starts on aggro). That setting is not saved: it resets when
the add-on reloads. Left as it is: your call (and an in-game check) whether it should be on by default and saved.

## 6. Tests
Node 84/84; Python: VanaSync 80/80 and the launcher's VanaSync tests 27 pass (add-on tests run with lupa). `dev/launcher-tests/test_vanasync.py` has 2 failures that are
**stale, not regressions** (they still expect add-on 0.4.0's snapshot without `threat`/`battle`): same result before
and after this change.

## 7. In-game steps (Hurami)
1. Update, open the launcher, PLAY with the vanasync add-on on, press **Start music**, Listen to: **Game Sync**.
2. In game: `/vanasync debug` (shows state changes in chat).
3. Mount a chocobo → Plume de Chocobo starts. Ride 20+ s, cross a zone line → it keeps playing. Dismount → it plays
   about 8 s more, then the game's music.
4. Draw on a monster → Solo theme; let it hit you, kill it → theme ends a few seconds after, game music back. Pull a
   second monster during those seconds → same track carries on.
5. Battle music → **VanaSync Battle Themes (Alt)**, repeat 4 → One Blade Drawn.
6. Optional: `/vanasync battle aggro`, let a monster aggro you before drawing → battle music starts on aggro.
7. If anything fails: `/vanasync status` in chat (screenshot), and the player window's text under Now Playing.

## 8. If the player still stops responding
Please send: what you clicked, what the window showed, and whether the game's music came back. On the PC: the launcher's
`logs\launcher.log`, and a screenshot of the player with **F12 → Console** open (any red lines). We could not read
`%LOCALAPPDATA%\VanaSync` from here (its `launcher.json` says what the Launcher Collection last did).

## 9. How to undo
Put back the `*.before-vanasync0101` copies of `app/core.js`, `server.py`, `package.json`, `app/index.html`,
`CHANGELOG.md`, and delete the two new test files. Nothing in `%LOCALAPPDATA%\VanaSync` needs undoing (the Launcher
Collection re-checks itself).
