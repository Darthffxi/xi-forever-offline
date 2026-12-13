// (0.12.0) A headless Chrome run of the real player page against the real host: Resume battle music, the complete
// Straight Outta Vana'diel album, Podcasts, and music chosen by hand playing on through cutscenes and conversations
// (39 checks; about 2.5 minutes).
// Needs Node with the "playwright" package and Google Chrome. Start a host with an EMPTY data folder first:
//   python server.py --port 8765 --no-open --game-port 0 --data <an empty folder>
// then:  node tests/browser-check-0120.mjs        (VANASYNC_URL, VANASYNC_CHROME and VANASYNC_SHOTS change the defaults)
// Outside the kit (no launcher folder) track 01 of the album is absent: the checks allow 9 or 10 songs.
import { chromium } from "playwright";
const shots = process.env.VANASYNC_SHOTS || "/tmp";
const out = (...a) => console.log(...a);
const browser = await chromium.launch({ executablePath: process.env.VANASYNC_CHROME || "/usr/bin/google-chrome", headless: true,
  args: ["--autoplay-policy=no-user-gesture-required", "--no-sandbox"] });
const page = await browser.newPage({ viewport: { width: 520, height: 900 } });
const errors = [];
page.on("pageerror", e => errors.push("pageerror: " + e.message));
page.on("console", m => { if (m.type() === "error") errors.push("console: " + m.text()); });
await page.addInitScript(() => {
  const Real = window.Audio; window.__audios = [];
  window.Audio = function (...a) { const el = new Real(...a); window.__audios.push(el); return el; };
  window.Audio.prototype = Real.prototype;
});
const playing = () => page.evaluate(() => window.__audios.filter(a => a.src && !a.paused && a.volume > 0.02)
  .map(a => ({ id: a.src.split("/").pop().slice(0, 8), t: +a.currentTime.toFixed(2), v: +a.volume.toFixed(2), d: Math.round(a.duration) })));
const set = (id, value) => page.evaluate(([id, value]) => { const el = document.getElementById(id);
  if (el.type === "checkbox") el.checked = value; else el.value = value;
  el.dispatchEvent(new Event(el.type === "range" ? "input" : "change", { bubbles: true })); }, [id, value]);
const text = id => page.evaluate(id => document.getElementById(id)?.textContent ?? null, id);
const wait = ms => page.waitForTimeout(ms);
const results = [];
const check = (name, ok, detail = "") => { results.push([ok ? "PASS" : "FAIL", name, detail]); out(ok ? "PASS" : "FAIL", name, detail); };

await page.goto(process.env.VANASYNC_URL || "http://127.0.0.1:8765/");
await wait(1500);
await page.click("#enable");
await set("mode", "Resonance"); await set("grace", 1); await set("fade", 0.3);
check("toggle present, off by default", await page.evaluate(() => document.getElementById("battle-resume").checked === false
  && !!document.querySelector('label[title] #battle-resume') && document.getElementById("battle-resume-hint").textContent.includes("Continue each battle track")));

// ---- restart behaviour with the setting off
await set("engaged", true); await wait(3000);
let a = await playing(); const first = a[0];
await set("engaged", false); await wait(2500);
await set("engaged", true); await wait(1200);
a = await playing();
check("off: a second fight starts the theme from the beginning", a.length === 1 && a[0].t < 2.5, JSON.stringify([first, a]));
await set("engaged", false); await wait(2500);

// ---- on
await set("battle-resume", true);
await set("engaged", true); await wait(4000);
a = await playing(); const p1 = a[0].t;
await set("engaged", false); await wait(600);
let during = await playing();                      // inside the wait after the fight: still the same track
await set("engaged", true); await wait(500);
let back = await playing();
check("on: back in the fight during the wait: no restart, no backward jump", back.length === 1 && back[0].t > during[0].t, JSON.stringify([during, back]));
await set("engaged", false); await wait(2600);
let quiet = await playing();
const savedAt = back[0].t + 1.0;                  // roughly where the wait ran out (1 s after leaving)
await set("engaged", true); await wait(1000);
a = await playing();
check("on: the next fight continues near where it stopped", a.length === 1 && a[0].t > p1 && Math.abs(a[0].t - (savedAt + 1.0)) < 2.5,
  JSON.stringify({ p1, quiet, now: a }));
const soloAt = a[0].t, soloId = a[0].id;
// several short fights move through the song
let last = soloAt, progressed = true;
for (let i = 0; i < 3; i++) { await set("engaged", false); await wait(1700); await set("engaged", true); await wait(1500);
  const now = (await playing())[0]; if (!now || now.t <= last) progressed = false; last = now?.t ?? last; }
check("on: several short fights move through the song", progressed, "last " + last);
// party theme keeps its own place; solo's place is still there afterwards
await set("members", 3); await wait(1500);
a = await playing();
check("on: the Party theme starts at its own beginning", a.length === 1 && a[0].id !== soloId && a[0].t < 3, JSON.stringify(a));
await wait(2500); const partyAt = (await playing())[0].t;
await set("members", 1); await wait(1500);
a = await playing();
check("on: Solo again picks up its own place", a.length === 1 && a[0].id === soloId && a[0].t >= last, JSON.stringify(a));
await set("members", 3); await wait(1500);
a = await playing();
check("on: Party again picks up its own place", a.length === 1 && a[0].id !== soloId && a[0].t >= partyAt, JSON.stringify(a));
// alt set
await set("members", 1); await set("mode", "Resonance:alt"); await wait(1500);
a = await playing();
check("on: the Alt set's Solo theme has its own place (starts fresh)", a.length === 1 && a[0].id !== soloId && a[0].t < 3, JSON.stringify(a));
await set("mode", "Resonance"); await wait(1200);
// switch off clears
await set("battle-resume", false);
await set("engaged", false); await wait(2500); await set("engaged", true); await wait(1200);
a = await playing();
check("switched off: themes start from the beginning again", a.length === 1 && a[0].t < 2.5, JSON.stringify(a));
await set("battle-resume", true); await set("engaged", false); await wait(2500); await set("engaged", true); await wait(1200);
a = await playing();
// (the theme was playing when it was switched on again, so a new, small place was taken: far below Solo's old 15 s+)
check("switched on again: the old places were let go", a.length === 1 && a[0].t < 6, JSON.stringify(a));
await set("engaged", false); await wait(2000);
// persists across a reload; places do not
await page.reload(); await wait(1500);
check("the setting survives a restart", await page.evaluate(() => document.getElementById("battle-resume").checked));
if (await page.isVisible("#enable")) await page.click("#enable");
await set("engaged", true); await wait(1500);
a = await playing();
check("after a restart the places are fresh", a.length === 1 && a[0].t < 3, JSON.stringify(a));
await set("engaged", false); await wait(2000);
await page.screenshot({ path: shots + "/vs-game.png", fullPage: true });

// ---- the album
await page.evaluate(() => { for (const d of document.querySelectorAll("details")) d.open = true; });
const album = await page.evaluate(() => { const heads = [...document.querySelectorAll("#library *")].filter(n => n.children.length === 0 && /Straight Outta Vana.diel/.test(n.textContent));
  const rows = [...document.querySelectorAll("li.numbered")].filter(li => /J-NULL × NOX/.test(li.textContent)).map(li => [li.value, li.textContent, getComputedStyle(li).listStyleType]);
  const bar = [...document.querySelectorAll(".album-progress")].map(n => n.textContent);
  return { heads: heads.length, rows, bar, upcoming: [...document.querySelectorAll("ol.upcoming li")].map(l => l.textContent) }; });
out(JSON.stringify(album).slice(0, 1500));
check("album: progress line says 9 of 10 here (01 is the launcher's file, absent in this workspace) or 10 of 10",
  album.bar.some(b => /^(9|10) of 10 tracks available$/.test(b)), JSON.stringify(album.bar));
check("album: no Straight Outta Upcoming titles", !album.upcoming.some(t => /Too Cool|Dial|Ballista/.test(t)));
check("album: rows count with two digits", album.rows.some(r => r[2] === "decimal-leading-zero" && /Too Cool to Warp — J-NULL × NOX/.test(r[1]) && r[0] === 7));

// every song of the album loads and decodes from the host
const media = await page.evaluate(async () => { const lib = await (await fetch("/api/library")).json();
  const ids = Object.entries(lib.tracks).filter(([, t]) => t.set === "A002" && !t.unavailable).sort((a, b) => a[1].no - b[1].no);
  const out = []; for (const [id, t] of ids) { out.push(await new Promise(done => { const el = document.createElement("audio"); el.preload = "metadata";
    el.onloadedmetadata = () => done([t.no, Math.round(el.duration)]); el.onerror = () => done([t.no, "ERROR"]); el.src = "/media/" + id; setTimeout(() => done([t.no, "TIMEOUT"]), 8000); })); }
  return out; });
check("album: every bundled song loads from the host with a real length", media.length >= 9 && media.every(m => typeof m[1] === "number" && m[1] > 120), JSON.stringify(media));
// play the album: the quiet second line
const bars = page.locator(".album-bar", { hasText: "of 10 tracks available" }).locator("button", { hasText: "Play available tracks" });
await bars.first().click(); await wait(2500);
const line = await page.evaluate(() => ({ album: document.getElementById("now-album").textContent, hidden: document.getElementById("now-album").hidden,
  track: document.getElementById("track").textContent, artist: document.getElementById("artist").textContent, title: document.title }));
check("album: Now Playing shows the title, the credit and the quiet album line", /^Straight Outta Vana'diel\s+·\s+0\d \/ 10$/.test(line.album) && !line.hidden && line.artist === "by J-NULL × NOX", JSON.stringify(line));
await page.screenshot({ path: shots + "/vs-album.png", fullPage: false });

// ---- Podcasts
await page.click('[data-listen="podcast"]'); await wait(2500);
a = await playing();
const pod = await page.evaluate(() => ({ panel: !document.getElementById("panel-podcast").hidden,
  summary: document.querySelector("#podcast-series summary")?.textContent, eps: [...document.querySelectorAll("button.episode")].map(b => b.textContent),
  pause: document.getElementById("podcast-pause").textContent, next: document.getElementById("podcast-next").disabled,
  now: document.getElementById("podcast-now").textContent, track: document.getElementById("track").textContent,
  artist: document.getElementById("artist").textContent, reason: document.getElementById("reason-text").textContent,
  title: document.title, seek: document.getElementById("progress").getAttribute("role"), status: document.getElementById("transport-status").textContent,
  overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth }));
out(JSON.stringify(pod));
check("Podcasts: section opens with Out of Sync podcast and one Episode 01", pod.panel && pod.summary === "Out of Sync podcast (1 episode)" && pod.eps.length === 1
  && pod.eps[0] === "OUT OF SYNC — EP. 01: Different Minds, Shared Melodies (v2.0 — Between the Notes)");
check("Podcasts: the episode plays, shown in Now Playing with its embedded title", a.length === 1 && a[0].d > 195 && a[0].d < 210 && pod.track === pod.eps[0] && pod.artist === "by jnull", JSON.stringify(a));
check("Podcasts: reason line, status and window title", pod.reason === "Podcasts • Out of Sync podcast • Manual selection" && pod.status === "Podcasts" && pod.title.includes("EP. 01"));
check("Podcasts: long title does not make the page scroll sideways", !pod.overflow);
const epId = a[0].id;
await set("engaged", true); await wait(1500); let f = await playing();
await set("members", 8); await set("mount", true); await set("zone", 230); await wait(1500); let g = await playing();
check("Podcasts: a fight, an alliance, a mount and another zone do not take over", f.length === 1 && f[0].id === epId && g.length === 1 && g[0].id === epId && g[0].t > f[0].t, JSON.stringify([f, g]));
await set("engaged", false); await set("mount", false); await set("members", 1);
await page.click("#podcast-pause"); await wait(700);
let paused = await playing(); const pausedText = await text("podcast-pause");
await page.click("#podcast-pause"); await wait(1500);
let resumed = await playing();
check("Podcasts: Pause silences it, Play continues from the same place", paused.length === 0 && pausedText === "Play" && resumed.length === 1 && resumed[0].t >= g[0].t && resumed[0].t < g[0].t + 6, JSON.stringify([g, resumed]));
// seek: click at 50% of the line, then keys
const box = await page.locator("#progress").boundingBox();
await page.mouse.click(box.x + box.width * 0.5, box.y + box.height / 2); await wait(600);
let s = await playing();
check("Podcasts: clicking the progress line moves through the episode", s.length === 1 && Math.abs(s[0].t - s[0].d / 2) < 6, JSON.stringify(s));
await page.focus("#progress"); await page.keyboard.press("ArrowRight"); await wait(400);
let s2 = await playing();
check("Podcasts: the arrow keys move 10 seconds", s2[0].t > s[0].t + 8, JSON.stringify([s, s2]));
// volume follows the album slider
// radio promos setting untouched
const promosBefore = await page.evaluate(() => document.getElementById("radio-promos").checked);
// the end: seek to 3 s before the end and let it finish
await page.evaluate(() => { const el = window.__audios.find(a => a.src && !a.paused && a.volume > 0.02); el.currentTime = el.duration - 2.5; });
await wait(4500);
let end = await playing();
const after = await page.evaluate(() => ({ pause: document.getElementById("podcast-pause").textContent, status: document.getElementById("transport-status").textContent,
  promos: document.getElementById("radio-promos").checked }));
check("Podcasts: the single episode ends and Podcasts stops (no loop, no promo, nothing else starts)", end.length === 0 && after.pause === "Play" && after.promos === promosBefore, JSON.stringify([end, after]));
await page.click("#podcast-pause"); await wait(1500);
let again = await playing();
check("Podcasts: Play after the end starts Episode 01 from the beginning", again.length === 1 && again[0].id === epId && again[0].t < 3, JSON.stringify(again));
await page.click("#podcast-previous"); await wait(1200);
check("Podcasts: Previous on the first episode restarts it; Next is disabled on the last", (await playing())[0]?.t < 2.5 && await page.isDisabled("#podcast-next"));
await page.screenshot({ path: shots + "/vs-podcast.png", fullPage: false });
// a restart in the middle of an episode: Podcasts is still chosen and the episode continues from its place
await page.evaluate(() => { const el = window.__audios.find(a => a.src && !a.paused && a.volume > 0.02); el.currentTime = 100; });
await wait(600); await page.click("#podcast-pause"); await wait(400); await page.click("#podcast-pause"); await wait(1200);
await page.reload(); await wait(1500);
if (await page.isVisible("#enable")) await page.click("#enable");
await wait(2000);
let re = await playing();
check("Podcasts: after a restart it is still chosen and the episode continues from its place", re.length === 1 && re[0].id === epId && re[0].t > 95 && re[0].t < 115
  && await page.evaluate(() => !document.getElementById("panel-podcast").hidden), JSON.stringify(re));
// the now-album line is not shown for an episode
check("Podcasts: no album line under an episode", await page.evaluate(() => document.getElementById("now-album").hidden));
// switch to Radio: one source only
await page.click('[data-listen="radio"]'); await wait(2500);
let r = await playing();
check("switching to Radio: one source, and it is not the episode", r.length === 1 && r[0].id !== epId, JSON.stringify(r));
await page.click('[data-listen="podcast"]'); await wait(2000);
let p2 = await playing();
check("back to Podcasts: the episode, alone", p2.length === 1 && p2[0].id === epId, JSON.stringify(p2));
await page.click('[data-listen="game"]'); await wait(1500);
await set("engaged", true); await wait(1500);
let gs = await playing();
check("Game Sync again: fights get battle music", gs.length === 1 && gs[0].id !== epId, JSON.stringify(gs));
await set("engaged", false); await wait(1500);
// episodes are in no assignment menu / Radio list
const leak = await page.evaluate(() => ({ menus: [...document.querySelectorAll("select option")].filter(o => /OUT OF SYNC/.test(o.textContent)).length,
  radio: [...document.querySelectorAll("#radio-albums label")].map(l => l.textContent) }));
check("episodes are in no assignment or playlist menu, and the series is not a Radio album", leak.menus === 0 && !leak.radio.some(t => /Out of Sync/.test(t)), JSON.stringify(leak));
// ---- events: a cutscene / NPC conversation / chest (one state in the game)
await page.click('[data-listen="radio"]'); await wait(2500);
let ev0 = await playing();
await set("cutscene", true); await wait(2000);
let ev1 = await playing();
await set("cutscene", false); await wait(1500);
let ev2 = await playing();
check("events: Radio plays on through a conversation or cutscene, no pause, no restart", ev0.length === 1 && ev1.length === 1 && ev2.length === 1
  && ev1[0].id === ev0[0].id && ev2[0].id === ev0[0].id && ev1[0].t > ev0[0].t + 1.5 && ev2[0].t > ev1[0].t + 1, JSON.stringify([ev0, ev1, ev2]));
await page.click('[data-listen="podcast"]'); await wait(2000);
let pe0 = await playing(); await set("cutscene", true); await wait(1500); let pe1 = await playing(); await set("cutscene", false); await wait(800);
check("events: an episode plays on through it too", pe0.length === 1 && pe1.length === 1 && pe1[0].id === pe0[0].id && pe1[0].t > pe0[0].t + 1, JSON.stringify([pe0, pe1]));
await page.click('[data-listen="game"]'); await wait(1200);
await set("engaged", true); await wait(2000); let ge0 = await playing();
await set("cutscene", true); await wait(1500); let ge1 = await playing();
await set("cutscene", false); await wait(2000); let ge2 = await playing();
check("events: Game Sync still gives the music to the game in a cutscene, and takes it back after", ge0.length === 1 && ge2.length === 1
  && !ge1.some(a => a.id === ge0[0].id), JSON.stringify([ge0, ge1, ge2]));
await set("engaged", false); await wait(1500);
// narrow layout screenshot
await page.setViewportSize({ width: 380, height: 760 }); await wait(400);
const narrow = await page.evaluate(() => [...document.querySelectorAll("[data-listen]")].map(b => { const r = b.getBoundingClientRect(); return [b.textContent, Math.round(r.left), Math.round(r.top), Math.round(r.width)]; }));
out(JSON.stringify(narrow));
await page.screenshot({ path: shots + "/vs-narrow.png", fullPage: false });
check("no page errors", errors.length === 0, errors.slice(0, 5).join(" | "));
out("SUMMARY", results.filter(r => r[0] === "PASS").length, "pass", results.filter(r => r[0] === "FAIL").length, "fail");
await browser.close();
