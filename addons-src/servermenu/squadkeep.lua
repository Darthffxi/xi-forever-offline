--[[
squadkeep (servermenu 1.59, 2026-12-05): lets the Squads menu ask the server less. VirtualReality's "squad gear lab"
bridge (#suggestions), taken in whole; thanks, VirtualReality! The server side is modules/custom/lua/squad_owned.lua.

Loaded by three marked blocks in servermenu.lua (-- SQUADKEEP begin / end). Without the server file squad_owned.lua,
with "/squadlab off", or at squad bags level 3 (gear), every hook says "not mine" and the menu does what it always did.

  Gear view     the list of a slot is built here from the kept owned set and the game client's own item data: nothing
                is asked, nothing is cut at 150. The server still checks every piece that is put on.
  Profile       the part of the sheet that does not move is asked once and kept; the timer asks for one live line.
                A full sheet is put together from the two and handed to the menu's own sheet reader, so the window
                draws exactly what it drew before.

  /squadlab             what was saved so far
  /squadlab off | on    the stock behaviour, or this one again

Kept in config/addons/servermenu/keep/<character>.menu.txt.
]]
local B = { on = true, version = '1.1' };

local JOBS = { 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG', 'SMN', 'BLU',
    'COR', 'PUP', 'DNC', 'SCH', 'GEO', 'RUN' };
local JOB_ID = {};
for id, name in ipairs(JOBS) do JOB_ID[name] = id; end
local VITAL = { HP = true, MP = true, TP = true };
local STAT = { STR = true, DEX = true, VIT = true, AGI = true, INT = true, MND = true, CHR = true };
local STAMP_EVERY = 120;    -- seconds between two "is my owned set still right?" lines, while the Gear view is used
local SERVER_WAIT = 20;     -- seconds without an answer before the server counts as not having the lab
local LIST_MAX = 150;       -- what the stock list is cut at (only to say what was saved)

local H = nil;              -- the menu: { S, X, enqueue, now, onSheetLine }
local T = {
    server = nil,           -- nil not known yet, true the server answers !squadown, false it does not
    askedAt = nil, stampAt = -1000, name = nil,
    owned = nil,            -- { ids, count, sum, mode }
    race = {}, mateRace = {}, era = nil, serverEra = nil,
    kept = {},              -- [mate slot] = { stamp, lines, chars }
    live = {},              -- [mate slot] = { stamp, values, order }
    sync = nil, eraSync = nil, sheetSync = nil, sheetAsked = {}, liveAsked = {}, liveMissed = 0, sheetOff = false,
    eraAsked = false, syncAsked = false,
};
local stats = { lists = 0, listStockChars = 0, listStockLines = 0, listPieces = 0, listCut = 0,
    sheets = 0, sheetStockChars = 0, received = 0, receivedLines = 0, asked = 0,
    sheetFirst = 0, sheetAgain = 0, sheetWhy = {} };      -- sheets fetched: the first time, and again (and what had changed)
local res = {};
B.stats, B.state = stats, T;

-- ---------------------------------------------------------------- small helpers
local function hasBit(mask, n)
    return math.floor((tonumber(mask) or 0) / 2 ^ n) % 2 == 1;
end

local function checksum(ids)
    local a, b = 1, 0;
    for _, id in ipairs(ids) do
        a = (a + id) % 65521;
        b = (b + a) % 65521;
    end
    return b * 65536 + a;
end

local function textSum(lines)
    local a, b = 1, 0;
    for _, line in ipairs(lines) do
        for i = 1, #line do
            a = (a + line:byte(i)) % 65521;
            b = (b + a) % 65521;
        end
        a = (a + 10) % 65521;
        b = (b + a) % 65521;
    end
    return b * 65536 + a;
end

local function parseRanges(text, into)
    for word in tostring(text):gmatch('[^,]+') do
        local first, last = word:match('^(%d+)%-(%d+)$');
        if first then
            for id = tonumber(first), tonumber(last) do into[#into + 1] = id; end
        elseif word:match('^%d+$') then
            into[#into + 1] = tonumber(word);
        end
    end
end

local function rangeWords(ids)
    local words, first, last = {}, nil, nil;
    for _, id in ipairs(ids) do
        if last ~= nil and id == last + 1 then
            last = id;
        else
            if first ~= nil then words[#words + 1] = first == last and tostring(first) or (first .. '-' .. last); end
            first, last = id, id;
        end
    end
    if first ~= nil then words[#words + 1] = first == last and tostring(first) or (first .. '-' .. last); end
    return words;
end

local function fields(text)
    local out = {};
    for part in (text .. '|'):gmatch('(.-)|') do out[#out + 1] = part; end
    return out;
end

local function ask(command, delay)
    stats.asked = stats.asked + 1;
    H.enqueue('/say ' .. command, delay or 0);
end

-- ---------------------------------------------------------------- the kept file
local function playerName()
    local ok, name = pcall(function() return AshitaCore:GetMemoryManager():GetParty():GetMemberName(0); end);
    if ok and type(name) == 'string' and name ~= '' then return name; end
    return nil;
end

local function filePath(name)
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' or name == nil then return nil, nil; end
    local dir = base .. 'config/addons/servermenu/keep/';
    return dir .. name:gsub('[^%w_%-]', '_') .. '.menu.txt', dir;
end

local function save()
    local path, dir = filePath(T.name);
    if path == nil or T.owned == nil then return false; end
    pcall(function() (ashita.fs.create_directory or ashita.fs.create_dir)(dir); end);
    local f = io.open(path, 'w');
    if f == nil then return false; end
    f:write(string.format('stamp|%d|%d|%s\n', T.owned.count, T.owned.sum, T.owned.mode or 'given'));
    f:write('owned|', table.concat(rangeWords(T.owned.ids), ','), '\n');
    local byMask = {};
    for id, mask in pairs(T.race) do
        byMask[mask] = byMask[mask] or {};
        table.insert(byMask[mask], id);
    end
    for mask, ids in pairs(byMask) do
        table.sort(ids);
        f:write(string.format('k|%d|', mask), table.concat(rangeWords(ids), ','), '\n');
    end
    if T.era then
        f:write(string.format('era|%d|%d|', T.era.count, T.era.sum), table.concat(rangeWords(T.era.ids), ','), '\n');
    end
    for slot, sheet in pairs(T.kept) do
        f:write(string.format('sheet|%d|%d|%d\n', slot, sheet.stamp, #sheet.lines));
        for _, line in ipairs(sheet.lines) do f:write(string.format('s|%d|', slot), line, '\n'); end
    end
    f:close();
    return true;
end

local function load()
    local path = filePath(T.name);
    local f = path and io.open(path, 'r') or nil;
    if f == nil then return false; end
    local head = f:read('*l') or '';
    local ids, race, era, sheets = {}, {}, nil, {};
    for row in f:lines() do
        local kind, rest = row:match('^(%a+)|(.*)$');
        if kind == 'owned' then
            parseRanges(rest, ids);
        elseif kind == 'k' then
            local mask, list = rest:match('^(%d+)|(.*)$');
            local locked = {};
            parseRanges(list or '', locked);
            for _, id in ipairs(locked) do race[id] = tonumber(mask); end
        elseif kind == 'era' then
            local n, sum, list = rest:match('^(%d+)|(%d+)|(.*)$');
            local eraIds = {};
            parseRanges(list or '', eraIds);
            if n and #eraIds == tonumber(n) and checksum(eraIds) == tonumber(sum) then
                era = { ids = eraIds, count = #eraIds, sum = tonumber(sum) };
            end
        elseif kind == 'sheet' then
            local slot, stamp = rest:match('^(%d+)|(%d+)|');
            if slot then sheets[tonumber(slot)] = { stamp = tonumber(stamp), lines = {}, chars = 0 }; end
        elseif kind == 's' then
            local slot, line = rest:match('^(%d+)|(.*)$');
            local sheet = slot and sheets[tonumber(slot)];
            if sheet then sheet.lines[#sheet.lines + 1] = line; sheet.chars = sheet.chars + #line + 11; end
        end
    end
    f:close();
    for slot, sheet in pairs(sheets) do
        if textSum(sheet.lines) == sheet.stamp then T.kept[slot] = sheet; end
    end
    local count, sum, mode = head:match('^stamp|(%d+)|(%d+)|(%w+)');
    if count == nil or #ids ~= tonumber(count) or checksum(ids) ~= tonumber(sum) then return false; end
    T.owned = { ids = ids, count = #ids, sum = tonumber(sum), mode = mode };
    T.race, T.era = race, era;
    return true;
end

-- ---------------------------------------------------------------- the game's own item data
-- (2026-12-15, Discord Zerikferil: a squad mate could not be given the Light Crossbow or the Crossbow Bolt) the server lets
-- every job wear the level-1 crossbow and bolts (modules/custom/sql/all_jobs_crossbow.sql), but a game client whose item
-- file was not changed (all_jobs_crossbow.py) still names only WAR, DRK and RNG, so the Gear lists left them out.
local ALL_JOBS = { [17216] = true, [17335] = true, [17336] = true, [17339] = true };
local function itemRes(id)
    local cached = res[id];
    if cached ~= nil then return cached or nil; end
    local info = false;
    pcall(function()
        local item = AshitaCore:GetResourceManager():GetItemById(id);
        if item == nil then return; end
        local name = item.Name and item.Name[1] or nil;
        if name == nil or name == '' then return; end
        info = { id = id, name = tostring(name), level = tonumber(item.Level or 0) or 0, slots = tonumber(item.Slots or 0) or 0,
            jobs = tonumber(item.Jobs or 0) or 0 };
        if ALL_JOBS[id] then info.jobs = 0x7FFFFE; end
    end);
    res[id] = info;
    return info or nil;
end

local function carriedIds()
    local ids, seen = {}, {};
    pcall(function()
        local inv = AshitaCore:GetMemoryManager():GetInventory();
        for container = 0, 16 do
            local max = tonumber(inv:GetContainerCountMax(container)) or 0;
            for index = 1, max do
                local item = inv:GetContainerItem(container, index);
                local id = item and tonumber(item.Id) or 0;
                if id > 0 and id < 65535 and not seen[id] then
                    seen[id] = true;
                    ids[#ids + 1] = id;
                end
            end
        end
    end);
    return ids;
end

-- every piece the mate can wear in the slot, best level first (the server's order), in the menu's own shape
function B.list(slot, job, level, eq, all)
    local found, seen = {}, {};
    local race = T.mateRace[slot] or 0;
    if race < 1 then race = 1; end
    local function take(ids)
        for _, id in ipairs(ids or {}) do
            if not seen[id] then
                seen[id] = true;
                local info = itemRes(id);
                if info and hasBit(info.slots, eq) and hasBit(info.jobs, job) and info.level <= level then
                    local only = T.race[id];
                    if not (only and not hasBit(only, race - 1)) then
                        found[#found + 1] = { id = id, level = info.level, name = info.name };
                    end
                end
            end
        end
    end
    take(T.owned and T.owned.ids);
    if all then
        take(carriedIds());
        take(T.era and T.era.ids);
    end
    table.sort(found, function(x, y) return x.level > y.level or (x.level == y.level and x.name < y.name); end);
    return found;
end

-- ---------------------------------------------------------------- the Gear view (servermenu X.askGear)
-- true: S.gear holds the finished list and the menu asks nothing
function B.gear(slot, eq)
    if not B.on or H == nil or T.server ~= true or T.owned == nil or T.sync ~= nil then return false; end
    local mode = T.owned.mode;
    if mode == 'bags' then return false; end                -- a mate wears only what is in its own bag: the server's list
    local mate = nil;
    for _, m in ipairs(H.S.mates or {}) do if m.slot == slot then mate = m; end end
    local job = mate and JOB_ID[mate.main] or nil;
    if job == nil then return false; end
    if mode == 'all' and (T.era == nil or (T.serverEra and (T.era.count ~= T.serverEra.count or T.era.sum ~= T.serverEra.sum))) then
        if not T.eraAsked then T.eraAsked = true; ask('!squadown era'); end
        return false;                                       -- (this once the server's list; the next click is ours)
    end

    local items = B.list(slot, job, tonumber(mate.mainLevel) or 1, eq, mode == 'all');
    H.S.gear = { slot = slot, eq = eq, items = items, done = true, total = #items, lab = true };
    H.S.waitUntil = 0;

    -- what the stock list would have been: one line per piece up to 150, and the count line
    stats.lists = stats.lists + 1;
    stats.listPieces = stats.listPieces + #items;
    stats.listCut = stats.listCut + math.max(0, #items - LIST_MAX);
    for i = 1, math.min(#items, LIST_MAX) do
        stats.listStockChars = stats.listStockChars + #string.format('squadpanel:gl|%d|%d|%d|%d|%s', slot, eq, items[i].id, items[i].level, items[i].name);
    end
    stats.listStockChars = stats.listStockChars + #string.format('squadpanel:gle|%d|%d|%d', slot, eq, #items);
    stats.listStockLines = stats.listStockLines + math.min(#items, LIST_MAX) + 1;

    local t = H.now();
    if t - T.stampAt > STAMP_EVERY then                     -- is the kept set still right? one line, in the background
        T.stampAt = t;
        ask('!squadown stamp');
    end
    return true;
end

-- ---------------------------------------------------------------- the Profile's sheet (servermenu askSheet)
-- the kept lines and the live values, handed to the menu's own sheet reader as one whole sheet
local function rebuild(slot)
    local kept, live = T.kept[slot], T.live[slot];
    if H == nil or kept == nil or live == nil or kept.stamp ~= live.stamp or H.S.sheetSlot ~= slot then return false; end
    local feed = H.onSheetLine;
    feed('slot|' .. slot);
    for _, line in ipairs(kept.lines) do feed(line); end
    for _, name in ipairs(live.order) do
        local value = (live.values[name] or ''):gsub('/', '|');
        if name == 'exp' then feed('exp|' .. value);
        elseif VITAL[name] then feed('vital|' .. name .. '|' .. value);
        elseif STAT[name] then feed('stat|' .. name .. '|' .. value);
        elseif name:sub(1, 6) == 'haste ' then feed('haste|' .. name:sub(7) .. '|' .. value);
        else feed('combat|' .. name .. '|' .. value); end
    end
    feed('end');
    return true;
end

-- true: the bridge asked (one live line) and the menu does not ask for the whole sheet
function B.sheet(slot, delay)
    if not B.on or H == nil or T.server ~= true or T.sheetOff or slot == nil then return false; end
    local t = H.now();
    local waiting = T.liveAsked[slot];
    if waiting and t - waiting > SERVER_WAIT then
        T.liveMissed = T.liveMissed + 1;
        T.liveAsked[slot] = nil;
        if T.liveMissed >= 2 then                           -- no live line twice: the stock sheet from here on
            T.sheetOff = true;
            return false;
        end
    end
    local shown = H.S.profile;
    if shown == nil or shown.forSlot ~= slot then rebuild(slot); end   -- the window just opened: what is kept shows at once
    if T.liveAsked[slot] == nil then
        -- (the window says "Asking the server..." while a sheet is on its way, not "No answer")
        if T.kept[slot] == nil or shown == nil or shown.forSlot ~= slot then H.S.sheetWaitUntil = t + (delay or 0) + 14; end
        T.liveAsked[slot] = t + (delay or 0);
        ask(string.format('!squadown live %d', slot), delay);
    end
    return true;
end

-- ---------------------------------------------------------------- the server's lines
function B.line(text)
    stats.received = stats.received + #text + 9;
    stats.receivedLines = stats.receivedLines + 1;
    local f = fields(text);
    local kind = f[1];
    if kind == 'r' then
        T.sync = T.sync or { ids = {}, race = {} };
        parseRanges(f[2] or '', T.sync.ids);
    elseif kind == 'k' then
        if T.sync then
            local locked = {};
            parseRanges(f[3] or '', locked);
            for _, id in ipairs(locked) do T.sync.race[id] = tonumber(f[2]) or 0; end
        end
    elseif kind == 'm' then
        if tonumber(f[2]) then T.mateRace[tonumber(f[2])] = tonumber(f[3]) or 0; end
    elseif kind == 'end' then
        T.server, T.askedAt = true, nil;
        local count, sum, mode = tonumber(f[2]) or 0, tonumber(f[3]) or 0, f[4] or 'given';
        if tonumber(f[6]) then T.serverEra = { count = tonumber(f[6]), sum = tonumber(f[7]) or 0 }; end
        local sy = T.sync;
        T.sync, T.syncAsked = nil, false;
        if sy then
            table.sort(sy.ids);
            if #sy.ids == count and checksum(sy.ids) == sum then
                T.owned = { ids = sy.ids, count = count, sum = sum, mode = mode };
                T.race = sy.race;
                save();
                if H.X and H.X.gearCache then for key in pairs(H.X.gearCache) do H.X.gearCache[key] = nil; end end
                local g = H.S.gear;
                if g and g.lab then B.gear(g.slot, g.eq); end       -- the list on screen, from the new set
            end
        elseif T.owned == nil or T.owned.count ~= count or T.owned.sum ~= sum then
            if not T.syncAsked then T.syncAsked = true; ask('!squadown'); end
        else
            T.owned.mode = mode;
        end
    elseif kind == 'e' then
        T.eraSync = T.eraSync or { ids = {} };
        parseRanges(f[2] or '', T.eraSync.ids);
    elseif kind == 'eend' then
        local es = T.eraSync;
        T.eraSync, T.eraAsked = nil, false;
        if es then
            table.sort(es.ids);
            local count, sum = tonumber(f[2]) or 0, tonumber(f[3]) or 0;
            if #es.ids == count and checksum(es.ids) == sum then
                T.era = { ids = es.ids, count = count, sum = sum };
                T.serverEra = { count = count, sum = sum };
                save();
            end
        end
    elseif kind == 's' then
        T.sheetSync = T.sheetSync or { lines = {}, chars = 0 };
        T.sheetSync.lines[#T.sheetSync.lines + 1] = text:sub(3);
        T.sheetSync.chars = T.sheetSync.chars + #text + 9;
    elseif kind == 'send' then
        local sy = T.sheetSync;
        T.sheetSync = nil;
        local slot, count, stamp = tonumber(f[2]) or 0, tonumber(f[3]) or 0, tonumber(f[4]) or 0;
        T.sheetAsked[slot] = nil;
        if sy and #sy.lines == count and textSum(sy.lines) == stamp then
            local old = T.kept[slot];
            if old == nil then
                stats.sheetFirst = stats.sheetFirst + 1;
            else                                            -- fetched again: note which kinds of line had changed
                stats.sheetAgain = stats.sheetAgain + 1;
                local had, kinds, any = {}, {}, false;
                for _, line in ipairs(old.lines) do had[line] = (had[line] or 0) + 1; end
                for _, line in ipairs(sy.lines) do
                    if (had[line] or 0) > 0 then had[line] = had[line] - 1; else kinds[line:match('^(%a+)') or '?'] = true; any = true; end
                end
                for line, n in pairs(had) do if n > 0 then kinds[line:match('^(%a+)') or '?'] = true; any = true; end end
                if not any then kinds['order only'] = true; end
                for kind in pairs(kinds) do stats.sheetWhy[kind] = (stats.sheetWhy[kind] or 0) + 1; end
            end
            T.kept[slot] = { stamp = stamp, lines = sy.lines, chars = sy.chars };
            save();
            rebuild(slot);
        end
    elseif kind == 'v' then
        local slot, stamp = tonumber(f[2]) or 0, tonumber(f[3]) or 0;
        local values, order = {}, {};
        for name, value in (f[5] or ''):gmatch('([^=;]+)=([^;]*)') do values[name] = value; order[#order + 1] = name; end
        T.live[slot] = { stamp = stamp, values = values, order = order };
        T.liveAsked[slot], T.liveMissed = nil, 0;
        local kept = T.kept[slot];
        if kept and kept.stamp == stamp then
            if rebuild(slot) then
                stats.sheets = stats.sheets + 1;
                stats.sheetStockChars = stats.sheetStockChars + kept.chars + #text + 9 + 22 * 14;   -- (the live values as 22 stock lines)
            end
        elseif T.sheetAsked[slot] == nil then               -- none kept, or it changed on the server: ask for it once
            T.sheetAsked[slot] = H.now();
            ask(string.format('!squadown sheet %d', slot));
        end
    elseif kind == 'serr' then
        T.sheetOff = true;                                  -- the server could not read the sheet: the stock one from here on
        T.liveAsked, T.sheetAsked, T.sheetSync = {}, {}, nil;
    end
end

-- ---------------------------------------------------------------- housekeeping
function B.tick(t)
    if H == nil or not B.on then return; end
    local name = playerName();
    if name == nil then return; end
    if T.name ~= name then
        T.name = name;
        T.owned, T.race, T.era, T.kept, T.live, T.mateRace = nil, {}, nil, {}, {}, {};
        T.server, T.askedAt, T.sheetOff, T.liveMissed = nil, nil, false, 0;
        pcall(load);
    end
    local shown = (H.S.open and H.S.open[1]) or (H.S.sheetOpen and H.S.sheetOpen[1]);
    if T.server == nil and T.askedAt == nil and shown then
        T.askedAt, T.stampAt = t, t;                        -- once the menu is open: does this server have the lab?
        ask('!squadown stamp');
    elseif T.server == nil and T.askedAt and t - T.askedAt > SERVER_WAIT then
        T.server = false;                                   -- it does not: every hook says "not mine"
    end
end

function B.report()
    local function say(text) print('[squadlab] ' .. text); end
    if not B.on then say('off: the Squads menu asks the server for everything, as it always did. /squadlab on'); return; end
    if T.server ~= true then
        say(T.server == false and 'this server does not answer !squadown: the stock behaviour is used.' or 'waiting for the server (open the Squads menu).');
        return;
    end
    say(string.format('gear lists built here: %d (%d pieces, %d of them beyond the stock cut at 150). The stock menu would have received %d lines, %d characters.',
        stats.lists, stats.listPieces, stats.listCut, stats.listStockLines, stats.listStockChars));
    say(string.format('sheet refreshes from the kept sheet and one live line: %d. The stock menu would have received about %d characters.%s',
        stats.sheets, stats.sheetStockChars, T.sheetOff and ' (Now off: the server did not answer; the stock sheet is used.)' or ''));
    local why = {};
    for kind, n in pairs(stats.sheetWhy) do why[#why + 1] = kind .. ' ' .. n; end
    table.sort(why);
    say(string.format('sheets fetched: %d for the first time, %d again after a change%s.', stats.sheetFirst, stats.sheetAgain,
        #why > 0 and (' (lines that had changed: ' .. table.concat(why, ', ') .. ')') or ''));
    say(string.format('received instead, syncs included: %d lines, %d characters. Lines asked: %d.', stats.receivedLines, stats.received, stats.asked));
end

-- the two hooks never let an error out into the menu: on one, the bridge switches itself off and says so, and the
-- menu does what it always did
local function guard(name)
    local inner = B[name];
    B[name] = function(...)
        local ok, result = pcall(inner, ...);
        if ok then return result; end
        B.on = false;
        print('[squadlab] switched off after an error in ' .. name .. ': ' .. tostring(result));
        return false;
    end
end

function B.init(host)
    H = host;
    guard('gear');
    guard('sheet');
    ashita.events.register('text_in', 'servermenu_gearlab_text_in', function (e)
        local text = tostring(e.message_modified or e.message or ''):gsub('%z', ''):gsub('[\30\31].', '');
        local at = text:find('squadown:', 1, true);
        if at == nil then return; end
        e.blocked = true;                                   -- (read here even when another add-on hid the line first)
        local ok, err = pcall(B.line, (text:sub(at + 9):gsub('%s+$', '')));
        if not ok and not T.lineError then T.lineError = true; print('[squadlab] ' .. tostring(err)); end
    end);
    ashita.events.register('d3d_present', 'servermenu_gearlab_present', function ()
        pcall(B.tick, H.now());
    end);
    ashita.events.register('command', 'servermenu_gearlab_command', function (e)
        local args = e.command:args();
        if #args == 0 or args[1]:lower() ~= '/squadlab' then return; end
        e.blocked = true;
        local sub = (args[2] or ''):lower();
        if sub == 'off' or sub == 'on' then
            B.on = (sub == 'on');
            if H.X and H.X.gearCache then for key in pairs(H.X.gearCache) do H.X.gearCache[key] = nil; end end
            if B.on then T.sheetOff, T.liveMissed, T.liveAsked = false, 0, {}; end
        end
        B.report();
    end);
    return true;
end

return B;
