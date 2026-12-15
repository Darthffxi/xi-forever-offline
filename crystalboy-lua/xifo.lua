--[[
* Crystalboy Lua -- XI: Forever Offline glue (2026-12-02).
*
* Sunie's Crystalboy Lua replaces the libretro Crystal Boy. The world around it stays the same, so this file keeps the
* old addon's contracts:
*
*   1. Rewards. The server (modules/custom/lua/crystalboy_quests.lua: Bluffnix, the Dragonland parts) reads
*      <Ashita>\config\addons\crystalboy\claims\<Character>\claims.lua. A game counts as finished after the play time
*      its rule asks for (config\addons\crystalboy\rewards.lua, else rewards_default.lua here: playtime_hours per ROM
*      header title). Play time is kept per character and title in claims\<Character>\playtime.lua, the same file the
*      old addon used, so time played before the switch still counts.
*      Only time with a key or button pressed in the last two minutes counts, as before.
*   2. Battery saves made by the old addon (config\addons\crystalboy\saves\<Character>\<ROM name>.sav) are taken over
*      the first time a game starts here without a save of its own.
*
* Nothing here runs the emulator; crystalboy.lua calls in at a few points (started, tick, stopped, active input).
--]]

require('common');

local M = {};

local IDLE = 120;            -- seconds without a key or button: not playing
local FLUSH_EVERY = 60;      -- seconds between play time writes while a game runs

local S = { title = nil, rom = nil, last_input = 0, last_tick = nil, last_flush = 0, rules = nil, ram_size = nil };

local function cfg_dir()
    local install = AshitaCore:GetInstallPath();
    if not install:match('[\\/]$') then install = install .. '\\'; end
    return install .. 'config\\addons\\crystalboy\\';
end

local function addon_dir()
    local install = AshitaCore:GetInstallPath();
    if not install:match('[\\/]$') then install = install .. '\\'; end
    return install .. 'addons\\crystalboy\\';
end

local function mkdir(path)
    local sofar = '';
    for part in path:gmatch('[^\\/]+') do
        sofar = (sofar == '' and part) or (sofar .. '\\' .. part);
        if not sofar:match('^%a:$') and not ashita.fs.exists(sofar) then
            ashita.fs.create_directory(sofar);
        end
    end
end

local function read(path)
    local f = io.open(path, 'rb');
    if not f then return nil; end
    local d = f:read('*a');
    f:close();
    return d;
end

local function write(path, data)
    local tmp = path .. '.tmp';
    local f, err = io.open(tmp, 'wb');
    if not f then return false, err; end
    f:write(data);
    f:close();
    os.remove(path);
    return os.rename(tmp, path);
end

local function ser(v, ind)
    local t = type(v);
    if t == 'string' then return string.format('%q', v);
    elseif t == 'number' or t == 'boolean' then return tostring(v);
    elseif t == 'table' then
        local keys = {};
        for k in pairs(v) do keys[#keys + 1] = k; end
        table.sort(keys, function(a, b) return tostring(a) < tostring(b); end);
        local out = { '{\n' };
        for _, k in ipairs(keys) do
            local ks = type(k) == 'string' and k:match('^[%a_][%w_]*$') and k or ('[' .. ser(k, '') .. ']');
            out[#out + 1] = ind .. '    ' .. ks .. ' = ' .. ser(v[k], ind .. '    ') .. ',\n';
        end
        out[#out + 1] = ind .. '}';
        return table.concat(out);
    end
    return 'nil';
end

local function load_table(path)
    local src = read(path);
    if not src then return nil; end
    local fn = loadstring(src, '@' .. path);
    if not fn then return nil; end
    setfenv(fn, {});
    local ok, res = pcall(fn);
    if ok and type(res) == 'table' then return res; end
    return nil;
end

local function save_table(path, t)
    return write(path, '-- Written by Crystal Boy.\nreturn ' .. ser(t, '') .. '\n');
end

-- the old addon's folder names: anything but letters, digits and - _ space . ( ) [ ] becomes _
local function clean(s)
    s = tostring(s or ''):gsub('[^%w%-_ %.%(%)%[%]]', '_');
    if s == '' then s = 'default'; end
    return s;
end

local function char_name()
    local ok, name = pcall(function()
        return AshitaCore:GetMemoryManager():GetParty():GetMemberName(0);
    end);
    if ok and type(name) == 'string' and name ~= '' then return name; end
    return nil;
end

-- "JUENO LEG 1JUNO" from the 16 header bytes (the last one is the colour flag on GBC games; zeros are padding)
function M.title(raw)
    raw = tostring(raw or ''):gsub('[%z\128-\255]', ' ');
    return (raw:gsub('^%s+', ''):gsub('%s+$', ''));
end

local function norm(s)
    return (tostring(s or ''):upper():gsub('[^%w]', ''));
end

local function rules()
    if S.rules then return S.rules; end
    local t = {};
    for _, path in ipairs({ cfg_dir() .. 'rewards.lua', addon_dir() .. 'rewards_default.lua' }) do
        for title, rule in pairs(load_table(path) or {}) do
            if t[title] == nil and type(rule) == 'table' then t[title] = rule; end
        end
    end
    S.rules = t;
    return t;
end

local function rule_for(title)
    local all = rules();
    if all[title] then return title, all[title]; end
    local n = norm(title);
    for key, rule in pairs(all) do
        if norm(key) == n then return key, rule; end
    end
    return nil, nil;
end

local function claims_dir(name)
    local d = cfg_dir() .. 'claims\\' .. clean(name);
    mkdir(d);
    return d .. '\\';
end

--- Count the play time since the last call (only while keys were pressed recently), write it, and record the game as
--- finished once its rule's hours are reached.
local function flush(now)
    if not S.title or not S.last_tick then return; end
    local name = char_name();
    local played = now - S.last_tick;
    S.last_tick = now;
    if not name or played <= 0 then return; end
    if now - S.last_input > IDLE then return; end          -- nobody playing: not counted

    local dir = claims_dir(name);
    local key, rule = rule_for(S.title);
    key = key or S.title;
    local play = load_table(dir .. 'playtime.lua') or {};
    play[key] = (tonumber(play[key]) or 0) + played;
    save_table(dir .. 'playtime.lua', play);

    local hours = rule and tonumber(rule.playtime_hours);
    if not hours or hours <= 0 or play[key] < hours * 3600 then return; end
    local claims = load_table(dir .. 'claims.lua') or {};
    if claims[key] then return; end
    claims[key] = { name = rule.name or key, rom = S.rom or '', finished = os.date('%Y-%m-%d %H:%M'), delivered = false };
    save_table(dir .. 'claims.lua', claims);
    print(('[crystalboy] *** %s COMPLETE! *** Recorded for %s.'):format(rule.name or key, name));
end

--- "Legend of Jueno 4: 6h 12m played (finished at 7h)" for the running game, or nil. (Sunie's SCOPE M8: show the
--- play time on cartridge load and on close, so players know where they stand.)
local function played_line()
    local name = char_name();
    if not S.title or not name then return nil; end
    local key, rule = rule_for(S.title);
    key = key or S.title;
    local play = load_table(cfg_dir() .. 'claims\\' .. clean(name) .. '\\playtime.lua') or {};
    local sec = math.floor(tonumber(play[key]) or 0);
    local text = ('%s: %dh %02dm played'):format((rule and rule.name) or key, math.floor(sec / 3600), math.floor(sec % 3600 / 60));
    local claims = load_table(cfg_dir() .. 'claims\\' .. clean(name) .. '\\claims.lua') or {};
    local hours = rule and tonumber(rule.playtime_hours);
    if claims[key] then
        text = text .. ' (finished)';
    elseif hours and hours > 0 then
        text = text .. (' (counts as finished at %dh)'):format(hours);
    end
    return text;
end

--- A game was loaded: raw header title and ROM file name.
function M.started(raw_title, rom_file)
    local now = os.time();
    if S.title then flush(now); end
    S.title = M.title(raw_title);
    if S.title == '' then S.title = nil; end
    S.rom = rom_file;
    S.ram_size = M.cart_ram_size(rom_file);
    S.last_tick, S.last_flush = now, now;
    local ok, line = pcall(played_line);
    if ok and line then print('[crystalboy] ' .. line); end
end

--- The game was closed or the addon unloads.
function M.stopped()
    if S.title then
        flush(os.time());
        local ok, line = pcall(played_line);
        if ok and line then print('[crystalboy] ' .. line); end
    end
    S.title, S.rom, S.last_tick = nil, nil, nil;
end

--- A key or button is down in play mode.
function M.input()
    S.last_input = os.time();
end

--- Every frame while the window is open.
function M.tick()
    if not S.title then return; end
    local now = os.time();
    if now - S.last_flush >= FLUSH_EVERY then
        S.last_flush = now;
        pcall(flush, now);
    end
end

--- The old addon's battery save for this ROM file and the current character, padded to `size` bytes, or nil.
function M.old_battery_save(rom_file, size)
    local name = char_name();
    if not name or not rom_file then return nil; end
    local stem = tostring(rom_file):gsub('%.[^%.]+$', '');
    local data = read(cfg_dir() .. 'saves\\' .. clean(name) .. '\\' .. clean(stem) .. '.sav');
    if not data or #data == 0 or #data > size then return nil; end
    return data .. string.rep('\0', size - #data);
end

---------------------------------------------------------------------
-- (2026-12-14, Hurami: Crystal Boy games in the XIFO app, with cross-save) the battery save travels as a plain .sav:
--   sync\<Character>\<TITLE>.sav             the PC's own save, written each time the Crystal Boy saves (only the
--                                             cartridge's real RAM size, as the app's emulator has it)
--   sync\<Character>\incoming\<TITLE>.sav    a newer save from the app (the launcher puts it there at PLAY): taken the
--                                             next time that cartridge starts, in place of the PC's own state
---------------------------------------------------------------------
local RAM_SIZES = { [1] = 2048, [2] = 8192, [3] = 32768, [4] = 131072, [5] = 65536 };

--- The cartridge's own battery RAM size, from its ROM header (byte 0x149), or nil.
function M.cart_ram_size(rom_file)
    if not rom_file then return nil; end
    local f = io.open(addon_dir() .. 'roms\\' .. tostring(rom_file), 'rb');
    if not f then return nil; end
    local ok = f:seek('set', 0x149);
    local b = ok and f:read(1) or nil;
    f:close();
    return b and RAM_SIZES[b:byte()] or nil;
end

--- A save from the app for this game and character, padded to `size` bytes, or nil. Taken: from now on it is the
--- PC's own copy (renamed, so it keeps the app's time).
function M.take_phone_save(raw_title, rom_file, size)
    local name = char_name();
    local title = M.title(raw_title);
    if not name or title == '' then return nil; end
    local dir = cfg_dir() .. 'sync\\' .. clean(name) .. '\\';
    local incoming = dir .. 'incoming\\' .. clean(title) .. '.sav';
    local data = read(incoming);
    if not data or #data == 0 or #data > size then return nil; end
    local own = dir .. clean(title) .. '.sav';
    os.remove(own);
    if not os.rename(incoming, own) then os.remove(incoming); end
    return data .. string.rep('\0', size - #data);
end

--- After the Crystal Boy saved: the battery save as the app's emulator has it (the cartridge's RAM size).
function M.export_save(sram)
    if not S.title or not S.ram_size or type(sram) ~= 'string' or #sram < S.ram_size then return; end
    local name = char_name();
    if not name then return; end
    local dir = cfg_dir() .. 'sync\\' .. clean(name) .. '\\';
    mkdir(dir);
    local data = sram:sub(1, S.ram_size);
    local path = dir .. clean(S.title) .. '.sav';
    if read(path) == data then return; end           -- unchanged: its time stays (it says how new the save is)
    write(path, data);
end

return M;
