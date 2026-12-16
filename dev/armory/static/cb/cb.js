// Crystal Boy for the XIFO app (2026-12-14). Plays the Recollections a character owns, with its in-game save shared
// with the PC through the armory (crystalboy_hub.py). Emulator: binjgb by Ben Smith (MIT, binjgb.js / binjgb.wasm);
// the audio and frame stepping follow its simple.js.
'use strict';

const API = '/armory/api/cb';
const TICKS_PER_SEC = 4194304;
const AUDIO_FRAMES = 4096;
const IDLE_SEC = 120;           // play time counts only with a button pressed in the last two minutes (as on the PC)
const UPLOAD_EVERY_MS = 60000;  // play time is sent at least this often while playing
const $ = (s) => document.querySelector(s);

const hash = new URLSearchParams(location.hash.slice(1));
const KEY = hash.get('k') || sessionStorage.getItem('cbkey') || '';
if (hash.get('k')) sessionStorage.setItem('cbkey', hash.get('k'));
let wantChar = hash.get('c') || localStorage.getItem('cb:char') || '';

let info = null;          // GET /armory/api/cb
let char = '';            // the character playing
let game = null;          // { item, title, file, name, ram, hours }
let emu = null;
let muted = localStorage.getItem('cb:muted') === '1';

function msg(text) { $('#msg').textContent = text || ''; }

async function api(path, body) {
  const opts = { headers: { 'X-Armory-Phone': KEY } };
  if (body !== undefined) {
    opts.method = 'POST';
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
    opts.keepalive = JSON.stringify(body).length < 60000;
  }
  const r = await fetch(path, opts);
  const j = await r.json().catch(() => ({ error: 'The server did not answer.' }));
  if (!r.ok && !j.error) j.error = 'The server said ' + r.status;
  return j;
}

function b64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
function unb64(text) {
  const s = atob(text), out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}
function hm(sec) { sec = Math.floor(sec || 0); return Math.floor(sec / 3600) + 'h ' + String(Math.floor(sec % 3600 / 60)).padStart(2, '0') + 'm'; }
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

// ---------------------------------------------------------------- the cartridge list
async function showPick() {
  stopGame();
  $('#boy').style.display = 'none';
  $('#bar').style.display = 'none';
  const pick = $('#pick');
  pick.style.display = 'block';
  if (!KEY) {
    pick.innerHTML = '<div class="panel"><h2>Crystal Boy</h2>Open the Crystal Boy from the XIFO app (Play, Crystal Boy) after pairing it with your launcher.</div>';
    return;
  }
  pick.innerHTML = '<div class="panel dim">Looking for your Crystal Boy...</div>';
  info = await api(API).catch(() => ({ error: 'No connection to xiforever.com.' }));
  if (info.error) { pick.innerHTML = '<div class="panel">' + esc(info.error) + '</div>'; return; }
  const names = Object.keys(info.chars || {}).sort();
  if (!names.length) {
    pick.innerHTML = '<div class="panel"><h2>Crystal Boy</h2>Press PLAY in the launcher on your PC once: it sends your characters\' Crystal Boys and saves here.</div>';
    return;
  }
  if (!names.includes(wantChar)) wantChar = names[0];
  char = wantChar;
  localStorage.setItem('cb:char', char);
  const c = info.chars[char];
  let html = '<div class="panel"><h2>Crystal Boy</h2>';
  if (names.length > 1) {
    html += '<div class="chips">' + names.map((n) => '<span class="chip' + (n === char ? ' on' : '') + '" data-c="' + esc(n) + '">' + esc(n) + '</span>').join('') + '</div>';
  }
  html += '</div>';
  if (!c.boy) {
    html += '<div class="panel">' + esc(char) + ' has no Crystal Boy yet. Bluffnix in Lower Jeuno mends one (the first Gobbiebag quest).</div>';
  } else {
    const carts = (c.carts || []).map((i) => info.games[String(i)]).filter(Boolean);
    html += '<div class="panel"><h2>Recollections</h2>';
    if (!carts.length) html += '<div class="dim">No Recollections yet: Bluffnix mends them, and every character got a few as a thank-you (check the delivery box in game).</div>';
    for (const g of carts) {
      const played = (c.played || {})[g.title] || 0;
      const done = (c.finished || []).includes(g.title);
      const icon = { 'duel.gbc': 'cart_duel.png', 'flappy.gbc': 'cart_flappy.png', 'folk.gbc': 'cart_folk.png', 'hexpop.gbc': 'cart_hexpop.png' }[g.file];
      html += '<div class="row" data-g="' + esc(g.title) + '"><img src="' + icon + '" alt=""><div><div class="t">' + esc(g.name) + '</div>' +
        '<div class="dim">' + hm(played) + ' played' + (done ? ' · finished' : ' · counts as finished at ' + g.hours + 'h') +
        ((c.saves || {})[g.title] ? ' · save on file' : '') + '</div></div></div>';
    }
    html += '</div><div class="panel dim">Your in-game save goes back and forth with your PC: save inside the game before you switch. ' +
      'Saves and play time from here reach your PC when you next press PLAY.</div>';
  }
  pick.innerHTML = html;
  pick.querySelectorAll('.chip').forEach((el) => el.onclick = () => { wantChar = el.dataset.c; showPick(); });
  pick.querySelectorAll('.row').forEach((el) => el.onclick = () => startGame(el.dataset.g));
}

// ---------------------------------------------------------------- playing
async function startGame(title) {
  game = Object.values(info.games).find((g) => g.title === title);
  if (!game) return;
  $('#pick').style.display = 'none';
  msg('Loading ' + game.name + '...');
  const local = JSON.parse(localStorage.getItem('cb:' + char + ':' + title) || 'null');
  const [romRes, remote] = await Promise.all([
    fetch('/armory/cb/' + game.file).then((r) => r.ok ? r.arrayBuffer() : null).catch(() => null),
    api(API + '/save?char=' + encodeURIComponent(char) + '&title=' + encodeURIComponent(title)).catch(() => ({})),
  ]);
  if (!romRes) { msg('The game could not be downloaded. Try again in a moment.'); showPick(); return; }
  let save = null, saveAt = 0;
  if (remote && remote.data) { save = unb64(remote.data); saveAt = remote.at || 0; }
  if (local && local.data && (local.at || 0) > saveAt) { save = unb64(local.data); saveAt = local.at; }
  const module = await Binjgb();
  emu = new Emu(module, romRes, save);
  emu.saveAt = saveAt;
  $('#gname').textContent = game.name.toUpperCase();
  $('#boy').style.display = 'block';
  $('#bar').style.display = 'flex';
  status();
  msg(saveAt ? 'Your save from ' + new Date(saveAt * 1000).toLocaleString() + ' is loaded.' : 'A fresh cartridge: no save yet.');
}

function stopGame() {
  if (!emu) return;
  emu.flush(true);
  emu.destroy();
  emu = null;
}

function status() {
  if (!emu || !game) return;
  const c = info.chars[char] || {};
  const total = ((c.played || {})[game.title] || 0) + emu.playedTotal;
  $('#status').textContent = hm(total) + ((c.finished || []).includes(game.title) || total >= game.hours * 3600 ? ' · finished' : ' / ' + game.hours + 'h');
}

class Emu {
  constructor(module, rom, save) {
    this.m = module;
    const size = (rom.byteLength + 0x7fff) & ~0x7fff;
    this.romPtr = module._malloc(size);
    new Uint8Array(module.HEAP8.buffer, this.romPtr, size).fill(0).set(new Uint8Array(rom));
    Emu.ctx = Emu.ctx || new (window.AudioContext || window.webkitAudioContext)();
    this.e = module._emulator_new_simple(this.romPtr, size, Emu.ctx.sampleRate, AUDIO_FRAMES, 2);
    if (!this.e) throw new Error('Invalid ROM');
    this.joypad = module._joypad_new();                       // (the buttons reach the game through this)
    module._emulator_set_default_joypad_callback(this.e, this.joypad);
    if (save) this.setRam(save);
    this.lastRam = this.getRam();
    this.canvas = $('#screen');
    this.ctx2d = this.canvas.getContext('2d');
    this.image = this.ctx2d.createImageData(160, 144);
    this.frame = new Uint8Array(module.HEAP8.buffer, module._get_frame_buffer_ptr(this.e), module._get_frame_buffer_size(this.e));
    this.audio = new Uint8Array(module.HEAP8.buffer, module._get_audio_buffer_ptr(this.e), module._get_audio_buffer_capacity(this.e));
    this.audioAt = 0;
    this.last = 0;
    this.lastInput = Date.now() / 1000;
    this.played = 0;            // seconds not yet sent
    this.playedTotal = 0;       // seconds this session
    this.dirty = false;
    this.lastUpload = Date.now();
    this.paused = false;
    this.raf = requestAnimationFrame(this.tick.bind(this));
    this.timer = setInterval(this.second.bind(this), 1000);
  }

  withFile(ptr, cb) {
    const buf = new Uint8Array(this.m.HEAP8.buffer, this.m._get_file_data_ptr(ptr), this.m._get_file_data_size(ptr));
    const out = cb(ptr, buf);
    this.m._file_data_delete(ptr);
    this.m._free(ptr);
    return out;
  }
  getRam() { return this.withFile(this.m._ext_ram_file_data_new(this.e), (p, buf) => { this.m._emulator_write_ext_ram(this.e, p); return new Uint8Array(buf); }); }
  setRam(bytes) {
    this.withFile(this.m._ext_ram_file_data_new(this.e), (p, buf) => {
      if (buf.byteLength === bytes.byteLength) { buf.set(bytes); this.m._emulator_read_ext_ram(this.e, p); }
    });
  }

  tick(ms) {
    this.raf = requestAnimationFrame(this.tick.bind(this));
    if (this.paused) { this.last = 0; return; }
    const sec = ms / 1000;
    const delta = Math.min(Math.max(sec - (this.last || sec), 0), 5 / 60);
    this.last = sec;
    const until = this.m._emulator_get_ticks_f64(this.e) + delta * TICKS_PER_SEC;
    for (;;) {
      const ev = this.m._emulator_run_until_f64(this.e, until);
      if (ev & 1) { this.image.data.set(this.frame); this.ctx2d.putImageData(this.image, 0, 0); }
      if (ev & 2) this.pushAudio();
      if (ev & 4) break;
    }
    if (this.m._emulator_was_ext_ram_updated(this.e)) this.dirty = true;
  }

  pushAudio() {
    const ctx = Emu.ctx;
    if (muted || ctx.state !== 'running') return;
    const now = ctx.currentTime;
    this.audioAt = this.audioAt < now ? now + 0.1 : this.audioAt;
    const buf = ctx.createBuffer(2, AUDIO_FRAMES, ctx.sampleRate);
    const l = buf.getChannelData(0), r = buf.getChannelData(1);
    for (let i = 0; i < AUDIO_FRAMES; i++) { l[i] = this.audio[2 * i] * 0.5 / 255; r[i] = this.audio[2 * i + 1] * 0.5 / 255; }
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.connect(ctx.destination);
    src.start(this.audioAt);
    this.audioAt += AUDIO_FRAMES / ctx.sampleRate;
  }

  second() {
    if (this.paused) return;
    if (Date.now() / 1000 - this.lastInput < IDLE_SEC) { this.played++; this.playedTotal++; }
    $('#led').classList.toggle('on', true);
    if (this.dirty) {
      this.dirty = false;
      const ram = this.getRam();
      if (!sameBytes(ram, this.lastRam)) {
        this.lastRam = ram;
        this.saveAt = Math.floor(Date.now() / 1000);
        this.pendingSave = true;
        localStorage.setItem('cb:' + char + ':' + game.title, JSON.stringify({ data: b64(ram), at: this.saveAt }));
        msg('Saved. It reaches your PC at your next PLAY.');
        setTimeout(() => this.flush(false), 3000);
      }
    }
    if (this.playedTotal % 10 === 0) status();
    if (Date.now() - this.lastUpload > UPLOAD_EVERY_MS) this.flush(false);
  }

  async flush(final) {
    if (!this.pendingSave && this.played < (final ? 1 : 30)) return;
    const body = { char: char, title: game.title, at: this.saveAt, played: this.played,
                   data: this.pendingSave ? b64(this.lastRam) : null };
    const sent = this.played;
    this.lastUpload = Date.now();
    try {
      const r = await api(API, body);
      if (r.error) { msg(r.error); return; }
      this.played -= sent;
      if (body.data) this.pendingSave = false;
      const c = info.chars[char];
      if (c) { c.played = c.played || {}; c.played[game.title] = (c.played[game.title] || 0) + sent; this.playedTotal -= sent; }
    } catch (e) { /* offline: kept for the next try (the save is also on this device) */ }
  }

  input(key, down) {
    this.lastInput = Date.now() / 1000;
    if (Emu.ctx.state !== 'running' && !muted) Emu.ctx.resume();
    const f = { Up: '_set_joyp_up', Down: '_set_joyp_down', Left: '_set_joyp_left', Right: '_set_joyp_right',
                A: '_set_joyp_A', B: '_set_joyp_B', Start: '_set_joyp_start', Select: '_set_joyp_select' }[key];
    if (f) this.m[f](this.e, down ? 1 : 0);
  }

  destroy() {
    cancelAnimationFrame(this.raf);
    clearInterval(this.timer);
    this.m._emulator_delete(this.e);
    this.m._joypad_delete(this.joypad);
    this.m._free(this.romPtr);
  }
}

function sameBytes(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

// ---------------------------------------------------------------- controls
// a tap is held for at least 60 ms, so the game sees it even when finger down and up land between two frames
const downAt = {};
function press(key, down, el) {
  if (el) el.classList.toggle('down', down);
  if (!emu) return;
  if (down) { downAt[key] = performance.now(); emu.input(key, true); return; }
  const wait = 60 - (performance.now() - (downAt[key] || 0));
  if (wait > 0) setTimeout(() => { if (emu) emu.input(key, false); }, wait); else emu.input(key, false);
}
document.querySelectorAll('[data-k]').forEach((el) => {
  const k = el.dataset.k;
  el.addEventListener('touchstart', (e) => { e.preventDefault(); press(k, true, el); }, { passive: false });
  el.addEventListener('touchend', (e) => { e.preventDefault(); press(k, false, el); }, { passive: false });
  el.addEventListener('touchcancel', () => press(k, false, el));
  el.addEventListener('mousedown', () => press(k, true, el));
  el.addEventListener('mouseup', () => press(k, false, el));
  el.addEventListener('mouseleave', () => press(k, false, el));
});

const dpad = $('#dpad');
let held = {};
function dpadAt(touches) {
  const r = dpad.getBoundingClientRect(), now = {};
  for (const t of touches) {
    const x = t.clientX - r.left - r.width / 2, y = t.clientY - r.top - r.height / 2;
    if (Math.hypot(x, y) < 10 || Math.abs(x) > r.width || Math.abs(y) > r.height) continue;
    if (Math.abs(x) > r.width * 0.15) now[x < 0 ? 'Left' : 'Right'] = true;
    if (Math.abs(y) > r.height * 0.15) now[y < 0 ? 'Up' : 'Down'] = true;
  }
  for (const k of ['Up', 'Down', 'Left', 'Right']) if (!!now[k] !== !!held[k]) press(k, !!now[k]);
  held = now;
}
['touchstart', 'touchmove'].forEach((ev) => dpad.addEventListener(ev, (e) => { e.preventDefault(); dpadAt(e.targetTouches); }, { passive: false }));
['touchend', 'touchcancel'].forEach((ev) => dpad.addEventListener(ev, (e) => { e.preventDefault(); dpadAt(e.targetTouches); }, { passive: false }));
let mouseDpad = false;
dpad.addEventListener('mousedown', (e) => { mouseDpad = true; dpadAt([e]); });
window.addEventListener('mousemove', (e) => { if (mouseDpad) dpadAt([e]); });
window.addEventListener('mouseup', () => { if (mouseDpad) { mouseDpad = false; dpadAt([]); } });

const KEYS = { ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right', KeyX: 'A', KeyZ: 'B',
               Enter: 'Start', Backspace: 'Select', ShiftRight: 'Select' };
window.addEventListener('keydown', (e) => { const k = KEYS[e.code]; if (k && emu) { e.preventDefault(); press(k, true); } });
window.addEventListener('keyup', (e) => { const k = KEYS[e.code]; if (k && emu) { e.preventDefault(); press(k, false); } });

$('#back').onclick = () => showPick();
function muteLabel() { $('#mute').textContent = muted ? 'Sound off' : 'Sound on'; }
$('#mute').onclick = () => { muted = !muted; localStorage.setItem('cb:muted', muted ? '1' : '0'); muteLabel(); if (!muted && Emu.ctx) Emu.ctx.resume(); };
muteLabel();

document.addEventListener('visibilitychange', () => {
  if (!emu) return;
  emu.paused = document.hidden;
  if (document.hidden) { emu.flush(true); if (Emu.ctx) Emu.ctx.suspend(); }
  else if (!muted && Emu.ctx) Emu.ctx.resume();
});
window.addEventListener('pagehide', () => { if (emu) emu.flush(true); });
window.addEventListener('message', (e) => { if (e.data === 'cb:pause' && emu) { emu.paused = true; emu.flush(true); } });

showPick();
