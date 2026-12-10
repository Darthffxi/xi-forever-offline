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

## 2. Theme-shaped player window: feasibility (nothing built yet)

**What the player is today:** VanaSync's window is an Edge/Chrome `--app=` window (`launcher_vanasync.window_command`,
440x720). The browser draws its own title bar and frame, the page cannot be transparent to the desktop, and
`-webkit-app-region: drag` (frameless dragging) is not available to a plain `--app` window. So **a real music-box /
crystal / sketchbook / DJ-deck silhouette with click-through around it is not possible in the current framework by
CSS alone.**

**Options:**
1. **Clip the existing window (smallest real shape).** The launcher already finds the player window by its handle
   (`find_player_windows`, user32). Windows can clip any top-level window to a shape with `SetWindowRgn`; clicks outside
   the shape then go to what is behind it. The page would draw the object and tell the launcher its outline (a
   polygon) through the local host; the launcher applies the region and re-applies it after a resize. Limits: Windows
   only; region edges are hard (no soft alpha edges); the browser's own resize border and title bar are clipped away,
   so dragging, resizing, minimize and close must be our own controls calling the host, which moves the window with
   `SetWindowPos`. The Standard setting simply removes the region. No rewrite, no new dependency; the player and
   audio stay untouched, so playback can't be interrupted by a shape change.
2. **A real transparent window** (soft edges, per-pixel alpha): needs a different host (WebView2 in a small
   native/pywebview window, or Electron). That is a framework change and a bigger download; JØ's handoff says to
   report this before doing it.
3. **Themed frame inside the normal window** (no rewrite, all platforms): the object drawn edge to edge inside the
   ordinary window, with the existing title bar. Cheapest, but not the "desktop object" JØ is after.

**Recommendation:** option 1, starting with the Music Box as the handoff asks: a Themed / Standard setting (Standard
by default), size remembered per theme, a reset-size button, keyboard-reachable controls. Linux and macOS keep the
Standard window. Waiting for Hurami's (and JØ's) go-ahead before building.
