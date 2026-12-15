--[[
weather 1.0  (XI: Forever Offline, 2026-11-28)

Vana'diel's weather in a window, like the XIFO app's Weather page: a pixel TV map of Vana'diel with the likeliest
weather at 22 places, Biscuit (a pitbull in a blazer, the add-on's own newscaster) pointing them out and reading the
report, a news ticker, the weather where you stand (live, from the game), a 5-day forecast for 55 places and a
Weather Hunt (where is Thunder likeliest in the next days).

  /weather              the window, open / shut          /weather show, /weather hide
  /weather button       a small Weather button on screen that opens and shuts the window, on / off (it stays
                        where you drag it, and stays on until you turn it off)
  /weather size N       how big the map is drawn: 1.5, 2 (default), 2.5 or 3

The odds are the server's own: every zone's 2160-day weather pattern (sql/zone_weather.sql, in tables.bin) and the
way the server rolls it every few minutes: 50% the day's usual weather, 35% the common one, 15% the rare one, and
outside towns calm weather becomes fog from 2:00 to 7:00. Vana'diel time is worked out from the PC's clock, as the
server (on the same PC) does. The weather where you are comes from the game itself (the zone-in and weather-change
packets), so it is what you see, not a guess.

The launcher copies this add-on into Ashita but does not start it: it is off until a player turns it on in
OPTIONS > Addons (or types /addon load weather). Nothing is sent to the game server and nothing leaves the PC.
data.lua, tables.bin, assets\map.png and assets\icons.png are made by dev/weather/build_weather_addon.py from the
XIFO app (src/weather, assets/weather); assets\newsdog.png (Biscuit) by dev/weather/make_newsdog.py.
]]

addon.name    = 'weather';
addon.author  = 'XI: Forever Offline';
addon.version = '1.0';
addon.desc    = "Vana'diel weather with Biscuit the newsdog: a pixel TV map, the live weather where you are, 5-day forecasts and a Weather Hunt.";
addon.link    = 'https://xiforever.com';

require('common');
local imgui = require('imgui');

-----------------------------------------------------------------------
-- paths and parts
-----------------------------------------------------------------------
local HERE = (addon.path or debug.getinfo(1, 'S').source:sub(2):gsub('[^\\/]*$', ''));
if not HERE:match('[\\/]$') then HERE = HERE .. '\\'; end
local ASSETS = HERE .. 'assets\\';

local function part(name)
    local ok, mod = pcall(dofile, HERE .. name .. '.lua');
    if not ok or mod == nil then error('weather: ' .. name .. '.lua could not be loaded: ' .. tostring(mod), 0); end
    return mod;
end
local gfx = part('gfx');
local D = part('data');

local function has(name) return type(imgui[name]) == 'function'; end
local function G(name) return rawget(_G, name); end

local function say(text)
    print('\31\200[\31\05Weather\31\200]\30\01 ' .. text);
end

local function configDir()
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' or base == '' then return nil; end
    if not base:match('[\\/]$') then base = base .. '\\'; end
    return base .. 'config\\addons\\weather\\';
end

local function makeDir(path)
    if ashita and ashita.fs and ashita.fs.create_directory then pcall(ashita.fs.create_directory, path); end
end

-----------------------------------------------------------------------
-- the weather tables and how the server rolls them (the app's src/weather/engine.ts, line for line)
-----------------------------------------------------------------------
local BASE = 1009810800;     -- the Vana'diel epoch, seconds since 1970 (Earth 2002-01-01 00:00 JST)
local CYCLE = D.cycle;
local NAMES = { [0] = 'Clear', 'Sunshine', 'Clouds', 'Fog', 'Hot Spell', 'Heat Wave', 'Rain', 'Squall', 'Dust Storm', 'Sand Storm', 'Wind',
                'Gales', 'Snow', 'Blizzards', 'Thunder', 'Thunderstorms', 'Auroras', 'Stellar Glare', 'Gloom', 'Darkness' };
local ELEMENTS = { [0] = 'Fire', 'Water', 'Earth', 'Wind', 'Ice', 'Lightning', 'Light', 'Dark' };
local ELEMENT_COLORS = { [0] = '#FF6A3D', '#4EA2FF', '#D9A441', '#5FD36B', '#9FE8FF', '#C58BFF', '#FFF2A8', '#A898D8' };
local DAYS = { [0] = 'Firesday', 'Earthsday', 'Watersday', 'Windsday', 'Iceday', 'Lightningday', 'Lightsday', 'Darksday' };
local DAY_ELEMENT = { [0] = 0, 2, 1, 3, 4, 5, 6, 7 };

local function elementOf(w) return w >= 4 and math.floor((w - 4) / 2) or -1; end
local function isDouble(w) return w >= 4 and (w - 4) % 2 == 1; end

local TABLES = nil;
local function loadTables()
    if TABLES then return TABLES; end
    local f = io.open(HERE .. 'tables.bin', 'rb');
    if not f then error('weather: tables.bin is missing', 0); end
    local data = f:read('*a');
    f:close();
    if #data ~= D.tables * CYCLE * 2 then error('weather: tables.bin is not the right size', 0); end
    TABLES = data;
    return TABLES;
end

local function entry(zone, dayNo)
    local t = loadTables();
    local d = dayNo % CYCLE;
    local at = (zone.table * CYCLE + d) * 2 + 1;
    local lo, hi = t:byte(at, at + 1);
    return lo + hi * 256;
end

-- the day's three weathers, merged into odds, likeliest first: { { wx, pct }, ... }
local function oddsFor(zone, dayNo)
    local v = entry(zone, dayNo);
    local add, order = {}, {};
    local function put(w, p)
        if add[w] == nil then add[w] = 0; order[#order + 1] = w; end
        add[w] = add[w] + p;
    end
    put(math.floor(v / 1024), 50);
    put(math.floor(v / 32) % 32, 35);
    put(v % 32, 15);
    local out = {};
    for _, w in ipairs(order) do out[#out + 1] = { wx = w, pct = add[w] }; end
    table.sort(out, function(a, b) if a.pct ~= b.pct then return a.pct > b.pct; end return a.wx < b.wx; end);
    return out;
end

-- at an hour: outside towns, 2:00-7:00 turns calm weather (clear, sunshine, clouds, fog) into fog, as the server does
local function oddsAt(zone, dayNo, hour)
    local o = oddsFor(zone, dayNo);
    if zone.town or hour < 2 or hour >= 7 then return o; end
    local fog, rest = 0, {};
    for _, c in ipairs(o) do
        if c.wx < 4 then fog = fog + c.pct; else rest[#rest + 1] = c; end
    end
    if fog == 0 then return o; end
    table.insert(rest, 1, { wx = 3, pct = fog });
    table.sort(rest, function(a, b) if a.pct ~= b.pct then return a.pct > b.pct; end return a.wx < b.wx; end);
    return rest;
end

local function hunt(el, fromDay, days, double)
    local res = {};
    for _, z in ipairs(D.zones) do
        for d = 0, days - 1 do
            for _, c in ipairs(oddsFor(z, fromDay + d)) do
                if elementOf(c.wx) == el and (not double or isDouble(c.wx)) then
                    res[#res + 1] = { zone = z, day = fromDay + d, pct = c.pct, wx = c.wx };
                end
            end
        end
    end
    table.sort(res, function(a, b)
        if a.pct ~= b.pct then return a.pct > b.pct; end
        if a.day ~= b.day then return a.day < b.day; end
        return a.zone.name < b.zone.name;
    end);
    return res;
end

local ZONE_BY_ID = {};
for _, z in ipairs(D.zones) do ZONE_BY_ID[z.id] = z; end
local AREAS = {};
do
    local seen = {};
    for _, z in ipairs(D.zones) do
        if not seen[z.area] then seen[z.area] = true; AREAS[#AREAS + 1] = z.area; end
    end
end

-- seconds since 1970 with a fraction (the ticker and the typing want more than whole seconds)
local clock0, time0 = os.clock(), os.time();
local function now()
    local t = time0 + (os.clock() - clock0);
    if math.abs(t - os.time()) > 1.5 then clock0, time0 = os.clock(), os.time(); t = time0; end
    return t;
end

local function vanaClock(t)
    local vmin = ((t or now()) - BASE) / 60 * 25;
    local dayNo = math.floor(vmin / 1440);
    local inDay = vmin - dayNo * 1440;
    return { dayNo = dayNo, hour = math.floor(inDay / 60), minute = math.floor(inDay % 60), weekday = dayNo % 8 };
end
local function dayStart(dayNo) return BASE + dayNo * 1440 * 60 / 25; end

local function fromNow(t)
    local m = math.floor((t - now()) / 60 + 0.5);
    if m <= 0 then return 'now'; end
    if m < 60 then return 'in ' .. m .. 'm'; end
    return string.format('in %dh %02dm', math.floor(m / 60), m % 60);
end

-----------------------------------------------------------------------
-- what the window knows
-----------------------------------------------------------------------
local W = {
    open = { false },
    cfg = { size = 2, button = false, bx = nil, by = nil, zone = 238, el = 5, double = false },
    live = { zone = nil, wx = nil, at = 0 },     -- the weather where you stand, from the game
    area = nil,
    step = 1, loop = 0, segAt = 0, jump = nil,   -- the running report
    resize = nil,
};
local SIZES = { 1.5, 2, 2.5, 3 };

local function loadSettings()
    local dir = configDir();
    local f = dir and io.open(dir .. 'settings.txt', 'r');
    if not f then return; end
    for line in f:lines() do
        local k, v = line:match('^%s*(%w+)%s*=%s*(.-)%s*$');
        if k == 'size' then W.cfg.size = math.max(1.5, math.min(3, tonumber(v) or 2));
        elseif k == 'button' then W.cfg.button = (v == 'on');
        elseif k == 'bx' then W.cfg.bx = tonumber(v);
        elseif k == 'by' then W.cfg.by = tonumber(v);
        elseif k == 'zone' then W.cfg.zone = ZONE_BY_ID[tonumber(v) or 0] and tonumber(v) or 238;
        elseif k == 'element' then W.cfg.el = math.max(0, math.min(7, tonumber(v) or 5));
        elseif k == 'double' then W.cfg.double = (v == 'on'); end
    end
    f:close();
end

local function saveSettings()
    local dir = configDir();
    if not dir then return; end
    makeDir(dir);
    local f = io.open(dir .. 'settings.txt', 'w');
    if not f then return; end
    f:write('size = ' .. tostring(W.cfg.size) .. '\n');
    f:write('button = ' .. (W.cfg.button and 'on' or 'off') .. '\n');
    if W.cfg.bx then f:write('bx = ' .. tostring(math.floor(W.cfg.bx)) .. '\nby = ' .. tostring(math.floor(W.cfg.by or 0)) .. '\n'); end
    f:write('zone = ' .. tostring(W.cfg.zone) .. '\n');
    f:write('element = ' .. tostring(W.cfg.el) .. '\n');
    f:write('double = ' .. (W.cfg.double and 'on' or 'off') .. '\n');
    f:close();
end

-----------------------------------------------------------------------
-- the live weather: the zone-in packet (0x00A: zone at 0x30, weather at 0x68) and the weather-change packet
-- (0x057: weather at 0x08); the zone also from the party list when the add-on is loaded in the middle of a zone
-----------------------------------------------------------------------
local function u16(data, at)
    local a, b = data:byte(at + 1, at + 2);
    if a == nil or b == nil then return nil; end
    return a + b * 256;
end

local function u32(data, at)
    local lo, hi = u16(data, at), u16(data, at + 2);
    if lo == nil or hi == nil then return nil; end
    return lo + hi * 65536;
end

local function myZone()
    local ok, z = pcall(function() return AshitaCore:GetMemoryManager():GetParty():GetMemberZone(0); end);
    if ok and type(z) == 'number' and z > 0 then return z; end
    return nil;
end

local function zoneName(id)
    if id == nil then return nil; end
    if ZONE_BY_ID[id] then return ZONE_BY_ID[id].name; end
    local ok, s = pcall(function() return AshitaCore:GetResourceManager():GetString('zones.names', id); end);
    if ok and type(s) == 'string' and s ~= '' then return s; end
    return 'Zone ' .. tostring(id);
end

local function onPacket(id, data)
    if type(data) ~= 'string' then return; end
    if id == 0x00A then
        local zone, wx = u32(data, 0x30), u16(data, 0x68);
        if zone and zone > 0 and zone < 1000 then
            W.live.zone = zone;
            W.live.wx = (wx and wx <= 19) and wx or nil;
            W.live.at = now();
        end
    elseif id == 0x057 then
        local wx = u16(data, 0x08);
        if wx and wx <= 19 then
            W.live.wx = wx;
            W.live.zone = W.live.zone or myZone();
            W.live.at = now();
        end
    end
end

-----------------------------------------------------------------------
-- what the report says
-----------------------------------------------------------------------
local QUIPS = {
    [-1] = { 'A fine day for adventuring.', 'Perfect weather for a walk. Walk? WALK?!', 'Nothing to worry about out there.' },
    [0] = { 'Bring something cold to drink.', 'Fire elementals are out in this.', 'Hot enough to roast a crawler.' },
    [1] = { "Don't forget an umbrella.", 'Water elementals are out splashing.', 'Puddles everywhere. I love puddles!' },
    [2] = { 'Cover your eyes out there.', 'Earth elementals are stirring.', 'Sand gets into everything.' },
    [3] = { 'Hold on to your hat.', 'Air elementals ride the breeze.', 'Perfect for flying a kite.' },
    [4] = { 'Bundle up.', 'Ice elementals are out. Brrr.', 'Watch your footing on the ice.' },
    [5] = { 'Stay off the hilltops.', 'Thunder elementals are crackling.', "I'll be under the bed if anyone needs me." },
    [6] = { 'Pretty lights tonight.', 'Light elementals are glowing.', 'Sunglasses recommended.' },
    [7] = { 'Keep a lantern handy.', 'Dark elementals are lurking.', 'Spooky out there.' },
};
local INTROS = { "Goood evening, Vana'diel! Biscuit here with your weather. Arf!", "It's Biscuit, live from the weather tower in Jeuno!",
                 "Woof! Time for the weather around Vana'diel. I'm Biscuit." };
local OUTROS = { "And that's the weather. Safe travels, adventurers! Arf!", 'Biscuit, signing off. Belly rubs welcome.',
                 'Remember: the odds are the odds. Even good boys get rained on.' };
local function pick(list, seed) return list[(math.abs(math.floor(seed)) % #list) + 1]; end

local function report(z, dayNo, hour, seed)
    local o = oddsAt(z, dayNo, hour);
    local top = o[1];
    local el = elementOf(top.wx);
    local s = z.name .. ': ' .. NAMES[top.wx]:lower() .. ', ' .. (top.pct >= 100 and 'all day' or (tostring(top.pct) .. '% chance')) .. '.';
    if el < 0 then
        for _, c in ipairs(o) do
            if elementOf(c.wx) >= 0 then
                return s .. ' But watch for ' .. NAMES[c.wx]:lower() .. ' (' .. tostring(c.pct) .. '%)! ' .. pick(QUIPS[elementOf(c.wx)], seed);
            end
        end
    end
    return s .. ' ' .. pick(QUIPS[el] or QUIPS[-1], seed);
end

-- (text goes to the draw list and the chat log as it is, never through a printf format, so a "%" is safe)
local function tickerText(dayNo, hour)
    local bits = { 'TODAY IS ' .. DAYS[dayNo % 8]:upper(), 'TOMORROW: ' .. DAYS[(dayNo + 1) % 8]:upper() };
    for el = 0, 7 do
        local h = hunt(el, dayNo, 1, false)[1];
        if h then bits[#bits + 1] = NAMES[h.wx]:upper() .. ' ' .. h.pct .. '% IN ' .. h.zone.name:upper(); end
    end
    if hour < 7 then bits[#bits + 1] = 'MORNING FOG OUTSIDE TOWNS UNTIL 7:00'; end
    bits[#bits + 1] = 'THE SERVER ROLLS THE WEATHER AGAIN EVERY FEW MINUTES';
    return table.concat(bits, '   *   ') .. '   *   ';
end

-----------------------------------------------------------------------
-- drawing helpers
-----------------------------------------------------------------------
local U = { k = 1, ids = 0 };
local C = {
    bg = '#14121E', bar = '#24203A', red = '#E8323A', yellow = '#FFE36A', cap = '#1E3A8C', white = '#FFFFFF', dim = '#A8A4C0',
    card = '#1C1930', cardEdge = '#3A3550', chip = '#24203A', chipOn = '#C9A048', chipText = '#E9ECF7', chipTextOn = '#241800',
    line = 'rgba(140,150,200,0.18)',
};

local function px(n) return n * U.k; end

-- an invisible button over a box (nothing happens while the window lays itself out)
local function hit(x, y, w, h)
    U.ids = U.ids + 1;
    if gfx.dry then return false; end
    imgui.SetCursorScreenPos({ x, y });
    local clicked = imgui.InvisibleButton('##wx' .. U.ids, { math.max(1, w), math.max(1, h) });
    return clicked, (has('IsItemHovered') and imgui.IsItemHovered()) or false;
end

local ICON_TEX = ASSETS .. 'icons.png';
local DOG_TEX = ASSETS .. 'newsdog.png';
local DOG = { w = 2048, h = 512, fw = 256, fh = 320, cols = 7, cw = 256, ch = 320, ox = 0, oy = 0 };   -- 7 frames, 64x80 at 4x
local DOG_FRAMES = { idle0 = 0, idle1 = 1, talk0 = 2, talk1 = 3, point0 = 4, point1 = 5, cheer = 6 };
local DOG_AT, DOG_SCALE = { x = 261, y = 162 }, 0.78;   -- his feet on the map grid; drawn a little smaller than 1:1
local MAP_TEX = ASSETS .. 'map.png';

-- Fit the measured caption close to its marker without covering another station,
-- the inset or the presenter. Coordinates are grid pixels, independent of zoom.
local function captionAt(s, w, h)
    local function clear(x, y)
        if x < 1 or y < 1 or x + w > D.map.w - 1 or y + h > D.map.h - 1 then return false; end
        if x + w > D.inset.x0 - 1 and y < D.inset.y1 + 8 then return false; end
        if x + w > DOG_AT.x - 32 * DOG_SCALE and y + h > DOG_AT.y - 80 * DOG_SCALE then return false; end
        for _, p in ipairs(D.stations) do
            if p.x + 9 > x and p.x - 9 < x + w and p.y + 9 > y and p.y - 9 < y + h then return false; end
        end
        return true;
    end
    if s.key == 'ahturhgan' then
        return D.inset.x0 - 4 - w, (D.inset.y0 + D.inset.y1 - h) / 2;
    end
    local left = s.x - w / 2;
    local above, below = s.y - h - 13, s.y + 13;
    local side = s.y - h / 2;
    if clear(left, above) then return left, above; end
    if clear(left, below) then return left, below; end
    if clear(s.x - w - 13, side) then return s.x - w - 13, side; end
    if clear(s.x + 13, side) then return s.x + 13, side; end
    -- The central stations are tightly packed. Use the clear water south of them.
    return 142 - w / 2, 149 - h / 2;
end

local function icon(wx, x, y, size, beat)
    local tex = gfx.tex(ICON_TEX);
    if not tex then return; end
    gfx.sprite(tex, D.icon, wx * 2 + (beat % 2), x, y, x + size, y + size);
end

-- a choice pill; returns its width and whether it was clicked
local function chip(x, y, label, on, colour)
    local h = px(22);
    local w = gfx.width(label, px(13), on) + px(18);
    local clicked, hover = hit(x, y, w, h);
    local fill = on and (colour or C.chipOn) or (hover and '#322C4C' or C.chip);
    gfx.rect(x, y, x + w, y + h, gfx.col(fill), h / 2);
    if not on then gfx.frame(x + 2, y, x + w - 2, y + 1, gfx.col(C.cardEdge)); end
    gfx.text(x + px(9), y + (h - px(13) * 1.15) / 2, gfx.col(on and C.chipTextOn or C.chipText), label, px(13), on);
    return w, clicked;
end

-- chips that wrap; returns the height used
local function chipRow(x, y, w, items, isOn, onClick, colourOf)
    local cx, cy = x, y;
    local h = px(22);
    for i, it in ipairs(items) do
        local cw = gfx.width(it, px(13), isOn(i, it)) + px(18);
        if cx > x and cx + cw > x + w then cx, cy = x, cy + h + px(5); end
        local _, clicked = chip(cx, cy, it, isOn(i, it), colourOf and colourOf(i, it) or nil);
        if clicked then onClick(i, it); end
        cx = cx + cw + px(5);
    end
    return cy + h - y;
end

local function section(x, y, w, title)
    gfx.rect(x, y, x + w, y + px(26), gfx.col(C.bar), 4);
    gfx.text(x + px(10), y + px(5), gfx.col(C.yellow), title, px(14), true);
    return px(26);
end

-----------------------------------------------------------------------
-- the broadcast: header, live strip, map, report, ticker
-----------------------------------------------------------------------
local function broadcast(x, y, w, vc, beat)
    local y0 = y;
    local S = w / D.map.w;
    -- header
    gfx.rect(x, y, x + w, y + px(26), gfx.col(C.bar), 6);
    gfx.rect(x, y + px(24), x + w, y + px(26), gfx.col(C.red));
    local lw = gfx.width('LIVE', px(12), true) + px(18);
    gfx.rect(x + px(6), y + px(5), x + px(6) + lw, y + px(20), gfx.col('#B01822'), 2);
    gfx.rect(x + px(10), y + px(10), x + px(15), y + px(15), gfx.col(C.white, beat % 2 == 0 and 1 or 0.35), 3);
    gfx.text(x + px(18), y + px(5), gfx.col(C.white), 'LIVE', px(12), true);
    gfx.text(x + px(14) + lw, y + px(4), gfx.col(C.yellow), "VANA'DIEL WEATHER", px(15), true);
    local clock = DAYS[vc.weekday] .. string.format(' %02d:%02d', vc.hour, vc.minute);
    gfx.text(x + w - px(8) - gfx.width(clock, px(13)), y + px(5), gfx.col(ELEMENT_COLORS[DAY_ELEMENT[vc.weekday]]), clock, px(13));
    y = y + px(28);

    -- where you are
    local hereZone = W.live.zone or myZone();
    local hereLine;
    local hereWx;
    if hereZone then
        local z = ZONE_BY_ID[hereZone];
        if W.live.wx ~= nil and W.live.zone == hereZone then
            hereWx = W.live.wx;
            hereLine = 'Here in ' .. zoneName(hereZone) .. ': ' .. NAMES[hereWx] .. ' (live)';
        elseif z then
            local o = oddsAt(z, vc.dayNo, vc.hour)[1];
            hereWx = o.wx;
            hereLine = 'Here in ' .. zoneName(hereZone) .. ': likeliest ' .. NAMES[o.wx]:lower() .. ' (' .. o.pct .. '%). Live weather shows at the next change.';
        else
            hereLine = 'Here in ' .. zoneName(hereZone) .. ': the live weather shows at the next change or zone.';
        end
    else
        hereLine = 'Log in to see the weather where you are.';
    end
    local hh = px(26);
    gfx.rect(x, y, x + w, y + hh, gfx.col('#1A2A50'), 4);
    local tx = x + px(8);
    if hereWx then
        icon(hereWx, x + px(5), y + px(3), px(20), beat);
        tx = x + px(30);
    end
    gfx.text(tx, y + px(6), gfx.col(C.white), gfx.fit(hereLine, px(13), x + w - tx - px(6)), px(13));
    y = y + hh + px(4);

    -- the map
    local mh = D.map.h * S;
    local tex = gfx.tex(MAP_TEX);
    if tex then
        gfx.image(tex, x, y, x + w, y + mh, 0, 0, D.map.w * D.map.up / D.map.texW, D.map.h * D.map.up / D.map.texH);
    else
        gfx.rect(x, y, x + w, y + mh, gfx.col('#1F55AA'));
    end
    local tint = (vc.hour >= 20 or vc.hour < 4) and 'rgba(6,10,50,0.42)' or vc.hour >= 17 and 'rgba(120,40,110,0.18)'
        or vc.hour < 6 and 'rgba(80,60,150,0.2)' or nil;
    if tint then gfx.rect(x, y, x + w, y + mh, gfx.col(tint)); end
    local ins = D.inset;
    local il = 'AHT URHGAN';
    local insetSize = math.max(10, 5.5 * S);
    gfx.shadowed(x + (ins.x0 + ins.x1) / 2 * S - gfx.width(il, insetSize, true) / 2, y + (ins.y1 + 1) * S, gfx.col('#F2E3A6'), gfx.col('#0E2A5C'), il, insetSize, true);

    -- the running report: hello, eight places, goodbye; a new order each loop
    local seg = W.segments;
    local cur = W.jump or (seg and seg[W.step]) or nil;
    local hi = cur and cur.station or nil;
    for i, s in ipairs(D.stations) do
        local z = ZONE_BY_ID[s.zone];
        if z then
            local top = oddsAt(z, vc.dayNo, vc.hour)[1];
            local on = hi == i;
            local mine = W.cfg.zone == s.zone;
            local k = on and 19 or 15;
            local ix, iy = x + (s.x - k / 2) * S, y + (s.y - k / 2) * S;
            local clicked, hover = hit(ix, iy, k * S, k * S);
            if on then
                gfx.rect(ix - 3, iy - 3, ix + k * S + 3, iy + k * S + 3, gfx.col(C.yellow, 0.9), k * S);
                gfx.rect(ix - 1, iy - 1, ix + k * S + 1, iy + k * S + 1, gfx.col('#14121E', 0.6), k * S);
            elseif mine or hover then
                gfx.rect(ix - 2, iy - 2, ix + k * S + 2, iy + k * S + 2, gfx.col(C.white, 0.28), k * S);
            end
            icon(top.wx, ix, iy, k * S, beat + i);
            if clicked then
                W.cfg.zone = s.zone;
                W.area = z.area;
                saveSettings();
                W.jump = { station = i, text = report(z, vc.dayNo, vc.hour, math.floor(now()) % 97), at = now() };
            end
        end
    end
    if hi and D.stations[hi] then
        local s = D.stations[hi];
        local name = (ZONE_BY_ID[s.zone] and ZONE_BY_ID[s.zone].name or ''):upper();
        local size = math.max(12, 6.5 * S);
        local tw, th = gfx.width(name, size, true) + 5 * S, size + 3 * S;
        local gx, gy = captionAt(s, tw / S, th / S);
        local lx, ly = x + gx * S, y + gy * S;
        gfx.rect(lx, ly, lx + tw, ly + th, gfx.col(C.bg));
        gfx.frame(lx, ly, lx + tw, ly + th, gfx.col(C.yellow), 1);
        gfx.text(lx + 2.5 * S, ly + 1.2 * S, gfx.col(C.white), name, size, true);
    end
    -- Biscuit: talks while his line is typed, points at the place he reads, cheers when he signs off
    local dogTex = gfx.tex(DOG_TEX);
    if dogTex and cur then
        local typed = (now() - (cur.at or W.segAt)) / 0.028;
        local talking = typed < #cur.text;
        local flap = math.floor(now() / 0.17) % 2;
        local f;
        if cur.station then f = (talking and flap == 1) and 'point1' or 'point0';
        elseif cur.outro and not talking then f = 'cheer';
        elseif talking then f = flap == 1 and 'talk1' or 'talk0';
        else f = beat % 2 == 1 and 'idle1' or 'idle0'; end
        local dw, dh = 64 * DOG_SCALE * S, 80 * DOG_SCALE * S;
        local dx, dy = x + DOG_AT.x * S - dw / 2, y + DOG_AT.y * S - dh;
        gfx.clip(x, y, x + w, y + mh);
        gfx.sprite(dogTex, DOG, DOG_FRAMES[f], dx, dy, dx + dw, dy + dh);
        gfx.clip(nil);
    end
    y = y + mh;

    -- the caption (three lines kept free, so the window does not jump as the lines change)
    local ch = px(58);
    gfx.rect(x, y, x + w, y + ch, gfx.col(C.cap));
    gfx.rect(x, y, x + w, y + px(2), gfx.col(C.yellow));
    if cur then
        local typed = math.floor((now() - (cur.at or W.segAt)) / 0.028);
        local text = cur.text:sub(1, math.min(#cur.text, math.max(0, typed)));
        if typed < #cur.text and beat % 2 == 0 then text = text .. '_'; end
        -- wrap by words
        local lines, line = {}, '';
        local maxw = w - px(16) - gfx.width('BISCUIT: ', px(14), true);
        for word in text:gmatch('%S+') do
            local try = line == '' and word or (line .. ' ' .. word);
            if gfx.width(try, px(14)) > maxw and line ~= '' then lines[#lines + 1] = line; line = word; else line = try; end
        end
        if line ~= '' then lines[#lines + 1] = line; end
        local who = 'BISCUIT: ';
        local ww = gfx.width(who, px(14), true);
        gfx.text(x + px(8), y + px(5), gfx.col(C.yellow), who, px(14), true);
        for i = 1, math.min(3, #lines) do
            gfx.text(x + px(8) + ww, y + px(5) + (i - 1) * px(17), gfx.col(C.white), lines[i], px(14));
        end
    end
    y = y + ch;

    -- the ticker
    local th = px(20);
    gfx.rect(x, y, x + w, y + th, gfx.col(C.yellow), 0);
    local tag = 'WEATHER NEWS';
    local tagw = gfx.width(tag, px(12), true) + px(12);
    local tt = tickerText(vc.dayNo, vc.hour);
    local ttw = gfx.width(tt, px(12), true);
    local off = ttw > 0 and ((now() * px(40)) % ttw) or 0;
    gfx.clip(x + tagw, y, x + w, y + th);
    gfx.text(x + tagw - off, y + px(3), gfx.col('#14121E'), tt, px(12), true);
    gfx.text(x + tagw - off + ttw, y + px(3), gfx.col('#14121E'), tt, px(12), true);
    gfx.clip(nil);
    gfx.rect(x, y, x + tagw, y + th, gfx.col(C.red));
    gfx.text(x + px(6), y + px(3), gfx.col(C.white), tag, px(12), true);
    y = y + th;
    return y - y0;
end

-----------------------------------------------------------------------
-- the forecast and the hunt
-----------------------------------------------------------------------
local function forecast(x, y, w, vc, beat)
    local y0 = y;
    local z = ZONE_BY_ID[W.cfg.zone] or D.zones[1];
    W.area = W.area or z.area;
    y = y + section(x, y, w, '5-day forecast: ' .. z.name) + px(6);
    y = y + chipRow(x, y, w, AREAS, function(_, a) return a == W.area; end, function(_, a) W.area = a; end) + px(6);
    local inArea, names = {}, {};
    for _, zz in ipairs(D.zones) do
        if zz.area == W.area then inArea[#inArea + 1] = zz; names[#names + 1] = zz.name; end
    end
    y = y + chipRow(x, y, w, names, function(i) return inArea[i].id == W.cfg.zone; end,
        function(i) W.cfg.zone = inArea[i].id; saveSettings(); end) + px(10);

    -- right now
    local o = oddsAt(z, vc.dayNo, vc.hour);
    icon(o[1].wx, x, y, px(44), beat);
    gfx.text(x + px(54), y, gfx.col(C.white), string.format('Right now (%02d:00)', vc.hour), px(14), true);
    local ry = y + px(20);
    for _, c in ipairs(o) do
        icon(c.wx, x + px(54), ry, px(16), beat);
        local el = elementOf(c.wx);
        gfx.text(x + px(74), ry, gfx.col(el >= 0 and ELEMENT_COLORS[el] or C.chipText), NAMES[c.wx], px(13));
        local p = tostring(c.pct) .. '%';
        gfx.text(x + w - gfx.width(p, px(13), true), ry, gfx.col(C.white), p, px(13), true);
        ry = ry + px(18);
    end
    if not z.town and vc.hour < 7 then
        gfx.text(x + px(54), ry, gfx.col(C.dim), 'Morning fog until 7:00 outside towns.', px(12));
        ry = ry + px(16);
    end
    y = math.max(y + px(48), ry) + px(8);

    -- five days
    local gap = px(6);
    local cw = (w - gap * 4) / 5;
    local chh = px(118);
    for i = 0, 4 do
        local d = vc.dayNo + i;
        local cx = x + i * (cw + gap);
        gfx.rect(cx, y, cx + cw, y + chh, gfx.col(C.card), 6);
        gfx.frame(cx, y, cx + cw, y + chh, gfx.col(C.cardEdge), 1);
        local wd = d % 8;
        gfx.text(cx + px(6), y + px(5), gfx.col(ELEMENT_COLORS[DAY_ELEMENT[wd]]), gfx.fit(i == 0 and 'Today' or DAYS[wd], px(13), cw - px(10), true), px(13), true);
        gfx.text(cx + px(6), y + px(21), gfx.col(C.dim), gfx.fit(i == 0 and DAYS[wd] or fromNow(dayStart(d)), px(11), cw - px(10)), px(11));
        local od = oddsFor(z, d);
        local isz = math.min(px(36), cw - px(16));
        icon(od[1].wx, cx + (cw - isz) / 2, y + px(38), isz, beat + i);
        local nm = gfx.fit(NAMES[od[1].wx], px(12), cw - px(8));
        gfx.text(cx + (cw - gfx.width(nm, px(12))) / 2, y + px(40) + isz, gfx.col(C.white), nm, px(12));
        local oy = y + px(58) + isz;
        local line = {};
        for _, c in ipairs(od) do line[#line + 1] = tostring(c.pct); end
        local s = table.concat(line, ' / ') .. '%';
        gfx.text(cx + (cw - gfx.width(s, px(11))) / 2, oy, gfx.col(C.dim), s, px(11));
    end
    y = y + chh;
    return y - y0;
end

local function weatherHunt(x, y, w, vc, beat)
    local y0 = y;
    y = y + section(x, y, w, 'Weather hunt') + px(6);
    local intro = "Elementals come out in their weather, and elemental magic gets a boost from it. Where is each element likeliest in the next 4 Vana'diel days?";
    local lines, line = {}, '';
    for word in intro:gmatch('%S+') do
        local try = line == '' and word or (line .. ' ' .. word);
        if gfx.width(try, px(12)) > w and line ~= '' then lines[#lines + 1] = line; line = word; else line = try; end
    end
    lines[#lines + 1] = line;
    for _, l in ipairs(lines) do gfx.text(x, y, gfx.col(C.dim), l, px(12)); y = y + px(16); end
    y = y + px(4);
    local items = {};
    for i = 0, 7 do items[#items + 1] = ELEMENTS[i]; end
    items[#items + 1] = 'Double only';
    y = y + chipRow(x, y, w, items, function(i) return (i <= 8 and i - 1 == W.cfg.el) or (i == 9 and W.cfg.double); end,
        function(i)
            if i == 9 then W.cfg.double = not W.cfg.double; else W.cfg.el = i - 1; end
            W.huntKey = nil;
            saveSettings();
        end,
        function(i) return i <= 8 and ELEMENT_COLORS[i - 1] or nil; end) + px(8);
    local key = W.cfg.el .. ':' .. tostring(W.cfg.double) .. ':' .. vc.dayNo;
    if W.huntKey ~= key then
        W.huntKey = key;
        W.huntList = hunt(W.cfg.el, vc.dayNo, 4, W.cfg.double);
    end
    local list = W.huntList or {};
    if #list == 0 then
        gfx.text(x, y, gfx.col(C.dim), 'No ' .. ELEMENTS[W.cfg.el]:lower() .. ' weather anywhere in the next 4 days. Try another element!', px(13));
        y = y + px(20);
    end
    for i = 1, math.min(8, #list) do
        local h = list[i];
        local rh = px(32);
        local clicked, hover = hit(x, y, w, rh);
        if hover then gfx.rect(x, y, x + w, y + rh, gfx.col('#24203A'), 4); end
        if i > 1 then gfx.rect(x, y, x + w, y + 1, gfx.col(C.line)); end
        icon(h.wx, x + px(4), y + px(5), px(22), beat + i);
        gfx.text(x + px(34), y + px(2), gfx.col(C.white), h.zone.name, px(14), true);
        local when = h.day == vc.dayNo and 'today' or (DAYS[h.day % 8] .. ', ' .. fromNow(dayStart(h.day)));
        gfx.text(x + px(34), y + px(17), gfx.col(C.dim), NAMES[h.wx] .. (isDouble(h.wx) and ' (double)' or '') .. '  -  ' .. when, px(11));
        local p = tostring(h.pct) .. '%';
        gfx.text(x + w - px(4) - gfx.width(p, px(17), true), y + px(6), gfx.col(ELEMENT_COLORS[W.cfg.el]), p, px(17), true);
        if clicked then
            W.cfg.zone = h.zone.id;
            W.area = h.zone.area;
            saveSettings();
        end
        y = y + rh;
    end
    return y - y0;
end

local function footer(x, y, w)
    local y0 = y;
    local text = "How the odds work: each place has a weather pattern that repeats every 2160 Vana'diel days. Every few minutes the server rolls the day's weather: 50% the usual, 35% the common one, 15% the rare one. One Vana'diel day is 57.6 minutes here on Earth.";
    local lines, line = {}, '';
    for word in text:gmatch('%S+') do
        local try = line == '' and word or (line .. ' ' .. word);
        if gfx.width(try, px(12)) > w and line ~= '' then lines[#lines + 1] = line; line = word; else line = try; end
    end
    lines[#lines + 1] = line;
    for _, l in ipairs(lines) do gfx.text(x, y, gfx.col(C.dim), l, px(12)); y = y + px(16); end
    y = y + px(6);
    local label = W.cfg.button and 'Weather button on screen: on' or 'Weather button on screen: off';
    local _, clicked = chip(x, y, label, W.cfg.button);
    if clicked then
        W.cfg.button = not W.cfg.button;
        saveSettings();
    end
    y = y + px(22);
    return y - y0;
end

-----------------------------------------------------------------------
-- the windows
-----------------------------------------------------------------------
local STYLE = {
    { 'ImGuiCol_WindowBg', 'rgba(20,18,30,0.97)' }, { 'ImGuiCol_Border', '#3A3550' }, { 'ImGuiCol_Text', '#E9ECF7' },
    { 'ImGuiCol_TitleBg', '#1A1628' }, { 'ImGuiCol_TitleBgActive', '#24203A' }, { 'ImGuiCol_TitleBgCollapsed', '#1A1628' },
    { 'ImGuiCol_ScrollbarBg', 'rgba(5,3,10,0.6)' }, { 'ImGuiCol_ScrollbarGrab', '#3A3550' }, { 'ImGuiCol_ScrollbarGrabHovered', '#5A5280' },
    { 'ImGuiCol_ScrollbarGrabActive', '#C9A048' }, { 'ImGuiCol_ResizeGrip', 'rgba(201,160,72,0.35)' },
    { 'ImGuiCol_ResizeGripHovered', '#C9A048' }, { 'ImGuiCol_ResizeGripActive', '#FFE36A' },
};
local PAD = 10;

local function pushStyle()
    local colours, vars = 0, 0;
    for _, item in ipairs(STYLE) do
        local id = G(item[1]);
        if id ~= nil and pcall(imgui.PushStyleColor, id, gfx.parse(item[2])) then colours = colours + 1; end
    end
    if has('PushStyleVar') and G('ImGuiStyleVar_WindowPadding') ~= nil and pcall(imgui.PushStyleVar, G('ImGuiStyleVar_WindowPadding'), { PAD, PAD }) then vars = 1; end
    return colours, vars;
end

local function popStyle(colours, vars)
    if vars > 0 then pcall(imgui.PopStyleVar, vars); end
    if colours > 0 then pcall(imgui.PopStyleColor, colours); end
end

local function sizeNear(v)
    local best = SIZES[1];
    for _, s in ipairs(SIZES) do
        if math.abs(s - v) < math.abs(best - v) then best = s; end
    end
    return best;
end

local function widthFor(size) return math.floor(D.map.w * size + PAD * 2 + 16); end

-- the running order, made again at each loop and each new Vana'diel day
local function segments(vc)
    local seed = vc.dayNo * 7 + W.loop * 13;
    local order = {};
    for i = 1, #D.stations do order[i] = i; end
    table.sort(order, function(a, b)
        local ka, kb = (a * 37 + seed) % 19, (b * 37 + seed) % 19;
        if ka ~= kb then return ka < kb; end
        return a < b;
    end);
    local list = { { text = pick(INTROS, seed) } };
    for n = 1, math.min(8, #order) do
        local s = D.stations[order[n]];
        local z = ZONE_BY_ID[s.zone];
        if z then list[#list + 1] = { station = order[n], text = report(z, vc.dayNo, vc.hour, seed + n) }; end
    end
    list[#list + 1] = { text = pick(OUTROS, seed), outro = true };
    return list;
end

local function advance(vc)
    local t = now();
    if W.segments == nil or W.segDay ~= vc.dayNo then
        W.segments, W.segDay, W.step, W.segAt = segments(vc), vc.dayNo, 1, t;
        W.segments[1].at = t;
    end
    local cur = W.jump or W.segments[W.step];
    local dur = math.max(3.6, #cur.text * 0.028 + 2.2);
    if t - (cur.at or W.segAt) >= dur then
        if W.jump then
            W.jump = nil;
        elseif W.step >= #W.segments then
            W.loop = W.loop + 1;
            W.segments, W.step = segments(vc), 1;
        else
            W.step = W.step + 1;
        end
        local nxt = W.jump or W.segments[W.step];
        nxt.at = t;
        W.segAt = t;
    end
end

local function render()
    local cond = G('ImGuiCond_FirstUseEver') or 4;
    if W.resize then
        W.cfg.size = sizeNear(W.resize);
        W.resize = nil;
        saveSettings();
        cond = G('ImGuiCond_Always') or 1;
    end
    imgui.SetNextWindowSize({ widthFor(W.cfg.size), 700 }, cond);
    if has('SetNextWindowSizeConstraints') then imgui.SetNextWindowSizeConstraints({ widthFor(1.5), 260 }, { widthFor(3) + 40, 4000 }); end
    local colours, vars = pushStyle();
    local flags = (G('ImGuiWindowFlags_AlwaysVerticalScrollbar') or 16384) + (G('ImGuiWindowFlags_NoCollapse') or 32);
    local shown = imgui.Begin("Vana'diel Weather###xifo_weather", W.open, flags);
    local ok, err = pcall(function()
        if not shown then return; end
        gfx.sweep();
        gfx.begin(os.clock());
        U.k = math.max(0.8, math.min(2.5, gfx.base() / 13));
        local ax = gfx.pair(imgui.GetContentRegionAvail());
        local x0, y0 = gfx.pair(imgui.GetCursorScreenPos());
        -- the map at one of the sizes that keep its pixels even; everything is as wide as the map
        local S = SIZES[1];
        for _, s in ipairs(SIZES) do
            if D.map.w * s <= ax + 0.5 then S = s; end
        end
        local w = D.map.w * S;
        local x = math.floor(x0 + math.max(0, (ax - w) / 2));
        local vc = vanaClock();
        advance(vc);
        local beat = math.floor(now() / 0.45);
        local function lay()
            U.ids = 0;
            local y = y0;
            y = y + broadcast(x, y, w, vc, beat) + px(12);
            y = y + forecast(x, y, w, vc, beat) + px(14);
            y = y + weatherHunt(x, y, w, vc, beat) + px(12);
            y = y + footer(x, y, w);
            return y - y0;
        end
        gfx.dry = true;
        lay();
        gfx.dry = false;
        local total = lay();
        imgui.SetCursorScreenPos({ x0, y0 });
        imgui.Dummy({ math.max(1, ax), math.max(1, total) });
    end);
    gfx.dry = false;
    pcall(gfx.finish);
    imgui.End();
    popStyle(colours, vars);
    if not ok and W.lastError ~= err then
        W.lastError = err;
        say('the window ran into a problem: ' .. tostring(err));
    end
end

-- the small Weather button: its own little window, dragged anywhere, remembered
local function button()
    if has('SetNextWindowPos') then
        if W.cfg.bx and not W.placed then
            pcall(imgui.SetNextWindowPos, { W.cfg.bx, W.cfg.by or 200 }, G('ImGuiCond_Always') or 1);
            W.placed = true;
        elseif not W.cfg.bx then
            pcall(imgui.SetNextWindowPos, { 20, 240 }, G('ImGuiCond_FirstUseEver') or 4);
        end
    end
    local colours, vars = pushStyle();
    local flags = (G('ImGuiWindowFlags_NoTitleBar') or 1) + (G('ImGuiWindowFlags_NoResize') or 2) + (G('ImGuiWindowFlags_NoScrollbar') or 8)
        + (G('ImGuiWindowFlags_NoCollapse') or 32) + (G('ImGuiWindowFlags_AlwaysAutoResize') or 64) + (G('ImGuiWindowFlags_NoSavedSettings') or 256);
    local shown = imgui.Begin('###xifo_weather_button', { true }, flags);
    local ok, err = pcall(function()
        if not shown then return; end
        gfx.begin(os.clock());
        U.k = math.max(0.8, math.min(2.5, gfx.base() / 13));
        local x, y = gfx.pair(imgui.GetCursorScreenPos());
        local vc = vanaClock();
        local beat = math.floor(now() / 0.45);
        local hereZone = W.live.zone or myZone();
        local wx = (W.live.wx ~= nil and W.live.zone == hereZone) and W.live.wx
            or (hereZone and ZONE_BY_ID[hereZone] and oddsAt(ZONE_BY_ID[hereZone], vc.dayNo, vc.hour)[1].wx) or 1;
        local label = 'Weather';
        local bw = px(30) + gfx.width(label, px(13), true) + px(8);
        local bh = px(26);
        U.ids = 1000;
        local clicked, hover = hit(x, y, bw, bh);
        gfx.rect(x, y, x + bw, y + bh, gfx.col(W.open[1] and '#C9A048' or (hover and '#322C4C' or '#24203A')), 6);
        icon(wx, x + px(5), y + px(3), px(20), beat);
        gfx.text(x + px(29), y + px(6), gfx.col(W.open[1] and '#241800' or C.yellow), label, px(13), true);
        if clicked then W.open[1] = not W.open[1]; end
        imgui.SetCursorScreenPos({ x, y });
        imgui.Dummy({ bw, bh });
        -- remember where it was dragged to (written when it has stopped moving)
        if has('GetWindowPos') then
            local wxp, wyp = gfx.pair(imgui.GetWindowPos());
            if W.cfg.bx == nil or math.abs(wxp - W.cfg.bx) > 0.5 or math.abs(wyp - (W.cfg.by or 0)) > 0.5 then
                W.cfg.bx, W.cfg.by = wxp, wyp;
                W.moved = os.clock();
            elseif W.moved and os.clock() - W.moved > 1 then
                W.moved = nil;
                saveSettings();
            end
        end
    end);
    pcall(gfx.finish);
    imgui.End();
    popStyle(colours, vars);
    if not ok and W.lastError ~= err then
        W.lastError = err;
        say('the button ran into a problem: ' .. tostring(err));
    end
end

-----------------------------------------------------------------------
-- events
-----------------------------------------------------------------------
ashita.events.register('load', 'weather_load', function()
    loadSettings();
    local ok, err = pcall(loadTables);
    if not ok then say(tostring(err)); end
end);

ashita.events.register('unload', 'weather_unload', function()
    if W.moved then saveSettings(); end
    gfx.release();
end);

ashita.events.register('packet_in', 'weather_packet_in', function(e)
    if e.id == 0x00A or e.id == 0x057 then
        pcall(onPacket, e.id, e.data_modified or e.data);
    end
end);

ashita.events.register('command', 'weather_command', function(e)
    local args = e.command:args();
    if #args == 0 then return; end
    local cmd = args[1]:lower();
    if cmd ~= '/weather' and cmd ~= '/wx' then return; end
    e.blocked = true;
    local sub = (args[2] or ''):lower();
    if sub == '' or sub == 'toggle' then
        W.open[1] = not W.open[1];
    elseif sub == 'show' or sub == 'open' then
        W.open[1] = true;
    elseif sub == 'hide' or sub == 'close' then
        W.open[1] = false;
    elseif sub == 'button' then
        local v = (args[3] or ''):lower();
        if v == 'on' then W.cfg.button = true; elseif v == 'off' then W.cfg.button = false; else W.cfg.button = not W.cfg.button; end
        saveSettings();
        say('the Weather button is ' .. (W.cfg.button and 'on (drag it anywhere; /weather button turns it off)' or 'off (/weather button turns it on)'));
    elseif sub == 'size' then
        local v = tonumber(args[3] or '');
        if v then
            W.resize = v;
            W.open[1] = true;
        end
        say('size ' .. tostring(v and sizeNear(v) or W.cfg.size) .. ' (/weather size 1.5, 2, 2.5 or 3)');
    elseif sub == 'here' then
        local z = W.live.zone or myZone();
        if not z then
            say('log in first.');
        else
            local vc = vanaClock();
            local line = zoneName(z) .. ': ';
            if W.live.wx ~= nil and W.live.zone == z then line = line .. NAMES[W.live.wx] .. ' now (live)'; end
            if ZONE_BY_ID[z] then
                local parts = {};
                for _, c in ipairs(oddsAt(ZONE_BY_ID[z], vc.dayNo, vc.hour)) do parts[#parts + 1] = NAMES[c.wx] .. ' ' .. c.pct .. '%'; end
                line = line .. (W.live.wx ~= nil and W.live.zone == z and '; ' or '') .. 'today ' .. table.concat(parts, ', ');
            elseif not (W.live.wx ~= nil and W.live.zone == z) then
                line = line .. 'no forecast for this place.';
            end
            say(line);
        end
    else
        say("/weather (the window; also show, hide), /weather button [on|off], /weather size <1.5-3>, /weather here (today's odds where you are)");
    end
end);

ashita.events.register('d3d_present', 'weather_present', function()
    if W.open[1] then render(); end
    if W.cfg.button then button(); end
end);

-- (for the tests: the parts they look into)
return { W = W, gfx = gfx, D = D, oddsFor = oddsFor, oddsAt = oddsAt, hunt = hunt, vanaClock = vanaClock, onPacket = onPacket,
         report = report, render = render, entry = entry };
