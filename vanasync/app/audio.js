const identity = target => target.key + ":" + target.id;
const loadTimeout = 8000;

// (0.6.0) ready: an element prime() already started loading for this track (it is used as it is)
function openAudio(target, signal, ready = null) {
  const audio = ready ?? new Audio();
  audio.preload = "auto";
  audio.loop = target.loop;
  audio.volume = 0;
  if (!ready) audio.src = "/media/" + target.id;
  return new Promise((resolve, reject) => {
    const finish = error => {
      clearTimeout(timer);
      audio.onloadeddata = audio.onerror = null;
      signal.removeEventListener("abort", abort);
      if (error) {
        dispose(audio);
        reject(error);
      } else resolve(audio);
    };
    const abort = () => finish(new Error("cancelled"));
    const timer = setTimeout(() => finish(new Error("load timeout")), loadTimeout);
    audio.onloadeddata = () => finish();
    audio.onerror = () => finish(new Error("decode or file error"));
    signal.addEventListener("abort", abort, { once: true });
    if (ready && ready.readyState >= 2) finish();
    else if (!ready) audio.load();
  });
}

// (0.6.0) a track the player will probably need next (the battle theme in Game Sync, the next song of a playlist or
// Radio), loading quietly so it can start without a gap; nothing plays
function primeAudio(id) {
  if (typeof Audio === "undefined") return null;
  const audio = new Audio();
  audio.preload = "auto";
  audio.volume = 0;
  audio.src = "/media/" + id;
  return audio;
}

function dispose(audio) {
  audio.onended = audio.onerror = null;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
}

// (0.6.0) a transition cut short by another (rapid zoning, a mode change in the middle of a crossfade) does not stop
// dead: what was fading out finishes fading in this long, at most, so there is no click
const TAIL = 0.25;
const TRIM_RAMP = 1.5;      // seconds a loudness correction takes to settle (no sudden volume jump)

export class Mixer {
  constructor(events, open = openAudio, prime = primeAudio) {
    this.events = events;
    this.open = open;
    this.makePrimed = prime;
    this.live = null;
    this.outgoing = null;
    this.tails = [];          // (0.6.0) older outgoing decks finishing their fade
    this.pending = null;
    this.last = "";
    this.frame = 0;
    this.volume = {};
    this.trim = {};           // (0.6.0) loudness levelling: track id -> gain 0..1 (never louder than the file)
    this.primed = new Map();  // (0.6.0) id -> an element loading in advance
  }

  position(key) {
    return this.live?.target.key === key ? this.live.audio.currentTime : null;
  }

  // (0.6.0) the playing track's length in seconds (null when unknown), for the progress line
  duration(key) {
    const d = this.live?.target.key === key ? this.live.audio.duration : null;
    return Number.isFinite(d) && d > 0 ? d : null;
  }

  trimOf(deck, now = performance.now()) {
    const want = this.trim[deck.target.id] ?? 1;
    const at = trim => trim.from + (trim.to - trim.from)
      * (trim.at ? Math.max(0, Math.min(1, (now - trim.at) / (TRIM_RAMP * 1000))) : 1);
    if (deck.trim === undefined) deck.trim = { from: want, to: want, at: 0 };
    else if (deck.trim.to !== want) deck.trim = { from: at(deck.trim), to: want, at: now };
    return at(deck.trim);
  }

  gain(deck, level) {
    deck.level = level;
    const value = level * (this.volume[deck.target.channel] ?? 1) * this.trimOf(deck);
    deck.audio.volume = Math.max(0, Math.min(1, value));
  }

  decks() {
    return [this.live, this.outgoing, ...this.tails].filter(Boolean);
  }

  setVolume(volume) {
    this.volume = volume;
    for (const deck of this.decks()) this.gain(deck, deck.level);
  }

  // (0.6.0) loudness levelling: a gain per track (1 or less; the file itself is never changed). A change settles
  // over TRIM_RAMP seconds.
  setTrim(trim) {
    this.trim = trim || {};
    for (const deck of this.decks()) this.gain(deck, deck.level);
    if (this.decks().some(deck => deck.trim && deck.trim.at && performance.now() - deck.trim.at < TRIM_RAMP * 1000)) {
      clearTimeout(this.trimTimer);
      const step = () => {
        for (const deck of this.decks()) this.gain(deck, deck.level);
        if (this.decks().some(deck => deck.trim?.at && performance.now() - deck.trim.at < TRIM_RAMP * 1000))
          this.trimTimer = setTimeout(step, 50);
      };
      this.trimTimer = setTimeout(step, 50);
    }
  }

  // (0.6.0) keep these tracks loading in the background (at most two); anything else primed is let go
  prime(ids) {
    const want = [...new Set(ids.filter(Boolean))].slice(0, 2);
    for (const [id, audio] of this.primed) if (!want.includes(id)) {
      dispose(audio);
      this.primed.delete(id);
    }
    for (const id of want) if (!this.primed.has(id) && id !== this.live?.target.id) {
      const audio = this.makePrimed?.(id);
      if (audio) this.primed.set(id, audio);
    }
  }

  takePrimed(id) {
    const audio = this.primed.get(id) ?? null;
    this.primed.delete(id);
    return audio;
  }

  dropOutgoing() {
    cancelAnimationFrame(this.frame);
    for (const deck of [this.outgoing, ...this.tails]) if (deck) dispose(deck.audio);
    this.outgoing = null;
    this.tails = [];
  }

  switchTo(deck, seconds) {
    cancelAnimationFrame(this.frame);
    // what was still fading out keeps fading (quickly) instead of stopping dead; a cut (no fade) drops it at once
    if (this.outgoing) this.tails.push(this.outgoing);
    for (const tail of this.tails) tail.tailFrom = tail.tailFrom ?? tail.level;
    if (!seconds || this.tails.length > 2) {
      for (const tail of (seconds ? this.tails.splice(0, this.tails.length - 2) : this.tails.splice(0))) dispose(tail.audio);
    }
    this.outgoing = this.live;
    this.live = deck;
    if (this.outgoing) this.outgoing.audio.onended = this.outgoing.audio.onerror = null;
    const start = performance.now();
    const from = this.outgoing?.level ?? 0;
    const tailTime = Math.min(seconds || 0, TAIL) * 1000;
    const frame = now => {
      const progress = seconds ? Math.max(0, Math.min(1, (now - start) / (seconds * 1000))) : 1;
      const tailProgress = tailTime ? Math.max(0, Math.min(1, (now - start) / tailTime)) : 1;
      if (this.outgoing) this.gain(this.outgoing, from * Math.cos(progress * Math.PI / 2));
      if (this.live) this.gain(this.live, Math.sin(progress * Math.PI / 2));
      for (const tail of this.tails) this.gain(tail, tail.tailFrom * (1 - tailProgress));
      if (tailProgress >= 1 && this.tails.length) {
        for (const tail of this.tails) dispose(tail.audio);
        this.tails = [];
      }
      if (progress < 1) this.frame = requestAnimationFrame(frame);
      else this.dropOutgoing();
    };
    frame(start);
    this.events.changed(deck?.target ?? null);
  }

  async reconcile(stack, catalog, fade, force = false) {
    const signature = JSON.stringify(stack.map(t => [identity(t), t.match, !!catalog[t.id]]));
    if (!force && signature === this.last) return;
    this.last = signature;
    this.pending?.abort();
    const controller = new AbortController();
    this.pending = controller;
    const { signal } = controller;
    try {
      for (const target of stack) {
        if (signal.aborted) return;
        if (!catalog[target.id]) {
          if (target.ownership === "custom" || target.channel === "ambience")
            this.events.error(target, "missing or unassigned audio");
          continue;
        }
        if (this.live && identity(this.live.target) === identity(target) && !force) {
          this.live.target = target;
          this.events.settled?.(target);
          return;
        }
        this.events.loading?.(target);
        let audio;
        try {
          audio = await this.open(target, signal, this.takePrimed(target.id));
          if (signal.aborted) {
            dispose(audio);
            return;
          }
          const prior = this.live;
          const position = target.match && target.match === prior?.target.match
            ? prior.audio.currentTime : target.position;
          if (position > 0 && Number.isFinite(audio.duration) && audio.duration > 0) {
            // (0.12.0) a place that cannot be set (a file that will not seek) never stops the track: it starts
            // from the beginning and the player is told, so it can forget that place
            try {
              audio.currentTime = target.loop ? position % audio.duration
                : Math.min(position, Math.max(0, audio.duration - 0.05));
            } catch (error) {
              this.events.seekFailed?.(target, error);
            }
          }
          let timer;
          let stopPending;
          const deadline = new Promise((_, reject) => {
            timer = setTimeout(() => reject(new Error("start timeout")), loadTimeout);
            stopPending = () => reject(new Error("cancelled"));
            signal.addEventListener("abort", stopPending, { once: true });
          });
          try {
            await Promise.race([audio.play(), deadline]);
          } finally {
            clearTimeout(timer);
            signal.removeEventListener("abort", stopPending);
          }
          if (signal.aborted) {
            dispose(audio);
            return;
          }
          const deck = { audio, target, level: 0 };
          audio.onended = () => {
            if (this.live === deck) this.events.ended(deck.target);
          };
          audio.onerror = () => {
            if (this.live !== deck) return;
            dispose(audio);
            this.dropOutgoing();
            this.live = null;
            this.events.error(deck.target, "playback failed");
            this.events.changed(null);
            this.events.failed?.(deck.target);
          };
          this.switchTo(deck, fade);
          return;
        } catch (error) {
          if (audio) dispose(audio);
          if (signal.aborted) return;
          this.events.error(target, error.name === "NotAllowedError"
            ? "Use Enable audio to allow playback" : error.message || "playback failed");
        }
      }
      this.switchTo(null, fade);
    } finally {
      if (this.pending === controller) this.pending = null;
    }
  }

  stop(notify = true) {
    this.pending?.abort();
    this.dropOutgoing();
    this.prime([]);
    if (this.live) dispose(this.live.audio);
    this.live = null;
    this.last = "";
    if (notify) this.events.changed(null);
  }
}
