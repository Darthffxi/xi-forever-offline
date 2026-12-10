# Report for JØ: Theme-Shaped Player Window + Launcher Music Reports (2026-12-09)

Two handoffs from JØ's DMs (saved in `Downloads\jo\VanaSync_Theme_Shaped_Window_Handoff\` and
`Downloads\jo\VanaSync_Launcher_Music_Reports_Handoff\`). Nothing below was tried on a Windows PC or in game yet.

## 1. Launcher music reports (Leith's volume report, Dexee's question)

**Reported:** theme music plays at full volume whatever the slider says (Leith, Windows; Dexee: Windows and Linux).

**Separate from VanaSync:** the launcher's theme song is played by `launcher_theme.py` (`Player`), not by VanaSync.
Windows: the system's MCI player (winmm). Linux: ffplay / mpv / mpg123 / cvlc. VanaSync has its own volume in its own
window; the two never touch each other.

**Confirmed cause (from the code):** since v0.4.18 every theme song has a `.wav` twin and Windows plays the `.wav`
(no MP3 decoder, no PowerShell; that change was for Vinci's antivirus). The volume was set with MCI
`setaudio <alias> volume to N`, which only the MP3 device (`mpegvideo`) honours; the `.wav` device (`waveaudio`)
ignores it. So the slider saved the value and the song played at 100%. On Linux, mpg123 and cvlc were started with
no volume at all.

**Fix (kit `launcher_theme.py`, backup `.before-wavvolume`):**
- For a `.wav` song the level is set with `waveOutSetVolume`, which on Windows Vista and later sets **this program's
  own volume in the Windows mixer** (the launcher plays no other sound). Not the system volume.
- It is set after the song is opened and **before** it starts playing, so a saved low or zero setting has no
  full-volume burst.
- Moving the slider while it plays changes it at once (same call).
- An MP3 song (no `.wav` twin) sets the mixer level back to full and uses the old MCI volume, so the two can't stack.
- Linux: mpg123 gets `-f`, cvlc `--gain`; there a new level counts from the next song (as before).

**Dexee's question:** he linked Leith's thread in the same message, so it was this bug, not a second one.

| Check | Result |
|---|---|
| Changing volume during playback (Windows) | NOT TESTED |
| Zero = silence | NOT TESTED |
| Low / medium / high | NOT TESTED |
| Restart with a saved low or zero setting | NOT TESTED |
| Song / theme change | NOT TESTED |
| Launcher and VanaSync both running | NOT TESTED (separate outputs by design) |
| Existing launcher theme tests (`dev/launcher-tests/test_vsr_themes.py`) | PASS |

Undo: copy `launcher_theme.py.before-wavvolume` back over `launcher_theme.py`.

## 2. Theme-shaped player window: VanaSync 0.11.0 (built, Music Box first)

**Feasibility (from the code):** the player was an Edge/Chrome `--app` window: always an opaque rectangle with the
browser's own frame, so no silhouette is possible there. Hurami chose a real see-through window. Hurami's PC test
(`dev/vanasync-shell-test/see_through_test.py`, pywebview 6.2.1 on WebView2): the round box floated on the desktop and
drag, clicks and Close worked ("seems to be working great"). Whether clicks in the transparent corners reach the
desktop was not answered separately: NOT TESTED.

**What was built (no rewrite: the same page, the same audio):**
- `vanasync/shell_host.py`: a frameless, transparent pywebview window (Edge WebView2) titled "VanaSync" that loads the
  player with `?shell=themed`. Gives the page `minimize`, `close`, `resize`, `center`, `keep_on_screen`, `geometry`.
  Remembers where it was (`<data>/shell-window.json`), checked against the screens now present. Same autoplay and
  background switches as the standard window. Exit code 3 when pywebview / WebView2 is missing.
- `app/shell.js`: builds the object around `#player` (the element is moved, never copied): the Music Box (open lid =
  drag area, brass plate, Minimize / Standard window / Close, walnut box with brass corners, crank, feet) and a
  rounded panel for Crystal, NOX and VSR until each gets its own silhouette. Resize grip (drag, or arrow keys). Size per
  look with minimums (Music Box 440 x 600, VSR 440 x 560, others 380 x 560) clamped to the screen.
- Settings > Window and look > **Window: Standard / Themed** (radio buttons, keyboard), separate from the look. Themed is
  greyed out where the launcher has no WebView2 host. Standard is the default.
- **Settings shared between the windows:** each window kind has its own browser storage, so the host keeps
  `prefs.json` (newer `savedAt` wins). Switching keeps look, mode, playlists and playlist position.
- Launcher (`launcher_vanasync.py`): opens the themed host when the setting is Themed, ends it as a process tree (one-file
  exe), finds it for the in-game icon (WindowsForms class, title "VanaSync"), switches on the page's request
  (`take_window` "reopen"; a window started by an already-open browser is asked to close with WM_CLOSE), and falls back
  to the standard window for the session when the themed one can't start.
- `build_release.ps1`: pywebview 6.2.1, pythonnet 3.2.1, clr_loader 0.3.1 (the versions tested on Hurami's PC) (+ deps) pinned and collected into the
  launcher exe. Linux and macOS: Themed is not offered.
- No animation added (not needed for the shape), so no animation toggle.

**Playback continuity:** the audio lives in the page, so Themed <-> Standard opens a new page. Look, mode, playlists and
the playlist position carry over (shared settings); Game Sync picks the game's music again from the game's state.
Radio starts paused after a switch, as it does after any restart. Changing the look inside the themed window never
reloads anything (only the shape and size change).

| Check | Result |
|---|---|
| Page in a transparent viewport (headless Chrome): only the object is drawn | PASS |
| Minimum / typical / large sizes: controls reachable, inside scrolls, no clipping | PASS (440x600 min, 460x740, 620x900) |
| Look switch to VSR: panel silhouette, its own size asked for | PASS |
| Tab order: Minimize, Standard window, Close, looks, the player | PASS |
| Accessible names on every window control and the grip | PASS |
| Grip by keyboard calls resize; sizes clamped to the minimum and the screen | PASS |
| Standard window button: settings saved to the host, switch asked once | PASS |
| Size checks, shared settings, switch endpoint, where the window opens, fallback (unit tests) | PASS (node 4, python 10) |
| Existing tests | PASS (node 84, python 80; launcher test file: the same 2 old add-on snapshot failures as before) |
| Real WebView2 window: drag, resize, minimize/restore, close, reopen | NOT TESTED |
| Clicks through the transparent corners | NOT TESTED |
| Display scaling 125-200 % | NOT TESTED |
| Screen reader | NOT TESTED |
| Unplugged monitor / off-screen recovery | NOT TESTED (logic unit-tested) |
| Switching while playing, OBS capture, resource use vs the standard window | NOT TESTED |

**Undo:** set Window back to Standard (or delete `%LOCALAPPDATA%\VanaSync\window.json`). Code: every changed file has a
`.before-vanasync0110` copy (server.py, app/app.js, app/core.js, app/index.html, app/style.css, package.json,
CHANGELOG.md, launcher_vanasync.py, build_release.ps1); new files: app/shell.js, shell_host.py, tests/shell0110.test.js,
tests/test_shell0110.py.
