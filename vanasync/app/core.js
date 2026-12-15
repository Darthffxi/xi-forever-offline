export const ARRANGEMENTS = ["solo", "party", "alliance"];
export const SLOTS = ["solo", "party", "alliance", "nativeSolo", "nativeParty",
  "nativeAlliance", "exploration", "cutscene", "ambience", "fishing", "venture", "moghouse", "mount"];
// (2026-11-27, J's usability, Mog House and Radio handoffs) what the player listens to:
//   game      Game Sync: the game decides (battle music, fishing, the Ventures window, Mog Houses, else the game's music)
//   playlist  an album or a saved playlist, in order
//   radio     a shuffled mix of the listening albums chosen
//   fishing / venture   that tune, chosen by hand, until something else is chosen
// (2026-11-29, J's Mount Music handoff) mount: Mount Music, chosen by hand, like fishing / venture
export const LISTEN = ["game", "playlist", "radio", "fishing", "venture", "mount", "podcast"];   // (0.12.0) podcast
export const FISHING_HOLD = 20;     // seconds the fishing tune stays after the last fishing state (between casts)
export const MOUNT_HOLD = 8;        // seconds Mount Music stays after the last riding state (zoning while mounted
                                    // shows no status for a moment; a fight or a cutscene ends it at once)
// Mog Houses with a door in a town, by zone (the game's zone ids). The music follows the zone-in's Mog House state, so
// a Mog House in a zone missing here still plays the "All Mog Houses" choice; this list is only for choosing per house.
export const MOG_HOUSES = [
  { zone: 230, name: "Southern San d'Oria", nation: "San d'Oria" },
  { zone: 231, name: "Northern San d'Oria", nation: "San d'Oria" },
  { zone: 232, name: "Port San d'Oria", nation: "San d'Oria" },
  { zone: 234, name: "Bastok Mines", nation: "Bastok" },
  { zone: 235, name: "Bastok Markets", nation: "Bastok" },
  { zone: 236, name: "Port Bastok", nation: "Bastok" },
  { zone: 238, name: "Windurst Waters", nation: "Windurst" },
  { zone: 239, name: "Windurst Walls", nation: "Windurst" },
  { zone: 240, name: "Port Windurst", nation: "Windurst" },
  { zone: 241, name: "Windurst Woods", nation: "Windurst" },
  { zone: 243, name: "Ru'Lude Gardens", nation: "Jeuno" },
  { zone: 244, name: "Upper Jeuno", nation: "Jeuno" },
  { zone: 245, name: "Lower Jeuno", nation: "Jeuno" },
  { zone: 246, name: "Port Jeuno", nation: "Jeuno" },
  { zone: 50, name: "Aht Urhgan Whitegate", nation: "Aht Urhgan" },
  { zone: 48, name: "Al Zahbi", nation: "Aht Urhgan" }
];
export const KEYS = { collapse: "F2", album: "F3", emergency: "F8" };
const idPattern = /^[a-f0-9]{32}$/;
const validId = value => typeof value === "string" && idPattern.test(value);
const listId = /^p[a-z0-9]{1,16}$/;
const setId = /^[GAL]\d{3}$/;   // (0.5.0) L: the Launcher Collection
const text = (value, max = 80) => typeof value === "string"
  ? value.replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, max) : "";
const zoneChoice = value => value === "native" || validId(value) ? value : "";
const number = (value, fallback, min, max) => typeof value === "number" && Number.isFinite(value)
  ? Math.max(min, Math.min(max, value)) : fallback;

function windowSizesOf(raw) {
  const out = {};
  if (raw && typeof raw === "object")
    for (const look of ["musicbox", "crystal", "nox", "vsr"]) {
      const v = raw[look];
      if (Array.isArray(v) && v.length === 2 && v.every(n => Number.isFinite(n) && n > 0 && n < 20000))
        out[look] = [Math.round(v[0]), Math.round(v[1])];
    }
  return out;
}

export function settings(raw = {}) {
  raw = raw && typeof raw === "object" ? raw : {};
  const album = Array.isArray(raw.album) ? raw.album.filter(validId).slice(0, 200) : [];
  // Saved playlists. A player from before 2026-11-27 had one list (album): it becomes the playlist "My album".
  const seen = new Set();
  let playlists = Array.isArray(raw.playlists) ? raw.playlists.filter(p => p && listId.test(p.id) && !seen.has(p.id)
    && seen.add(p.id)).slice(0, 50).map(p => ({ id: p.id, name: text(p.name) || "Playlist",
    tracks: Array.isArray(p.tracks) ? p.tracks.filter(validId).slice(0, 200) : [] })) : null;
  if (!playlists) playlists = album.length ? [{ id: "palbum", name: "My album", tracks: [...album] }] : [];
  const active = typeof raw.active === "string" && (setId.test(raw.active.slice(4)) && raw.active.startsWith("set:")
    || raw.active.startsWith("pl:") && playlists.some(p => "pl:" + p.id === raw.active)) ? raw.active
    : playlists.length ? "pl:" + playlists[0].id : "";
  const listen = LISTEN.includes(raw.listen) ? raw.listen : raw.albumOn === true ? "playlist" : "game";
  const zones = {};
  for (const [key, value] of Object.entries(raw.zones && typeof raw.zones === "object" ? raw.zones : {}))
    if (/^mog(?::\d{1,4})?$/.test(key) && zoneChoice(value)) zones[key] = value;
  const cursor = Math.floor(number(raw.cursor, 0, 0, 199));   // (the queue's length is checked where it is known)
  const usedKeys = new Set();
  const keys = {};
  const slots = {};
  for (const slot of SLOTS) slots[slot] = validId(raw.slots?.[slot]) ? raw.slots[slot] : "";
  for (const action of Object.keys(KEYS)) {
    const value = raw.keys?.[action] ?? KEYS[action];
    if (/^(?:F[2-9]|[A-Z])$/.test(value) && !usedKeys.has(value)) {
      keys[action] = value;
      usedKeys.add(value);
    } else {
      keys[action] = "";
    }
  }
  return {
    mode: ["Vanilla", "Resonance", "Off"].includes(raw.mode) ? raw.mode : "Vanilla",
    // (0.10.0, J's Alternate Battle Theme Selection handoff) which VanaSync battle set plays: "main" (VanaSync Battle
    // Themes, everyone's setting so far) or "alt" (VanaSync Battle Themes (Alt)). Kept across restarts.
    // (0.13.0, J's Melodies of Forever Six Battle Profiles handoff) six sets: Vol. 1 ("main"), Vol. 2 ("alt", the
    // value kept from 0.10.0 so an existing pick stays the same music), Vol. 3, 4, 5 and Vol. XX
    battleSet: BATTLE_SETS.includes(raw.battleSet) ? raw.battleSet : "main",
    override: ARRANGEMENTS.includes(raw.override) ? raw.override : "auto",
    grace: number(raw.grace, 5, 0, 30), fade: number(raw.fade, 0.8, 0, 4),
    sync: raw.sync === true, slots, album, cursor,
    position: number(raw.position, 0, 0, 86400), listen, playlists, active, zones,
    radio: [...new Set(Array.isArray(raw.radio) ? raw.radio.filter(v => setId.test(v) || v === "mine") : [])],
    radioInterrupt: raw.radioInterrupt === true, nowPlaying: raw.nowPlaying === true,
    // (2026-12-02, J's Radio Commercials handoff) station promos on Radio: on for new installs, one after at least
    // promoSongs finished songs AND promoMinutes of Radio music listened to
    promos: raw.promos !== false,
    promoSongs: Math.round(number(raw.promoSongs, PROMO_SONGS, 3, 20)),
    promoMinutes: Math.round(number(raw.promoMinutes, PROMO_MINUTES, 5, 60)),
    paused: raw.paused === true, repeat: raw.repeat === true,
    interrupt: raw.interrupt === true, locked: raw.locked === true,
    collapsed: raw.collapsed === true, transparency: number(raw.transparency, 1, 0.45, 1),
    scale: number(raw.scale, 1, 0.75, 1.4),
    x: number(raw.x, 0, -10000, 10000), y: number(raw.y, 0, -10000, 10000),
    volume: Object.fromEntries(["battle", "exploration", "album", "ambience"]
      .map(key => [key, number(raw.volume?.[key], key === "ambience" ? 0.4 : 0.8, 0, 1)])),
    keys,
    // (0.4.0) the window follows what the player shows
    fitWindow: raw.fitWindow !== false,
    // (0.11.0) the themed window's size, per look: { musicbox: [w, h], ... } (shell.js checks it again before use)
    windowSizes: windowSizesOf(raw.windowSizes),
    // (0.6.0, J's Crystal Resonance handoff) the look: Music Box for fresh installs and for the old default blue
    // (Classic), once; a look chosen on purpose stays. skinVersion makes the migration run once and never again.
    theme: skinOf(raw), skinVersion: SKIN_MIGRATION,
    hud: hudSettings(raw.hud),
    // (0.6.0, J's NOX Has Concerns handoff) sound: a source preference for Game Sync (Forever = everything as before),
    // loudness levelling (off unless chosen), and the zone track picking up where it was after a fight
    profile: PROFILES.includes(raw.profile) ? raw.profile : "forever",
    level: raw.level === true,
    resume: raw.resume !== false,
    // (0.12.0, J's Resume Battle Music handoff) a battle theme continues from where it last stopped instead of
    // starting over at every fight. Off unless chosen (every install keeps the restart it had); the places
    // themselves are kept by the player for one session only.
    battleResume: raw.battleResume === true,
    // (0.12.0, J's Podcasts handoff) Podcasts keeps its own place and pause, apart from Playlist and Radio
    podcast: { set: /^P\d{3}$/.test(raw.podcast?.set) ? raw.podcast.set : "",
      cursor: Math.floor(number(raw.podcast?.cursor, 0, 0, 999)),
      position: number(raw.podcast?.position, 0, 0, 86400), paused: raw.podcast?.paused === true },
    // (0.6.0, J's VSR handoff) VSR's street labels and its Radio splash: cosmetic, both off unless chosen
    vsrLabels: raw.vsrLabels === true, vsrSplash: raw.vsrSplash === true,
    jokes: raw.jokes !== false,       // Crayon NOX's one-liners in the in-game icon's hover text (only with NOX)
    // (0.8.0) an album's shuffled order after "Shuffle available tracks" ({ setId: [track ids] })
    albumOrder: Object.fromEntries(Object.entries(raw.albumOrder && typeof raw.albumOrder === "object" ? raw.albumOrder : {})
      .filter(([set, ids]) => setId.test(set) && Array.isArray(ids))
      .map(([set, ids]) => [set, ids.filter(id => typeof id === "string" && /^[a-f0-9]{32}$/.test(id)).slice(0, 200)])),
    // (0.8.0) the one-time "New on VanaSync" notice for a newly released song (on unless switched off)
    releaseNotice: raw.releaseNotice !== false,
    // (0.8.0) the listening albums Radio has already been offered: a new album joins Radio once; a choice made after
    // that (unticking it) stays
    radioKnown: [...new Set(Array.isArray(raw.radioKnown) ? raw.radioKnown.filter(v => setId.test(v)) : [])]
  };
}

// (0.6.0) The looks, in the title bar's fixed order: Resonance Music Box, Crystal Resonance, Crayon NOX, VSR. Classic
// (the original blue) is kept only as the fallback a missing look falls back to; it is no longer offered.
export const SKINS = ["musicbox", "crystal", "nox", "vsr"];
export const SKIN_NAMES = { musicbox: "Resonance Music Box", crystal: "Crystal Resonance", nox: "Crayon NOX",
  vsr: "VSR (VanaSync Radio)", classic: "Classic" };
export const SKIN_SWATCH = { musicbox: "#94633E", crystal: "#51C9FF", nox: "#DED2B9", vsr: "#C7F83E" };
export const SKIN_MIGRATION = 1;
function skinOf(raw) {
  const theme = typeof raw.theme === "string" ? raw.theme : "";
  if ((Number(raw.skinVersion) || 0) >= SKIN_MIGRATION) return THEMES.includes(theme) ? theme : "musicbox";
  return SKINS.includes(theme) ? theme : "musicbox";      // fresh, or the old default blue: Music Box (once)
}
// The skin the in-game icon wears: the window's (the usual), or one chosen for it under In-game icon
export function hudSkin(prefs) {
  const own = prefs.hud?.skin;
  if (SKINS.includes(own)) return own;
  return SKINS.includes(prefs.theme) ? prefs.theme : "musicbox";
}

// (0.6.0) Mode colours (the same in the window and the icon): Sync sapphire, Radio amber, Playlist amethyst, Manual
// emerald; paused and not started dim grey, not connected crimson. VSR has its own street palette.
export const MODE_COLOURS = { sync: "#51C9FF", radio: "#EAB64F", playlist: "#B18AFF", manual: "#55DBA1",
  paused: "#A0A8B5", inactive: "#A0A8B5", disconnected: "#EE6868" };
export const VSR_COLOURS = { sync: "#23D5ED", radio: "#C7F83E", playlist: "#C18AFF", manual: "#FF672B",
  paused: "#A0A8B5", inactive: "#A0A8B5", disconnected: "#EE6868" };

// (0.6.0, J's NOX Has Concerns handoff) Sound profiles: which sources Game Sync may play. They are preferences, not
// modes: Playlist, Radio and music chosen by hand keep exactly what was chosen. A slot nobody changed follows the
// profile; a slot you changed yourself (Track assignments, Mount Music, a Mog House's own choice) always wins.
//   forever    Melodies of Forever: every assignment as it is (the behaviour before 0.6.0, and the default)
//   classic    Vanilla: the game's own music in Game Sync
//   hybrid     per slot, the game's own or the VanaSync track, chosen once per zone visit (no rerolls)
//   community  only tracks from a community set; the game's own otherwise (none are in the catalog yet)
//   personal   only your own imports; the game's own otherwise
// Never a random song for a slot: when the profile has nothing for it, the game's own music plays.
export const PROFILES = ["forever", "classic", "hybrid", "community", "personal"];
export const PROFILE_NAMES = { forever: "Forever", classic: "Classic", hybrid: "Hybrid", community: "Community",
  personal: "Personal" };
function flip(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return ((h >>> 0) & 1) === 1;
}
// The track a Game Sync slot plays under the profile: the id ("" when the slot is empty, as before), or null for the
// game's own music. ctx: { defaults, library, visit, seed }
export function profileTrack(prefs, slot, ctx = {}, id = prefs.slots[slot]) {
  const profile = PROFILES.includes(prefs.profile) ? prefs.profile : "forever";
  if (profile === "forever") return id || "";
  if (!id) return null;
  if (ctx.defaults && id !== (ctx.defaults[slot] || "")) return id;        // chosen by you: always
  const track = ctx.library?.tracks?.[id];
  if (profile === "hybrid") return flip(slot + "|" + (ctx.zone ?? 0) + "|" + (ctx.visit ?? 0) + "|" + (ctx.seed ?? 0))
    ? id : null;
  if (profile === "community") return track?.community === true ? id : null;
  if (profile === "personal") return track?.origin === "import" ? id : null;
  return null;                                                             // classic
}

// (0.4.0, In-Game Integration phase I) what the in-game icon may do. Position and size live in the add-on (per
// character); the player only keeps the choices. Every field has a safe default, so older settings simply gain them.
export const THEMES = ["musicbox", "crystal", "nox", "vsr", "classic"];
export function hudSettings(raw = {}) {
  raw = raw && typeof raw === "object" ? raw : {};
  return {
    show: raw.show !== false,                     // the icon itself (on when the add-on is there)
    badge: raw.badge !== false,                   // one small context badge in Game Sync
    glow: raw.glow === true,                      // a soft glow while music plays (off)
    toast: raw.toast === true,                    // Now Playing note on a track change (off)
    toastSeconds: number(raw.toastSeconds, 4, 2, 10),
    artist: raw.artist !== false,                 // the artist in the note and the tooltip
    quietInCombat: raw.quietInCombat !== false,   // no note during a fight
    hideInCutscene: raw.hideInCutscene !== false, // the icon steps aside in cutscenes
    strictLock: raw.strictLock === true,          // Shift no longer moves or sizes the icon
    autoRecover: raw.autoRecover !== false,       // (0.7.0) the launcher opens the player again after a crash (on)
    skin: ["musicbox", "crystal", "nox", "vsr"].includes(raw.skin) ? raw.skin : "auto",   // (0.6.0) follows the window
    reset: Math.floor(number(raw.reset, 0, 0, 1e6))   // raised by "Reset position and size"
  };
}

export function arrangement(prefs, game) {
  if (prefs.override !== "auto") return prefs.override;
  if (game.alliance || game.members > 6) return "alliance";
  return game.members > 1 ? "party" : "solo";
}

export class CombatState {
  game = { engaged: false, members: 1, alliance: false, zone: 1, cutscene: false,
    fishing: false, venture: false, mog: false, mount: false };
  endedAt = null;
  fishedAt = null;     // when the character was last seen fishing (casts have short gaps between them)
  rodeAt = null;       // (2026-11-29) when the character was last seen riding
  visit = 0;           // (0.6.0) counts zone changes: a zone visit (Hybrid's choices, the zone track's place)

  update(snapshot, now) {
    // (0.6.0, J's Battle Synchronization fix) add-on 0.6.0 says when a fight really is on ("battle": engaged with a
    // monster fighting you or your party, and while party combat goes on); older add-ons only say "engaged"
    // (the battle field itself is not kept: a later update built from this state says "engaged" again)
    if (typeof snapshot.battle === "boolean") {
      const { battle, ...rest } = snapshot;
      snapshot = { ...rest, drawn: snapshot.engaged === true, engaged: battle };
    }
    if ((snapshot.zone ?? this.game.zone) !== this.game.zone) this.visit++;
    // (0.10.1, J's Game Sync Verification handoff) the player only passes a snapshot on when it changes, so "the last
    // riding / fishing state" is the moment it stopped, not the last time it was set: a ride or a fishing spell longer
    // than the hold used to end its music at once on dismount (and on every zone line while riding)
    if (this.game.mount && !snapshot.mount) this.rodeAt = now;
    if (this.game.fishing && !snapshot.fishing) this.fishedAt = now;
    if (this.game.engaged && !snapshot.engaged) this.endedAt = now;
    if (snapshot.engaged) this.endedAt = null;
    // a fight, a cutscene or another zone ends the fishing hold (casting again starts it again)
    if (snapshot.engaged || snapshot.cutscene || (snapshot.zone ?? this.game.zone) !== this.game.zone) this.fishedAt = null;
    if (snapshot.fishing) this.fishedAt = now;
    if (snapshot.engaged || snapshot.cutscene) this.rodeAt = null;
    if (snapshot.mount) this.rodeAt = now;
    this.game = { fishing: false, venture: false, mog: false, mount: false, ...snapshot };
  }

  // The activity the game shows now: "fishing" (also for FISHING_HOLD seconds after the last fishing state),
  // "venture" (the Ventures window is open), or "". A new zone, combat or a cutscene ends the fishing hold.
  // (2026-11-29) "mount" while riding (also MOUNT_HOLD seconds after the last riding state), after fishing and before
  // the Ventures window.
  activity(now) {
    if (this.game.fishing || (this.fishedAt !== null && now - this.fishedAt < FISHING_HOLD * 1000)) return "fishing";
    if (this.game.mount || (this.rodeAt !== null && now - this.rodeAt < MOUNT_HOLD * 1000)) return "mount";
    return this.game.venture ? "venture" : "";
  }

  forgetFishing() {
    this.fishedAt = null;
    this.rodeAt = null;
  }

  phase(now, grace) {
    if (this.game.engaged) return "combat";
    if (this.endedAt !== null && now - this.endedAt < grace * 1000) return "grace";
    return "exploration";
  }
}

// The music for the Mog House the character is in: that house's own choice, else "All Mog Houses", else the bundled
// Mog House theme. "native" is the game's own music. null outside a Mog House.
export function zoneMusic(prefs, game, ctx = null) {
  if (!game.mog) return null;
  const own = prefs.zones["mog:" + game.zone] || prefs.zones.mog;
  // (0.6.0) the bundled default follows the sound profile; a house's own choice or "All Mog Houses" always wins
  const choice = own || (ctx ? profileTrack(prefs, "moghouse", ctx) ?? "native" : prefs.slots.moghouse);
  return { key: "zone/mog", id: choice === "native" ? "" : choice || "", native: choice === "native" || !choice };
}

// (0.12.0, J's report of 12 Dec) The game has one state for a cutscene and for every NPC conversation, chest, crystal
// and Survival Guide. Only Game Sync gives the music to the game in that state. Music chosen by hand (Playlist, Radio,
// Podcasts, and Fishing / Venture / Mount picked by hand) plays on through it: no pause when you open a chest.
export function handsOver(prefs, game) {
  const listen = prefs.listen || (prefs.albumOn ? "playlist" : "game");
  return game?.cutscene === true && listen === "game";
}

// ctx (2026-11-27): queue: the ids of the album or playlist being played (default: prefs.album, the old single list);
// radio: Radio's state now ({ id, index, position, paused }); no id: nothing to play.
export function select(prefs, state, now, emergency = false, ctx = {}) {
  const listen = prefs.listen || (prefs.albumOn ? "playlist" : "game");
  const queue = ctx.queue ?? prefs.album;
  const phase = state.phase(now, prefs.grace);
  const battle = phase !== "exploration";
  const kind = arrangement(prefs, state.game);
  const nativeBattle = "native" + kind[0].toUpperCase() + kind.slice(1);
  const native = battle ? nativeBattle : "exploration";
  const stack = [];
  // (0.6.0) what the sound profile needs to know: the bundled defaults, the library, this zone visit
  const sound = { defaults: ctx.defaults, library: ctx.library, zone: state.game.zone, visit: state.visit ?? 0,
    seed: ctx.seed ?? 0 };
  const add = (key, id, channel, ownership, match = null, loop = true, position = 0) => {
    stack.push({ key, id, channel, ownership, match, loop, position });
  };
  if (handsOver(prefs, state.game)) {
    add("cutscene", prefs.slots.cutscene, "exploration", "native");
  } else if (emergency) {
    add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
  } else if (listen === "fishing" || listen === "venture" || listen === "mount") {
    // chosen by hand: stays through fights and zoning until something else is chosen
    add("activity/" + listen, prefs.slots[listen], "activity", "custom");
    add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
  } else if (listen === "podcast") {
    // (0.12.0, J's Podcasts handoff) an episode chosen by hand: it stays through fights, mounts, fishing and zoning
    // (nothing of Game Sync takes over) and never has a promo. ctx.podcast: { queue, cursor, position, paused }
    const episodes = ctx.podcast?.queue ?? [];
    if (!ctx.podcast?.paused && episodes.length) {
      const at = Math.min(ctx.podcast.cursor ?? 0, episodes.length - 1);
      add("podcast/" + at, episodes[at], "podcast", "custom", null, false, ctx.podcast.position ?? 0);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
    } else if (!ctx.podcast?.paused) {
      add("podcast/empty", "", "podcast", "custom", null, false);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
    }
  } else if (listen === "playlist" && !(battle && prefs.interrupt && !prefs.paused)) {
    if (!prefs.paused && queue.length) {
      add("album/" + prefs.cursor, queue[prefs.cursor], "album", "custom",
        null, false, prefs.position);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
    } else if (!prefs.paused) {
      add("album/empty", "", "album", "custom", null, false);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
    }
  } else if (listen === "radio" && !(battle && prefs.radioInterrupt && !ctx.radio?.paused)) {
    // Radio keeps its own place and pause (ctx.radio: { id, index, position, paused })
    if (!ctx.radio?.paused && ctx.radio?.promo) {
      // (2026-12-02) a station promo between two songs: on Radio's channel, under its own key
      add("promo/" + ctx.radio.promo, ctx.radio.promo, "radio", "custom", null, false, 0);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
    } else if (!ctx.radio?.paused && ctx.radio?.id) {
      add("radio/" + ctx.radio.index, ctx.radio.id, "radio", "custom", null, false, ctx.radio.position ?? 0);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
    } else if (!ctx.radio?.paused) {
      add("radio/empty", "", "radio", "custom", null, false);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native");
    }
  } else if (battle || listen !== "game") {
    // a fight (Game Sync, or a playlist / Radio set to switch to battle music)
    if (prefs.mode !== "Off") {
      const match = battle && prefs.sync ? "battle-shared-timeline" : null;
      const id = battle && prefs.mode === "Resonance" ? battleTheme(prefs, kind, sound) : null;
      if (id !== null) add(kind, id, "battle", "custom", match);
      add(native, prefs.slots[native], battle ? "battle" : "exploration", "native", match);
    }
  } else {
    // Game Sync out of a fight: fishing, a mount, the Ventures window, a Mog House, else the game's own music
    const activity = state.activity(now);
    const zone = zoneMusic(prefs, state.game, sound);
    const tune = activity ? profileTrack(prefs, activity, sound) : null;
    if (activity && tune !== null) add("activity/" + activity, tune, "activity", "custom");
    else if (zone && !zone.native) add(zone.key, zone.id, "zone", "custom");
    if (prefs.mode !== "Off" || activity || (zone && !zone.native))
      add(native, prefs.slots[native], "exploration", "native");
  }
  const ambience = !emergency && !handsOver(prefs, state.game) && prefs.slots.ambience
    ? { key: "ambience", id: prefs.slots.ambience, channel: "ambience", loop: true, position: 0 }
    : null;
  return { phase, kind, stack, ambience, listen };
}

export function nextAlbum(prefs, step, automatic = false, queue = prefs.album) {
  if (!queue.length) return;
  const next = Math.min(prefs.cursor, queue.length - 1) + step;
  if (automatic && next >= queue.length && !prefs.repeat) {
    prefs.paused = true;
    prefs.cursor = 0;
  } else {
    prefs.cursor = (next + queue.length) % queue.length;
  }
  prefs.position = 0;
}

// (2026-11-26, J's Choose to Fight update) the title shown for a file: its name without the extension and without the
// copy numbers a download adds at the very end ("Against the Odds (Solo Battle Theme) (1).mp3", "Track (2) (1).mp3").
// Only whole " (n)" groups at the end go, n from 1 to 99; words in brackets ("(Battle Theme)", "(Remix)", "(Live)") and
// numbers anywhere else stay. Display only: ids, files and assignments are untouched, and two files may show one title.
export function trackTitle(filename) {
  const dot = filename.lastIndexOf(".");
  const name = dot > 0 ? filename.slice(0, dot) : filename;
  const clean = name.replace(/(?:\s+\([1-9]\d?\))+\s*$/, "");
  return clean.trim() ? clean : name;
}

// (2026-11-27) The ordered tracks of what Playlist Mode plays: a saved playlist ("pl:<id>") or a catalog album
// ("set:A001", in its own order). Unknown: [].
export function queueOf(prefs, library) {
  if (prefs.active.startsWith("pl:")) return prefs.playlists.find(p => "pl:" + p.id === prefs.active)?.tracks ?? [];
  const set = prefs.active.slice(4);
  const inOrder = Object.entries(library?.tracks ?? {}).filter(([, t]) => t.set === set)
    .sort((a, b) => a[1].no - b[1].no).map(([id]) => id);
  // (0.8.0) "Shuffle available tracks" keeps a shuffled order for the album; songs that came since go after it
  const shuffled = prefs.albumOrder?.[set];
  if (!Array.isArray(shuffled)) return inOrder;
  const kept = shuffled.filter(id => inOrder.includes(id));
  return [...kept, ...inOrder.filter(id => !kept.includes(id))];
}

export function newPlaylistId(prefs, random = Math.random) {
  for (;;) {
    const id = "p" + Math.floor(random() * 2 ** 40).toString(36);
    if (!prefs.playlists.some(p => p.id === id)) return id;
  }
}

// Radio may only play listening music: tracks of an artist or community album (catalog group "album") and imports the
// player marked as listening music ("mine"). Gameplay tracks (battle, fishing, ventures, zones) and imports nobody
// classified never qualify, whatever playlist they are in.
export function radioEligible(track) {
  return !!track && track.role === "listening" && track.group !== "gameplay" && track.removed !== true
    && track.unavailable !== true;
}

// (0.4.0, J's Library handoff) an import taken out of the library (soft removal): it keeps its record and every
// reference to it, but no list, menu, shuffle or queue offers it until it is restored
// (0.9.0, J's Resonance Album Release handoff) a launcher song an album recording replaces (library.tracks[id].replacedBy):
// saved playlists and album orders point at the album track instead (once, no duplicates). Assignments are left as
// they are. Returns true when prefs changed. Never throws.
export function remapReplaced(prefs, library) {
  if (!prefs || !Array.isArray(prefs.playlists)) return false;
  const by = id => library?.tracks?.[id]?.replacedBy;
  let changed = false;
  for (const list of prefs.playlists) {
    if (!Array.isArray(list?.tracks) || !list.tracks.some(by)) continue;
    const seen = new Set();
    list.tracks = list.tracks.map(id => by(id) || id).filter(id => !seen.has(id) && seen.add(id));
    changed = true;
  }
  return changed;
}

// (0.9.0, J's Battle Theme Organization handoff) "Solo — Default — Against the Odds — J-NULL & NOX",
// "Solo — Alternative 01 — One Blade Drawn — J-NULL × NOX"; "" for a track that is not a mode's battle theme
export const BATTLE_MODES = ["Solo", "Party", "Alliance"];
export function battleLabel(track) {
  if (!track || !BATTLE_MODES.includes(track.mode)) return "";
  // (0.13.0) the volume the theme belongs to: "Vol. 1" for the defaults, "Vol. 2" ... "Vol. XX"
  const role = BATTLE_SET_NAMES[BATTLE_SETS[track.variant || 0]]?.replace("Melodies of Forever Battle Themes ", "")
    ?? "Alternative " + String(track.variant).padStart(2, "0");
  return [track.mode, role, track.song || track.title].join(" — ") + (track.artist ? " — " + track.artist : "");
}

// (0.13.0, J's Melodies of Forever Six Battle Profiles handoff) the battle sets in menu order. A set's place in this
// list is its tracks' variant in the catalog: Vol. 1 = variant 0 (the slots' own defaults), Vol. 2 = variant 1 (the
// 0.10.0 "Alt" set), Vol. 3 = 2, Vol. 4 = 3, Vol. 5 = 4, Vol. XX = 5.
export const BATTLE_SETS = ["main", "alt", "v3", "v4", "v5", "vxx"];
export const BATTLE_SET_NAMES = {
  main: "Melodies of Forever Battle Themes Vol. 1", alt: "Melodies of Forever Battle Themes Vol. 2",
  v3: "Melodies of Forever Battle Themes Vol. 3", v4: "Melodies of Forever Battle Themes Vol. 4",
  v5: "Melodies of Forever Battle Themes Vol. 5", vxx: "Melodies of Forever Battle Themes Vol. XX" };
// A set's theme for a group size: that mode's track of the set's variant, or "" when this install has none playable
// for it. (0.10.0's altBattleTrack is the Vol. 2 case.)
export function setBattleTrack(library, kind, set) {
  const variant = BATTLE_SETS.indexOf(set);
  const mode = BATTLE_MODES.find(m => m.toLowerCase() === kind);
  if (!mode || variant < 0) return "";
  const found = Object.entries(library?.tracks ?? {}).filter(([id, t]) => t.mode === mode && t.variant === variant
    && !isRemoved(library, id)).sort(([a], [b]) => a < b ? -1 : 1);
  return found.length ? found[0][0] : "";
}
export function altBattleTrack(library, kind) {
  return setBattleTrack(library, kind, "alt");
}
// the group sizes a chosen set has no theme for: the player says so next to the menu (they play the slot's own
// theme for that size instead, never a guess). Vol. 1 is the slots' own themes, so it has no gaps.
export function altBattleGaps(library, set = "alt") {
  if (set === "main") return [];
  return ARRANGEMENTS.filter(kind => !setBattleTrack(library, kind, set));
}
// The battle theme that plays for a group size: with the Alt set chosen, that size's Alt theme (picking the set is the
// player's own choice, so the sound profile does not skip it); otherwise, or when the Alt set has no theme for that
// size, the slot's own theme exactly as before
export function battleTheme(prefs, kind, ctx = {}) {
  if (prefs.battleSet && prefs.battleSet !== "main") {
    const id = setBattleTrack(ctx.library, kind, prefs.battleSet);
    if (id) return id;
  }
  return profileTrack(prefs, kind, ctx);
}

export function isRemoved(library, id) {
  const track = library?.tracks?.[id];
  return track?.removed === true || track?.unavailable === true;   // (0.5.0) or a launcher song the launcher no longer has
}

// (0.5.0, J's Launcher Collection handoff) a search over the library's titles, artists and albums: every word must match
export function matchesSearch(text, query) {
  const words = String(query ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const hay = String(text ?? "").toLowerCase();
  return words.every(word => hay.includes(word));
}

export function activeQueue(queue, library) {
  return queue.filter(id => !isRemoved(library, id));
}

// (0.8.0, J's Growing Album Library handoff) released album songs join Radio by themselves: a listening album that has a
// playable song and that Radio has never been offered is ticked once (initial migration included). An album the player
// unticked later stays unticked; a hidden (removed) song never comes back this way. Returns true when prefs changed.
export function offerNewAlbums(prefs, library) {
  // (0.8.1) never throw: the settings may not be loaded yet, and an error here once stopped the whole player
  if (!prefs || !Array.isArray(prefs.radioKnown) || !Array.isArray(prefs.radio)) return false;
  let changed = false;
  for (const set of library?.sets ?? []) {
    if (set.group !== "album" || !/^A\d{3}$/.test(set.id) || prefs.radioKnown.includes(set.id)) continue;
    if (!Object.values(library.tracks ?? {}).some(t => t.set === set.id && radioEligible(t))) continue;
    prefs.radioKnown.push(set.id);
    if (!prefs.radio.includes(set.id)) prefs.radio.push(set.id);
    changed = true;
  }
  return changed;
}

// (0.8.0) an album's songs as the library shows them: the playable ones and the approved titles still to come
export function albumView(set, library) {
  const tracks = Object.entries(library?.tracks ?? {}).filter(([, t]) => t.set === set.id);
  const playable = tracks.filter(([, t]) => !t.removed && !t.unavailable);
  const have = new Set(tracks.map(([, t]) => t.no));
  const upcoming = (set.planned ?? []).filter(p => !have.has(p.no));
  // (0.9.0, J's Resonance Album Release handoff) a bonus track sorts after the main tracks and is never counted in the
  // album's size: "6 of 11 main tracks available + 1 bonus track"
  const main = playable.filter(([, t]) => !t.bonus), bonus = playable.filter(([, t]) => t.bonus);
  const size = Math.max(set.size || 0, main.length + upcoming.length);
  const progress = !size ? "" : bonus.length ? main.length + " of " + size + " main tracks available + " + bonus.length
    + " bonus track" + (bonus.length > 1 ? "s" : "") : main.length + " of " + size + " tracks available";
  return { playable: playable.sort((a, b) => a[1].no - b[1].no).map(([id]) => id),
    main: main.sort((a, b) => a[1].no - b[1].no).map(([id]) => id), bonus: bonus.sort((a, b) => a[1].no - b[1].no)
      .map(([id]) => id),
    missing: tracks.filter(([, t]) => t.removed || t.unavailable).map(([id]) => id), upcoming, size, progress };
}

// (0.8.0) the one-time release notice's text, or "" when there is nothing to say
export function releaseNoticeText(ids, library) {
  const songs = ids.map(id => [id, library?.tracks?.[id]]).filter(([, t]) => t && radioEligible(t));
  if (!songs.length) return "";
  // (0.9.0) a batch from one album says so: "7 new songs available — Resonance of Vana'diel"
  const albums = new Set(songs.map(([, t]) => t.album || ""));
  if (songs.length > 1 && albums.size === 1 && [...albums][0]) return songs.length + " new songs available — " + [...albums][0];
  if (songs.length > 1) return songs.length + " new songs are available in VanaSync.";
  const [, t] = songs[0];
  return "New on VanaSync: " + (t.title || "a new song") + (t.artist ? " — " + t.artist : "")
    + (t.album ? " (" + t.album + " · Available in Albums and Radio)" : "");
}

export function radioPool(prefs, library) {
  const chosen = new Set(prefs.radio);
  const out = [];
  for (const [id, track] of Object.entries(library?.tracks ?? {})) {
    if (!radioEligible(track)) continue;
    if (track.origin === "import" ? chosen.has("mine") : chosen.has(track.set)) out.push(id);
  }
  return out.sort();
}

// A shuffled round of the pool. No track twice in a round; the first of a new round is not the last of the one before.
export function shuffleRound(pool, last = null, random = Math.random) {
  const order = [...new Set(pool)];
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [order[i], order[j]] = [order[j], order[i]];
  }
  if (order.length > 1 && order[0] === last) [order[0], order[1]] = [order[1], order[0]];
  return order;
}

export class Radio {
  round = [];
  index = 0;

  // The pool changed (albums chosen, catalog changed): keep the round if it still fits, otherwise start a new one.
  sync(pool, random = Math.random) {
    // (0.8.0, J: "the radio still plays songs in the same order") with no round yet (a fresh launch), the songs used to
    // be put in one by one after the first, so the round kept the pool's sorted order and every launch began with the
    // same song. A fresh round is a shuffled one.
    if (!this.round.length) {
      this.round = shuffleRound(pool, this.last ?? null, random);
      this.index = 0;
      return;
    }
    const allowed = new Set(pool);
    const current = this.current();
    this.round = this.round.filter(id => allowed.has(id));
    for (const id of pool) if (!this.round.includes(id)) this.round.splice(this.index + 1 + Math.floor(random()
      * (this.round.length - this.index)), 0, id);
    if (!this.round.length) this.index = 0;
    else if (current && this.round.includes(current)) this.index = this.round.indexOf(current);
    else this.index = Math.min(this.index, this.round.length - 1);
  }

  current() {
    return this.round[this.index] ?? null;
  }

  next(pool, random = Math.random) {
    if (!pool.length) return null;
    this.last = this.current();
    if (this.index + 1 < this.round.length) this.index++;
    else {
      this.round = shuffleRound(pool, this.current(), random);
      this.index = 0;
    }
    return this.current();
  }

  start(pool, random = Math.random) {
    this.round = shuffleRound(pool, this.last ?? null, random);
    this.index = 0;
    return this.current();
  }
}

// ---------- (2026-12-02, J's Radio Commercials handoff) station promos ----------
// Four short promos (catalog set "VanaSync Radio — Station Promos", role "commercial") play on Radio only, one at a time,
// between two songs that ended by themselves, once BOTH limits are reached: promoSongs finished songs and promoMinutes of
// Radio music listened to (pauses, promos, skips and other modes do not count). The clock starts when Radio starts and
// again from each promo; missed promos are never saved up. The clips come from a shuffled bag: each once per cycle, never
// the same one twice in a row, and (with three or more) a cycle never in the same order as the one before.
export const PROMO_SONGS = 8;
export const PROMO_MINUTES = 25;

// (0.12.0, J's Podcasts handoff) a podcast episode: played from the Podcasts section only
export function isEpisode(track) {
  return track?.role === "episode";
}

// The podcast series on this PC (in catalog order), and a series' playable episodes in episode order.
export function podcastSets(library) {
  return (library?.sets ?? []).filter(set => set.group === "podcast");
}

export function podcastQueue(library, set = podcastSets(library)[0]?.id) {
  return Object.entries(library?.tracks ?? {}).filter(([, t]) => set && t.set === set && isEpisode(t)
    && t.removed !== true && t.unavailable !== true).sort((a, b) => a[1].no - b[1].no).map(([id]) => id);
}

// What the end of an episode does: the next one in order; after the last one Podcasts stops (paused, back at the
// first episode), never an endless loop. Returns true while there is another episode to play.
export function podcastAdvance(state, count, step = 1) {
  const next = (state.cursor ?? 0) + step;
  state.position = 0;
  if (next < 0) state.cursor = 0;
  else if (next >= count) { state.cursor = 0; state.paused = true; return false; }
  else state.cursor = next;
  return true;
}

export function isCommercial(track) {
  return track?.role === "commercial";
}

// the promos that can play: bundled, in the library and with a file
export function promoPool(library, catalog) {
  return Object.entries(library?.tracks ?? {})
    .filter(([id, track]) => isCommercial(track) && track.removed !== true && track.unavailable !== true && catalog?.[id])
    .map(([id]) => id).sort();
}

export function promoText(prefs) {
  const songs = prefs.promoSongs ?? PROMO_SONGS;
  const minutes = prefs.promoMinutes ?? PROMO_MINUTES;
  return "Play one station promo after at least " + songs + " song" + (songs === 1 ? "" : "s") + " and " + minutes
    + " minute" + (minutes === 1 ? "" : "s") + ".";
}

export class Promos {
  constructor(saved = {}) {
    saved = saved && typeof saved === "object" ? saved : {};
    const ids = list => Array.isArray(list) ? list.filter(v => typeof v === "string" && /^[a-f0-9]{32}$/.test(v)) : [];
    this.bag = ids(saved.bag);              // what is left of this cycle, in order
    this.cycle = ids(saved.cycle);          // the whole order of this cycle (so the next one can differ)
    this.last = ids([saved.last])[0] ?? null;
    this.failed = new Set();                // clips that would not play: out of the rotation this session
    this.reset();
  }

  // a fresh interval: Radio started, promos switched back on, a promo started
  reset() {
    this.songs = 0;
    this.listened = 0;
  }

  // a Radio song that ended by itself (skips, failures and promos never call this)
  song() {
    this.songs++;
  }

  // seconds of Radio music really heard
  listen(seconds) {
    if (Number.isFinite(seconds) && seconds > 0) this.listened += seconds;
  }

  due(prefs) {
    return prefs.promos === true && this.songs >= (prefs.promoSongs ?? PROMO_SONGS)
      && this.listened >= (prefs.promoMinutes ?? PROMO_MINUTES) * 60;
  }

  // the next promo, taken from the bag (a new cycle when it is empty); starting one uses the break up. null: none can play.
  take(pool, random = Math.random) {
    const ids = [...new Set(pool)].filter(id => !this.failed.has(id));
    if (!ids.length) return null;
    this.bag = this.bag.filter(id => ids.includes(id));
    if (!this.bag.length) this.bag = this.newCycle(ids, random);
    const id = this.bag.shift();
    this.last = id;
    this.reset();
    return id;
  }

  newCycle(ids, random) {
    const same = (a, b) => a.length === b.length && a.every((id, i) => id === b[i]);
    const previous = this.cycle.filter(id => ids.includes(id));
    let order = shuffleRound(ids, this.last, random);
    for (let tries = 0; ids.length > 2 && same(order, previous) && tries < 20; tries++)
      order = shuffleRound(ids, this.last, random);
    if (ids.length > 2 && same(order, previous))          // (a random source that keeps repeating itself)
      [order[1], order[2]] = [order[2], order[1]];
    this.cycle = [...order];
    return order;
  }

  saved() {
    return { bag: [...this.bag], cycle: [...this.cycle], last: this.last };
  }
}

// What a track is called: the catalog's approved credit, then the player's own correction or the file's tags, then
// the file name (without its copy numbers). The artist is only ever what someone wrote down: "" when nobody did.
export function credit(id, library, catalog) {
  const track = library?.tracks?.[id];
  const file = catalog?.[id] ?? track?.file ?? "";
  return { title: track?.title || (file ? trackTitle(file) : ""), artist: track?.artist || "" };
}

// (0.12.0, J's display standard) the quiet second line for an album song: "Straight Outta Vana'diel · 07 / 10"
// (two-digit numbers; a bonus track says "Bonus"). "" for anything that is not a numbered song of a bundled album.
export function albumLine(id, library) {
  const track = library?.tracks?.[id];
  if (!track || track.group !== "album" || track.origin === "launcher" || !(track.no > 0)) return "";
  const set = (library.sets ?? []).find(s => s.id === track.set);
  if (!set?.name) return "";
  if (track.bonus) return set.name + "  ·  Bonus";
  const main = Object.values(library.tracks).filter(t => t.set === track.set && !t.bonus).length;
  const size = Math.max(set.size || 0, main);
  const two = n => String(n).padStart(2, "0");
  return set.name + "  ·  " + two(track.no) + " / " + two(size);
}

// The window title and the Now Playing text: "VanaSync — Title — Artist", the artist left out when unknown.
export function windowTitle(playing, paused = false) {
  if (!playing?.title) return "VanaSync";
  return (paused ? "Paused — " : "") + "VanaSync — " + playing.title + (playing.artist ? " — " + playing.artist : "");
}

export function nowPlayingText(playing, paused = false) {
  if (!playing?.title) return "";
  return (paused ? "(Paused) " : "") + playing.title + (playing.artist ? " — " + playing.artist : "");
}

// (2026-11-29, J's Playback Clarity handoff) why this music plays, in a few words: what is playing and how it was
// chosen, from the plan the player really follows (never guessed from a track name). key: the playing target's key
// ("" when nothing of VanaSync's plays); live: the game is connected; listName: the playlist's name.
const ACTIVITY_NAMES = { fishing: "Fishing Music", venture: "Venture Music", mount: "Mount Music" };
export function playbackReason(args) {
  const text = reasonText(args);
  // (0.6.0) a sound profile other than Forever says so where it decides (Game Sync), in the same line
  const profile = PROFILE_NAMES[args.profile];
  return text && profile && args.profile !== "forever" && args.listen === "game" && !args.emergency && !args.paused
    ? text + " • " + profile + " profile" : text;
}

function reasonText({ listen, key = "", channel = "", live = false, paused = false, listName = "",
  zoneName = "", enabled = true, emergency = false }) {
  if (!enabled) return "";
  if (emergency) return "The game's own music • You chose Game music only";
  if (paused && listen === "podcast") return "Podcasts • " + (listName || "Podcast") + " • Paused";
  if (paused) return listen === "radio" ? "Radio • Paused" : "Playlist • " + (listName || "Playlist") + " • Paused";
  const auto = live ? "Automatically selected" : "Waiting for the game";
  if (key.startsWith("activity/")) {
    const what = ACTIVITY_NAMES[key.slice(9)] || "Activity Music";
    return what + " • " + (listen === "game" ? auto : "Manual selection");
  }
  if (key === "zone/mog") return "Mog House Music" + (zoneName ? " • " + zoneName : "") + " • " + auto;
  if (channel === "album") return "Playlist • " + (listName || "Playlist") + " • Manual selection";
  if (channel === "radio") return "Radio • Manual selection";
  if (channel === "podcast") return "Podcasts • " + (listName || "Podcast") + " • Manual selection";
  if (channel === "battle") return "Battle Music • " + (listen === "game" ? auto : "Your playlist resumes after the fight");
  if (listen === "game") return live ? "The game's own music • Game Sync" : "Game Sync • Waiting for the game";
  return "";
}
