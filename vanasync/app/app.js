import { SLOTS, KEYS, LISTEN, MOG_HOUSES, settings, CombatState, select, nextAlbum, trackTitle, queueOf,
  newPlaylistId, radioPool, radioEligible, matchesSearch, Radio, credit, windowTitle, nowPlayingText, FISHING_HOLD, MOUNT_HOLD,
  playbackReason, isRemoved, activeQueue, hudSettings, SKINS, SKIN_NAMES, hudSkin, MODE_COLOURS, VSR_COLOURS,
  PROFILE_NAMES, profileTrack, Promos, promoPool, promoText, isCommercial, offerNewAlbums, albumView,
  remapReplaced, battleLabel, BATTLE_MODES, battleTheme, altBattleGaps,
  releaseNoticeText, albumLine, handsOver, isEpisode, podcastSets, podcastQueue, podcastAdvance } from "/core.js";
import { Mixer } from "/audio.js";
import { Leveller } from "/loudness.js";
import { Shell } from "/shell.js";

const VERSION = "0.9.0";
const $ = id => document.getElementById(id);
const storageKey = "vanasync.settings.v1";
const game = new CombatState();
const slotLabels = {
  solo: "Battle · Solo", party: "Battle · Party", alliance: "Battle · Alliance",
  nativeSolo: "Simulator stand-in · Solo", nativeParty: "Simulator stand-in · Party",
  nativeAlliance: "Simulator stand-in · Alliance", exploration: "Simulator stand-in · Exploration",
  cutscene: "Simulator stand-in · Cutscene", ambience: "Ambience",
  fishing: "Fishing", venture: "Ventures", moghouse: "Mog Houses (all)", mount: "Mount Music"
};
const volumeIds = { battle: "battle", exploration: "exploration-volume",
  album: "album", ambience: "ambience" };
const phaseNames = { combat: "Combat", grace: "Post-combat", exploration: "Exploration" };
const listenNames = { game: "Game Sync", playlist: "Playlist", radio: "Radio", fishing: "Fishing", venture: "Venture",
  mount: "Mount", podcast: "Podcasts" };
// (2026-11-27) short explanations: on hover, keyboard focus and tap (the "?" buttons)
const HELP = {
  listen: "Game Sync lets the game choose the music, and steps aside for cutscenes and conversations. Playlist, Radio, Podcasts, Fishing, Venture and Mount play what you choose until you pick Return to Game Sync: talking to an NPC or opening a chest does not pause them.",
  game: "Changes music to match supported activities in your game: battles, fishing, riding a mount, the Ventures window and Mog Houses.",
  mount: "Choose what plays while you ride a chocobo or another mount. The game's own mount music is a choice too. Your choice is kept on this PC.",
  battleResume: "Off (the usual): every fight starts its battle theme from the beginning. On: each battle theme continues from where it last stopped, so short fights move through the song. Each theme keeps its own place (Solo, Party, Alliance, the Alt set, your own picks) until you close the player.",
  podcast: "Podcast episodes play in order and stop after the last one. Nothing from the game takes over while Podcasts is chosen (fights, mounts, fishing and zoning leave it playing), and station promos never play here. Choose Game Sync again for music that follows the game.",
  reason: "Why this music is playing now. Select it to open the setting that chose it.",
  fishing: "Play Just One More Cast while fishing. Choose Fishing above if automatic detection is unavailable.",
  venture: "Play Beyond the Next Hill while the Ventures window is open. Automatic switching requires a supported game connection.",
  mog: "Play the Mog House theme inside every Mog House. Choose a different track, or the game's own music, for each house in Music library > Zone Music.",
  playlist: "Play an album or a playlist you saved on this PC.",
  interrupt: "On: battle music plays during combat, then your playlist resumes where it stopped. Off: your playlist keeps playing through battles. Requires a live game connection.",
  promos: "Short VanaSync Radio station promos by J-NULL & NOX, only on Radio, never in Game Sync or a playlist. One plays between two songs once both limits are reached: the songs that played to the end and the minutes of Radio music you listened to (pauses and promos do not count). Never two in a row, never one right when Radio starts, and missed ones are not saved up. Next skips a promo.",
  radioInterrupt: "Off (the usual): Radio keeps playing through battles. On: battle music plays during combat, then Radio resumes where it stopped.",
  radio: "Shuffle music from the artist albums you choose. Battle, fishing, venture and zone soundtracks stay in Game Sync.",
  import: "Add music from your PC for your own listening. MP3 only. It is copied into VanaSync on this PC and does not go to the shared catalog.",
  saved: "Keeps this playlist on this PC. It will not appear on other devices by itself.",
  restore: "Stops VanaSync's own music at once and gives the music back to the game. Start music returns to your choice.",
  nowPlaying: "Writes \"Title — Artist\" to a text file whenever the music changes, for OBS or other streaming software (Text source > Read from file).",
  mine: "Songs you imported and marked as listening music. They stay on this PC.",
  removeTrack: "Takes the song out of VanaSync's lists, menus, Radio and playlists. Your own MP3 file is not deleted or changed. Restore brings it back with its credits and playlist places.",
  removed: "Songs you took out of the library. Restore brings one back where it was. Importing the same file again restores it too.",
  fitWindow: "The window grows and shrinks with the sections you open, and never runs off your screen. Turn it off to size the window yourself.",
  theme: "Four looks, in the title bar: Resonance Music Box (walnut and brass), Crystal Resonance (midnight navy and crystal), Crayon NOX (NOX's notebook) and VSR (VanaSync Radio). A look never interrupts the music. The in-game icon follows the player's look unless you pick one for it under In-game icon.",
  profile: "Where Game Sync takes its music from. Forever: Melodies of Forever (as before). Classic: the game's own music. Hybrid: some of each, chosen once per zone visit. Community: community tracks only. Personal: your own imports only. Anything you chose yourself (Track assignments, Mount Music, a Mog House's music) always plays. Playlist, Radio and music chosen by hand are not affected. With nothing to play for a moment, the game's own music plays: never a random song.",
  level: "Plays loud tracks a little quieter so they sit near the same loudness (-16 LUFS). Each track is measured once on this PC. Your files are never changed, and nothing is ever made louder than it is.",
  hud: "A small icon in the game shows what VanaSync plays. Click it to show or hide this player; right-click for quick controls. Shift + drag moves it, Shift + mouse wheel sizes it. Needs the vanasync add-on 0.4.0.",
  launcher: "The songs the launcher plays, as one album, each marked Launcher. They arrive and update with the launcher by themselves; a song VanaSync already had stays as it is, and this album has its own copy. Not added to zones or other Radio albums unless you choose so.",
  toast: "A short note in the game when the track or what plays changes, and after you change areas: title, artist and the mode (Zone, Battle, Mount, Fishing, Venture, Radio or Playlist). Off by default.",
  recover: "If this window stops unexpectedly (it crashed or stopped answering), the launcher opens it again by itself and the music picks up where it was. Closing the window yourself never brings it back. After three failed tries in five minutes it stops trying, gives the game its music back and says so in the game's chat log."
};

let prefs;
let catalog = {};
let library = { sets: [], tracks: {} };
// (0.8.1) declared up here: loadLibrary() runs during start-up, before the line this stood on in 0.8.0 (which threw)
let releaseTimer = 0;
let enabled = false;
let emergency = false;
let pending = false;
let selected = null;
let lastPlayed = null;       // the last track that really played (for "Paused — ..." titles)
let graceTimer;
let polling = false;
let drag;
let disposed = false;
const journal = [];
const failed = new Set();
let previousPlan = "";
const liveLaunch = new URLSearchParams(location.search).has("live");
// (0.7.0, J's Single Playback handoff) one audible player at a time: every page asks the host each second; only the
// page that holds it plays (and speaks for the in-game icon). The others stay silent and offer "Play here".
const pageId = (globalThis.crypto?.randomUUID?.() ?? (Date.now().toString(36) + "-" + Math.random().toString(36).slice(2)))
  .replace(/[^A-Za-z0-9-]/g, "").slice(0, 64);
const lease = { mine: null, legacy: false, waitUntil: 0, asking: false };
let leaseWait;
let live = false;
let livePolling = false;
let lastLive = "";
let lastOwn = null;
let nowPlayingFile = "";
let lastNowPlaying = null;
let undo = null;             // a deleted playlist, for a few seconds
let librarySearch = "";     // (0.5.0) what the Music library search box holds
const radio = new Radio();
// (0.12.0, J's Resume Battle Music handoff) where each battle theme last stopped: track id -> seconds. The id is the
// file's own hash, so a replaced file never takes over an old place. This session only: a restart begins fresh.
const battleMemo = new Map();
let zoneMemo = null;        // (0.6.0) where a zone / activity track was when something (a fight) took over
const hybridSeed = Math.floor(Math.random() * 1e9);   // (0.6.0) Hybrid's choices: new each session, fixed per visit
const leveller = new Leveller(() => applyTrim());
const radioState = { position: 0, paused: true, promo: null };   // Radio starts paused after a restart: press Play
// (2026-12-02, J's Radio Commercials handoff) the station promos' rotation, kept between sessions (never a promo that was
// cut off: a restart starts a fresh interval)
const promoKey = "vanasync.promos.v1";
const promos = (() => {
  try {
    return new Promos(JSON.parse(localStorage.getItem(promoKey)));
  } catch {
    return new Promos();
  }
})();
let promoTick = null;
function savePromos() {
  try {
    localStorage.setItem(promoKey, JSON.stringify(promos.saved()));
  } catch { /* the rotation simply starts over */ }
}
// a promo that is playing or due is let go: switched off, Radio paused or left, a fight or the game took over
function dropPromo(why) {
  if (!radioState.promo) return;
  log("Station promo dropped", { reason: why });
  radioState.promo = null;
}

let defaults = {};
try {
  const response = await fetch("/api/bootstrap");
  if (!response.ok) throw new Error("catalog unavailable");
  const initial = await response.json();
  defaults = initial.defaults;
  catalog = initial.tracks;
  nowPlayingFile = initial.nowPlayingFile || "";
} catch {
  log("Initial catalog could not be read");
}
await loadLibrary();

try {
  // (0.6.0) the settings as they were before 0.6.0's one-time look migration, kept once (rolling back is: put this
  // copy back under vanasync.settings.v1, or simply run 0.5.0 again: it ignores everything 0.6.0 added)
  const before = localStorage.getItem(storageKey);
  if (before && !before.includes('"skinVersion"') && localStorage.getItem(storageKey + ".before-0.6.0") === null)
    localStorage.setItem(storageKey + ".before-0.6.0", before);
} catch { /* nothing to keep */ }
// (0.11.0) the Themed and the Standard window each keep their own browser storage: the host keeps a copy of the
// settings too (prefs.json), and the newer of the two is used, so switching windows keeps everything
const shell = new Shell();
let sharedPrefs = null;
try {
  const response = await fetch("/api/prefs");
  const copy = response.ok ? await response.json() : null;
  let localAt = 0;
  try { localAt = Number(localStorage.getItem(storageKey + ".savedAt")) || 0; } catch { /* none */ }
  if (copy?.prefs && typeof copy.prefs === "object" && (copy.savedAt || 0) > localAt) sharedPrefs = copy.prefs;
} catch { /* an older host: this window's own storage only */ }
try {
  const stored = sharedPrefs || JSON.parse(localStorage.getItem(storageKey));
  prefs = settings({ ...(liveLaunch && !stored ? { mode: "Resonance" } : {}),
    ...stored, slots: { ...defaults, ...stored?.slots } });
  // a slot added after the player was first used (fishing, venture, moghouse in 0.2.0): its bundled default
  for (const slot of SLOTS) if (!prefs.slots[slot] && defaults[slot] && !(stored?.slots && slot in stored.slots))
    prefs.slots[slot] = defaults[slot];
} catch {
  prefs = settings({ slots: defaults });
  log("Stored settings could not be read");
}
// (0.8.1) the album offer the first loadLibrary() had to skip (settings were not read yet); optional, so it never stops
// the player
try {
  if (offerNewAlbums(prefs, library)) save();
  if (remapReplaced(prefs, library)) save();
} catch (error) {
  log("Album offer skipped", { error: String(error) });
}

function log(event, detail) {
  journal.push({ at: new Date().toISOString(), event, ...(detail ? { detail } : {}) });
  if (journal.length > 300) journal.shift();
}

function notice(message, action = null) {
  $("notice-text").textContent = message;
  const button = $("notice-action");
  button.hidden = !action;
  if (action) {
    button.textContent = action.label;
    button.onclick = () => {
      button.hidden = true;
      action.run();
    };
  }
}

let saveFailed = false;
var shareTimer = 0;   // var: save() can run before this line (a hoisted call at start)
function share() {
  // (0.11.0) the host's copy of the settings, a moment after the last change
  clearTimeout(shareTimer);
  shareTimer = setTimeout(() => {
    const savedAt = Date.now();
    try { localStorage.setItem(storageKey + ".savedAt", String(savedAt)); } catch { /* storage blocked */ }
    fetch("/api/prefs", { method: "POST", headers: { "X-VanaSync": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ savedAt, prefs }) }).catch(() => {});
  }, 600);
}
function save() {
  share();
  try {
    localStorage.setItem(storageKey, JSON.stringify(prefs));
    saveFailed = false;
  } catch {
    saveFailed = true;
    notice("Settings and playlists could not be saved on this PC (the browser's storage is full or blocked).");
  }
  renderSaved();
}

async function loadLibrary() {
  try {
    const response = await fetch("/api/library");
    if (!response.ok) throw new Error("library unavailable");
    library = await response.json();
  } catch {
    library = { sets: [], tracks: {} };
  }
  // (0.8.0) a newly released album joins Radio by itself, once; then the one-time "New on VanaSync" notice
  // (0.8.1) the first call runs before the settings are read (prefs is still empty): the offer is made right after they
  // are, below. 0.8.0 called it here unguarded, which threw and stopped the player before any control was wired.
  if (prefs && offerNewAlbums(prefs, library)) save();
  if (prefs && remapReplaced(prefs, library)) save();       // (0.9.0) Roots: the album take replaces the launcher one
  releaseNoticeSoon();
}

// (0.8.0, J's Growing Album Library handoff) one small notice per newly released song, in this window only (the in-game
// icon has its own now-playing toasts; one surface per announcement). Shown only by the window that plays, only when
// it can be seen, and marked as shown on the host afterwards, so a restart or a second window never shows it again.
// Switched off (More settings): nothing is shown and the songs stay pending, never announced later in a burst.
function releaseNoticeSoon() {
  clearTimeout(releaseTimer);
  releaseTimer = setTimeout(showReleaseNotice, 1500);
}

async function showReleaseNotice() {
  const ids = (library.announce ?? []).filter(id => library.tracks?.[id]);
  if (!ids.length || !prefs.releaseNotice) return;
  if (lease.mine !== true || document.visibilityState !== "visible") return releaseNoticeLater();
  const text = releaseNoticeText(ids, library);
  if (!text) return;
  notice(text);
  log("Release notice", { count: ids.length });
  const ok = await post("/api/releases/announced", { ids, page: pageId });
  if (ok) library.announce = [];
  setTimeout(() => { if ($("notice-text").textContent === text) notice(""); }, 5000);
}

function releaseNoticeLater() {
  clearTimeout(releaseTimer);
  releaseTimer = setTimeout(showReleaseNotice, 30000);
}

const errors = (target, message) => {
  log("Audio fallback", { target: target.channel, reason: message });
  if (message === "Use Enable audio to allow playback") {
    enabled = false;
    notice("Your browser stopped the music from starting.", { label: "Start music", run: start });
  }
};

const music = new Mixer({
  loading() { pending = true; renderStatus(); },
  settled(target) {
    pending = false;
    selected = target;
    if (target && !target.key.startsWith("promo/")) lastPlayed = target;   // (2026-12-02) never a promo
    renderStatus();
  },
  changed(target) {
    pending = false;
    selected = target;
    if (target && !target.key.startsWith("promo/")) lastPlayed = target;   // (2026-12-02) never a promo
    log("Music changed", { source: target?.ownership ?? "silence", channel: target?.channel ?? "" });
    applyTrim();
    renderStatus();
  },
  ended(target) {
    if (target.key.startsWith("promo/")) {
      // the promo is over: the song that was next plays now
      radioState.promo = null;
      apply(false);
    } else if (target.channel === "album") {
      nextAlbum(prefs, 1, true, queue());
      apply(false, queue().length === 1);
    } else if (target.channel === "podcast") {
      // (0.12.0) the next episode in order; after the last one Podcasts stops (never a loop, never a promo)
      const more = podcastAdvance(prefs.podcast, episodes().length);
      log(more ? "Next episode" : "The last episode ended: Podcasts stopped");
      apply(false);
    } else if (target.channel === "radio") {
      radio.next(radioPool(prefs, library));
      radioState.position = 0;
      // (2026-12-02) a song that ended by itself counts; a promo comes between this song and the next once it is due
      promos.song();
      if (promos.due(prefs)) {
        const id = promos.take(promoPool(library, catalog));
        if (id) {
          radioState.promo = id;
          savePromos();
          log("Station promo", { id });
        }
      }
      apply(false, radioPool(prefs, library).length === 1);
    }
  },
  error: errors,
  // (0.12.0) a saved place the file would not take: the track plays from its start and the place is forgotten
  seekFailed(target, error) {
    battleMemo.delete(target.id);
    log("Could not continue from the saved place; playing from the start", { id: target.id, channel: target.channel,
      error: String(error?.message || error) });
  },
  failed(target) {
    if (target.key.startsWith("promo/")) {
      // (2026-12-02) a promo that will not play is left out of the rotation; the music goes on, no retry
      promos.failed.add(target.id);
      radioState.promo = null;
      log("Station promo could not play", { id: target.id });
      return reconcile();
    }
    failed.add(target.key + ":" + target.id);
    if (target.channel === "podcast") {
      // (0.12.0) an episode that will not play: Podcasts pauses and says so (no retry loop)
      prefs.podcast.paused = true;
      notice("That episode could not be played.");
    }
    if (target.channel === "radio") {
      // an unplayable Radio track is skipped; after a whole round of failures Radio stops with a message
      const pool = radioPool(prefs, library);
      if ([...failed].filter(key => key.startsWith("radio/")).length >= pool.length) {
        radioState.paused = true;
        notice("None of the Radio tracks could be played.");
      } else radio.next(pool);
      radioState.position = 0;
    }
    reconcile();
  }
});

const ambience = new Mixer({ changed() {}, ended() {}, error: errors });

function queue() {
  // (0.4.0) a song taken out of the library keeps its place in a playlist, but is not played until it is restored
  return activeQueue(queueOf(prefs, library), library);
}

// (0.12.0, J's Podcasts handoff) the series Podcasts plays (the one chosen, else the first on this PC), its episodes
// that are on this PC, and Podcasts' own place and pause
function podcastSet() {
  const sets = podcastSets(library);
  return sets.find(set => set.id === prefs.podcast.set) ?? sets[0] ?? null;
}

function episodes(set = podcastSet()) {
  return set ? podcastQueue(library, set.id).filter(id => catalog[id]) : [];
}

function podcastContext() {
  const list = episodes();
  return { queue: list, cursor: Math.min(prefs.podcast.cursor, Math.max(0, list.length - 1)),
    position: prefs.podcast.position, paused: prefs.podcast.paused };
}

function radioContext() {
  return { id: radio.current(), index: radio.index, position: radioState.position, paused: radioState.paused,
    promo: prefs.promos ? radioState.promo : null };
}

function plan(now = performance.now()) {
  const chosen = select(prefs, game, now, emergency, { queue: queue(), radio: radioContext(), defaults, library,
    seed: hybridSeed, podcast: podcastContext() });
  if (zoneMemo && (!prefs.resume || zoneMemo.visit !== game.visit || zoneMemo.profile !== prefs.profile)) zoneMemo = null;
  if (zoneMemo) for (const target of chosen.stack)
    if (target.key === zoneMemo.key && target.id === zoneMemo.id) target.position = zoneMemo.position;
  // (0.12.0) "Resume battle music": the theme the usual rules chose starts where it last stopped (no place: the start)
  if (prefs.battleResume) for (const target of chosen.stack)
    if (target.channel === "battle" && target.ownership === "custom" && battleMemo.has(target.id))
      target.position = battleMemo.get(target.id);
  return chosen;
}

// (0.6.0) what will probably play next, loading quietly: the battle theme in Game Sync (or with a list's battle
// switch on), and the next song of a playlist or Radio
function primeNext() {
  const ids = [];
  const battleOn = prefs.listen === "game" || (prefs.listen === "playlist" && prefs.interrupt)
    || (prefs.listen === "radio" && prefs.radioInterrupt);
  if (battleOn && prefs.mode === "Resonance") {
    const kind = plan().kind;
    const id = battleTheme(prefs, kind, { defaults, library, zone: game.game.zone, visit: game.visit, seed: hybridSeed });
    if (id && catalog[id] && selected?.id !== id) ids.push(id);
  }
  if (prefs.listen === "playlist" && !prefs.paused) {
    const list = queue();
    if (list.length > 1) ids.push(list[(prefs.cursor + 1) % list.length]);
  } else if (prefs.listen === "radio" && !radioState.paused) {
    const next = radio.round[radio.index + 1];
    if (next) ids.push(next);
  }
  music.prime(ids.filter(id => catalog[id]));
}

// (0.6.0) loudness levelling: the gains of what plays and what is primed (measured once each, in the background)
function applyTrim() {
  if (!prefs.level) return music.setTrim({});
  const ids = new Set([selected?.id, ...music.primed.keys()].filter(id => id && catalog[id]));
  music.setTrim(leveller.gains([...ids].map(id => [id, catalog[id]])));
}

// (0.6.0, J's NOX Has Concerns handoff) the zone track's place, kept while it plays, so after a fight it picks up
// where it was: only in the same zone visit, for the same track and the same sound profile
function rememberZone() {
  if (!prefs.resume || !selected || !["zone", "activity"].includes(selected.channel)) return;
  const position = music.position(selected.key);
  if (Number.isFinite(position)) zoneMemo = { key: selected.key, id: selected.id, visit: game.visit,
    profile: prefs.profile, position };
}

// (0.12.0) the battle theme's place, taken while it is the track that plays: at every change of plan and when the
// wait after a fight runs out, which is the moment its fade-out begins. The next fight starts it there, so nothing
// is skipped (the second or so that was fading out is heard again).
function rememberBattle() {
  if (!prefs.battleResume || !selected || selected.channel !== "battle" || selected.ownership !== "custom") return;
  const position = music.position(selected.key);
  if (Number.isFinite(position) && position > 0) battleMemo.set(selected.id, position);
}

function checkpoint() {
  rememberZone();
  rememberBattle();
  if (prefs.listen === "playlist" && !prefs.paused && selected?.channel === "album"
      && selected.key === "album/" + prefs.cursor && selected.id === queue()[prefs.cursor]) {
    const position = music.position(selected.key);
    if (Number.isFinite(position)) prefs.position = Math.round(position * 1000) / 1000;
  }
  if (prefs.listen === "radio" && !radioState.paused && selected?.channel === "radio"
      && selected.id === radio.current()) {
    const position = music.position(selected.key);
    if (Number.isFinite(position)) radioState.position = Math.round(position * 1000) / 1000;
  }
  // (0.12.0) Podcasts keeps its place too (a pause, a cutscene, another mode and back)
  if (prefs.listen === "podcast" && !prefs.podcast.paused && selected?.channel === "podcast"
      && selected.id === episodes()[prefs.podcast.cursor]) {
    const position = music.position(selected.key);
    if (Number.isFinite(position)) prefs.podcast.position = Math.round(position * 1000) / 1000;
  }
}

function volumes() {
  const v = prefs.volume;
  return { ...v, activity: v.exploration, zone: v.exploration, radio: v.album, podcast: v.album };
}

function reconcile(retry = false) {
  clearTimeout(graceTimer);
  rememberBattle();       // (0.12.0) the wait after a fight ends here without a checkpoint
  const now = performance.now();
  let chosen = plan(now);
  // (2026-12-02) a promo is never kept for later: when anything else comes first (a fight, a cutscene, Radio paused or
  // left, promos switched off), it is let go, and the music that was next plays when Radio comes back
  if (radioState.promo && chosen.stack[0]?.key !== "promo/" + radioState.promo) {
    dropPromo(prefs.listen !== "radio" ? "Radio left" : radioState.paused ? "paused" : !prefs.promos ? "switched off"
      : "the game took over");
    chosen = plan(now);
  }
  if (chosen.phase === "grace") {
    graceTimer = setTimeout(reconcile, Math.max(1, game.endedAt + prefs.grace * 1000 - now));
  } else if (prefs.listen === "game" && game.fishedAt !== null && !game.game.fishing) {
    // the fishing tune's hold runs out by itself
    graceTimer = setTimeout(reconcile, Math.max(1, game.fishedAt + FISHING_HOLD * 1000 - now + 5));
  } else if (prefs.listen === "game" && game.rodeAt !== null && !game.game.mount) {
    // (2026-11-29) Mount Music's short hold after riding runs out by itself
    graceTimer = setTimeout(reconcile, Math.max(1, game.rodeAt + MOUNT_HOLD * 1000 - now + 5));
  }
  music.setVolume(volumes());
  ambience.setVolume(volumes());
  const planKey = JSON.stringify(chosen.stack.map(target => [target.key, target.id]));
  if (retry || planKey !== previousPlan) {
    for (const key of [...failed]) if (!key.startsWith("radio/")) failed.delete(key);
  }
  if (retry) failed.clear();
  previousPlan = planKey;
  // (0.7.0) a page that does not hold the music stays silent; after a "Play here" it waits until the other is quiet
  const wait = lease.waitUntil - now;
  if (lease.mine === true && wait > 0) {
    clearTimeout(leaseWait);
    leaseWait = setTimeout(reconcile, wait + 5);
  }
  if (enabled && lease.mine === true && wait <= 0) {
    // In live mode the game itself plays its own music, so only VanaSync's own tracks play here.
    const stack = chosen.stack.filter(target => !failed.has(target.key + ":" + target.id)
      && (!live || target.ownership === "custom"));
    // (0.12.0) only Game Sync gives the music to the game in a cutscene / conversation / chest (core.js handsOver);
    // music chosen by hand plays on
    const handOver = handsOver(prefs, game.game);
    const fade = emergency || handOver ? 0 : prefs.fade;
    if (handOver && selected && selected.key !== "cutscene") music.stop();
    music.reconcile(stack, catalog, fade, retry);
    ambience.reconcile(chosen.ambience ? [chosen.ambience] : [], catalog, fade, retry);
    primeNext();
  }
  renderStatus();
}

// ---------- what the player shows ----------

function capabilities() {
  const addon = game.game.addon || "";
  const newer = live && addon >= "0.2.0";
  return { battle: live ? "Automatic" : "Not connected", fishing: newer ? "Automatic" : "Manual only",
    venture: newer ? "Automatic" : "Manual only", mog: newer ? "Automatic" : "Not connected",
    mount: live && addon >= "0.3.0" ? "Automatic" : "Manual only" };
}

function playingCredit() {
  return selected && catalog[selected.id] ? credit(selected.id, library, catalog) : null;
}

function isPaused() {
  return (prefs.listen === "playlist" && prefs.paused) || (prefs.listen === "radio" && radioState.paused)
    || (prefs.listen === "podcast" && prefs.podcast.paused);
}

function renderStatus() {
  const chosen = plan();
  const { phase, kind, stack } = chosen;
  $("phase").textContent = game.game.cutscene ? "Cutscene" : phaseNames[phase];
  $("indicator").dataset.phase = game.game.cutscene ? "" : phase;
  $("arrangement").textContent = phase === "exploration" ? "" : kind[0].toUpperCase() + kind.slice(1);
  const playing = playingCredit();
  // paused: the track Playlist / Radio stopped on (only that list's own track, never one from somewhere else)
  const own = { playlist: "album", radio: "radio", podcast: "podcast" }[prefs.listen];
  const paused = !playing && isPaused() && lastPlayed?.channel === own && catalog[lastPlayed.id]
    ? credit(lastPlayed.id, library, catalog) : null;
  const title = !enabled ? "Music not started" : playing ? playing.title : paused ? paused.title
    : pending ? "Loading audio" : live ? "The game’s own music" : "No audio playing";
  if ($("track").textContent !== title) $("track").textContent = title;
  document.body.classList.toggle("playing", !!playing);   // (0.4.0) the Music Box cylinder turns
  $("artist").textContent = (playing || paused)?.artist ? "by " + (playing || paused).artist : "";
  const desired = stack[0];
  let status;
  // (0.10.0) the box under it already says another window plays: this line only says what to do
  if (lease.mine === false) status = "Press Play here to move the music to this window.";
  else if (!enabled) status = "Press Start music once to let VanaSync play.";
  else if (emergency) status = "Game music only. Press Start music to return to your choice.";
  else if (pending) status = "Changing tracks";
  else if (paused) status = "Paused";
  else if (playing) {
    const where = { battle: "Battle music", activity: prefs.listen === "game" ? "Game Sync · " + (selected.key.endsWith("fishing")
      ? "Fishing" : selected.key.endsWith("mount") ? "Mount" : "Ventures") : listenNames[prefs.listen], zone: "Game Sync · Mog House", album: "Playlist",
      radio: "Radio", podcast: "Podcasts", exploration: "", ambience: "" }[selected.channel] ?? "";
    status = where || "Playing";
  } else if (desired?.ownership === "custom" && desired.id && !catalog[desired.id])
    status = "That track is missing. Pick another in Music library, or the game’s own music plays.";
  else if (desired?.key === "album/empty") status = "This playlist is empty: add a track below.";
  else if (desired?.key === "radio/empty" || (prefs.listen === "radio" && !radioPool(prefs, library).length))
    status = "Choose at least one album for Radio below.";
  else if (desired?.key === "podcast/empty" || (prefs.listen === "podcast" && !episodes().length))
    status = "No podcast episodes are on this PC yet.";
  else if (prefs.listen === "podcast" && prefs.podcast.paused) status = "Podcasts is paused: press Play.";
  else if (prefs.listen === "radio" && radioState.paused) status = "Radio is paused: press Play.";
  else if (prefs.listen === "playlist" && prefs.paused) status = "Paused: press Resume.";
  else status = live ? "The game’s own music is playing." : "No VanaSync music right now.";
  $("transport-status").textContent = status;
  // (2026-11-29) why this music plays: from what really plays (or the paused list), never from a track name
  const mogHouse = MOG_HOUSES.find(house => house.zone === game.game.zone);
  const reasonText = playbackReason({ listen: prefs.listen, key: playing ? selected.key : "",
    channel: playing ? selected.channel : "", live, paused: !!paused,
    listName: prefs.listen === "podcast" ? podcastSet()?.name ?? "" : activePlaylist()?.name
      || library.sets.find(set => "set:" + set.id === prefs.active)?.name || "", zoneName: mogHouse?.name ?? "",
    enabled, emergency, profile: prefs.profile });
  if ($("reason-text").textContent !== reasonText) $("reason-text").textContent = reasonText;
  $("reason").hidden = !reasonText;
  // (0.12.0) an album song's quiet second line: the album and "07 / 10"
  const albumText = playing ? albumLine(selected.id, library) : "";
  if ($("now-album").textContent !== albumText) $("now-album").textContent = albumText;
  $("now-album").hidden = !albumText;
  $("reason").dataset.go = playing && selected.key.startsWith("activity/mount") ? "mount"
    : playing && selected.channel === "album" ? "playlist" : playing && selected.channel === "radio" ? "radio"
    : playing && selected.channel === "podcast" ? "podcast" : playing && selected.channel === "battle" ? "game" : "";
  $("enable").hidden = enabled && !emergency;
  $("enable").textContent = emergency ? "Return to my music" : "Start music";
  $("back-to-game").hidden = prefs.listen === "game";
  // the one window title everything follows: what really plays now
  const shown = playing ? windowTitle(playing) : paused ? windowTitle(paused, true) : "VanaSync";
  if (document.title !== shown) document.title = shown;
  writeNowPlaying(playing ? nowPlayingText(playing) : paused ? nowPlayingText(paused, true) : "");
  renderLook(phase, !!playing);
  renderProgress();
  renderConnection();
  $("position").textContent = clock(prefs.position);
  const now = radio.current();
  $("radio-now").textContent = now && catalog[now] ? credit(now, library, catalog).title : "";
  const list = episodes();
  $("podcast-now").textContent = !list.length ? "" : "Episode " + (Math.min(prefs.podcast.cursor, list.length - 1) + 1)
    + " of " + list.length;
}

function renderConnection() {
  const caps = capabilities();
  $("connection-dot").dataset.on = String(live);
  $("connection-text").textContent = live ? "Connected to the game"
    : liveLaunch ? "Not connected to the game. Music you choose here still plays."
    : "Not connected to the game (test page). Music you choose here still plays.";
  for (const key of ["battle", "fishing", "venture", "mog", "mount"]) $("auto-" + key).textContent = caps[key];
  for (const button of document.querySelectorAll("[data-listen]")) {
    const on = button.dataset.listen === prefs.listen;
    button.setAttribute("aria-checked", String(on));
    button.tabIndex = on ? 0 : -1;
  }
  $("simulator").hidden = live;
}

async function writeNowPlaying(text) {
  if (!prefs.nowPlaying || text === lastNowPlaying || lease.mine !== true) return;
  lastNowPlaying = text;
  try {
    await fetch("/api/nowplaying", { method: "POST", headers: { "X-VanaSync": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: true, text, page: pageId }) });
  } catch {
    lastNowPlaying = null;
  }
}

function clock(value) {
  const seconds = Math.floor(value);
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

function owning() {
  return lease.mine === true && enabled && !emergency && !pending && selected?.ownership === "custom";
}

// ---------- (0.7.0, J's Single Playback handoff) which window plays ----------
async function claim(take = false) {
  if (disposed || (lease.asking && !take) || lease.legacy) return;
  lease.asking = true;
  try {
    const response = await fetch("/api/claim", { method: "POST", headers: { "X-VanaSync": "1",
      "Content-Type": "application/json" }, body: JSON.stringify({ page: pageId, take }) });
    if (response.status === 404) {          // a host from before 0.7.0: no other window is checked
      lease.legacy = true;
      return setMine(true);
    }
    if (!response.ok) return;
    const answer = await response.json();
    if (answer.mine === true && answer.wait > 0) lease.waitUntil = performance.now() + answer.wait * 1000;
    setMine(answer.mine === true);
  } catch {
    // host closed: nothing changes until it answers again
  } finally {
    lease.asking = false;
  }
}

function setMine(mine) {
  if (mine === lease.mine) return;
  lease.mine = mine;
  log(mine ? "This window plays the music" : "Another VanaSync window plays the music");
  if (!mine) {
    music.stop();
    ambience.stop();
  }
  $("standby").hidden = mine;
  document.body.classList.toggle("standby", !mine);
  lastOwn = null;
  lastBattle = null;
  hudSent = "";
  reconcile();
}

// (0.6.0, J's Battle Synchronization fix) whether a fight starting now would get VanaSync's battle music (Game Sync,
// or a list whose battle switch is on, with VanaSync battle themes and a track ready). The add-on uses it to quiet the
// game's own battle music the moment a fight starts, before the first reply that says VanaSync plays; it gives the
// music back by itself when no such reply comes.
function replacesBattle() {
  if (lease.mine !== true || !live || !enabled || emergency || prefs.mode !== "Resonance") return false;
  if (!(prefs.listen === "game" || (prefs.listen === "playlist" && prefs.interrupt && !prefs.paused)
      || (prefs.listen === "radio" && prefs.radioInterrupt && !radioState.paused))) return false;
  const id = battleTheme(prefs, plan().kind, { defaults, library, zone: game.game.zone, visit: game.visit, seed: hybridSeed });
  return !!(id && catalog[id] && !failed.has(plan().kind + ":" + id));
}

let lastBattle = null;
async function reportOwner() {
  if (lease.mine !== true) return;            // (0.7.0) a silent window never touches the game's music
  const own = live && owning();
  const battle = replacesBattle();
  if (own === lastOwn && !own && battle === lastBattle) return;
  lastOwn = own;
  lastBattle = battle;
  try {
    await fetch("/api/owner", { method: "POST", headers: { "X-VanaSync": "1",
      "Content-Type": "application/json" }, body: JSON.stringify({ own, battle, page: pageId }) });
  } catch {
    lastOwn = null;
  }
}

const gameFields = ["engaged", "members", "alliance", "zone", "cutscene", "fishing", "venture", "mog", "mount"];

async function pollGame() {
  if (livePolling || disposed) return;
  livePolling = true;
  try {
    const response = await fetch("/api/game?page=" + pageId);
    const data = response.ok ? await response.json() : { live: false };
    if (data.live !== live) {
      live = data.live === true;
      log(live ? "Game connected" : "Game disconnected");
      document.body.classList.toggle("live", live);
      for (const id of gameFields) $(id).disabled = live;
      if (!live) {
        // Hand music back to the game: no battle, no cutscene, nothing the game was doing.
        game.update({ ...game.game, engaged: false, cutscene: false, fishing: false, venture: false, mog: false, mount: false },
          performance.now());
        game.forgetFishing();
        lastLive = "";
      }
      reconcile();
    }
    for (const name of Array.isArray(data.commands) ? data.commands.slice(0, 16) : []) {
      if (typeof name === "string") hudCommand(name);
    }
    if (live && data.state) {
      const key = JSON.stringify(data.state);
      if (key !== lastLive) {
        lastLive = key;
        checkpoint();
        game.update(data.state, performance.now());
        for (const [id, value] of Object.entries(data.state)) {
          if (!$(id)) continue;
          if (typeof value === "boolean") $(id).checked = value;
          else $(id).value = value;
        }
        log("Game state changed", { ...game.game });
        reconcile();
      }
    }
  } catch {
    // Host closed; nothing to do until it comes back.
  } finally {
    livePolling = false;
    reportOwner();
    if (live) {
      reportHud();
      renderHudState();
    }
  }
}

function apply(capture = true, retry = false) {
  if (capture) checkpoint();
  save();
  renderSettings();
  reconcile(retry);
}

function option(label, value) {
  return new Option(label, value);
}

// (0.4.0) a choice that points at a song no longer playable: say why, and keep the choice
function keptChoice(id) {
  return library.tracks[id]?.unavailable ? "No longer in the launcher (choice kept)"
    : isRemoved(library, id) ? "Removed from your library (choice kept)" : "Missing file (choice kept)";
}

function titleOf(id) {
  return catalog[id] ? credit(id, library, catalog).title : "";
}

function trackOptions() {
  // (2026-12-02) station promos belong to Radio's promo breaks only: never in an assignment menu
  return Object.keys(catalog).filter(id => !isCommercial(library.tracks[id]) && !isEpisode(library.tracks[id])).sort((a, b) => titleOf(a).localeCompare(titleOf(b)))
    .map(id => option(titleOf(id) + (library.tracks[id]?.artist ? " — " + library.tracks[id].artist : ""), id));
}

// (0.9.0, J's Battle Theme Organization handoff) the three battle menus: Solo, Party, Alliance in that order, each mode's
// default first, then its alternatives by number, then the other battle themes; everything else after. Which one is
// chosen shows as the menu's selection; "Default" always names VanaSync's designated theme, never the choice.
const BATTLE_SLOTS = ["solo", "party", "alliance"];
function battleOptions() {
  const ids = Object.keys(catalog).filter(id => !isCommercial(library.tracks[id]) && !isEpisode(library.tracks[id]));
  const themes = ids.filter(id => battleLabel(library.tracks[id])).sort((a, b) => {
    const x = library.tracks[a], y = library.tracks[b];
    return BATTLE_MODES.indexOf(x.mode) - BATTLE_MODES.indexOf(y.mode) || (x.variant || 0) - (y.variant || 0)
      || titleOf(a).localeCompare(titleOf(b));
  });
  const group = (label, list) => {
    const g = document.createElement("optgroup");
    g.label = label;
    g.append(...list);
    return g;
  };
  const otherBattle = ids.filter(id => !themes.includes(id) && library.tracks[id]?.set === "G001")
    .sort((a, b) => titleOf(a).localeCompare(titleOf(b)))
    .map(id => option(titleOf(id) + (library.tracks[id]?.artist ? " — " + library.tracks[id].artist : ""), id));
  const rest = new Set([...themes, ...ids.filter(id => library.tracks[id]?.set === "G001")]);
  return [group("Battle themes (Melodies of Forever)", [...themes.map(id => option(battleLabel(library.tracks[id]), id)),
    ...otherBattle]), group("Other music", trackOptions().filter(o => !rest.has(o.value)))];
}

function renderAssignments() {
  for (const slot of SLOTS) {
    const field = $("slot-" + slot);
    const current = prefs.slots[slot];
    const entries = [option("Unassigned", ""), ...(BATTLE_SLOTS.includes(slot) ? battleOptions() : trackOptions())];
    if (current && !catalog[current]) entries.push(option(library.tracks[current]?.unavailable
      ? "No longer in the launcher (assignment kept)" : isRemoved(library, current)
      ? "Removed from your library (assignment kept)" : "Missing file (assignment kept)", current));
    field.replaceChildren(...entries);
    field.value = current;
  }
}

// ---------- Playlist Mode ----------

function activePlaylist() {
  return prefs.active.startsWith("pl:") ? prefs.playlists.find(p => "pl:" + p.id === prefs.active) : null;
}

function albums() {
  return library.sets.filter(set => set.group === "album"
    && Object.values(library.tracks).some(track => track.set === set.id));
}

function renderLists() {
  const field = $("active-list");
  const groups = [];
  const listed = albums();
  if (listed.length) {
    const group = document.createElement("optgroup");
    group.label = "Albums";
    group.append(...listed.map(set => option(set.id + " · " + set.name + (set.artist ? " — " + set.artist : ""),
      "set:" + set.id)));
    groups.push(group);
  }
  if (prefs.playlists.length) {
    const group = document.createElement("optgroup");
    group.label = "My playlists";
    group.append(...prefs.playlists.map(p => option(p.name, "pl:" + p.id)));
    groups.push(group);
  }
  if (!groups.length) groups.push(option("Nothing yet: make a playlist", ""));
  field.replaceChildren(...groups);
  field.value = prefs.active;
  const own = activePlaylist();
  $("pl-edit-row").hidden = !own;
  $("pl-add").hidden = !own;
  $("pl-import-box").hidden = !own;
  if (own && document.activeElement !== $("pl-name")) $("pl-name").value = own.name;
  $("pl-pick").replaceChildren(...trackOptions());
  renderPlaylist();
}

function renderSaved() {
  $("pl-saved").textContent = activePlaylist() ? (saveFailed ? "Not saved: this browser refused to store it."
    : "Saved on this PC") : "";
  $("pl-saved").dataset.failed = String(saveFailed);
}

function renderPlaylist() {
  const own = activePlaylist();
  // (0.4.0) your own playlist shows every place, a removed song greyed out where it was; the cursor counts the
  // songs that play
  const tracks = own ? own.tracks : queue();
  let playable = -1;
  const items = tracks.map((id, index) => {
    const item = document.createElement("li");
    const name = document.createElement("span");
    const removed = isRemoved(library, id);
    const info = catalog[id] ? credit(id, library, catalog) : removed ? credit(id, library, {}) : null;
    name.textContent = info ? info.title + (info.artist ? " — " + info.artist : "") : "Missing file";
    if (removed) {
      name.className = "inactive";
      name.textContent += library.tracks[id]?.unavailable ? " (no longer in the launcher)" : " (removed from library)";
    } else if (!info) name.className = "missing";
    item.append(name);
    if (!removed) playable++;
    item.dataset.active = removed ? "" : String(playable);
    item.setAttribute("aria-current", String(!removed && playable === prefs.cursor));
    if (own) {
      for (const [text, label, delta] of [["↑", "Move earlier", -1], ["↓", "Move later", 1], ["Remove", "Remove", 0]]) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = text;
        button.setAttribute("aria-label", label + " track " + (index + 1));
        button.disabled = index + delta < 0 || index + delta >= tracks.length;
        button.onclick = () => editTrack(own, index, delta);
        item.append(button);
      }
    }
    return item;
  });
  $("playlist").replaceChildren(...items);
  const empty = $("playlist-empty");
  empty.hidden = tracks.length > 0;
  empty.textContent = own ? "This playlist is empty. Add a track below, or import songs."
    : prefs.active ? "This album has no tracks on this PC yet." : "Make a playlist to start.";
}

function editTrack(own, index, delta) {
  checkpoint();
  const tracks = own.tracks;
  // (0.4.0) the list holds removed songs too, so the cursor (which counts only the songs that play) follows the
  // song it points at rather than a list position
  const current = queue()[prefs.cursor];
  const removingCurrent = !delta && tracks[index] === current && !isRemoved(library, current);
  if (!delta) {
    tracks.splice(index, 1);
  } else {
    const next = index + delta;
    [tracks[index], tracks[next]] = [tracks[next], tracks[index]];
  }
  const after = queue();
  if (removingCurrent) {
    prefs.position = 0;
    prefs.cursor = Math.min(prefs.cursor, Math.max(0, after.length - 1));
  } else if (current !== undefined && after.includes(current)) {
    prefs.cursor = after.indexOf(current);
  } else {
    prefs.cursor = Math.min(prefs.cursor, Math.max(0, after.length - 1));
  }
  renderPlaylist();
  apply(false);
}

function chooseList(value) {
  checkpoint();
  if (value === prefs.active) return;
  prefs.active = value;
  prefs.cursor = 0;
  prefs.position = 0;
  renderLists();
  apply(false);
}

function newPlaylist() {
  if (prefs.playlists.length >= 50) return notice("You have 50 playlists, the most this player keeps.");
  const id = newPlaylistId(prefs);
  prefs.playlists.push({ id, name: "Playlist " + (prefs.playlists.length + 1), tracks: [] });
  chooseList("pl:" + id);
  renderLists();
  $("pl-name").focus();
  $("pl-name").select();
}

function deletePlaylist() {
  const own = activePlaylist();
  if (!own) return;
  checkpoint();
  const at = prefs.playlists.indexOf(own);
  const wasPlaying = prefs.listen === "playlist";
  prefs.playlists.splice(at, 1);
  undo = { list: own, at, cursor: prefs.cursor, position: prefs.position };
  // the deleted playlist stops; the next list is chosen, paused, so nothing starts by surprise
  prefs.active = prefs.playlists.length ? "pl:" + prefs.playlists[Math.min(at, prefs.playlists.length - 1)].id
    : albums().length ? "set:" + albums()[0].id : "";
  prefs.cursor = 0;
  prefs.position = 0;
  if (wasPlaying) prefs.paused = true;
  renderLists();
  apply(false);
  notice("Deleted “" + own.name + "”. The songs themselves are still in your library.", { label: "Undo", run: () => {
    if (!undo) return;
    prefs.playlists.splice(Math.min(undo.at, prefs.playlists.length), 0, undo.list);
    prefs.active = "pl:" + undo.list.id;
    prefs.cursor = undo.cursor;
    prefs.position = undo.position;
    undo = null;
    renderLists();
    apply(false);
    notice("“" + prefs.playlists.find(p => "pl:" + p.id === prefs.active).name + "” is back.");
  } });
}

// ---------- Radio ----------

function renderRadio() {
  const box = $("radio-albums");
  const choices = albums().map(set => ({ key: set.id, label: set.id + " · " + set.name
    + (set.artist ? " — " + set.artist : ""), help: null }));
  const mine = Object.values(library.tracks).filter(t => t.origin === "import" && radioEligible(t)).length;
  if (mine) choices.push({ key: "mine", label: "My listening music (" + mine + ")", help: "mine" });
  box.replaceChildren(...choices.map(choice => {
    const label = document.createElement("label");
    label.className = "check";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = prefs.radio.includes(choice.key);
    input.onchange = () => {
      prefs.radio = input.checked ? [...new Set([...prefs.radio, choice.key])] : prefs.radio.filter(k => k !== choice.key);
      syncRadio();
      apply(false);
    };
    label.append(input, " " + choice.label);
    return label;
  }));
  const empty = $("radio-empty");
  empty.hidden = choices.length > 0 && prefs.radio.length > 0;
  empty.textContent = !choices.length
    ? "No listening albums are on this PC yet. Artist albums arrive with VanaSync updates; your own imports can be marked as listening music in Music library > My imports."
    : "Tick at least one album.";
  $("radio-pause").textContent = radioState.paused ? "Play" : "Pause";
  $("radio-interrupt").checked = prefs.radioInterrupt;
  // (2026-12-02) station promos
  $("radio-promos").checked = prefs.promos;
  $("promo-songs").value = prefs.promoSongs;
  $("promo-minutes").value = prefs.promoMinutes;
  $("promo-songs").disabled = $("promo-minutes").disabled = !prefs.promos;
  const clips = promoPool(library, catalog).length;
  $("promo-text").textContent = !prefs.promos ? "Station promos are off."
    : clips ? promoText(prefs) : "Station promos are on, but none are on this PC yet.";
}

// (0.12.0, J's Podcasts handoff) the Podcasts section: each series opens to its episodes in episode order; choosing
// one plays it. Which series is folded is kept while the player is open.
const podcastFolded = new Set();
function renderPodcast() {
  const sets = podcastSets(library);
  const current = podcastSet();
  const list = episodes();
  $("podcast-series").replaceChildren(...sets.map(set => {
    const details = document.createElement("details");
    details.open = !podcastFolded.has(set.id);
    details.ontoggle = () => details.open ? podcastFolded.delete(set.id) : podcastFolded.add(set.id);
    const summary = document.createElement("summary");
    const ids = episodes(set);
    summary.textContent = set.name + " (" + ids.length + (ids.length === 1 ? " episode)" : " episodes)");
    const ol = document.createElement("ol");
    ol.append(...ids.map((id, index) => {
      const li = document.createElement("li");
      li.value = library.tracks[id]?.no || index + 1;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "episode";
      const info = credit(id, library, catalog);
      button.textContent = info.title;
      button.title = info.title + (info.artist ? " — " + info.artist : "");
      if (set.id === current?.id && index === Math.min(prefs.podcast.cursor, list.length - 1))
        button.setAttribute("aria-current", "true");
      button.onclick = () => playEpisode(set.id, index);
      li.append(button);
      return li;
    }));
    details.append(summary, ol);
    return details;
  }));
  $("podcast-empty").hidden = sets.some(set => episodes(set).length);
  $("podcast-pause").textContent = prefs.podcast.paused || !list.length ? "Play" : "Pause";
  $("podcast-pause").disabled = $("podcast-previous").disabled = !list.length;
  $("podcast-next").disabled = !list.length || prefs.podcast.cursor >= list.length - 1;
}

function playEpisode(set, index) {
  checkpoint();
  prefs.podcast = { set, cursor: index, position: 0, paused: false };
  if (!enabled && liveLaunch) enabled = true;
  apply(false, true);
}

function syncRadio() {
  const pool = radioPool(prefs, library);
  radio.sync(pool);
  if (pool.length && !radio.current()) radio.start(pool);
  if (!pool.length) radioState.paused = true;
}

// ---------- Music library ----------

// (0.5.0, J's Launcher Collection handoff) the launcher's songs: when they were last checked and a manual check
function launcherBar() {
  const bar = document.createElement("p");
  bar.className = "hint launcher-bar";
  const info = library.launcher ?? {};
  const text = document.createElement("span");
  text.id = "launcher-status";
  const problems = (info.problems ?? []).length;
  text.textContent = (info.available ?? 0) + " song" + (info.available === 1 ? "" : "s") + " from the launcher"
    + (info.unavailable ? " · " + info.unavailable + " no longer in it" : "")
    + (problems ? " · " + problems + " file" + (problems === 1 ? "" : "s") + " could not be used" : "") + ". ";
  if (problems) text.title = info.problems.map(p => p.file + ": " + p.problem).join("\n");
  const check = document.createElement("button");
  check.type = "button";
  check.id = "launcher-refresh";
  check.textContent = "Check the launcher's songs";
  check.onclick = async () => {
    check.disabled = true;
    try {
      const response = await fetch("/api/launcher/refresh", { method: "POST", headers: { "X-VanaSync": "1" } });
      const result = await response.json();
      const changed = (result.added ?? 0) + (result.updated ?? 0) + (result.unavailable ?? 0);
      notice(result.error ?? (changed ? "Launcher Collection updated: " + (result.added ?? 0) + " new, "
        + (result.updated ?? 0) + " changed." : "The Launcher Collection is up to date."));
      await refreshCatalog();
      await refreshLibrary(true);
    } catch {
      notice("The launcher's songs could not be checked just now.");
    } finally {
      check.disabled = false;
    }
  };
  bar.append(text, check);
  return bar;
}

// (0.5.0) the search box above the library: hides the lines and cards that do not match
function filterLibrary() {
  for (const row of $("library").querySelectorAll("li, form.credit")) {
    row.hidden = !matchesSearch(row.dataset.search ?? row.textContent, librarySearch);
  }
}

function renderLibrary() {
  const root = $("library");
  const parts = [];
  const section = (title, help) => {
    const head = document.createElement("h3");
    head.textContent = title;
    if (help) head.append(" ", helpButton(help, "About " + title));
    parts.push(head);
  };
  const list = ids => {
    const ol = document.createElement("ol");
    // (0.9.0) a launcher song an album recording replaced is not browsed any more (its file stays the launcher's)
    ol.append(...ids.filter(id => !library.tracks[id]?.replacedBy).map(id => {
      const li = document.createElement("li");
      const track = library.tracks[id];
      const info = credit(id, library, catalog[id] ? catalog : {});
      li.textContent = info.title + (info.artist ? " — " + info.artist : "");
      // (0.9.0, J's Resonance Album Release handoff) an artist album shows its own track numbers; the bonus says so
      if (track?.origin === "bundled" && track.group === "album" && track.no > 0) {
        li.value = track.no;
        li.classList.add("numbered");      // (0.12.0) two-digit album numbers: 07, so 10 follows 09
        if (track.bonus) li.textContent = "Bonus · " + li.textContent;
      }
      if (track?.mode && battleLabel(track)) li.textContent = battleLabel(track);
      if (track?.isNew) {
        // (0.8.0) new to this PC within the last week: a badge of its own, never part of the title or the file's tags
        const badge = document.createElement("span");
        badge.className = "tag new";
        badge.textContent = "NEW";
        badge.title = "New on this PC in the last " + (library.newDays ?? 7) + " days (not necessarily a new worldwide release)";
        li.append(" ", badge);
      }
      if (track?.origin === "launcher") {
        // (0.5.0) official launcher songs: a compact label, and which launcher theme opens with it
        const tag = document.createElement("span");
        tag.className = "tag";
        tag.textContent = "Launcher";
        li.prepend(tag, " ");
        const themes = track.launcher?.themes ?? [];
        li.title = themes.length ? "The launcher's " + themes.join(", ") + " theme" : "From the launcher";
        if (track.unavailable) {
          li.classList.add("inactive");
          li.append(" (no longer in the launcher)");
        }
      }
      // (0.12.0) an older title of the same recording is found too ("Straight Outta Jeuno")
      li.dataset.search = li.textContent + (track?.aliases?.length ? " " + track.aliases.join(" ") : "");
      return li;
    }));
    parts.push(ol);
  };
  const inSet = set => Object.entries(library.tracks).filter(([, t]) => t.set === set.id)
    .sort((a, b) => a[1].no - b[1].no).map(([id]) => id);
  // Gameplay soundtrack: Battle Themes, the activities, Zone Music. Never in Radio.
  const gameplay = library.sets.filter(set => set.group === "gameplay");
  for (const set of gameplay.filter(s => s.section !== "zone")) {
    section(set.id + " · " + set.name);
    // (0.9.0) battle themes in the same order as the battle menus: Solo, Party, Alliance, default before alternatives
    const rank = id => { const t = library.tracks[id]; const m = BATTLE_MODES.indexOf(t?.mode);
      return m < 0 ? 1000 + (t?.no ?? 0) : m * 100 + (t.variant || 0); };
    list(set.section === "battle" ? inSet(set).sort((a, b) => rank(a) - rank(b)) : inSet(set));
  }
  section("Zone Music", "mog");
  const zones = document.createElement("div");
  zones.className = "zones";
  const zoneSelect = (key, label, inherit) => {
    const field = document.createElement("select");
    field.id = "zone-" + key.replace(":", "-");
    field.append(option(inherit, ""), option("The game’s own music", "native"), ...trackOptions());
    const value = prefs.zones[key] ?? "";
    if (value && value !== "native" && !catalog[value]) field.append(option(keptChoice(value), value));
    field.value = value;
    field.onchange = () => {
      if (field.value) prefs.zones[key] = field.value;
      else delete prefs.zones[key];
      apply();
    };
    const wrap = document.createElement("label");
    wrap.append(label, field);
    return wrap;
  };
  const mogDefault = prefs.slots.moghouse && catalog[prefs.slots.moghouse] ? titleOf(prefs.slots.moghouse) : "none";
  zones.append(zoneSelect("mog", "All Mog Houses", "Mog House theme (" + mogDefault + ")"));
  const apply_all = document.createElement("button");
  apply_all.type = "button";
  apply_all.textContent = "Use “All Mog Houses” everywhere";
  apply_all.title = "Clears every house's own choice, so each one plays the All Mog Houses choice.";
  apply_all.onclick = () => {
    const own = Object.keys(prefs.zones).filter(k => k.startsWith("mog:"));
    for (const key of own) delete prefs.zones[key];
    notice(own.length ? own.length + " Mog House choice" + (own.length > 1 ? "s" : "") + " cleared." : "No house had a choice of its own.");
    apply();
    renderLibrary();
  };
  zones.append(apply_all);
  const byNation = {};
  for (const house of MOG_HOUSES) (byNation[house.nation] ??= []).push(house);
  for (const [nation, houses] of Object.entries(byNation)) {
    const group = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "Mog Houses · " + nation;
    group.append(summary, ...houses.map(h => zoneSelect("mog:" + h.zone, h.name, "Same as All Mog Houses")));
    zones.append(group);
  }
  parts.push(zones);
  for (const set of library.sets.filter(s => s.group === "album")) {
    section(set.id + " · " + set.name + (set.project ? " (" + set.project + ")" : "") + (set.artist ? " — " + set.artist : ""),
      set.launcher ? "launcher" : null);
    if (set.launcher) parts.push(launcherBar());
    const ids = inSet(set);
    if (!set.launcher && (set.size || set.planned?.length)) {
      // (0.8.0, J's Growing Album Library handoff) progress, Play / Shuffle the songs that are here, then the titles to come
      const view = albumView(set, library);
      const bar = document.createElement("p");
      bar.className = "hint album-bar";
      const progress = document.createElement("span");   // (0.10.0) its own line, the two buttons together under it
      progress.className = "album-progress";
      progress.textContent = view.progress;
      bar.append(progress);
      for (const [label, shuffle] of [["Play available tracks", false], ["Shuffle available tracks", true]]) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.disabled = !view.playable.length;
        button.onclick = () => playAlbum(set.id, view.playable, shuffle);
        bar.append(button);
      }
      parts.push(bar);
      if (view.main.length) list(view.main);
      if (view.upcoming.length) {
        const ol = document.createElement("ol");
        ol.className = "upcoming";
        ol.append(...view.upcoming.map(p => {
          const li = document.createElement("li");
          li.value = p.no;
          li.classList.add("inactive");
          li.textContent = p.title + " — Upcoming";
          li.title = "Approved for this album, not released yet. It plays once its song arrives with an update.";
          li.dataset.search = li.textContent;
          return li;
        }));
        parts.push(ol);
      }
      if (view.bonus.length) list(view.bonus);    // (0.9.0) after track 11, never in place of an Upcoming title
      continue;
    }
    if (ids.length) list(ids);
    else {
      const p = document.createElement("p");
      p.className = "hint";
      p.textContent = "Not on this PC yet.";
      parts.push(p);
    }
  }
  const imports = Object.entries(library.tracks).filter(([, t]) => t.origin === "import" && !t.removed);
  section("My imports", "import");
  if (!imports.length) {
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = "Songs you import (Playlist > Import songs) show here. MP3 only; they stay on this PC.";
    parts.push(p);
  }
  for (const [id, track] of imports) parts.push(creditCard(id, track, false));
  // (0.4.0, J's Library handoff) songs taken out of the library, each with Restore
  const removed = Object.entries(library.tracks).filter(([, t]) => t.origin === "import" && t.removed)
    .sort((a, b) => String(b[1].removedAt).localeCompare(String(a[1].removedAt)));
  if (removed.length) {
    const box = document.createElement("details");
    box.id = "removed-tracks";
    box.open = removedOpen;
    box.ontoggle = () => { removedOpen = box.open; };
    const summary = document.createElement("summary");
    summary.textContent = "Removed tracks (" + removed.length + ")";
    summary.append(" ", helpButton("removed", "About Removed tracks"));
    box.append(summary);
    const ol = document.createElement("ul");
    ol.className = "removed";
    for (const [id, track] of removed) {
      const li = document.createElement("li");
      const name = document.createElement("span");
      const info = credit(id, library, {});
      name.textContent = (info.title || track.file || "Untitled") + (info.artist ? " — " + info.artist : "");
      const back = document.createElement("button");
      back.type = "button";
      back.textContent = "Restore";
      back.setAttribute("aria-label", "Restore " + name.textContent);
      back.onclick = () => setRemoved(id, false, name.textContent);
      li.append(name, back);
      ol.append(li);
    }
    box.append(ol);
    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = "VanaSync keeps its own copy, so Restore works even if the original file was moved. Importing the same file again also brings it back, with its credits and playlist places.";
    box.append(hint);
    parts.push(box);
  }
  root.replaceChildren(...parts);
  filterLibrary();
}

let removedOpen = false;

// (0.8.0) "Play available tracks" / "Shuffle available tracks": the album in Playlist mode, from its first song. Upcoming
// and missing songs are never in it (albumView only gives the playable ones).
function playAlbum(setId, ids, shuffle) {
  if (!ids.length) return;
  checkpoint();
  if (shuffle) {
    const order = [...ids];
    for (let i = order.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [order[i], order[j]] = [order[j], order[i]];
    }
    prefs.albumOrder[setId] = order;
  } else delete prefs.albumOrder[setId];
  prefs.active = "set:" + setId;
  prefs.cursor = 0;
  prefs.position = 0;
  prefs.paused = false;
  save();
  setListen("playlist");
  renderLists();
}

// (0.4.0) take an import out of the library, or bring it back. The server keeps the record and its copy; the
// player's own file is never touched. Every reference (playlists, zone and mount choices) is kept as it was, so a
// restored song is back where it was, unless that choice was changed meanwhile.
async function setRemoved(id, removed, name) {
  checkpoint();
  const ok = await post(removed ? "/api/library/remove" : "/api/library/restore", { id });
  if (!ok) return notice(removed ? "It could not be removed." : "It could not be restored.");
  log(removed ? "Track removed from library" : "Track restored", { id });
  await refreshCatalog();
  await refreshLibrary(true);
  renderAssignments();
  syncRadio();
  apply(false);
  notice(removed ? "“" + name + "” was removed from VanaSync. Your own file was not touched."
    : "“" + name + "” is back in your library.", removed ? { label: "Undo", run: () => setRemoved(id, false, name) } : null);
}

// the per-song menu of an import: Remove from VanaSync, with a confirmation that says what it does
function trackMenu(id, card) {
  const menu = document.createElement("details");
  menu.className = "track-menu";
  const summary = document.createElement("summary");
  summary.textContent = "More";
  summary.setAttribute("aria-label", "More actions for this song");
  menu.append(summary);
  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "Remove from VanaSync…";
  remove.onclick = () => {
    const info = credit(id, library, catalog);
    const ask = document.createElement("div");
    ask.className = "confirm";
    ask.setAttribute("role", "alertdialog");
    ask.setAttribute("aria-label", "Remove from VanaSync");
    const text = document.createElement("p");
    text.textContent = "Remove “" + (info.title || "this song") + "” from VanaSync? It leaves your lists, Radio and playlists. Your original MP3 file is not deleted. You can restore it later from Removed tracks.";
    const yes = document.createElement("button");
    yes.type = "button";
    yes.className = "primary";
    yes.textContent = "Remove";
    yes.onclick = () => setRemoved(id, true, info.title || "This song");
    const no = document.createElement("button");
    no.type = "button";
    no.textContent = "Cancel";
    no.onclick = () => { ask.remove(); menu.open = false; summary.focus(); };
    ask.append(text, yes, no);
    card.append(ask);
    yes.focus();
  };
  menu.append(remove, helpButton("removeTrack", "About removing a song"));
  return menu;
}

function helpButton(key, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "help";
  button.dataset.help = key;
  button.setAttribute("aria-label", label);
  button.textContent = "?";
  return button;
}

// An imported song's credits: what its tags said, what the player corrected, and whether it is listening music
// (Radio may play it). fresh: just imported, with Keep / Remove.
function creditCard(id, track, fresh) {
  const card = document.createElement("form");
  card.className = "credit";
  card.onsubmit = event => event.preventDefault();
  const head = document.createElement("p");
  head.textContent = (catalog[id] ?? track.file ?? "") + (fresh ? " · check the credits" : "");
  card.append(head);
  card.dataset.search = [track.title, track.artist, track.album, catalog[id] ?? track.file].filter(Boolean).join(" ");
  const tagged = track.tagged ?? {};
  const fields = {};
  for (const [key, label] of [["title", "Title"], ["artist", "Artist"], ["album", "Album"], ["track", "Track number"]]) {
    const input = document.createElement("input");
    input.maxLength = 200;
    input.value = track[key] || (key === "title" ? trackTitle(catalog[id] ?? track.file ?? "") : "");
    input.placeholder = key === "artist" ? "Artist not provided" : "";
    fields[key] = input;
    const wrap = document.createElement("label");
    wrap.append(label, input);
    card.append(wrap);
  }
  if (!tagged.artist) {
    const warn = document.createElement("p");
    warn.className = "hint";
    warn.textContent = "This file has no Artist tag. Type the artist or group to credit, or leave it empty.";
    card.append(warn);
  }
  const listening = document.createElement("label");
  listening.className = "check";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.checked = track.role === "listening";
  listening.append(box, " Listening music (Radio may play it)");
  card.append(listening);
  const row = document.createElement("div");
  row.className = "row";
  const keep = document.createElement("button");
  keep.type = "button";
  keep.textContent = fresh ? "Keep" : "Save credits";
  keep.onclick = async () => {
    const edit = {};
    for (const [key, input] of Object.entries(fields)) {
      const value = input.value.trim();
      if (value && value !== (tagged[key] || "")) edit[key] = value;
    }
    const ok = await post("/api/meta", { id, edit, listening: box.checked });
    notice(ok ? "Credits saved." : "The credits could not be saved.");
    await refreshLibrary(true);
  };
  row.append(keep);
  if (!fresh) row.append(trackMenu(id, card));
  if (fresh) {
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "Remove from VanaSync";
    cancel.onclick = async () => {
      const ok = await post("/api/remove", { id });
      if (ok) for (const list of prefs.playlists) list.tracks = list.tracks.filter(t => t !== id);
      notice(ok ? "Removed. Your own file was not touched." : "It could not be removed.");
      card.remove();
      await refreshLibrary(true);
      apply(false);
    };
    row.append(cancel);
  }
  card.append(row);
  return card;
}

async function post(path, body) {
  try {
    const response = await fetch(path, { method: "POST", headers: { "X-VanaSync": "1", "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    return response.ok;
  } catch {
    return false;
  }
}

// ---------- settings ----------

function place() {
  const player = $("player");
  if (fitting()) {
    // (0.4.0) the window itself follows the player: the player sits at the top, the window moves instead
    const scale = Math.min(prefs.scale, Math.max(280, document.documentElement.clientWidth - 16) / player.offsetWidth);
    player.style.transform = "scale(" + scale + ")";
    player.style.opacity = prefs.transparency;
    return [prefs.x, prefs.y];
  }
  if (shell.themed) {
    // (0.11.0) inside the music box: the object is the window, so the player just fills it (no moving, no scaling)
    player.style.transform = "";
    player.style.opacity = prefs.transparency;
    return [0, 0];
  }
  const available = Math.max(280, document.documentElement.clientWidth - 16);
  const scale = Math.min(prefs.scale, available / player.offsetWidth);
  const centered = (document.documentElement.clientWidth - player.offsetWidth) / 2;
  const left = centered - (scale - 1) * player.offsetWidth / 2;
  const right = left + scale * player.offsetWidth;
  const horizontal = Math.max(8 - left, Math.min(available + 8 - right, prefs.x));
  const vertical = Math.max(-player.offsetTop + 8, Math.min(innerHeight - 125, prefs.y));
  player.style.transform = "translate(" + horizontal + "px," + vertical + "px) scale(" + scale + ")";
  player.style.opacity = prefs.transparency;
  return [horizontal, vertical];
}

function renderSettings() {
  for (const id of ["mode", "override", "grace", "fade", "scale", "transparency"])
    $(id).value = prefs[id];
  // (0.10.0) the Battle music menu: VanaSync Battle Themes, VanaSync Battle Themes (Alt), the game's own, none
  $("mode").value = prefs.mode === "Resonance" && prefs.battleSet && prefs.battleSet !== "main" ? "Resonance:" + prefs.battleSet : prefs.mode;
  renderBattleSetNote();
  for (const id of ["locked", "sync", "interrupt", "repeat"]) $(id).checked = prefs[id];
  $("now-playing").checked = prefs.nowPlaying;
  $("release-notice").checked = prefs.releaseNotice;
  $("now-playing-file").textContent = prefs.nowPlaying && nowPlayingFile ? "File: " + nowPlayingFile : "";
  for (const [channel, id] of Object.entries(volumeIds)) $(id).value = prefs.volume[channel];
  for (const action of Object.keys(KEYS)) $("key-" + action).value = prefs.keys[action];
  $("drag").classList.toggle("locked", prefs.locked);
  $("quick-lock").textContent = prefs.locked ? "Unlock position" : "Lock position";
  $("deck").hidden = prefs.collapsed;
  $("collapse").textContent = prefs.collapsed ? "+" : "−";
  $("collapse").setAttribute("aria-label", prefs.collapsed ? "Expand player" : "Collapse player");
  $("collapse").setAttribute("aria-expanded", String(!prefs.collapsed));
  for (const name of ["game", "playlist", "radio", "podcast"]) $("panel-" + name).hidden = prefs.listen !== name;
  $("panel-activity").hidden = !["fishing", "venture", "mount"].includes(prefs.listen);
  renderMountPick();
  if (["fishing", "venture", "mount"].includes(prefs.listen)) {
    const id = prefs.slots[prefs.listen];
    $("activity-text").textContent = ({ fishing: "Fishing music", venture: "Venture music", mount: "Mount music" })[prefs.listen]
      + (id && catalog[id] ? ": " + titleOf(id) : "") + ". It keeps playing until you choose something else.";
    const missing = $("activity-missing");
    missing.hidden = !!(id && catalog[id]);
    missing.textContent = "That tune is not in your library. Pick one in More settings > Track assignments; the game’s own music plays meanwhile.";
  }
  $("pause").textContent = prefs.paused ? "Resume" : "Pause";
  for (const id of ["previous", "pause", "next"]) $(id).disabled = !queue().length;
  renderRadio();
  renderPodcast();
  renderSaved();
  // (0.4.0) look, window and the in-game icon
  document.documentElement.dataset.theme = prefs.theme;
  shell.apply(prefs.theme, prefs.windowSizes);       // (0.11.0) the themed window only
  renderWindowShape();
  document.documentElement.dataset.open = String(!prefs.collapsed);
  for (const button of document.querySelectorAll("[data-skin]")) {
    const on = button.dataset.skin === prefs.theme;
    button.setAttribute("aria-checked", String(on));
    button.tabIndex = on || (!SKINS.includes(prefs.theme) && button.dataset.skin === "musicbox") ? 0 : -1;
  }
  $("tagline").textContent = prefs.theme === "vsr" ? "Tune in. Zone out." : "Attune yourself to the world.";
  // (0.6.0) VSR's street labels: cosmetic only; the controls keep their usual accessible names
  const street = prefs.theme === "vsr" && prefs.vsrLabels;
  for (const node of document.querySelectorAll("[data-vsr]")) {
    node.dataset.std ??= node.textContent;
    const text = street ? node.dataset.vsr : node.dataset.std;
    if (node.textContent !== text) node.textContent = text;
    if (street) node.setAttribute("aria-label", node.dataset.std); else node.removeAttribute("aria-label");
  }
  $("profile").value = prefs.profile;
  $("level").checked = prefs.level;
  $("resume").checked = prefs.resume;
  $("battle-resume").checked = prefs.battleResume;
  $("vsr-labels").checked = prefs.vsrLabels;
  $("vsr-splash").checked = prefs.vsrSplash;
  $("hud-skin").value = prefs.hud.skin;
  $("jokes").checked = prefs.jokes;
  document.documentElement.dataset.hudSkin = hudSkin(prefs);
  $("fit-window").checked = prefs.fitWindow;
  const hud = prefs.hud;
  for (const [id, key] of hudBoxes) $(id).checked = hud[key];
  $("hud-seconds").value = hud.toastSeconds;
  $("hud-seconds").disabled = $("hud-artist").disabled = $("hud-combat").disabled = !hud.toast;
  place();
  fitSoon();
  for (const row of $("playlist").children)
    row.setAttribute("aria-current", String(row.dataset.active !== "" && Number(row.dataset.active) === prefs.cursor));
}

async function refreshLibrary(force = false) {
  const before = JSON.stringify(library);
  await loadLibrary();
  if (force || JSON.stringify(library) !== before) {
    renderLists();
    renderLibrary();
    syncRadio();
    renderSettings();
  }
}

async function refreshCatalog() {
  if (polling || disposed) return;
  polling = true;
  try {
    const response = await fetch("/api/tracks");
    if (!response.ok) throw new Error("catalog unavailable");
    const next = await response.json();
    if (JSON.stringify(next) !== JSON.stringify(catalog)) {
      checkpoint();
      catalog = next;
      await refreshLibrary(true);
      renderAssignments();
      reconcile();
    }
  } catch {
    if (Object.keys(catalog).length) {
      checkpoint();
      catalog = {};
      renderAssignments();
      renderLists();
      log("Catalog connection lost");
      reconcile();
    }
  } finally {
    polling = false;
  }
}

async function importTracks(event) {
  const field = event.currentTarget;
  const files = [...field.files];
  const own = activePlaylist();
  field.disabled = true;
  let imported = 0;
  const problems = [];
  const fresh = [];
  let restored = 0;
  try {
    for (const file of files) {
      if (!/\.mp3$/i.test(file.name)) {
        problems.push(file.name + ": only MP3 files can be added");
        continue;
      }
      if (own && own.tracks.length >= 200) {
        problems.push(file.name + ": a playlist holds 200 tracks");
        continue;
      }
      try {
        const response = await fetch("/api/tracks", { method: "POST", body: file,
          headers: { "Content-Type": "application/octet-stream", "X-VanaSync": "1",
            "X-Filename": encodeURIComponent(file.name) } });
        const answer = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(answer.error === "Not an MP3 file"
          ? "this is not really an MP3 (renamed?)" : answer.error || "it was refused");
        if (answer.existed && isRemoved(library, answer.id)) restored++;   // (0.4.0) it was in Removed tracks
        catalog[answer.id] = answer.filename;
        if (own && !own.tracks.includes(answer.id)) own.tracks.push(answer.id);
        if (!answer.existed) fresh.push(answer.id);
        imported++;
      } catch (error) {
        problems.push(file.name + ": " + error.message);
      }
    }
    notice(imported + " imported" + (restored ? " (" + restored + " restored from Removed tracks)" : "")
      + (problems.length ? " · " + problems.join("; ") : ""));
    log("Import completed", { imported, rejected: problems.length });
    await refreshLibrary(true);
    renderAssignments();
    apply();
    // the credits of each new song, to check before it is kept
    const box = $("pl-import-box");
    for (const id of fresh) if (library.tracks[id]) box.append(creditCard(id, library.tracks[id], true));
  } finally {
    field.value = "";
    field.disabled = false;
  }
}

function restore() {
  checkpoint();
  save();
  emergency = true;
  enabled = true;
  music.stop();
  ambience.stop();
  log("Emergency restoration requested");
  reconcile();
}

function start() {
  checkpoint();
  enabled = true;
  emergency = false;
  notice("");
  apply(false, true);
}

function setListen(value) {
  if (!LISTEN.includes(value)) return;
  checkpoint();
  prefs.listen = value;
  if (value === "radio" && prefs.listen !== "radio" && prefs.theme === "vsr" && prefs.vsrSplash) splash();
  if (value === "radio") {
    syncRadio();
    if (radioPool(prefs, library).length) radioState.paused = false;
    promos.reset();      // (2026-12-02) a new Radio session: never a promo right away
  }
  if (value === "playlist" && queue().length) prefs.paused = false;
  if (value === "podcast" && episodes().length) prefs.podcast.paused = false;   // (0.12.0) like Playlist and Radio
  if (value === "game") game.forgetFishing();   // fresh: only what the game says from now on
  if (!enabled && liveLaunch) enabled = true;
  apply(false);
  fitSoon(true);
}

function toggleAlbum() {
  setListen(prefs.listen === "playlist" ? "game" : "playlist");
}

function toggleCollapse() {
  prefs.collapsed = !prefs.collapsed;
  apply();
  fitSoon(true);
}

// ---------- help: hover, keyboard focus and tap ----------

let helpFor = null;
function showHelp(button) {
  const pop = $("help-pop");
  pop.textContent = HELP[button.dataset.help] ?? "";
  pop.hidden = false;
  helpFor = button;
  button.setAttribute("aria-describedby", "help-pop");
  button.setAttribute("aria-expanded", "true");
  const box = button.getBoundingClientRect();
  const width = Math.min(300, innerWidth - 16);
  pop.style.maxWidth = width + "px";
  pop.style.left = Math.max(8, Math.min(box.left, innerWidth - width - 8)) + "px";
  const below = box.bottom + 6;
  pop.style.top = (below + pop.offsetHeight > innerHeight ? Math.max(8, box.top - pop.offsetHeight - 6) : below) + "px";
}
function hideHelp() {
  if (!helpFor) return;
  helpFor.removeAttribute("aria-describedby");
  helpFor.setAttribute("aria-expanded", "false");
  helpFor = null;
  $("help-pop").hidden = true;
}
document.addEventListener("click", event => {
  const button = event.target.closest?.(".help");
  if (button) {
    event.preventDefault();
    event.stopPropagation();
    if (helpFor === button) hideHelp();
    else showHelp(button);
    return;
  }
  hideHelp();
  $("quick").hidden = true;
}, true);
document.addEventListener("focusin", event => {
  if (event.target.classList?.contains("help")) showHelp(event.target);
  else hideHelp();
});
document.addEventListener("mouseover", event => {
  const button = event.target.closest?.(".help");
  if (button && helpFor !== button) showHelp(button);
});
document.addEventListener("mouseout", event => {
  const button = event.target.closest?.(".help");
  if (button && helpFor === button && document.activeElement !== button
      && !button.contains(event.relatedTarget)) hideHelp();
});

// ---------- Mount Music (2026-11-29, J's Mount Music handoff) ----------
// One selector: the recommended theme (the bundled default), any other track in the library, or the game's own
// mount music (an empty Mount Music slot). The choice is kept in this PC's settings like every other assignment.
function renderMountPick() {
  const field = $("mount-pick");
  if (!field) return;
  const recommended = defaults.mount && catalog[defaults.mount] ? defaults.mount : "";
  const entries = [];
  if (recommended) entries.push(option(titleOf(recommended) + " (recommended)", "default"));
  entries.push(option("The game's own mount music", "native"));
  for (const entry of trackOptions()) if (entry.value !== recommended) entries.push(entry);
  const current = prefs.slots.mount;
  if (current && !catalog[current]) entries.push(option(keptChoice(current), current));
  field.replaceChildren(...entries);
  field.value = !current ? "native" : current === recommended ? "default" : current;
}

// ---------- (0.4.0, J's Library handoff) the window follows the player ----------
// The player window (an app window the launcher opens) is resized to what the player shows: sections opening and
// closing, collapse, scale, the look. The size is measured from the rendered player, kept inside the screen's usable
// area, and only changed when it really differs, so there is no loop and no jitter. A window you size yourself keeps
// your size until the next section change. In a normal browser tab a page may not resize its window: the page
// scrolls instead, and More settings says so.
const fit = { supported: null, at: -1e9, ours: null, userSized: false, frame: 0 };

function fitting() {
  if (shell.themed) return false;      // (0.11.0) the themed window has its own size per look
  return prefs.fitWindow && fit.supported !== false;
}

function fitSoon(contentChanged = false) {
  if (contentChanged) fit.userSized = false;
  if (fit.frame) return;
  fit.frame = requestAnimationFrame(() => {
    fit.frame = 0;
    fitWindow();
  });
}

function fitWindow() {
  if (!fitting() || fit.userSized || document.hidden) return;
  const player = $("player").getBoundingClientRect();
  const pad = parseFloat(getComputedStyle(document.body).paddingTop) || 0;
  // the width stays what it is (the player is laid out for it); the height follows what is open
  const chromeH = Math.max(0, outerHeight - innerHeight);
  const wantW = outerWidth;
  const wantH = Math.ceil(player.height + 2 * pad + chromeH);
  const maxW = Math.max(320, (screen.availWidth || wantW) - Math.max(0, screenX - (screen.availLeft || 0)));
  const maxH = Math.max(240, (screen.availHeight || wantH) - Math.max(0, screenY - (screen.availTop || 0)));
  const width = Math.max(320, Math.min(wantW, maxW));
  const height = Math.max(200, Math.min(wantH, maxH));
  document.body.classList.toggle("scrolls", wantH > maxH);
  if (Math.abs(outerWidth - width) <= 2 && Math.abs(outerHeight - height) <= 2) return;
  const before = [outerWidth, outerHeight];
  try {
    fit.at = performance.now();
    fit.ours = [width, height];
    window.resizeTo(width, height);
  } catch {
    fit.supported = false;
  }
  // a plain browser tab ignores resizeTo: then the page scrolls and the setting says why
  setTimeout(() => {
    if (fit.supported !== null) return;
    fit.supported = outerWidth !== before[0] || outerHeight !== before[1] || (outerWidth === width && outerHeight === height);
    if (!fit.supported) {
      log("Window resizing not available here");
      renderSettings();
    }
    renderFitNote();
  }, 400);
}

function renderFitNote() {
  const note = $("fit-note");
  note.hidden = fit.supported !== false || !prefs.fitWindow;
  note.textContent = "This window cannot be resized by the player here (a normal browser tab). The player scrolls instead; the launcher's VanaSync window follows the player.";
}

window.addEventListener("resize", () => {
  // a resize we did not ask for is the player's own: keep it until the next section change
  if (performance.now() - fit.at > 700) fit.userSized = true;
});
new ResizeObserver(() => fitSoon()).observe($("player"));
document.addEventListener("toggle", event => {
  if (event.target.closest?.("#player")) fitSoon(true);
}, true);

// ---------- (0.4.0, In-Game Integration phase I) the in-game icon ----------
// The player is the only authority: it tells the host what plays (mode, track, paused, context) and the host passes
// it to the add-on with each reply. The icon's requests come back the other way and are checked here like any click.
const hudBoxes = [["hud-show", "show"], ["hud-badge", "badge"], ["hud-glow", "glow"], ["hud-cutscene", "hideInCutscene"],
  ["hud-lock", "strictLock"], ["hud-toast", "toast"], ["hud-artist", "artist"], ["hud-combat", "quietInCombat"],
  ["hud-recover", "autoRecover"]];
let hudSent = "";
let hudSentAt = 0;
let hudTrack = 0;
let hudLastKey = "";

function hudMode() {
  if (prefs.listen === "game") return "sync";
  if (prefs.listen === "playlist" || prefs.listen === "radio") return prefs.listen;
  return "manual";   // Fishing, Venture or Mount music chosen by hand
}

function hudContext() {
  if (!live || prefs.listen !== "game") return "";
  const g = game.game;
  if (g.engaged || plan().phase === "grace") return "battle";
  if (g.fishing) return "fishing";
  if (g.mount) return "mount";
  if (g.venture) return "venture";
  if (g.mog) return "mog";
  return "";
}

function hudSource(id) {
  const track = library.tracks[id];
  if (!track) return "";
  if (track.origin === "import") return "My imports";
  const set = library.sets.find(entry => entry.id === track.set);
  return set ? set.name : "";
}

// (0.7.0) what really plays, from the track that plays (never from the last game event): an unbroken playlist stays
// "Playlist" while you ride or fight
function hudPlay() {
  if (!selected || !playingCredit() || isPaused()) return "";
  const channel = selected.channel;
  if (channel === "album") return prefs.listen === "radio" ? "Radio" : "Playlist";
  if (channel === "radio") return "Radio";
  if (channel === "battle") return "Battle";
  if (channel === "activity")
    return selected.key.endsWith("fishing") ? "Fishing" : selected.key.endsWith("mount") ? "Mount" : "Venture";
  return "Zone";
}

async function reportHud() {
  if (lease.mine !== true) return;            // (0.7.0) only the window that plays speaks for the in-game icon
  const playing = playingCredit();
  const own = { playlist: "album", radio: "radio", podcast: "podcast" }[prefs.listen];
  const paused = !playing && isPaused() && lastPlayed?.channel === own && catalog[lastPlayed.id]
    ? credit(lastPlayed.id, library, catalog) : null;
  const shown = playing || paused;
  const key = playing ? selected.key + ":" + selected.id : "";
  if (key && key !== hudLastKey) hudTrack++;
  hudLastKey = key || hudLastKey;
  const channel = prefs.listen === "playlist" ? "album" : prefs.listen === "radio" ? "album"
    : selected?.channel === "battle" ? "battle" : "exploration";
  const report = { mode: hudMode(), label: listenNames[prefs.listen], paused: !!paused || isPaused(),
    playing: !!playing, started: enabled && !emergency, title: shown?.title ?? "", artist: shown?.artist ?? "",
    source: playing ? hudSource(selected.id) : paused ? hudSource(lastPlayed.id) : "",
    context: hudContext(), combat: !!game.game.engaged, track: hudTrack,
    volume: Math.round((prefs.volume[channel] ?? 0) * 100), settings: prefs.hud,
    // (0.6.0) the icon's look, the sound profile (shown in its hover text) and NOX's remarks
    skin: hudSkin(prefs), profile: prefs.profile === "forever" ? "" : PROFILE_NAMES[prefs.profile] ?? "",
    jokes: prefs.jokes, play: hudPlay(), page: pageId };
  const text = JSON.stringify(report);
  const now = performance.now();
  if (text === hudSent && now - hudSentAt < 1000) return;
  hudSent = text;
  hudSentAt = now;
  try {
    await fetch("/api/hud", { method: "POST", headers: { "X-VanaSync": "1", "Content-Type": "application/json" },
      body: text });
  } catch {
    hudSent = "";
  }
}

// the icon's quick controls: the same actions as the buttons here, nothing the player could not do itself
function hudCommand(name) {
  log("In-game icon", { request: name });
  if (name === "start") return (!enabled || emergency) && start();
  if (name.startsWith("listen:")) return setListen(name.slice(7));
  if (name.startsWith("vol:")) {
    const level = Math.max(0, Math.min(100, Number(name.slice(4)))) / 100;
    const channel = ["playlist", "radio", "podcast"].includes(prefs.listen) ? "album"
      : selected?.channel === "battle" ? "battle" : "exploration";
    prefs.volume[channel] = level;
    return apply();
  }
  if (!enabled || emergency) {
    if (name === "playpause") start();
    return;
  }
  if (prefs.listen === "playlist") {
    if (name === "playpause") $("pause").click();
    else if (name === "next") $("next").click();
    else if (name === "prev") $("previous").click();
  } else if (prefs.listen === "radio") {
    if (name === "playpause") $("radio-pause").click();
    else if (name === "next") $("radio-next").click();
  } else if (prefs.listen === "podcast") {
    if (name === "playpause") $("podcast-pause").click();
    else if (name === "next") $("podcast-next").click();
    else if (name === "prev") $("podcast-previous").click();
  }
  // Game Sync and the activity music follow the game: Play/Pause and Next are not offered there
}

function renderHudState() {
  $("hud-state").textContent = !live ? "" : (game.game.addon || "") >= "0.4.0" ? "Connected" : "Needs add-on 0.4.0";
}

// ---------- (0.6.0) the look follows the player's state ----------
// The mode colours the logo's gem, the accents and the progress line; paused and not started dim it, no game
// connection turns it crimson. A status is never shown by colour alone: the badge says it in words too.
let lookKey = "";
function lookState() {
  if (!enabled || emergency) return "inactive";
  if (liveLaunch && !live) return "disconnected";
  return isPaused() ? "paused" : "playing";
}
function renderLook(phase, playing) {
  const mode = hudMode();
  const status = lookState();
  const palette = prefs.theme === "vsr" ? VSR_COLOURS : MODE_COLOURS;
  const fight = phase === "combat" && live;
  const key = [prefs.theme, prefs.listen, mode, status, playing, fight].join("|");
  if (key === lookKey) return;                 // nothing changed: no restyle
  lookKey = key;
  const root = document.documentElement;
  root.dataset.mode = mode;
  root.dataset.status = status;
  root.dataset.fight = String(fight);
  root.style.setProperty("--mode", status === "playing" ? palette[mode] : palette[status]);
  root.style.setProperty("--mode-live", palette[mode]);
  const words = { paused: "Paused", inactive: "Not started", disconnected: "Not connected" }[status];
  const marks = { paused: "\u23F8 ", inactive: "\u25CB ", disconnected: "\u26A0 " }[status] ?? "";
  $("listen-badge").textContent = marks + listenNames[prefs.listen] + (words ? " · " + words : "");
}
function renderProgress() {
  const bar = $("progress");
  const shown = selected && ["album", "radio", "podcast"].includes(selected.channel)
    && music.duration(selected.key);
  bar.hidden = !shown;
  // (0.12.0) an episode can be moved through: click the line, or focus it and use the arrow keys
  const seek = !!shown && selected.channel === "podcast";
  bar.classList.toggle("seek", seek);
  if (seek) {
    bar.tabIndex = 0;
    bar.setAttribute("role", "slider");
    bar.setAttribute("aria-label", "Place in the episode");
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", String(Math.round(music.duration(selected.key))));
    bar.setAttribute("aria-valuenow", String(Math.round(music.position(selected.key) ?? 0)));
    bar.setAttribute("aria-valuetext", clock(music.position(selected.key) ?? 0) + " of " + clock(music.duration(selected.key)));
  } else for (const name of ["tabindex", "role", "aria-label", "aria-valuemin", "aria-valuemax", "aria-valuenow",
    "aria-valuetext"]) bar.removeAttribute(name);
  if (shown) $("progress-bar").style.width = Math.min(100, 100 * (music.position(selected.key) ?? 0)
    / music.duration(selected.key)).toFixed(2) + "%";
}
let splashTimer;
function splash() {
  const box = $("splash");
  box.hidden = false;
  clearTimeout(splashTimer);
  splashTimer = setTimeout(() => { box.hidden = true; }, 900);
}

// ---------- wiring ----------

// (0.6.0) the look: one click on a square in the title bar; the arrow keys move between them. Nothing about playback
// changes (the plan is the same, so nothing restarts).
function setSkin(skin) {
  if (!SKINS.includes(skin) || skin === prefs.theme) return;
  prefs.theme = skin;
  log("Look changed", { look: skin });
  apply();
  reportHud();
  fitSoon(true);
}
for (const button of document.querySelectorAll("[data-skin]")) {
  button.onclick = () => setSkin(button.dataset.skin);
  button.onkeydown = event => {
    const order = [...document.querySelectorAll("[data-skin]")];
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = order[(order.indexOf(button) + step + order.length) % order.length];
    setSkin(next.dataset.skin);
    next.focus();
  };
  button.onpointerdown = event => event.stopPropagation();   // a click on a square never drags the window
}
$("profile").onchange = () => {
  checkpoint();
  prefs = settings({ ...prefs, profile: $("profile").value });
  log("Sound profile", { profile: prefs.profile });
  apply(false);
  reportHud();
};
$("level").onchange = () => {
  prefs.level = $("level").checked;
  apply();
  applyTrim();
};
$("battle-resume").onchange = () => {
  prefs.battleResume = $("battle-resume").checked;
  // switched off: the places are let go, so switching it on again starts every theme fresh
  if (!prefs.battleResume) battleMemo.clear();
  log("Resume battle music", { on: prefs.battleResume });
  apply();
};
$("resume").onchange = () => {
  prefs.resume = $("resume").checked;
  if (!prefs.resume) zoneMemo = null;
  apply();
};
$("sound-reset").onclick = () => {
  checkpoint();
  prefs = settings({ ...prefs, profile: "forever", fade: 0.8, level: false, resume: true });
  leveller.reset();
  zoneMemo = null;
  apply(false);
  applyTrim();
  notice("Sound settings are back to how they started: Forever, a 0.8 second crossfade, loudness as recorded.");
};
for (const [id, key] of [["vsr-labels", "vsrLabels"], ["vsr-splash", "vsrSplash"], ["jokes", "jokes"]]) {
  $(id).onchange = () => {
    prefs[key] = $(id).checked;
    apply();
    reportHud();
  };
}
$("hud-skin").onchange = () => {
  prefs.hud = hudSettings({ ...prefs.hud, skin: $("hud-skin").value });
  apply();
  reportHud();
};
$("library-search").oninput = event => {   // (0.5.0) search the library's titles
  librarySearch = event.currentTarget.value;
  filterLibrary();
};
$("fit-window").onchange = () => {
  prefs.fitWindow = $("fit-window").checked;
  if (prefs.fitWindow) prefs.x = prefs.y = 0;
  apply();
  renderFitNote();
  fitSoon(true);
};
for (const [id, key] of hudBoxes) {
  $(id).onchange = () => {
    prefs.hud = hudSettings({ ...prefs.hud, [key]: $(id).checked });
    apply();
    reportHud();
  };
}
$("hud-seconds").onchange = () => {
  prefs.hud = hudSettings({ ...prefs.hud, toastSeconds: $("hud-seconds").valueAsNumber });
  apply();
  reportHud();
};
$("hud-reset").onclick = () => {
  prefs.hud = hudSettings({ ...prefs.hud, reset: prefs.hud.reset + 1 });
  apply();
  reportHud();
  notice("The in-game icon goes back to its first place and size.");
};

$("mount-pick").onchange = () => {
  const value = $("mount-pick").value;
  prefs.slots.mount = value === "default" ? (defaults.mount || "") : value === "native" ? "" : value;
  apply();
  renderAssignments();
};
$("reason-text").onclick = () => {
  const go = $("reason").dataset.go;
  if (go === "mount") {
    if (prefs.listen !== "game" && prefs.listen !== "mount") return;
    $("mount-pick").focus();
  } else if (go) {
    setListen(go === "game" ? prefs.listen : go);
  }
};

for (const slot of SLOTS) {
  const field = document.createElement("select");
  field.id = "slot-" + slot;
  const label = document.createElement("label");
  label.append(slotLabels[slot], field);
  $("slots").append(label);
  field.onchange = () => {
    prefs.slots[slot] = field.value;
    apply();
    renderLibrary();
  };
}

const shortcutValues = ["", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9",
  ..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"];
for (const action of Object.keys(KEYS)) {
  const field = $("key-" + action);
  field.replaceChildren(...shortcutValues.map(key => option(key || "Disabled", key)));
  field.onchange = () => {
    if (field.value && Object.entries(prefs.keys).some(([other, key]) => other !== action && key === field.value)) {
      notice("That shortcut is already assigned.");
      renderSettings();
      return;
    }
    prefs.keys[action] = field.value;
    apply();
  };
}

// (0.10.0, J's Alternate Battle Theme Selection handoff) "Resonance:alt" is VanaSync Battle Themes (Alt): battle music
// stays "Resonance" and the set is kept on its own, so every other check of the battle music is unchanged
$("mode").addEventListener("change", () => {
  checkpoint();
  const [mode, set] = $("mode").value.split(":");
  prefs = settings({ ...prefs, mode, ...(mode === "Resonance" ? { battleSet: set || "main" } : {}) });
  apply(false);
});
// a size the Alt set has no theme for is named under the menu (that size plays its own theme instead)
function renderBattleSetNote() {
  const note = $("battle-set-note");
  if (!note) return;
  const gaps = prefs.mode === "Resonance" ? altBattleGaps(library, prefs.battleSet || "main") : [];
  note.hidden = !gaps.length;
  note.textContent = gaps.length ? "No theme in this set for " + gaps.map(k => k[0].toUpperCase() + k.slice(1)).join(", ")
    + " on this install: that plays its own battle theme." : "";
}

for (const id of ["override", "grace", "fade", "locked", "sync", "interrupt", "repeat",
    "scale", "transparency"]) {
  const field = $(id);
  field.addEventListener(field.type === "range" ? "input" : "change", () => {
    checkpoint();
    const value = field.type === "checkbox" ? field.checked
      : ["range", "number"].includes(field.type) ? field.valueAsNumber : field.value;
    prefs = settings({ ...prefs, [id]: value });
    apply(false);
  });
}
$("radio-interrupt").onchange = () => {
  checkpoint();
  prefs.radioInterrupt = $("radio-interrupt").checked;
  apply(false);
};
$("release-notice").onchange = () => {
  prefs.releaseNotice = $("release-notice").checked;
  save();
  if (prefs.releaseNotice) releaseNoticeSoon();
};
$("now-playing").onchange = async () => {
  prefs.nowPlaying = $("now-playing").checked;
  lastNowPlaying = null;
  if (!prefs.nowPlaying) {
    // switched off: the file is emptied once, so a stream does not keep showing an old song
    await fetch("/api/nowplaying", { method: "POST", headers: { "X-VanaSync": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: true, text: "" }) }).catch(() => {});
  }
  apply();
};
for (const [channel, id] of Object.entries(volumeIds)) {
  $(id).oninput = () => {
    prefs.volume[channel] = $(id).valueAsNumber;
    apply();
  };
}
for (const id of gameFields) {
  $(id).onchange = () => {
    checkpoint();
    const members = Math.max(1, Math.min(18, Math.floor($("members").valueAsNumber || 1)));
    const zone = Math.max(1, Math.min(9999, Math.floor($("zone").valueAsNumber || 1)));
    $("members").value = members;
    $("zone").value = zone;
    game.update({ engaged: $("engaged").checked, alliance: $("alliance").checked,
      cutscene: $("cutscene").checked, members, zone, fishing: $("fishing").checked,
      venture: $("venture").checked, mog: $("mog").checked, mount: $("mount").checked, addon: VERSION }, performance.now());
    log("Simulator state changed", { ...game.game });
    save();
    reconcile();
  };
}
for (const button of document.querySelectorAll("[data-listen]")) {
  button.onclick = () => setListen(button.dataset.listen);
  button.onkeydown = event => {
    const order = [...document.querySelectorAll("[data-listen]")];
    const at = order.indexOf(button);
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = order[(at + step + order.length) % order.length];
    setListen(next.dataset.listen);
    next.focus();
  };
}
$("back-to-game").onclick = () => setListen("game");
$("album-import").onchange = event => importTracks(event);
$("enable").onclick = start;
$("restore").onclick = restore;
$("collapse").onclick = toggleCollapse;
$("active-list").onchange = () => chooseList($("active-list").value);
$("pl-new").onclick = newPlaylist;
$("pl-delete").onclick = deletePlaylist;
$("pl-name").oninput = () => {
  const own = activePlaylist();
  if (!own) return;
  own.name = $("pl-name").value.replace(/[\u0000-\u001f\u007f]/g, "").slice(0, 80) || "Playlist";
  save();
  for (const opt of $("active-list").options) if (opt.value === "pl:" + own.id) opt.textContent = own.name;
};
$("pl-add-button").onclick = () => {
  const own = activePlaylist();
  const id = $("pl-pick").value;
  if (!own || !id) return;
  if (own.tracks.length >= 200) return notice("A playlist holds 200 tracks.");
  own.tracks.push(id);
  renderPlaylist();
  apply();
};
$("pause").onclick = () => {
  checkpoint();
  prefs.paused = !prefs.paused;
  if (!prefs.paused && prefs.listen !== "playlist") prefs.listen = "playlist";
  apply(false);
};
for (const [id, step] of [["previous", -1], ["next", 1]]) {
  $(id).onclick = () => {
    nextAlbum(prefs, step, false, queue());
    apply(false, queue().length === 1);
  };
}
// ---------- (0.12.0, J's Podcasts handoff) Podcasts: Play / Pause, Previous, Next, and moving through an episode ----------
$("podcast-pause").onclick = () => {
  checkpoint();
  if (!episodes().length) return notice("No podcast episodes are on this PC yet.");
  prefs.podcast.paused = !prefs.podcast.paused;
  apply(false);
};
for (const [id, step] of [["podcast-previous", -1], ["podcast-next", 1]]) {
  $(id).onclick = () => {
    const count = episodes().length;
    if (!count) return;
    const next = Math.min(prefs.podcast.cursor, count - 1) + step;
    if (next >= count) return;                 // Next on the last episode: nothing (it never wraps around)
    // Previous on the first episode starts it again
    prefs.podcast = { ...prefs.podcast, cursor: Math.max(0, next), position: 0, paused: false };
    apply(false, true);
  };
}
function seekEpisode(seconds) {
  if (selected?.channel !== "podcast" || !music.live) return;
  const length = music.duration(selected.key);
  if (!length) return;
  try {
    music.live.audio.currentTime = Math.max(0, Math.min(length - 0.25, seconds));
  } catch (error) {
    return log("Could not move through the episode", { error: String(error?.message || error) });
  }
  checkpoint();
  save();
  renderProgress();
}
$("progress").onclick = event => {
  if (selected?.channel !== "podcast") return;
  const box = $("progress").getBoundingClientRect();
  const length = music.duration(selected.key);
  if (length && box.width) seekEpisode(length * Math.max(0, Math.min(1, (event.clientX - box.left) / box.width)));
};
$("progress").onkeydown = event => {
  if (selected?.channel !== "podcast") return;
  const step = { ArrowRight: 10, ArrowUp: 10, ArrowLeft: -10, ArrowDown: -10, PageUp: 60, PageDown: -60 }[event.key];
  if (!step && event.key !== "Home") return;
  event.preventDefault();
  seekEpisode(event.key === "Home" ? 0 : (music.position(selected.key) ?? 0) + step);
};

$("radio-pause").onclick = () => {
  checkpoint();
  syncRadio();
  if (!radioPool(prefs, library).length) return notice("Choose at least one album for Radio first.");
  radioState.paused = !radioState.paused;
  apply(false);
};
$("radio-next").onclick = () => {
  const pool = radioPool(prefs, library);
  if (!pool.length) return;
  if (radioState.promo) {
    // (2026-12-02) Next during a promo skips the promo (it counts as played): the song that was next plays
    dropPromo("skipped");
    return apply(false);
  }
  radio.next(pool);
  radioState.position = 0;
  apply(false, pool.length === 1);
};

// (2026-12-02, J's Radio Commercials handoff) station promos: on/off and how often
$("radio-promos").onchange = () => {
  prefs.promos = $("radio-promos").checked;
  promos.reset();                 // back on: a fresh interval, never a promo at once; off: one that plays stops
  if (!prefs.promos) dropPromo("switched off");
  apply(false);
};
for (const [id, key, low, high] of [["promo-songs", "promoSongs", 3, 20], ["promo-minutes", "promoMinutes", 5, 60]]) {
  $(id).onchange = () => {
    const value = Math.round($(id).valueAsNumber);
    if (Number.isFinite(value)) prefs[key] = Math.max(low, Math.min(high, value));
    apply(false);
  };
}

$("drag").onpointerdown = event => {
  if (shell.themed) return;                          // (0.11.0) the themed window is moved by its lid and header
  if (prefs.locked || event.button !== 0 || event.target.closest("button")) return;
  if (fitting()) {
    // (0.4.0) the window follows the player, so dragging the header moves the window itself
    drag = { pointer: event.pointerId, window: true, x: event.screenX, y: event.screenY };
    $("drag").setPointerCapture(event.pointerId);
    return;
  }
  const [x, y] = place();
  drag = { pointer: event.pointerId, x: event.clientX - x, y: event.clientY - y };
  $("drag").setPointerCapture(event.pointerId);
};
$("drag").onpointermove = event => {
  if (drag?.pointer !== event.pointerId) return;
  if (drag.window) {
    const dx = event.screenX - drag.x;
    const dy = event.screenY - drag.y;
    drag.x = event.screenX;
    drag.y = event.screenY;
    try { window.moveBy(dx, dy); } catch { /* a normal tab cannot move its window */ }
    return;
  }
  prefs.x = event.clientX - drag.x;
  prefs.y = event.clientY - drag.y;
  place();
};
function finishDrag(event) {
  if (drag?.pointer !== event.pointerId) return;
  if (drag.window) {
    drag = null;
    fitSoon();
    return;
  }
  drag = null;
  [prefs.x, prefs.y] = place();
  save();
}
$("drag").onpointerup = finishDrag;
$("drag").onpointercancel = finishDrag;
$("drag").onlostpointercapture = finishDrag;
$("reset-position").onclick = () => {
  if (shell.themed) {
    // (0.11.0) the look's usual size, in the middle of the screen; its remembered size is forgotten
    delete prefs.windowSizes[prefs.theme];
    save();
    shell.reset(prefs.theme);
    return;
  }
  prefs.x = prefs.y = 0;
  apply();
};
$("player").oncontextmenu = event => {
  if (event.target.closest("input, select")) return;
  event.preventDefault();
  $("quick").hidden = false;
  $("quick").style.left = Math.max(0, Math.min(event.clientX, innerWidth - $("quick").offsetWidth)) + "px";
  $("quick").style.top = Math.max(0, Math.min(event.clientY, innerHeight - $("quick").offsetHeight)) + "px";
  $("quick-lock").focus();
};
$("quick-lock").onclick = () => {
  prefs.locked = !prefs.locked;
  apply();
};
$("quick-settings").onclick = () => {
  prefs.collapsed = false;
  apply();
  $("settings-section").open = true;
  $("settings-section").querySelector("summary").focus();
};
$("quick-restore").onclick = restore;
document.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    $("quick").hidden = true;
    hideHelp();
  }
  if (event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey
      || event.target.closest("input, select, textarea, [contenteditable]")) return;
  const key = event.key.toUpperCase();
  const actions = { collapse: toggleCollapse, album: toggleAlbum, emergency: restore };
  for (const [action, value] of Object.entries(prefs.keys)) {
    if (key === value) {
      event.preventDefault();
      actions[action]();
      return;
    }
  }
});
$("report").onclick = () => {
  const data = JSON.stringify({ version: VERSION, source: live ? "live" : "simulator", events: journal }, null, 2);
  const download = document.createElement("a");
  const url = URL.createObjectURL(new Blob([data], { type: "application/json" }));
  download.href = url;
  download.download = "VanaSync-diagnostics.json";
  download.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
window.addEventListener("resize", place);
const catalogTimer = setInterval(refreshCatalog, 1500);
const gameTimer = setInterval(pollGame, 250);
const leaseTimer = setInterval(claim, 1000);   // (0.7.0)
$("play-here").onclick = () => claim(true);
const positionTimer = setInterval(() => {
  // (2026-12-02) the promos' clock: only Radio music really heard (not paused, not a promo, not another mode)
  const tick = performance.now();
  if (promoTick !== null && lease.mine === true && enabled && !emergency && !pending && prefs.listen === "radio"
      && !radioState.paused && !radioState.promo && selected?.key?.startsWith("radio/") && playingCredit())
    promos.listen(Math.min(2, (tick - promoTick) / 1000));
  promoTick = tick;
  const earlier = prefs.position;
  checkpoint();
  if (prefs.position !== earlier) save();
  renderStatus();
}, 1000);
window.addEventListener("pagehide", () => {
  checkpoint();
  save();
  disposed = true;
  // (0.7.0) goodbye: this window lets go of the music, and the launcher knows it was closed on purpose (a crash never
  // says this, so the launcher only opens the window again after a crash)
  try {
    fetch("/api/bye", { method: "POST", keepalive: true, headers: { "X-VanaSync": "1",
      "Content-Type": "application/json" }, body: JSON.stringify({ page: pageId, reason: "close" }) });
  } catch {
    // nothing to tell
  }
  clearInterval(leaseTimer);
  clearTimeout(leaseWait);
  clearInterval(catalogTimer);
  clearInterval(positionTimer);
  clearInterval(gameTimer);
  clearTimeout(graceTimer);
  music.stop(false);
  ambience.stop(false);
});
window.addEventListener("pageshow", event => {
  if (event.persisted) location.reload();
});

if (liveLaunch) enabled = true; // launched by XI Forever Offline with autoplay allowed
syncRadio();
renderLists();
renderLibrary();
renderSettings();
renderAssignments();
refreshCatalog();
claim();
pollGame();
reconcile();

// ---------- (0.11.0, JØ's Theme-Shaped Window handoff) Window: Standard / Themed ----------
var windowInfo;       // var: apply() renders this before the line runs
function renderWindowShape() {
  const box = $("window-shape");
  if (!box) return;
  const current = shell.themed ? "themed" : "standard";
  $("reset-position").textContent = shell.themed ? "Reset size and position" : "Reset position";
  for (const button of box.querySelectorAll("[data-shape]")) {
    const on = button.dataset.shape === current;
    button.setAttribute("aria-checked", String(on));
    button.tabIndex = on ? 0 : -1;
    button.disabled = button.dataset.shape === "themed" && !windowInfo?.themedAvailable && !shell.themed;
  }
  $("window-shape-note").textContent = shell.themed
    ? "The player is a desktop object: drag it by its lid, resize it with the corner grip (or the arrow keys on it)."
    : windowInfo?.themedAvailable ? "Themed opens the player shaped like its look (the Music Box first)."
      : "Themed needs the XI: Forever Offline launcher on Windows with Microsoft Edge WebView2.";
}
async function switchWindow(shape) {
  if ((shape === "themed") === shell.themed) return;
  save();
  clearTimeout(shareTimer);
  const savedAt = Date.now();
  try { localStorage.setItem(storageKey + ".savedAt", String(savedAt)); } catch { /* storage blocked */ }
  await post("/api/prefs", { savedAt, prefs });
  if (await post("/api/window", { shape, reopen: true }))
    notice(shape === "themed" ? "Opening the themed window…" : "Opening the standard window…");
  else
    notice("The window could not be switched (the player's host did not answer).");
}
shell.onStandard = () => switchWindow("standard");
shell.onSized = (look, size) => {
  prefs.windowSizes = { ...prefs.windowSizes, [look]: size };
  save();
};
for (const button of document.querySelectorAll("#window-shape [data-shape]")) {
  button.onclick = () => switchWindow(button.dataset.shape);
  button.onkeydown = event => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const order = [...document.querySelectorAll("#window-shape [data-shape]")].filter(b => !b.disabled);
    const next = order[(order.indexOf(button) + step + order.length) % order.length];
    next?.focus();
  };
}
fetch("/api/window").then(r => r.ok ? r.json() : null).then(info => {
  if (info) windowInfo = info;
  renderWindowShape();
}).catch(() => renderWindowShape());
if (shell.themed) {
  for (const id of ["drag"]) $(id).classList.add("pywebview-drag-region");
  shell.ready.then(() => shell.apply(prefs.theme, prefs.windowSizes));
}
