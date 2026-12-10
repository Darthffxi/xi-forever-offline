"""VanaSync's themed window (0.11.0, JØ's Theme-Shaped Window handoff).

A see-through, frameless window (pywebview on Microsoft Edge WebView2) that shows the player page with ?shell=themed:
the page draws the object (the Music Box first) and everything around it stays transparent, so the desktop shows
through. The page has no title bar to drag or borders to pull, so this window gives it a few functions to call
(window.pywebview.api): minimize, close, resize, center, keep_on_screen, geometry.

Started by the launcher (launcher_vanasync.Player) when Settings > Window and look > Window is "Themed":
    python shell_host.py <url> <data folder>          (the packaged launcher: "XI Forever Offline.exe --run ...")
Exit codes: 0 closed normally; 3 pywebview or WebView2 is missing (the launcher then opens the standard window).

Where the window was and how big it was is kept in <data folder>/shell-window.json and put back next time, checked
against the screens that are there now (a monitor that was unplugged never leaves the window out of reach).
"""
import json
import os
import sys

TITLE = "VanaSync"           # the launcher finds the player window by this title (launcher_vanasync.find_player_windows)
DEFAULT_SIZE = (440, 720)
MIN_SIZE = (360, 480)
# the same switches the standard window gets: music may start without a click, and a minimised player keeps its timers
BROWSER_ARGS = ("--autoplay-policy=no-user-gesture-required --disable-background-timer-throttling "
                "--disable-renderer-backgrounding --disable-backgrounding-occluded-windows")


def visible_spot(geo, screens, size=None):
    """(x, y, w, h) for the window: the saved place when at least 120 x 60 px of it (its top strip, where it is dragged)
    is on a screen, else the middle of the first screen. screens: [(x, y, w, h)]."""
    w, h = size or (geo.get("width"), geo.get("height"))
    w = int(w) if isinstance(w, (int, float)) and w >= MIN_SIZE[0] else DEFAULT_SIZE[0]
    h = int(h) if isinstance(h, (int, float)) and h >= MIN_SIZE[1] else DEFAULT_SIZE[1]
    x, y = geo.get("x"), geo.get("y")
    if not screens:
        return (x if isinstance(x, int) else 100, y if isinstance(y, int) else 100, w, h)
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        for sx, sy, sw, sh in screens:
            if x + w - 120 >= sx and x + 120 <= sx + sw and y >= sy - 10 and y + 60 <= sy + sh:
                return int(x), int(y), min(w, sw), min(h, sh)
    sx, sy, sw, sh = screens[0]
    w, h = min(w, sw), min(h, sh)
    return sx + (sw - w) // 2, sy + (sh - h) // 2, w, h


LOOK_SIZES = {"musicbox": (460, 740), "crystal": (420, 700), "nox": (420, 700), "vsr": (480, 700)}   # = app/shell.js


def first_size(data):
    """The size the page will ask for at once (its look's remembered size, else the look's usual one), read from the
    shared settings, so the window opens at it and does not have to grow right after it appears."""
    prefs = read_json(os.path.join(data, "prefs.json")).get("prefs") or {}
    look = prefs.get("theme") if prefs.get("theme") in LOOK_SIZES else "musicbox"
    size = (prefs.get("windowSizes") or {}).get(look)
    if isinstance(size, list) and len(size) == 2 and all(isinstance(n, (int, float)) and n > 0 for n in size):
        return int(size[0]), int(size[1])
    return LOOK_SIZES[look]


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, value):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(value, handle)
        os.replace(temporary, path)
    except OSError:
        pass


class Api:
    """What the page may ask of its window (window.pywebview.api.<name>)."""

    # pywebview hands the page every public attribute of this object, and walks into objects it finds there: a public
    # .window led it through the whole Windows Forms window (window.native.AccessibilityObject.Bounds.Empty...) until
    # Python's recursion limit. Everything that is not a function for the page starts with "_".
    def __init__(self, store):
        self._window = None
        self._store = store
        self._clear = None

    def _screens(self):
        import webview
        try:
            return [(s.x, s.y, s.width, s.height) for s in webview.screens]
        except Exception:
            return []

    def minimize(self):
        self._window.minimize()

    def close(self):
        self._remember()
        self._window.destroy()

    def resize(self, width, height):
        w = max(MIN_SIZE[0], int(width))
        h = max(MIN_SIZE[1], int(height))
        if (w, h) != (self._window.width, self._window.height):
            self._window.resize(w, h)
            self._refit()
        return {"width": w, "height": h}

    def _refit(self):
        """(2026-12-09, Hurami: "theres a white border") After the window grew, the see-through page still covered only
        the old size and the strip it gained showed the window's own white background. The page is laid out over the
        whole window again, on the window's own thread."""
        try:
            from System import Action
            import System.Windows.Forms as WinForms
            form = self._window.native
            view = form.browser.webview

            def fit():
                view.Dock = getattr(WinForms.DockStyle, "None")
                view.Size = form.ClientSize
                view.Dock = WinForms.DockStyle.Fill
                view.Invalidate()
                form.Invalidate()

            form.Invoke(Action(fit))
        except Exception:
            pass
        if self._clear:
            self._clear()

    def center(self):
        x, y, w, h = visible_spot({}, self._screens(), (self._window.width, self._window.height))
        self._window.move(x, y)

    def keep_on_screen(self):
        """Back in reach when it is not (a theme change made it bigger, a monitor is gone)."""
        geo = {"x": self._window.x, "y": self._window.y}
        x, y, w, h = visible_spot(geo, self._screens(), (self._window.width, self._window.height))
        if (x, y) != (self._window.x, self._window.y):
            self._window.move(x, y)
        if (w, h) != (self._window.width, self._window.height):
            self._window.resize(w, h)
            self._refit()

    def geometry(self):
        return {"x": self._window.x, "y": self._window.y, "width": self._window.width, "height": self._window.height}

    def _remember(self):
        try:
            write_json(self._store, self.geometry())
        except Exception:
            pass


def main(argv):
    if len(argv) < 3:
        print("usage: shell_host.py <url> <data folder>", file=sys.stderr)
        return 2
    url, data = argv[1], argv[2]
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = BROWSER_ARGS
    try:
        import webview
    except Exception as error:      # not packaged with it, or pythonnet / .NET missing
        print(f"VanaSync themed window: pywebview is not available ({error})", file=sys.stderr)
        return 3
    webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True   # buttons in the lid click, they never drag
    store = os.path.join(data, "shell-window.json")
    api = Api(store)
    screens = []
    try:
        screens = [(s.x, s.y, s.width, s.height) for s in webview.screens]
    except Exception:
        pass
    x, y, w, h = visible_spot(read_json(store), screens, first_size(data))
    window = webview.create_window(TITLE, url, js_api=api, width=w, height=h, x=x, y=y,
                                   min_size=MIN_SIZE, frameless=True, easy_drag=False, transparent=True,
                                   background_color="#000000", text_select=True)
    api._window = window
    window.events.closing += api._remember

    def on_moved(x, y):
        api._remember()

    window.events.moved += on_moved

    def clear_background():
        """(2026-12-09, Hurami: the white strip stayed) Wherever the see-through page does not cover the window, Windows
        Forms paints the window's own background, which is white. The window's whole inside is made "glass" (the DWM
        frame stretched over it, margins -1) and its background black: on glass, black is see-through. The page itself
        draws on its own layer above and is not affected."""
        try:
            import ctypes
            from System import Action
            from System.Drawing import Color

            class MARGINS(ctypes.Structure):
                _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int), ("top", ctypes.c_int), ("bottom", ctypes.c_int)]

            form = window.native

            def paint():
                form.BackColor = Color.Black
                ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(form.Handle.ToInt64()),
                                                                  ctypes.byref(MARGINS(-1, -1, -1, -1)))
                form.Invalidate()

            form.Invoke(Action(paint))
        except Exception as error:
            print(f"VanaSync themed window: background not cleared ({error})", file=sys.stderr)

    api._clear = clear_background

    def on_shown():
        # a frameless Windows Forms window has no "minimize box" style, so after Minimize a click on its taskbar button
        # did not bring it back (pywebview issue 1357): the style is added (it draws nothing on a frameless window)
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = window.native.Handle.ToInt64()
            style = user32.GetWindowLongW(hwnd, -16)                     # GWL_STYLE
            user32.SetWindowLongW(hwnd, -16, style | 0x00020000 | 0x00080000)   # WS_MINIMIZEBOX | WS_SYSMENU
        except Exception:
            pass
        clear_background()

    window.events.shown += on_shown
    try:
        webview.start(gui="edgechromium", private_mode=False, storage_path=os.path.join(data, "shell"))
    except Exception as error:      # WebView2 runtime missing or broken
        print(f"VanaSync themed window: could not start ({error})", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
