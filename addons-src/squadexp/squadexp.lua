--[[
squadexp 1.08
A small on-screen box for XI: Forever Offline: every squad mate's name, main / support job and an EXP bar
toward the next level (2,500/5,000). Drag it anywhere to move it, resize it by its side or corner; its place and size
are kept. Its height follows the number of squad mates by itself.

  /sqexp                 show or hide the box (it is shown whenever the add-on loads)
  /sqexp show | hide
  /sqexp refresh         ask the server again now
  /sqexp scale <0.75-3>  text size of the box (0.75 by default, 1 = the game's size)
  /sqexp opacity <10-100> how see-through its background is
  /sqexp alpha <20-100>   how see-through the whole box is, text and bars too
  /sqexp theme <name>     the background look: xiui (the same as XIUI's party list, the default), window1 - window8,
                         plain or none. The pictures are read from your addons/XIUI folder; without XIUI: none.
  Right-click the box     its settings: Text size, Background, Text and bars (sliders), Background look, Hide box
  Drag the box anywhere to move it (it has no title bar, like XIUI's windows), off the screen's edge too.
  /sqexp reset           put the box back in its first place and size

How it works: it asks the squad server with the same chat commands you could type yourself:
  !squad panel           the mate list (names, jobs, out or away), every 30 seconds
  !squad sheet <slot> exp  one mate's EXP (one line; an older server sends the whole sheet), one every 6 seconds: a mate that is out every 20 s, an away one
                         every 5 minutes
The answers (squadpanel: / squadsheet: lines) are kept out of the chat log. Answers asked for by servermenu are read
too, so with both loaded the box is fresher and asks less. Lines are spaced 2.2 s apart (the game drops a chat line
that follows another too closely), also after a line another add-on or you sent.
Settings: config/addons/squadexp/settings.cfg
]]

addon.name    = 'squadexp';
addon.author  = 'UnNamedKiller (XI: Forever Offline)';
addon.version = '1.10';   -- (1.10) the mate list: only what changed is asked for (panel_feed.lua; server cap3 paneldiff); (1.09) asks for the EXP line only (!squad sheet <slot> exp, one squadexp: line), not a whole sheet of 100+ lines that lagged the game (Dexee, P2); (1.08) the XIUI background no longer fills the screen when the box is dragged partly off it; (1.07) never docks: dragged to a screen edge it no longer fills the screen, it can go off the edge; (1.06) XIUI's window background (its party list's theme, the pictures from addons/XIUI), no title bar, /sqexp theme; (1.05) the height follows the number of mates (width still by hand); (1.04) text size 75% by default; (1.03) right-click the box: Text size, Background and Text and bars sliders, /sqexp alpha; (1.02) the box is shown at every load; (1.01) text size by PushFont: Ashita's ImGui has no SetWindowFontScale
addon.desc    = 'Squad mates\' names, jobs and EXP bars in a small movable, resizable box.';
addon.link    = '';

require('common');
local imgui = require('imgui');

-- ---------------------------------------------------------------- constants
local SAY_GAP     = 2.2;   -- s between two chat lines
local SHEET_GAP   = 6;     -- s between two sheet asks
local EVERY_OUT   = 20;    -- s: how old a called mate's EXP may get
local EVERY_AWAY  = 300;   -- s: an away mate's (its EXP does not move)
local PANEL_EVERY = 30;    -- s: the mate list

local COL = {
    gold = { 0.95, 0.80, 0.45, 1.00 },
    dim  = { 0.60, 0.60, 0.64, 1.00 },
    text = { 0.92, 0.92, 0.92, 1.00 },
    exp  = { 0.62, 0.36, 0.70, 0.90 },
};

-- ---------------------------------------------------------------- state
local S = {
    cfg = { visible = 'true', x = '', y = '', w = '', h = '', scale = '0.75', opacity = '100', alpha = '100', theme = 'xiui' },
    showOpts = false, sizeBuf = nil,
    dirty = false, savedAt = -1000, place = true,
    mates = {}, incoming = nil, sheetIn = nil, exp = {}, tried = {}, who = nil,
    queue = {}, lastSay = -1000, otherSayAt = -1000, own = {}, hideUntil = 0,
    lastPanel = -1000, lastSheet = -1000, waitUntil = 0,
};

local function now()
    if ashita and ashita.time and type(ashita.time.get_tick64) == 'function' then
        local ok, n = pcall(ashita.time.get_tick64);
        if ok and type(n) == 'number' then return n / 1000; end
    end
    return os.clock();
end

local function say(text) print('[squadexp] ' .. tostring(text)); end

-- (1.10) the server's short answers to !squad panel, asked for by this box or by servermenu, read as the whole answer they
-- stand for (panel_feed.lua, next to this file). Without that file the whole list is asked for, as before.
do
    local ok, feed = pcall(require, 'panel_feed');
    if ok and type(feed) == 'table' then S.feed = feed.new(); end
end

local function strip(message)
    local text = tostring(message or ''):gsub('%z', ''):gsub('[\30\31].', ''):gsub('^%s+', ''):gsub('%s+$', '');
    return text;
end

local function installPath()
    local ok, base = pcall(function () return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' then return nil; end
    if not base:match('[/\\]$') then base = base .. '/'; end
    return base;
end

-- ---------------------------------------------------------------- settings
local function cfgPaths()
    local base = installPath();
    if not base then return nil, nil; end
    return base .. 'config/addons/squadexp/', base .. 'config/addons/squadexp/settings.cfg';
end

local function loadCfg()
    local _, path = cfgPaths();
    local f = path and io.open(path, 'r');
    if not f then return; end
    for line in f:lines() do
        local k, v = line:match('^%s*([%w_]+)%s*=%s*(.-)%s*$');
        if k and S.cfg[k] ~= nil then S.cfg[k] = v; end
    end
    f:close();
end

local function saveCfg()
    local dir, path = cfgPaths();
    if not path then return; end
    if ashita and ashita.fs and ashita.fs.create_directory then pcall(ashita.fs.create_directory, dir); end
    local f = io.open(path, 'w');
    if not f then return; end
    local keys = {};
    for k in pairs(S.cfg) do keys[#keys + 1] = k; end
    table.sort(keys);
    for _, k in ipairs(keys) do f:write(k .. '=' .. tostring(S.cfg[k]) .. '\n'); end
    f:close();
    S.dirty, S.savedAt = false, now();
end

local function setCfg(key, value)
    value = tostring(value);
    if S.cfg[key] ~= value then S.cfg[key] = value; S.dirty = true; end
end

local function scale() return math.max(0.75, math.min(3, tonumber(S.cfg.scale) or 0.75)); end
local function opacity() return math.max(10, math.min(100, tonumber(S.cfg.opacity) or 100)) / 100; end
-- (1.03) the whole box, text and bars included (not below 20 %, so it can always be found again)
local function alpha() return math.max(20, math.min(100, tonumber(S.cfg.alpha) or 100)) / 100; end

-- ---------------------------------------------------------------- the character
local function identity()
    local ok, id = pcall(function ()
        local party = AshitaCore:GetMemoryManager():GetParty();
        local name = tostring(party:GetMemberName(0) or ''):match('^%s*(.-)%s*$') or '';
        if name == '' then return nil; end
        return name .. ':' .. tostring(party:GetMemberServerId(0));
    end);
    return ok and id or nil;
end

local function inWorld()
    local ok, ready = pcall(function ()
        local player = AshitaCore:GetMemoryManager():GetPlayer();
        if player:GetLoginStatus() ~= 2 then return false; end
        if type(player.GetIsZoning) == 'function' then
            local z = player:GetIsZoning();
            if z == true or (type(z) == 'number' and z ~= 0) then return false; end
        end
        return true;
    end);
    if not ok then ready = true; end
    return ready == true and identity() ~= nil;
end

-- ---------------------------------------------------------------- chat lines, one at a time
local function chatManager()
    local ok, chat = pcall(function () return AshitaCore:GetChatManager(); end);
    return ok and chat or nil;
end

local function typing(chat)
    local ok, open = pcall(function () return chat:IsInputOpen(); end);
    return ok and (open == true or (type(open) == 'number' and open ~= 0));
end

local function enqueue(command)
    for _, c in ipairs(S.queue) do if c == command then return; end end
    S.queue[#S.queue + 1] = command;
end

local function pump(t)
    if #S.queue == 0 then return; end
    if t - S.lastSay < SAY_GAP or t - S.otherSayAt < SAY_GAP then return; end
    local chat = chatManager();
    if chat == nil or typing(chat) then return; end
    local command = table.remove(S.queue, 1);
    S.lastSay, S.hideUntil = t, t + 6;
    S.own[#S.own + 1] = { text = command, at = t };
    pcall(function () chat:QueueCommand(1, command); end);
end

-- a /say line: one of ours (forgotten), or another add-on's or yours (the next one of ours waits SAY_GAP after it)
local function seenSay(command, t)
    for i = #S.own, 1, -1 do
        local o = S.own[i];
        if t - o.at > 5 then table.remove(S.own, i);
        elseif o.text == command then table.remove(S.own, i); return; end
    end
    S.otherSayAt = t;
end

-- ---------------------------------------------------------------- the server's answers
-- squadpanel: <slot>|<name>|<main>|<level>|<sub>|<sub level>|<role>|<mode>|<1 out>[|<mask>] ... end
local function onPanel(payload)
    local caps = payload:match('^cap3|([%w_,]+)$');
    if caps then S.short = (',' .. caps .. ','):find(',paneldiff,', 1, true) ~= nil; return; end
    if payload == 'end' then
        S.mates, S.incoming = S.incoming or {}, nil;
        S.lastPanel, S.waitUntil = math.max(S.lastPanel, now()), 0;
        return;
    end
    local slot, name, main, lv, sub, slv, _, _, out =
        payload:match('^(%d+)|([^|]+)|([^|]+)|(%d+)|([^|]+)|(%d+)|(%a+)|(%a+)|([01])|?%d*$');
    if slot then
        S.incoming = S.incoming or {};
        S.incoming[#S.incoming + 1] = { slot = tonumber(slot), name = name, main = main, level = tonumber(lv),
                                        sub = sub, subLevel = tonumber(slv), out = out == '1' };
    end
end

-- squadsheet: [slot|<n>] hdr|<name>|<job>|<level>|<sub>|<sub level>|... exp|<job>|<level>|<cur>|<needed> ... end
local function onSheet(payload)
    if payload == 'end' then
        local d = S.sheetIn;
        S.sheetIn = nil;
        if not (d and d.hdr) then return; end
        local slot = d.slot;
        if slot == nil then   -- (an older server names only the mate)
            for _, m in ipairs(S.mates) do if m.name == d.hdr.name then slot = m.slot; end end
        end
        if slot then
            S.exp[slot] = { exp = d.exp, job = d.hdr.job, level = d.hdr.level, sub = d.hdr.sub, subLevel = d.hdr.subLevel, at = now() };
        end
        return;
    end
    local key, rest = payload:match('^(%a+)|(.*)$');
    if not key then return; end
    if key == 'slot' then S.sheetIn = { slot = tonumber(rest) }; return; end
    if key == 'hdr' and (S.sheetIn == nil or S.sheetIn.hdr ~= nil) then S.sheetIn = {}; end
    local d = S.sheetIn;
    if not d then return; end
    if key == 'hdr' then
        local name, job, level, sub, subLevel = rest:match('^(.-)|([^|]*)|(%d+)|([^|]*)|(%d+)|');
        if name then d.hdr = { name = name, job = job, level = tonumber(level), sub = sub, subLevel = tonumber(subLevel) }; end
    elseif key == 'exp' then
        local job, level, cur, needed = rest:match('^([^|]*)|(%d+)|(%d+)|(%d+)$');
        if job then d.exp = { job = job, level = tonumber(level), cur = tonumber(cur), needed = tonumber(needed) }; end
    end
end

-- (1.09) squadexp:<slot>|<main>|<level>|<sub or ->|<sub level>|<own level>|<exp>|<needed>: the answer to !squad sheet <slot> exp
local function onExp(payload)
    local slot, job, level, sub, subLevel, own, cur, needed =
        payload:match('^(%d+)|([^|]*)|(%d+)|([^|]*)|(%d+)|(%d+)|(%d+)|(%d+)');
    if not slot then return; end
    S.exp[tonumber(slot)] = { exp = { job = job, level = tonumber(own), cur = tonumber(cur), needed = tonumber(needed) },
                              job = job, level = tonumber(level), sub = sub, subLevel = tonumber(subLevel), at = now() };
end

-- ---------------------------------------------------------------- what to ask next
local function tick(t)
    if S.cfg.visible ~= 'true' or not inWorld() then return; end
    local who = identity();
    if S.who ~= who then   -- another character: another squad
        S.who, S.mates, S.exp, S.tried, S.lastPanel = who, {}, {}, {}, -1000;
    end
    if #S.queue > 0 then return; end
    if t - S.lastPanel > PANEL_EVERY then
        enqueue('/say !squad panel' .. ((S.feed and S.short) and (' all ' .. S.feed:word()) or ''));
        S.lastPanel, S.waitUntil = t, t + 8;
        return;
    end
    if t - S.lastSheet < SHEET_GAP then return; end
    local pick, overdue = nil, 0;
    for _, m in ipairs(S.mates) do
        local e = S.exp[m.slot];
        local last = math.max(e and e.at or -1000, S.tried[m.slot] or -1000);
        local late = (t - last) - (m.out and EVERY_OUT or EVERY_AWAY);
        if late >= 0 and late >= overdue then pick, overdue = m, late; end
    end
    if pick then
        S.lastSheet, S.tried[pick.slot] = t, t;
        enqueue(string.format('/say !squad sheet %d exp', pick.slot));
    end
end

-- ---------------------------------------------------------------- drawing helpers
local function two(a, b)
    if type(a) == 'table' then return tonumber(a[1] or a.x), tonumber(a[2] or a.y); end
    return tonumber(a), tonumber(b);
end

local function textW(text)
    local ok, a = pcall(imgui.CalcTextSize, tostring(text or ''));
    if ok then local w = two(a); if w then return w; end end
    return #tostring(text or '') * 7 * scale();
end

local function avail()
    local ok, a = pcall(imgui.GetContentRegionAvail);
    if ok then local w = two(a); if w then return w; end end
    return 150;
end

local function clip(text, maxW)
    text = tostring(text or '');
    if textW(text) <= maxW then return text; end
    for n = #text - 1, 1, -1 do
        local c = text:sub(1, n) .. '...';
        if textW(c) <= maxW then return c; end
    end
    return '...';
end

-- a tooltip whose text is never read as a printf format
local function tip(text)
    if text == nil or not imgui.IsItemHovered() then return; end
    imgui.BeginTooltip();
    if imgui.TextUnformatted then imgui.TextUnformatted(text); else imgui.Text((text:gsub('%%', '%%%%'))); end
    imgui.EndTooltip();
end

local function commas(n)
    local s = tostring(math.floor(tonumber(n) or 0));
    while true do
        local done;
        s, done = s:gsub('^(-?%d+)(%d%d%d)', '%1,%2');
        if done == 0 then break; end
    end
    return s;
end

-- "WAR 34/NIN 17" (a support job not unlocked yet: "NIN (locked)")
local function jobsText(m, e)
    local x = e and e.exp;
    local job = (x and x.job ~= '' and x.job) or (e and e.job) or m.main;
    local level = tonumber((x and x.level) or m.level) or 0;
    local text = string.format('%s %d', tostring(job), level);
    local sub, subLevel = m.sub, tonumber(m.subLevel) or 0;
    if e and e.sub and e.sub ~= '' then sub, subLevel = e.sub, tonumber(e.subLevel) or 0; end
    if sub and sub ~= '' and sub ~= '-' then
        text = text .. '/' .. tostring(sub) .. (subLevel > 0 and (' ' .. subLevel) or ' (locked)');
    end
    return text;
end

-- ---------------------------------------------------------------- (1.06) the XIUI background
-- The box wears the same window background as XIUI: the theme's picture (addons/XIUI/assets/backgrounds/<theme>-bg.png)
-- with its four corner pieces (-tl, -tr, -bl, -br) on top, laid out the way XIUI lays them out (a 21 px border, 1 px
-- outside the background; the tl, tr and bl pictures hold a 21 px corner and an arm that is stretched along its side).
-- The pictures are read from your XIUI folder, nothing of XIUI is copied here. Without XIUI the box keeps a plain
-- ImGui background.
-- Theme: 'xiui' (default) follows XIUI's party list in the profile your character uses (config/addons/xiui), else one
-- of Window1 - Window8, Plain (the picture without borders) or None (the plain ImGui background).
local ffi, d3d8;
do
    local ok1, m1 = pcall(require, 'ffi'); if ok1 then ffi = m1; end
    local ok2, m2 = pcall(require, 'd3d8'); if ok2 then d3d8 = m2; end
end
local THEMES = { 'xiui', 'Window1', 'Window2', 'Window3', 'Window4', 'Window5', 'Window6', 'Window7', 'Window8', 'Plain', 'None' };
local THEME_LABEL = { xiui = 'Same as XIUI' };
local BORDER, CORNER_UV = 21, 21 / 491;   -- the corner pieces' size, and the corner's share of the 491 px pictures
local textures = {};

local function xiuiDir()
    local base = installPath();
    return base and (base .. 'addons/XIUI/assets/backgrounds/') or nil;
end

local function fileExists(path)
    local f = path and io.open(path, 'rb');
    if f then f:close(); return true; end
    return false;
end

-- one picture as a texture (kept; a picture that is not there is not looked for again)
local function texture(name)
    local t = textures[name];
    if t ~= nil then return t or nil; end
    local ok, result = pcall(function ()
        if ffi == nil or d3d8 == nil then return nil; end
        local path = (xiuiDir() or '') .. name .. '.png';
        if not fileExists(path) then return nil; end
        local device = d3d8.get_device();
        if device == nil then return nil; end
        local out = ffi.new('IDirect3DTexture8*[1]');
        if ffi.C.D3DXCreateTextureFromFileA(device, path, out) ~= 0 or out[0] == nil then return nil; end
        local image = d3d8.gc_safe_release(ffi.cast('IDirect3DTexture8*', out[0]));
        return { image = image, ptr = tonumber(ffi.cast('uint32_t', image)) };
    end);
    textures[name] = (ok and result) or false;
    return textures[name] or nil;
end

-- XIUI's party list theme in the profile this character uses (looked at every 10 seconds)
local function xiuiTheme()
    local t = now();
    if S.xiuiAt and t - S.xiuiAt < 10 then return S.xiuiTheme; end
    S.xiuiAt = t;
    local found = nil;
    pcall(function ()
        local base = installPath() .. 'config/addons/xiui/';
        local profile = 'Default';
        local party = AshitaCore:GetMemoryManager():GetParty();
        local who = tostring(party:GetMemberName(0) or '') .. '_' .. tostring(party:GetMemberServerId(0));
        local f = io.open(base .. who .. '/settings.lua', 'r');
        if f then
            local text = f:read('*a'); f:close();
            profile = text:match('currentProfile"?%]?%s*=%s*"([^"]+)"') or profile;
        end
        f = io.open(base .. 'profiles/' .. profile .. '.lua', 'r');
        if not f then return; end
        local any = nil;
        for line in f:lines() do
            local v = line:match('backgroundName"?%]?%s*=%s*"([^"]+)"');
            if v then
                if line:find('partyListA', 1, true) then found = v; break; end
                any = any or v;
            end
        end
        f:close();
        found = found or any;
    end);
    if found == '-None-' then found = 'None'; end
    S.xiuiTheme = found or 'Window1';   -- (XIUI's own default)
    return S.xiuiTheme;
end

-- the theme in use now: 'None' when the pictures are not there
local function themeNow()
    local th = S.cfg.theme;
    if th == 'xiui' or th == nil or th == '' then th = xiuiTheme(); end
    if th == 'None' or S.bgFailed then return 'None'; end
    if not fileExists((xiuiDir() or '') .. th .. '-bg.png') or ffi == nil or d3d8 == nil then return 'None'; end
    return th;
end

-- the background and its corners over the window's whole rectangle (x, y, w, h: screen pixels)
local function drawBackground(th, x, y, w, h)
    local dl = imgui.GetWindowDrawList and imgui.GetWindowDrawList();
    if dl == nil then return; end
    local bgTint = imgui.GetColorU32({ 1, 1, 1, opacity() });
    local edgeTint = imgui.GetColorU32({ 1, 1, 1, 1 });
    -- (1.08) the clip rectangle is kept inside the screen. Ashita's D3D8 renderer cannot clip to a rectangle that
    -- goes past the screen's edge: the pictures were then stretched over the whole screen when the box was dragged
    -- partly off it. ImGui keeps its own clip rectangles on screen; this one has to be cut to the screen by hand.
    local sw, sh = nil, nil;
    pcall(function () sw, sh = two(imgui.GetIO().DisplaySize); end);
    if not (sw and sh and sw > 0 and sh > 0) and imgui.GetMainViewport then
        pcall(function () sw, sh = two(imgui.GetMainViewport().Size); end);
    end
    local pushed;
    if sw and sh and sw > 0 and sh > 0 then
        local cx1, cy1 = math.max(0, x - 2), math.max(0, y - 2);
        local cx2, cy2 = math.min(sw, x + w + 2), math.min(sh, y + h + 2);
        if cx2 <= cx1 or cy2 <= cy1 then return; end   -- (the box is wholly off the screen)
        pushed = pcall(function () dl:PushClipRect({ cx1, cy1 }, { cx2, cy2 }, false); end);
    else
        -- (the screen's size is not known: cut to the window's own clip rectangle, which ImGui keeps on screen)
        pushed = pcall(function () dl:PushClipRect({ x - 2, y - 2 }, { x + w + 2, y + h + 2 }, true); end);
    end
    if not pushed then return; end   -- (no picture rather than one stretched over the screen)
    local function img(name, p1, p2, uv1, uv2, tint)
        local t = texture(th .. '-' .. name);
        if t then dl:AddImage(t.ptr, p1, p2, uv1, uv2, tint); end
    end
    img('bg', { x, y }, { x + w, y + h }, { 0, 0 }, { 1, 1 }, bgTint);
    if th:match('^Window%d$') then
        local s, off = BORDER, 1;
        local brX, brY = x + w - (s - off), y + h - (s - off);
        local left, top = x - off, y - off;
        local armW, armH = brX - left - s, brY - top - s;
        img('br', { brX, brY }, { brX + s, brY + s }, { 0, 0 }, { 1, 1 }, edgeTint);
        img('tr', { brX, top }, { brX + s, top + s }, { 0, 0 }, { 1, CORNER_UV }, edgeTint);
        if armH > 0 then img('tr', { brX, top + s }, { brX + s, brY }, { 0, CORNER_UV }, { 1, 1 }, edgeTint); end
        img('tl', { left, top }, { left + s, top + s }, { 0, 0 }, { CORNER_UV, CORNER_UV }, edgeTint);
        if armW > 0 then img('tl', { left + s, top }, { brX, top + s }, { CORNER_UV, 0 }, { 1, CORNER_UV }, edgeTint); end
        if armH > 0 then img('tl', { left, top + s }, { left + s, brY }, { 0, CORNER_UV }, { CORNER_UV, 1 }, edgeTint); end
        img('bl', { left, brY }, { left + s, brY + s }, { 0, 0 }, { CORNER_UV, 1 }, edgeTint);
        if armW > 0 then img('bl', { left + s, brY }, { brX, brY + s }, { CORNER_UV, 0 }, { 1, 1 }, edgeTint); end
    end
    pcall(function () dl:PopClipRect(); end);
end

-- ---------------------------------------------------------------- (1.03) the settings strip (right-click the box)
-- Text size, background transparency, and the transparency of the whole box (text and bars too). The text size is
-- applied when the slider is let go: the text growing under the mouse would move the slider while it is dragged.
local function slider(label, id, value, lo, hi, sc)
    imgui.TextColored(COL.dim, label);
    imgui.SameLine(110 * sc, 0);
    if imgui.PushItemWidth then imgui.PushItemWidth(160 * sc); end
    local buf = { value };
    local changed = imgui.SliderInt('##sqexp_' .. id, buf, lo, hi, '%d%%');
    if imgui.PopItemWidth then imgui.PopItemWidth(); end
    local active = imgui.IsItemActive and imgui.IsItemActive() or false;
    return changed, math.floor(tonumber(buf[1]) or value), active;
end

local function optionsStrip(sc)
    if not imgui.SliderInt then
        imgui.TextColored(COL.dim, 'Settings: /sqexp scale, /sqexp opacity, /sqexp alpha');
        return;
    end
    -- text size: held in sizeBuf while dragged, saved when let go
    local size = S.sizeBuf or math.floor(scale() * 100 + 0.5);
    local changed, v, active = slider('Text size', 'size', size, 75, 300, sc);
    if changed then S.sizeBuf = v; end
    if not active and S.sizeBuf then setCfg('scale', S.sizeBuf / 100); S.sizeBuf = nil; end
    tip('How big the text is (100% = normal). Applied when you let go.');
    changed, v = slider('Background', 'bg', math.floor(opacity() * 100 + 0.5), 10, 100, sc);
    if changed then setCfg('opacity', v); end
    tip('How solid the box\'s background is: lower is more see-through.');
    changed, v = slider('Text and bars', 'alpha', math.floor(alpha() * 100 + 0.5), 20, 100, sc);
    if changed then setCfg('alpha', v); end
    tip('How solid everything in the box is, the names and bars too.');
    -- (1.06) the background: XIUI's (its party list's theme), one of its themes, or the plain one
    imgui.TextColored(COL.dim, 'Background look');
    imgui.SameLine(110 * sc, 0);
    local cur = S.cfg.theme ~= '' and S.cfg.theme or 'xiui';
    local function label(t) return THEME_LABEL[t] or t; end
    if imgui.BeginCombo and imgui.Selectable and imgui.EndCombo then
        if imgui.PushItemWidth then imgui.PushItemWidth(160 * sc); end
        if imgui.BeginCombo('##sqexp_theme', label(cur)) then
            for _, t in ipairs(THEMES) do
                if imgui.Selectable(label(t) .. '##sqexp_th' .. t, t == cur) then setCfg('theme', t); S.bgFailed = nil; end
            end
            imgui.EndCombo();
        end
        if imgui.PopItemWidth then imgui.PopItemWidth(); end
    else
        imgui.TextColored(COL.text, label(cur) .. '   (/sqexp theme <name>)');
    end
    if not fileExists((xiuiDir() or '') .. 'Window1-bg.png') then
        tip('XIUI was not found in addons/XIUI: the plain background is used.');
    else
        tip('Same as XIUI: the theme of XIUI\'s party list (now ' .. tostring(xiuiTheme()) .. ').\nPlain: the picture without borders. None: no picture.');
    end
    if imgui.Button('Reset##sqexp_optreset') then
        setCfg('scale', 0.75); setCfg('opacity', 100); setCfg('alpha', 100); S.sizeBuf = nil;
    end
    tip('Back to 75% text, 100% background, 100% text and bars.');
    imgui.SameLine(0, 8);
    if imgui.Button('Done##sqexp_optdone') then S.showOpts = false; end
    imgui.SameLine(0, 8);
    if imgui.Button('Hide box##sqexp_opthide') then
        S.showOpts = false; setCfg('visible', 'false'); say('box hidden. /sqexp shows it again.');
    end
    tip('Hides the box until /sqexp or the next load.');
    imgui.SameLine(0, 10);
    imgui.TextColored(COL.dim, '(right-click the box to open or close this)');
    if imgui.Separator then imgui.Separator(); end
end

-- ---------------------------------------------------------------- the box
local function render()
    if S.cfg.visible ~= 'true' or not inWorld() then return; end
    local sc = scale();
    local cond = S.place and ImGuiCond_Always or ImGuiCond_Once;
    S.place = false;
    imgui.SetNextWindowPos({ tonumber(S.cfg.x) or 240, tonumber(S.cfg.y) or 320 }, cond);
    -- (1.05) the height follows the rows: what the content needed in the last frame (a guess in the first one), held
    -- with a size constraint, so it grows and shrinks with the squad and the settings strip. The width stays the
    -- player's (drag the side or the corner).
    local guessH = math.floor((48 + 24 * math.max(1, #S.mates)) * sc);
    local h = S.autoH or guessH;
    imgui.SetNextWindowSize({ tonumber(S.cfg.w) or math.floor(400 * sc), h }, cond);
    if imgui.SetNextWindowSizeConstraints then imgui.SetNextWindowSizeConstraints({ 200, h }, { 2000, h }); end
    -- (1.06) XIUI's look: no title bar (drag the box anywhere to move it), and with a XIUI theme no ImGui background
    -- or border of its own: the theme's pictures are drawn instead (drawBackground, first thing in the window)
    local th = themeNow();
    if imgui.SetNextWindowBgAlpha then imgui.SetNextWindowBgAlpha(th == 'None' and opacity() or 0); end
    local open = { true };
    -- (1.07) never docked: Ashita's ImGui has docking on, and a window dragged to a screen edge snapped into the
    -- screen's dock space and filled the whole screen. With NoDocking it just moves, off the edge too (ImGui keeps
    -- a small corner on screen so it can be grabbed again). A box docked by an older version is undocked here.
    if imgui.SetNextWindowDockID then pcall(imgui.SetNextWindowDockID, 0, ImGuiCond_Always); end
    local flags = ImGuiWindowFlags_NoCollapse + ImGuiWindowFlags_NoFocusOnAppearing + (ImGuiWindowFlags_NoTitleBar or 0)
        + (ImGuiWindowFlags_NoScrollbar or 0) + (ImGuiWindowFlags_NoScrollWithMouse or 0)
        + (ImGuiWindowFlags_NoDocking or 0);
    local vars = 0;
    if imgui.PushStyleVar then
        if pcall(imgui.PushStyleVar, ImGuiStyleVar_WindowPadding, { 10, 9 }) then vars = vars + 1; end
        if th ~= 'None' and pcall(imgui.PushStyleVar, ImGuiStyleVar_WindowBorderSize, 0) then vars = vars + 1; end
    end
    -- the text at the box's size: the font pushed at the scaled size (ImGui 1.92: PushFont(font, size)), or
    -- SetWindowFontScale on an older ImGui; at 1 nothing is pushed
    local fontPushed = false;
    if sc ~= 1 and imgui.PushFont and imgui.GetFont and imgui.GetFontSize then
        fontPushed = pcall(function () imgui.PushFont(imgui.GetFont(), imgui.GetFontSize() * sc); end);
    end
    local alphaPushed = false;
    if alpha() < 1 and imgui.PushStyleVar and ImGuiStyleVar_Alpha then
        alphaPushed = pcall(imgui.PushStyleVar, ImGuiStyleVar_Alpha, alpha());
    end
    local shown = imgui.Begin('Squad EXP###squadexp_box', open, flags);
    local ok, err = pcall(function ()
        if not shown then return; end
        if sc ~= 1 and not fontPushed and imgui.SetWindowFontScale then imgui.SetWindowFontScale(sc); end
        -- the place and size, kept for the next load
        local wx, wy = two(imgui.GetWindowPos());
        local ww, wh = two(imgui.GetWindowSize());
        -- (1.07) a docked box's place and size are the dock's, not the player's: not kept
        local docked = false;
        if imgui.IsWindowDocked then
            local okD, d = pcall(imgui.IsWindowDocked);
            docked = okD and d == true;
        end
        if ww and ww > 2000 then ww = nil; end   -- (a width from a dock: not kept)
        for key, v in pairs(docked and {} or { x = wx, y = wy, w = ww }) do   -- (1.05: not the height, which follows the rows)
            if v and math.abs(v - (tonumber(S.cfg[key]) or -100000)) >= 1 then setCfg(key, math.floor(v + 0.5)); end
        end
        -- (1.06) the XIUI background, under everything that follows
        if th ~= 'None' and wx and wy and ww and wh then
            local okBg = pcall(drawBackground, th, wx, wy, ww, wh);
            if not okBg then S.bgFailed = true; end   -- (then the plain background, rather than an error every frame)
        end
        -- (1.03) right-click anywhere on the box: its settings strip opens (and closes again)
        if imgui.IsWindowHovered and imgui.IsMouseClicked and imgui.IsWindowHovered() and imgui.IsMouseClicked(1) then
            S.showOpts = not S.showOpts;
        end
        if S.showOpts then optionsStrip(sc); end
        if #S.mates == 0 then
            imgui.TextColored(COL.dim, now() < S.waitUntil and 'Asking the server...' or 'No squad mates yet.');
            return;
        end
        -- the columns: names, jobs (as wide as the widest of each), then the bar in the width that is left
        local nameW, jobW, rows = 0, 0, {};
        for _, m in ipairs(S.mates) do
            local e = S.exp[m.slot];
            local jobs = jobsText(m, e);
            rows[#rows + 1] = { m = m, e = e, jobs = jobs };
            nameW = math.max(nameW, textW(m.name));
            jobW = math.max(jobW, textW(jobs));
        end
        local gap = 10 * sc;
        nameW = math.min(nameW, 110 * sc);
        local startX = (imgui.GetCursorPosX and two(imgui.GetCursorPosX())) or 8;
        local jobX = startX + nameW + gap;
        local barX = jobX + jobW + gap;
        for _, r in ipairs(rows) do
            local m, e = r.m, r.e;
            local x = e and e.exp;
            if imgui.AlignTextToFramePadding then imgui.AlignTextToFramePadding(); end
            imgui.TextColored(m.out and COL.gold or COL.dim, clip(m.name, nameW));
            tip(m.name .. (m.out and '  (out)' or '  (away)'));
            imgui.SameLine(jobX, 0);
            imgui.TextColored(COL.text, r.jobs);
            imgui.SameLine(barX, 0);
            local barW = math.max(50, avail());
            if x then
                local maxed = (x.needed or 0) <= 0;
                local frac = maxed and 1 or math.max(0, math.min(1, (x.cur or 0) / x.needed));
                local overlay = maxed and 'Max level' or (commas(x.cur) .. '/' .. commas(x.needed));
                imgui.PushStyleColor(ImGuiCol_PlotHistogram, COL.exp);
                imgui.PushStyleVar(ImGuiStyleVar_FramePadding, { 4, 1 });
                local okB, errB = pcall(imgui.ProgressBar, frac, { barW, 0 }, overlay);
                imgui.PopStyleVar(1);
                imgui.PopStyleColor(1);
                if not okB then error(errB, 0); end
                tip(maxed and (tostring(x.job) .. ' ' .. tostring(x.level) .. ': max level')
                    or string.format('%s to %s %d', commas(math.max(0, x.needed - x.cur)), tostring(x.job), (x.level or 0) + 1));
            else
                imgui.TextColored(COL.dim, e and 'no EXP reported' or '...');
                tip(e and 'The server sent this mate\'s sheet without EXP.' or 'Asking the server for this mate\'s EXP...');
            end
        end
    end);
    -- (1.05) how high the content was (from the window's top, title bar included), for the next frame's height: where
    -- the cursor stands after the last row, less the spacing below it, plus the window's bottom padding
    if shown and ok and imgui.GetCursorPosY then
        local okY, y = pcall(imgui.GetCursorPosY);
        y = okY and two(y) or nil;
        if y and y > 0 then
            local padY, spaceY = 8, 4;
            if imgui.GetStyle then
                pcall(function ()
                    local st = imgui.GetStyle();
                    padY = select(2, two(st.WindowPadding)) or padY;
                    spaceY = select(2, two(st.ItemSpacing)) or spaceY;
                end);
            end
            S.autoH = math.max(50, math.floor(y - spaceY + padY + 0.5));
        end
    end
    imgui.End();
    if vars > 0 then pcall(imgui.PopStyleVar, vars); end
    if alphaPushed then pcall(imgui.PopStyleVar, 1); end
    if fontPushed then pcall(imgui.PopFont); end
    if not open[1] then setCfg('visible', 'false'); say('box hidden. /sqexp shows it again.'); end
    if not ok then error(err, 0); end
end

-- ---------------------------------------------------------------- events
ashita.events.register('load', 'squadexp_load', function ()
    loadCfg();
    -- (1.02) the box is shown at every load, also when it was hidden last time
    setCfg('visible', 'true');
    say('squadexp ' .. addon.version .. ' loaded. /sqexp shows or hides the box; right-click it for text size and transparency.');
end);

ashita.events.register('unload', 'squadexp_unload', function ()
    if S.dirty then saveCfg(); end
end);

ashita.events.register('d3d_present', 'squadexp_present', function ()
    local t = now();
    tick(t);
    pump(t);
    if S.dirty and t - S.savedAt > 1 then saveCfg(); end
    local ok, err = pcall(render);
    if not ok and not S.renderError then
        S.renderError = true;
        say('the box hit a problem and was hidden: ' .. tostring(err));
        S.cfg.visible = 'false';
    end
end);

ashita.events.register('text_in', 'squadexp_text_in', function (e)
    local text = strip(e.message_modified or e.message);
    -- (read also when another add-on, such as servermenu, has blocked the line already)
    local at = text:find('squadpanel:', 1, true);
    if at then
        e.blocked = true;
        local payload = text:sub(at + 11);
        local lines = S.feed and S.feed:take(payload) or nil;
        if lines == nil then onPanel(payload); return; end
        for _, line in ipairs(lines) do onPanel(line); end
        return;
    end
    local sheetAt = text:find('squadsheet:', 1, true);
    if sheetAt then e.blocked = true; onSheet(text:sub(sheetAt + 11)); return; end
    local expAt = text:find('squadexp:', 1, true);
    if expAt then e.blocked = true; onExp(text:sub(expAt + 9)); return; end
    if e.blocked or now() >= S.hideUntil then return; end
    -- the echo of our own asks, and the generic line the game prints after an add-on's /say
    if text:match('^%.%.%.%s*A command error occurred%.$') or text:match('^!squad') or text:match(':%s*!squad%s') then
        e.blocked = true;
    end
end);

ashita.events.register('command', 'squadexp_command', function (e)
    local args = e.command:args();
    if #args == 0 then return; end
    local first = args[1]:lower();
    if first == '/say' or first == '/s' then seenSay(e.command, now()); return; end
    if first ~= '/sqexp' and first ~= '/squadexp' then return; end
    e.blocked = true;
    local sub = (args[2] or ''):lower();
    if sub == 'show' or sub == 'on' then
        setCfg('visible', 'true');
    elseif sub == 'hide' or sub == 'off' then
        setCfg('visible', 'false');
    elseif sub == 'refresh' then
        S.lastPanel, S.tried, S.lastSheet = -1000, {}, -1000;
        for slot, ex in pairs(S.exp) do ex.at = -1000; end
        setCfg('visible', 'true');
        say('asking the server again.');
    elseif sub == 'scale' then
        local v = tonumber(args[3] or '');
        if v then setCfg('scale', math.max(0.75, math.min(3, v))); end
        say(string.format('text size: %.2f   (/sqexp scale <0.75-3>)', scale()));
    elseif sub == 'opacity' then
        local v = tonumber(args[3] or '');
        if v then setCfg('opacity', math.floor(math.max(10, math.min(100, v)))); end
        say(string.format('background opacity: %d%%   (/sqexp opacity <10-100>)', math.floor(opacity() * 100 + 0.5)));
    elseif sub == 'theme' then
        -- (1.06) /sqexp theme xiui | window1-8 | plain | none
        local want, pick = (args[3] or ''):lower(), nil;
        for _, t in ipairs(THEMES) do if t:lower() == want then pick = t; end end
        if pick then setCfg('theme', pick); S.bgFailed = nil; end
        say('background: ' .. (THEME_LABEL[S.cfg.theme] or S.cfg.theme) .. '   (/sqexp theme xiui | window1-8 | plain | none)');
    elseif sub == 'alpha' then
        local v = tonumber(args[3] or '');
        if v then setCfg('alpha', math.floor(math.max(20, math.min(100, v)))); end
        say(string.format('text and bars: %d%%   (/sqexp alpha <20-100>)', math.floor(alpha() * 100 + 0.5)));
    elseif sub == 'reset' then
        setCfg('x', ''); setCfg('y', ''); setCfg('w', ''); setCfg('h', ''); setCfg('visible', 'true');
        S.place = true;
        say('the box is back in its first place and size.');
    elseif sub == 'help' then
        say('/sqexp  show or hide  |  /sqexp refresh  |  /sqexp scale <0.75-3>  |  /sqexp opacity <10-100>  |  /sqexp alpha <20-100>  |  /sqexp theme xiui|window1-8|plain|none  |  /sqexp reset   (or right-click the box)');
    else
        setCfg('visible', S.cfg.visible == 'true' and 'false' or 'true');
    end
end);
