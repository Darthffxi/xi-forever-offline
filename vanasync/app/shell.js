// (0.11.0, JØ's Theme-Shaped Window handoff) The themed window: the player drawn as an object on the desktop (the Music
// Box first; the other looks use a rounded panel until each gets its own silhouette).
//
// The launcher opens this page in a see-through, frameless window (vanasync/shell_host.py, WebView2) when Settings >
// Window and look > Window is "Themed", with ?shell=themed in the address. That window has no title bar or borders,
// so this file gives the player its own: a drag area (the lid), Minimize, "Standard window" and Close buttons, and a
// resize grip, all reachable by keyboard. The player itself (#player) is moved inside the object unchanged: playback,
// Game Sync and every setting keep working as they are.
//
// Size is remembered per look (a DJ deck wants a wider window than a crystal), checked against a minimum and the
// screen. Nothing here runs in the standard window.

const MIN = { musicbox: [440, 600], crystal: [380, 560], nox: [380, 560], vsr: [440, 560] };
const DEFAULT = { musicbox: [460, 740], crystal: [420, 700], nox: [420, 700], vsr: [480, 700] };
const STEP = 20;               // keyboard resizing: pixels per arrow press

export function themedRequested(search = location.search) {
  return new URLSearchParams(search).get("shell") === "themed";
}

// [w, h] that fits: at least the look's minimum, at most the screen (when known)
export function fitSize(look, size, screenSize = null) {
  const min = MIN[look] || MIN.musicbox;
  let [w, h] = Array.isArray(size) && size.length === 2 && size.every(Number.isFinite) ? size : (DEFAULT[look] || DEFAULT.musicbox);
  w = Math.max(min[0], Math.round(w));
  h = Math.max(min[1], Math.round(h));
  if (screenSize) {
    w = Math.min(w, Math.max(min[0], screenSize[0]));
    h = Math.min(h, Math.max(min[1], screenSize[1]));
  }
  return [w, h];
}

// the remembered sizes, cleaned: { look: [w, h] } for the four looks only
export function cleanSizes(raw) {
  const out = {};
  if (raw && typeof raw === "object") {
    for (const look of Object.keys(MIN)) {
      const v = raw[look];
      if (Array.isArray(v) && v.length === 2 && v.every(n => Number.isFinite(n) && n > 0 && n < 20000))
        out[look] = [Math.round(v[0]), Math.round(v[1])];
    }
  }
  return out;
}

export class Shell {
  constructor({ doc = document, win = window } = {}) {
    this.doc = doc;
    this.win = win;
    this.themed = themedRequested(win.location.search);
    this.look = null;
    this.api = null;            // the window's own functions (shell_host.py), once the window says it is ready
    this.ready = this.themed ? this.waitForHost() : Promise.resolve(null);
    this.onStandard = null;     // set by the player: switch to the standard window
    this.onSized = null;        // set by the player: a size the user chose for this look, to remember
  }

  waitForHost() {
    return new Promise(resolve => {
      const done = () => {
        this.api = this.win.pywebview?.api || null;
        resolve(Boolean(this.api));   // (never the api object itself: a promise would ask it for .then)
      };
      if (this.win.pywebview?.api) return done();
      this.win.addEventListener("pywebviewready", done, { once: true });
      setTimeout(() => resolve(Boolean(this.api)), 8000);      // a page opened by hand in a browser: no host, no buttons work
    });
  }

  async call(name, ...args) {
    await this.ready;
    try {
      return this.api?.[name] ? await this.api[name](...args) : null;
    } catch {
      return null;
    }
  }

  // builds the object around #player (once). The player element itself is moved, never copied.
  build() {
    if (!this.themed || this.doc.getElementById("shell")) return;
    const d = this.doc;
    d.documentElement.classList.add("shell-themed");
    const shell = d.createElement("div");
    shell.id = "shell";
    shell.innerHTML = `
      <div class="shell-crank" aria-hidden="true"><i></i></div>
      <div class="shell-lid pywebview-drag-region" title="Drag to move the window">
        <span class="shell-plate pywebview-drag-region">VanaSync</span>
        <div class="shell-buttons" role="group" aria-label="Window">
          <button type="button" id="shell-min" aria-label="Minimize the window" title="Minimize">&#8211;</button>
          <button type="button" id="shell-standard" aria-label="Switch to the standard window" title="Standard window">&#9645;</button>
          <button type="button" id="shell-close" aria-label="Close the player" title="Close">&#215;</button>
        </div>
      </div>
      <div class="shell-body">
        <span class="shell-corner tl" aria-hidden="true"></span><span class="shell-corner tr" aria-hidden="true"></span>
        <span class="shell-corner bl" aria-hidden="true"></span><span class="shell-corner br" aria-hidden="true"></span>
        <div class="shell-inner" id="shell-inner"></div>
        <button type="button" id="shell-grip" class="shell-grip"
          aria-label="Resize the window: drag, or use the arrow keys" title="Drag to resize (or focus it and use the arrow keys)"></button>
      </div>
      <div class="shell-feet" aria-hidden="true"><i></i><i></i></div>`;
    const player = d.getElementById("player");
    d.body.insertBefore(shell, player);
    d.getElementById("shell-inner").appendChild(player);
    d.getElementById("shell-min").onclick = () => this.call("minimize");
    d.getElementById("shell-close").onclick = () => this.call("close");
    d.getElementById("shell-standard").onclick = () => this.onStandard?.();
    this.wireGrip(d.getElementById("shell-grip"));
  }

  wireGrip(grip) {
    let start = null;
    let frame = 0;
    let want = null;
    const push = () => {
      frame = 0;
      if (want) this.call("resize", want[0], want[1]);
    };
    grip.onpointerdown = async event => {
      event.preventDefault();
      grip.setPointerCapture?.(event.pointerId);
      const geo = await this.call("geometry");
      start = { x: event.screenX, y: event.screenY, w: geo?.width ?? this.win.innerWidth, h: geo?.height ?? this.win.innerHeight };
    };
    grip.onpointermove = event => {
      if (!start) return;
      want = fitSize(this.look, [start.w + event.screenX - start.x, start.h + event.screenY - start.y], this.screenSize());
      if (!frame) frame = this.win.requestAnimationFrame(push);
    };
    const end = () => {
      if (start && want) this.onSized?.(this.look, want);
      start = null;
    };
    grip.onpointerup = end;
    grip.onpointercancel = end;
    grip.onkeydown = async event => {
      const dx = { ArrowRight: STEP, ArrowLeft: -STEP }[event.key] || 0;
      const dy = { ArrowDown: STEP, ArrowUp: -STEP }[event.key] || 0;
      if (!dx && !dy) return;
      event.preventDefault();
      const geo = await this.call("geometry");
      const size = fitSize(this.look, [(geo?.width ?? this.win.innerWidth) + dx, (geo?.height ?? this.win.innerHeight) + dy],
        this.screenSize());
      await this.call("resize", size[0], size[1]);
      this.onSized?.(this.look, size);
    };
  }

  screenSize() {
    const s = this.win.screen;
    return s && s.availWidth > 0 ? [s.availWidth, s.availHeight] : null;
  }

  // the look changed (or the page started): its silhouette and its remembered size
  async apply(look, sizes) {
    if (!this.themed) return;
    this.build();
    const changed = look !== this.look;
    this.look = look;
    this.doc.documentElement.dataset.shellLook = look === "musicbox" ? "musicbox" : "panel";
    if (!changed) return;
    const size = fitSize(look, sizes?.[look], this.screenSize());
    const geo = await this.call("geometry");
    if (!geo || geo.width !== size[0] || geo.height !== size[1]) await this.call("resize", size[0], size[1]);
    await this.call("keep_on_screen");
  }

  // "Reset position and size": the look's usual size, in the middle of the screen
  async reset(look) {
    if (!this.themed) return;
    const size = fitSize(look, null, this.screenSize());
    await this.call("resize", size[0], size[1]);
    await this.call("center");
  }
}
