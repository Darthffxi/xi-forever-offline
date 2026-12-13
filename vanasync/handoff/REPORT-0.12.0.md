# VanaSync 0.12.0: report for JØ (12 Dec 2026)

Three of the handoffs from 10-11 December are built. Three are not, and why is at the end.
Nothing here was tried in the real game: the checks below ran the real player page in headless Chrome against the real
host (simulator page, real MP3s), plus the unit tests. Every in-game line is NOT TESTED.

## 1. Resume Battle Music (Cliffleaf's request): built

- **Did it exist already?** No. Zone and activity music already picked up after a fight ("Zone music picks up where
  it was"); battle themes always started over. The mixer could already start a track at a place, so no audio change
  was needed beyond a guard.
- **Where:** Game Sync, right under Battle music: "Resume battle music — Continue each battle track from where it last
  stopped." A "?" explains it. Off for every install (existing and new); the switch is saved, also between the
  Standard and Themed windows.
- **How a place is taken:** while the battle theme is the track that plays, at every change of plan and at the moment
  the wait after a fight runs out (the start of its fade-out). The next fight starts it there, already in place and
  silent before it fades in. Nothing is skipped; the part that was fading out (your crossfade length) is heard again.
- **How a track is identified:** by its id, which is the file's own hash. Two songs with one title never share a
  place, and a replaced file never inherits one.
- Places live in the player's memory only: closing the player forgets them. Switching the setting off forgets them.
- Files: `app/core.js` (setting `battleResume`), `app/app.js` (`battleMemo`, `rememberBattle`, the plan, the toggle),
  `app/audio.js` (a place that cannot be set no longer stops the track), `app/index.html`.

| Check (handoff's list) | Result |
|---|---|
| 1 fight, leave, fight again: resumes near its place | PASS (Chrome: left at about 6.1 s, back at 7.05 s one second in) |
| 2 several short fights move through the song | PASS (Chrome: 7.0 → 14.5 s over three more fights) |
| 3 back in during the wait: no restart, no backward jump | PASS (Chrome and unit test) |
| 4 Solo, Party, Alliance, Alt keep their own places | PASS for Solo, Party, Alt Solo (Chrome); Alliance by the same code, NOT TESTED separately |
| 5 a theme that finishes | PASS by unit test (battle themes loop; a place past the end wraps) ; not listened through |
| 6 switched off: from the beginning again | PASS (Chrome) |
| 7 restart: the switch is kept, the places are not | PASS (Chrome) |
| 8 missing or replaced file, failed seek | failed seek PASS (unit test); a replaced file has a new id (by design); missing file: existing fallback, unchanged |
| 9 volume, crossfade, other Game Sync, Radio, playlists | PASS for Radio, Game Sync fights, Podcasts (Chrome); volume and crossfade code untouched |
| 10 keyboard, label, themes, sizes | label and keyboard PASS (a real checkbox); seen in Music Box at 380 and 520 px; other three looks NOT TESTED |
| In the real game | NOT TESTED |

Roll back: switch it off (nothing else changes), or restore the `.before-vanasync0120` files.

## 2. Podcasts / Out of Sync launch: built

- **Podcasts** is a seventh Listen-to button. Its section lists each series as a fold-out with its episodes in episode
  order; choosing an episode plays it. Controls: Play / Pause, Previous, Next, "Episode 1 of 1", and the progress line
  can be clicked or moved with the arrow keys (10 s; Page Up / Down 60 s; Home).
- **Out of Sync podcast** is one catalog record (set `P001`, group `podcast`). Episode 01 is your file, byte for byte
  (sha256 e76ddb1c…28137, checked against SHA256SUMS.txt), with its embedded title and artist "jnull". The trailing
  "2" in the file name is nowhere.
- **Where the file lives:** `vanasync/battle-pack/Out of Sync - EP 01 - Different Minds, Shared Melodies.mp3`, listed
  in `battle-pack.json`. That is the managed bundled-media folder every install gets; nothing points at the zip.
- **No promos:** Podcasts never builds a promo into what it plays, whatever Radio's setting is, and that setting is
  not changed. Episodes have the role "episode": Radio, the promo pool, playlists, assignment menus and the
  "new songs" notice all leave them out.
- **Order and end:** episode order, no shuffle. After the last episode Podcasts pauses at Episode 01 (no loop).
  There is no repeat control for podcasts.
- **One source:** Podcasts uses the same mixer as everything else. While it is chosen, fights, mounts, fishing, Mog
  Houses and zoning do not take over; choosing Game Sync gives the game its say back.
- **Not in the Playlist picker.** The series is reachable from Podcasts only. Say if you want it there too.
- Its place and pause are saved (a restart continues the episode where it was).

**Adding Episode 02 later** (no code): put the MP3 in `vanasync/battle-pack`, add `{ "file", "sha256" }` to
`battle-pack.json` "extras", and add a track to `P001` in `catalog.json`: `"no": 2`, `"id"` (first 32 hex digits of
the sha256), `"title"`, `"artist"`, `"role": "episode"`, `"episode": "out-of-sync-ep02"`. A replacement recording
takes the old entry's place (same no and episode name, new id). A second series is a new set `P002`.
The same file twice cannot make two episodes: the id is the file's hash and a track id belongs to one set.

| Check | Result |
|---|---|
| Podcasts button visible and usable | PASS in Music Box at 380 / 520 px (in a narrow window it takes a row of its own under the six); other looks NOT TESTED |
| One series, one Episode 01, embedded title | PASS |
| Plays, pauses, seeks, ends normally | PASS (Chrome, the real MP3, 3:22) |
| Volume / mute | uses the Album volume slider like Radio; NOT TESTED by ear |
| Previous / Next / end with one episode | PASS (Previous restarts it, Next is disabled, the end stops) |
| No commercials, also with Radio promos on | PASS |
| Switching modes: no overlap | PASS (Podcasts ↔ Radio ↔ Game Sync, one audible source each time) |
| Combat, mount, zone do not take over; Game Sync works again after | PASS |
| Survives a restart | setting and place PASS (unit test); the media path is the bundled folder |
| Reimport does not duplicate | by design (hash ids); the import button is for your own music and was not used |
| Future-episode order (10 after 2) | PASS (unit test with made-up entries, none shipped) |
| Radio, playlists, Game Sync still work | PASS (Chrome) |
| In the real game, the in-game icon | NOT TESTED. The icon will show the label "Podcasts" with the Manual colour; Play / Pause, Next, Previous from the icon are wired but not tried |

Cutscenes and conversations do not interrupt an episode either (see the section on the pause below).

## 3. Straight Outta Vana'diel, complete: built (album part), display standard started

| # | Title | Result |
|---|---|---|
| 01 | Straight Outta Vana'diel | reused. Installed file and the package's "VSR 01 — Straight Outta Jeuno" differ only in tags (same audio stream); the installed record, with its history, stays. "Straight Outta Jeuno" is a search alias |
| 02 | Chocobo Drift | reused (identical file) |
| 03 | No Gil, No Problem | added |
| 04 | Moogle Frequency | added |
| 05 | Aggro Magnet | added |
| 06 | Home Point Hijack | added |
| 07 | Too Cool to Warp | added |
| 08 | Linkshell After Dark | added |
| 09 | Ballista Bounce | added |
| 10 | Don't Touch That Dial | added |

- All ten sha256 values match TRACKS.csv. The files are copied unchanged to `vanasync/battle-pack/VSR NN - Title.mp3`.
- One album (`A002`), spelling "Straight Outta Vana'diel", credit J-NULL × NOX, 10 of 10, no Upcoming titles.
  Your note said 01-06 matched an earlier six-file delivery: this install only had 01 and 02, so 03-06 are new here.
- Each song is in the album list, the library search, the Playlist picker and Radio's pool (once each).
- **Duplicates removed:** none were found. No recording is in two sets, no file is bundled twice (a test checks both).
  "Chocobo Drift (Instrumental Remix)" (the VSR Remix launcher theme) is a different mix and stays.
- **Display standard, done:** two-digit album numbers; "Title — Artist" rows; the quiet second line
  "Straight Outta Vana'diel  ·  07 / 10" under Now Playing; search by old title.
- **Display standard, NOT done:** the shared formatter for every list, the metadata editor's "missing credit" flag,
  the import pipeline changes (prefix clean-up for other releases, Unsorted, preview of uncertain changes, alias
  matching for albums, duplicate detection by decoded audio at import). Imports work as before.

| Check | Result |
|---|---|
| Ten rows against TRACKS.csv, order, titles, credits | PASS (tests) |
| Each plays from the album and the main player | 02-10 load and play in Chrome's Radio / album (spot checks, not all ten listened to); 01 is the launcher's file, absent from the test workspace: NOT TESTED there |
| Restart with the zip gone | by design (bundled folder); NOT TESTED on the PC |
| Import the same zip again: zero new | NOT TESTED (not an import: the songs are bundled) |
| Other artists, same-title recordings, remix, untagged, long title | NOT TESTED |

## 4. Resonance of Vana'diel, complete, and Commercials Vol. 2 (your 8 Dec handoffs): built

These two were missed until 12 Dec; sorry about that.

- **Resonance:** already present and kept: 01-08 and the bonus (all nine are byte-identical to the package, so there
  are no version differences to decide). Added: 09 The Space Between, 10 Common Ground, 11 Resonance. Duplicates
  removed: none existed. The album shows "11 of 11 main tracks available + 1 bonus track", in order, bonus last. The
  artwork files in the package (track 8, bonus) are not used: the player shows no cover art.
- **Commercials Vol. 2:** 005 A Skill Issue, 006 Identity Crisis, 007 The Bastokan Economy, 008 Offline, Together. are
  promos 5-8 of the same set (G006), same role, same rotation and limits as 1-4; files unchanged. Titles follow Vol. 1:
  "VanaSync Radio — A Skill Issue (Commercial)".
- Checked: all 12 album songs and all 8 promos load from the host and decode in Chrome with real lengths; catalog tests
  updated (eight promos, complete album). Hearing a Vol. 2 promo in a real Radio break: NOT TESTED.
- Straight Outta Vana'diel's Tracklist Correction (8 Dec) is covered by section 3 (ten tracks, title of 01).

## The pause when talking to NPCs, opening chests, crystals, Survival Guides (your report of 12 Dec): changed

- **Cause:** the game reports one state for cutscenes and for every such interaction. In that state VanaSync stopped
  its own music and gave the music back to the game, then started again when the state ended. That was the pause. It
  was built for real cutscenes.
- **Hurami's decision (12 Dec):** music chosen by hand plays on through that state: Playlist, Radio, Podcasts, and
  Fishing / Venture / Mount when picked by hand. No stop, no restart, same place in the song.
- **Game Sync is unchanged:** it still gives the music to the game there (so story cutscenes keep their own music),
  which means a battle, mount or Mog House theme in Game Sync still pauses for a chest or an NPC.
- While your own music plays through a real cutscene, the game's cutscene music stays quiet (VanaSync holds the music).
- Files: `app/core.js` (`handsOver`), `app/app.js`. The add-on is unchanged; its icon still steps aside in that state
  when "Hide in cutscenes" is on.
- Checked in Chrome on the test page: Radio and an episode keep playing through the state with time moving on; Game
  Sync goes quiet and comes back. In the real game: NOT TESTED.

## Not built

- **Launcher Music Controls** (Play / Stop / Repeat bar in the launcher): not started. It changes `launcher_gui.pyw`,
  which Meli's launcher redesign (launcher-lab) is replacing right now. Hurami decides whether it goes into the
  current launcher or the new one.
- **Player disappears after interactions** (Akiraheaven): it was the sound; see the section on the pause above.
- **Game Sync Albums / Custom World Soundtracks (Spaceroast)**: not started. It is the largest of the set (zone
  registry, per-zone overrides, .bgw decoding, a mapping manifest).
- **Project Infinity XI**: held, as you asked on 12 Dec.

## Roll back everything

Restore every `*.before-vanasync0120` file over its original and delete: the nine new MP3s in `battle-pack`
(VSR 03-10, Out of Sync), `tests/resume0120.test.js`, `tests/album0120.test.js`, `tests/podcast0120.test.js`,
`tests/browser-check-0120.mjs`, this report.
