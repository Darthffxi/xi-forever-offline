"""VanaSync (2026-11-25, the user): JØ's battle music player (VanaSync by JØ × NOX) in the game.

Off by default: it is the add-on "vanasync" on OPTIONS > Addons. While that add-on is switched on and the world runs,
the launcher runs JØ's VanaSync host (<kit>/vanasync/server.py, loaded from disk, Python standard library only) on
127.0.0.1:8765 and opens its player in a small window. The add-on sends the game's state (combat, group size,
alliance, zone, cutscene) to the host over loopback UDP 8766; the player picks the Solo, Party or Alliance mix.
While the player really is playing one of its own tracks the add-on fades the game's music out (client packet 0x060,
sound effects untouched) and fades it back in when it stops, fails or the window is closed.
/vanasync open in game brings a closed player window back (the add-on asks the host, tick() opens it).
(0.4.0, J's In-Game Integration phase I) the in-game icon shows or hides the player window: a click asks "toggle"
(minimise it, or bring it back in front), "Open the player" and /vanasync open ask "open" (back in front, or a new
window when there is none). Hiding only minimises the window, so the music goes on. One path for all three.

(0.7.0, J's Long-Session Stability handoff) the launcher watches the player window: when it ends without the page
saying goodbye (a crash), or its page stops answering (frozen, or the page crashed inside a running window), the
window is closed and opened again after 2, 10, then 30 seconds. More than three tries within five minutes: it stops
trying, the game's own music comes back and the game's chat log says so; the icon or /vanasync open start it again.
Closing the window yourself never brings it back. The player's "Open the player again by itself" switch turns the
watch off. Only the window the launcher opened is ever closed. The plain-browser fallback (no Edge or Chrome) is not
watched: a web page cannot be opened again by itself.

(0.11.0, JØ's Theme-Shaped Window handoff) Settings > Window and look > Window: "Standard" (the usual app window, the
default) or "Themed": a see-through, frameless window (vanasync/shell_host.py, pywebview on Microsoft Edge WebView2,
packaged in the launcher) in which the page draws the player as an object (the Music Box first). The choice is
<data>/window.json; switching asks the launcher to close one window and open the other (take_window "reopen"). When
the themed window cannot start (WebView2 or pywebview missing, exit code 3, or it ends before its page loads), the
standard window is opened instead for the rest of the session.

Nothing goes online. Imported tracks and settings live in %LOCALAPPDATA%\\VanaSync (JØ's default).
No tkinter here. Tests: dev/launcher-tests/test_vanasync.py.
"""
import importlib.util
import os
import subprocess
import threading
import time
import webbrowser

FOLDER = "vanasync"          # in the kit: JØ's VanaSync (server.py, app/, battle-pack/, battle-pack.json)
ADDON = "vanasync"           # the Ashita add-on (addons-src/vanasync)
PORT, GAME_PORT = 8765, 8766
URL = f"http://127.0.0.1:{PORT}/?live=1"


def themed_host_available():
    """(0.11.0) The themed window can be offered: Windows, and pywebview is in this launcher (or this Python)."""
    if os.name != "nt":
        return False
    try:
        return importlib.util.find_spec("webview") is not None
    except Exception:
        return False


def themed_command(kit, data_dir, url):
    """(0.11.0) The themed window: shell_host.py through the launcher exe (or this Python when run from source)."""
    import launcher_core as core
    return core.py_cmd(os.path.join(kit, FOLDER, "shell_host.py"), url, str(data_dir))


def addon_on(ashita, boot_name):
    """True while the vanasync add-on is switched on in the launcher's script."""
    try:
        import launcher_core as core
        return ADDON in core.ScriptManager(ashita, boot_name).enabled("addon")
    except Exception:
        return False


def load_server(kit):
    """JØ's server.py as a module, straight from the kit folder (it stays his file, unchanged by the launcher)."""
    path = os.path.join(kit, FOLDER, "server.py")
    spec = importlib.util.spec_from_file_location("vanasync_server", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def find_edge():
    """Microsoft Edge (on every Windows 10/11 PC), else Chrome: both can open a page as its own app window."""
    places = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        root = os.environ.get(env)
        if root:
            places.append(os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"))
            places.append(os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"))
    return next((p for p in places if os.path.isfile(p)), None)


def window_command(browser, data_dir, url=None):
    """An app window with its own profile, so the autoplay switch applies even when Edge is already open."""
    # (0.4.0) a minimised player keeps its timers: it still follows the game while hidden
    return [browser, f"--app={url or URL}", "--autoplay-policy=no-user-gesture-required",
            f"--user-data-dir={os.path.join(data_dir, 'window')}", "--no-first-run",
            "--no-default-browser-check", "--window-size=440,720",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows"]


# ---- (0.4.0) the player window on Windows: found by its title (the page's own title always holds "VanaSync") ----
def _user32():
    if os.name != "nt":
        return None
    try:
        import ctypes
        return ctypes.windll.user32
    except Exception:
        return None


def find_player_windows(user32=None):
    """Handles of the visible top-level browser app windows whose title holds "VanaSync" (Edge or Chrome)."""
    user32 = user32 or _user32()
    if user32 is None:
        return []
    import ctypes
    from ctypes import wintypes
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        klass = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, klass, 64)
        # (0.11.0) the themed window is a WebView2 window inside a Windows Forms window, titled exactly "VanaSync"
        if ("VanaSync" in title.value and klass.value.startswith("Chrome_WidgetWin")) or \
                (title.value == "VanaSync" and klass.value.startswith("WindowsForms10.Window")):
            found.append(hwnd)
        return True

    user32.EnumWindows(proc(each), 0)
    return found


SW_MINIMIZE, SW_RESTORE = 6, 9
WM_CLOSE = 0x0010


def close_player_windows(user32=None):
    """(0.11.0) Asks every player window to close (as its own close button does). Used only when the player itself asked
    to switch between the Themed and the Standard window. Returns how many were asked."""
    user32 = user32 or _user32()
    if user32 is None:
        return 0
    windows = find_player_windows(user32)
    for hwnd in windows:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    return len(windows)


def show_or_hide(kind, user32=None):
    """"toggle": in front -> minimised; minimised or behind -> back in front. "open": always back in front.
    Returns "shown", "hidden", or None when no player window was found."""
    user32 = user32 or _user32()
    windows = find_player_windows(user32)
    if not windows:
        return None
    hwnd = windows[0]
    front = user32.GetForegroundWindow() == hwnd and not user32.IsIconic(hwnd)
    if kind == "toggle" and front:
        user32.ShowWindow(hwnd, SW_MINIMIZE)
        return "hidden"
    # minimised, or open but behind the game: a click means "show me"
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return "shown"


class Player:
    """The host thread plus the player window, for one world session."""

    # (0.7.0) the watch over the window (see the top of this file)
    HANG = 25.0           # seconds the window's page may stay silent before it counts as frozen or crashed
    FIRST_LOAD = 45.0     # seconds a freshly opened window may take before its page first asks
    TRIES, WITHIN = 3, 300.0
    BACKOFF = (2.0, 10.0, 30.0)
    SLEPT = 20.0          # a gap this long between two checks: the PC slept or the launcher was busy; wait again

    def __init__(self, kit, log=print, open_window=True):
        self.log = log
        self.window = None
        self.launched_at = None   # time.monotonic() when our window was opened
        self.fails = []           # when the window stopped unexpectedly (the last five minutes)
        self.next_try = None      # when the window opens again after a stop
        self.recovering = False   # opened again: say so once its page asks
        self.gave_up = False
        self.closed_by_user = False
        self.quiet_off = False    # "the switch is off" said once
        self.last_watch = None
        self.grace_until = 0.0
        mod = load_server(kit)
        self.kit = kit
        self.data = mod.DEFAULT_DATA
        self.server = mod.Server(PORT, self.data, bundled=True, game_port=GAME_PORT)
        self.themed_failed = False   # (0.11.0) the themed window could not start: the standard one for this session
        self.themed = False          # the window we opened is the themed one
        if hasattr(self.server, "window"):
            self.server.window.themed_available = themed_host_available()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        if open_window:
            self.open_window()

    def open_window(self, recover=False, check=True):
        # (2026-12-01, Ricc's four windows; JØ's Single Player Window hotfix) one player window per session: when a
        # VanaSync window is already open (left from an earlier session, or run by a browser that was already open), it
        # is used as it is and no second one is started. Not brought to the front here: the game is starting.
        if check:
            try:
                already = find_player_windows()
            except Exception:
                already = []
            if already:
                self.window = None
                self.next_try, self.recovering = None, False
                self.log("VanaSync: a player window is already open; it is used (no second one).")
                return
        if self.want_themed():
            try:
                os.makedirs(self.data, exist_ok=True)
                url = URL + "&shell=themed" + ("&recover=1" if recover else "")
                self.window = subprocess.Popen(themed_command(self.kit, self.data, url),
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.launched_at = time.monotonic()
                self.themed = True
                self.log("VanaSync: the player opened in its themed window.")
                return
            except Exception as e:
                self.themed_failed = True
                self.log(f"VanaSync: the themed window could not start ({e}); opening the standard window.")
        self.themed = False
        browser = find_edge()
        if browser:
            os.makedirs(self.data, exist_ok=True)
            self.window = subprocess.Popen(window_command(browser, str(self.data), URL + "&recover=1" if recover else None),
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.launched_at = time.monotonic()
            self.log("VanaSync: battle music player opened again." if recover else "VanaSync: battle music player opened.")
        else:
            webbrowser.open(URL)
            self.log("VanaSync: player opened in your browser; click Enable audio once.")

    def want_themed(self):
        window = getattr(self.server, "window", None)
        return (window is not None and not self.themed_failed and window.themed_available
                and window.shape() == "themed")

    PAGE_FRESH = 75   # seconds: a browser tab that asked for the game's state this recently counts as still open

    def show(self, kind="open"):
        """(0.4.0) The in-game icon and /vanasync open: show or hide the window that is there (minimise / bring back in
        front: the music never stops), or open one when there is none. Never two players at once."""
        if kind == "reopen":
            # (0.11.0) Themed / Standard was switched in the player: close this window, open the other kind
            self.themed_failed = False
            self.reopen(switch=True)
            return "shown"
        try:
            result = show_or_hide(kind)
        except Exception as e:
            result = None
            self.log(f"VanaSync: could not reach the player window ({e}).")
        if result is not None:
            return result
        if kind == "toggle" and self.window is not None and self.window.poll() is None:
            # our window is running but could not be found (another system): bring it up the old way
            self.reopen()
            return "shown"
        self.reopen()
        return "shown"

    def reopen(self, switch=False):
        """/vanasync open in game (2026-11-26, Hexblood: "I could not find a way to open it back up while in game if I
        accidently closed the window"). Ends with one player window, in front: our own app window is closed first when
        it is still there (behind the game, minimised), so two players never play at once. In the plain-browser
        fallback a tab cannot be closed from here, so it is only opened again once it has stopped asking."""
        # (0.7.0) asked for by hand: the watch starts over (also after it gave up)
        self.fails, self.next_try, self.recovering = [], None, False
        self.gave_up = self.closed_by_user = self.quiet_off = False
        if self.window is not None:
            if self.window.poll() is None:
                self.stop_process()
                lease = getattr(self.server, "lease", None)
                if lease is not None:
                    lease.reset()       # (0.7.0) its page had no time to let go: the new window may play at once
            self.window = None
            self.open_window(check=False)   # ours was just closed: it may still be listed for a moment
            return
        elif switch:
            # (0.11.0) the window that plays is not one we started (a browser that was already open runs it): asked by
            # the player itself to switch, so it is asked to close (WM_CLOSE, as its own close button would)
            closed = close_player_windows()
            if closed:
                time.sleep(1.5)
            lease = getattr(self.server, "lease", None)
            if lease is not None:
                lease.reset()
            self.open_window(check=False)
            return
        elif find_edge() is None:
            age = self.server.game.page_age()
            if age is not None and age < self.PAGE_FRESH:
                self.log("VanaSync: the player is already open in your browser.")
                return
        self.open_window()

    # ---- (0.7.0, J's Long-Session Stability handoff) the watch over the window ----
    def watch(self, now=None):
        """Called by tick() every few seconds: notices a window that ended or a page that stopped answering, and opens
        the window again (see the top of this file). Never touches anything but our own window."""
        now = time.monotonic() if now is None else now
        game = self.server.game
        if hasattr(game, "ensure") and game.ensure():
            self.log("VanaSync: the game connection had stopped; it is listening again.")
        if self.last_watch is not None and now - self.last_watch > self.SLEPT:
            self.grace_until = now + self.HANG
        self.last_watch = now
        if self.next_try is not None:
            if now >= self.next_try:
                self.next_try = None
                self.open_window(recover=True)
            return
        if self.window is None or self.gave_up or self.closed_by_user:
            return
        if self.recovering and self.launched_at is not None and game.page_since(self.launched_at):
            self.recovering = False
            game.notify("recovered")
            self.log("VanaSync: the player window is back.")
        code = self.window.poll()
        if code is not None and self.themed and (
                code == 3 or (self.launched_at is not None and not game.page_since(self.launched_at))):
            # (0.11.0) the themed window could not start (no WebView2 / pywebview, or it ended before its page loaded):
            # the standard window instead, for this session; the player's setting stays as chosen
            self.themed_failed = True
            self.window = None
            self.log(f"VanaSync: the themed window could not start (code {code}); opening the standard window.")
            self.open_window(check=False)
            return
        if code is not None:
            if game.closed_on_purpose():
                self.closed_by_user = True
                self.log("VanaSync: player window closed. The icon in the game or /vanasync open opens it again.")
            elif code == 0 and self.launched_at is not None and game.page_since(self.launched_at):
                self.handed_off(now)
            elif code == 0 and self.launched_at is not None and now - self.launched_at < self.FIRST_LOAD:
                pass      # (handed over, see handed_off) its page may not have asked yet: wait for it
            else:
                self.trouble(f"the player window ended unexpectedly (code {code})", now)
            return
        if now < self.grace_until or self.launched_at is None or game.closed_on_purpose():
            return    # (closed on purpose, but the browser stays in the background: that is not a frozen page)
        if game.page_since(self.launched_at):
            with game.lock:
                age = None if game.page_at is None else now - game.page_at
            if age is not None and age > self.HANG:
                self.trouble(f"the player page stopped answering ({int(age)} s)", now)
        elif now - self.launched_at > self.FIRST_LOAD:
            self.trouble("the player page did not load", now)

    def handed_off(self, now):
        """(2026-12-01, Ricc: "VanaSync opening 4 times") Edge (or Chrome) started with a profile that a running copy of
        itself already uses (a player window left open, or the browser's background mode) hands the new window to that
        copy and ends at once with code 0, while the window plays on. That was taken for a crash: opened again after 2,
        10 and 30 s, four windows, and none of them could be closed from here. A process that ended with code 0 while its
        page goes on asking is now that case: the window is left alone and not watched (it is not ours to close)."""
        self.window = None
        self.next_try, self.recovering = None, False
        self.log("VanaSync: the player window is run by a browser that was already open; it is not watched this session.")

    def trouble(self, problem, now):
        game = self.server.game
        if not game.auto_recover():
            if not self.quiet_off:
                self.quiet_off = True
                self.log(f"VanaSync: {problem}. Opening it again by itself is switched off in the player.")
            if self.window is not None and self.window.poll() is not None:
                self.window = None
            return
        self.fails = [t for t in self.fails if now - t < self.WITHIN] + [now]
        self.log(f"VanaSync: {problem}.")
        self.end_window()                 # a frozen window may still sound: it is quiet before another one starts
        self.server.lease.reset()
        game.set_owner(False)             # the game's own music meanwhile
        if len(self.fails) > self.TRIES:
            self.gave_up = True
            game.notify("failed")
            self.log("VanaSync: the player window kept stopping, so it is not opened again by itself. The game's own "
                     "music is back. The icon in the game or /vanasync open start it again.")
            return
        self.next_try = now + self.BACKOFF[min(len(self.fails), len(self.BACKOFF)) - 1]
        self.recovering = True

    def stop_process(self):
        """Ends our window. (0.11.0) The themed window runs through the one-file launcher exe, which is two processes
        (a starter and the real one): the whole tree is ended, as the launcher does for its other helpers."""
        if self.window is None or self.window.poll() is not None:
            return
        if self.themed:
            try:
                import launcher_core as core
                core.kill_tree(self.window)
                self.window.wait(timeout=3)
                return
            except Exception:
                pass
        try:
            self.window.terminate()
            self.window.wait(timeout=3)
        except Exception:
            try:
                self.window.kill()
            except Exception:
                pass

    def end_window(self):
        self.stop_process()
        self.window = None

    def close(self):
        self.next_try = None
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass
        if self.window is not None and self.window.poll() is None:
            if self.themed:
                self.stop_process()
            else:
                try:
                    self.window.terminate()
                except Exception:
                    pass
        self.window = None


def tick(app_state, kit, ashita, boot_name, running, log=print):
    """Called every few seconds by the launcher. app_state is a dict the launcher keeps between calls.
    Starts the player when the add-on is on and the world runs, closes it when either stops. One failed start per
    world session is enough (a port in use, missing files): it is not retried until the world starts again."""
    want = bool(running) and addon_on(ashita, boot_name) \
        and os.path.isfile(os.path.join(kit, FOLDER, "server.py"))
    player = app_state.get("player")
    if want and player is None and not app_state.get("failed"):
        try:
            app_state["player"] = Player(kit, log)
        except OSError as e:
            app_state["failed"] = True
            log(f"VanaSync: could not start ({e}). Is another VanaSync already open?")
        except Exception as e:
            app_state["failed"] = True
            log(f"VanaSync: could not start ({e}).")
    elif not want and player is not None:
        player.close()
        app_state.pop("player", None)
    elif player is not None and not player.thread.is_alive():
        # (0.7.0) the player's host stopped: start it again (a few times per world session at most)
        player.close()
        app_state.pop("player", None)
        app_state["restarts"] = app_state.get("restarts", 0) + 1
        if app_state["restarts"] > Player.TRIES:
            app_state["failed"] = True
            log("VanaSync: stopped again and again; it starts with the world next time.")
        else:
            log("VanaSync: the player had stopped; starting it again.")
    elif player is not None:
        try:
            player.watch()                          # (0.7.0) the window: crashed or frozen -> opened again
        except Exception as e:
            log(f"VanaSync: could not check the player window ({e}).")
        try:
            # (0.4.0) one path for the in-game icon and /vanasync open: show (or hide) the window that is there
            asked = player.server.game.take_window() if hasattr(player.server.game, "take_window") else None
            if player.server.game.take_open():      # /vanasync open in game (an older add-on asks only this way)
                asked = asked or "open"
            if asked:
                player.show(asked)
        except Exception as e:
            log(f"VanaSync: could not open the player again ({e}).")
    if not running:
        app_state.pop("failed", None)
        app_state.pop("restarts", None)


def stop(app_state):
    player = app_state.pop("player", None)
    if player is not None:
        player.close()
