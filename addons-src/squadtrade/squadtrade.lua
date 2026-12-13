--[[
squadtrade 1.0
XI: Forever Offline: give gear from any of your bags to your squad, and put it on a mate, from one window.

  /sqtrade           open or close the window (also /squadtrade)
  /sqtrade refresh   ask the server for your squad mates again

What it does
  - Lists every piece of gear your character has, in any bag: inventory, Mog Safe (1 and 2), storage, locker,
    satchel, sack, case and the wardrobes, with its icon, level, slot and where it is. Worn pieces are marked.
  - Give: the same as typing !squad give <item id>. The squad keeps a given piece for good and EVERY mate can wear
    it (the server's rule: gear goes to the squad's collection, not to one mate). Nothing is moved first: the server
    takes it from wherever it is.
  - Give + equip: gives it, then !squad equip <mate> <item id>, so the mate you picked at the top wears it.
  - Tick several pieces and give them in one go: they go one at a time, 2.2 s apart (the game drops chat lines sent
    closer than that), or at once when the server takes the addon channel packet (chan|1, as servermenu uses).
  - Remembers what this character has given, so "Hide given" can hide it (only what was given through this window,
    or answered "already has", is known here).

How it talks to the server
  - Only the commands you could type yourself: !squad give, !squad equip, !squad panel (the mate list), and
    !squad reapply <slot> for "Apply now" when the server offers it (cap reapply1).
  - It reads the squadpanel: lines servermenu also reads, and never hides them while servermenu is loaded before it.

Settings and the given list: config/addons/squadtrade/<character>.cfg
]]

addon.name    = 'squadtrade';
addon.author  = 'XI: Forever Offline';
addon.version = '1.41';   -- (1.41) reads servermenu's short answers too (panel_feed.lua); (1.4) Spells: a mate that is out is read from its own sheet (the spells it really knows), as servermenu's Profile; (1.3.3) learned list read whenever it comes, any line prefix, optional id line, /sqtrade spells; (1.3.2) learned list: wrapped lines, shortened names, asked on every open, learns seen anywhere; (1.3.1) !squad spells read through timestamps, asked once, not every 8 s; (1.3) a Spells view: missing spells a mate can have at their level, and Give scroll; (1.2) pieces the squad already has cannot be ticked or given again (Equip still puts them on); (1.1) every bag, worn pieces too, nothing moved first; (1.0.1) BeginChild takes child flags
addon.desc    = 'Give gear from any of your bags to your squad mates, from one window.';
addon.link    = '';

require('common');

local imgui;
do
    local ok, mod = pcall(require, 'imgui');
    if ok then imgui = mod; end
end

local ffi, d3d8;
do
    local ok, mod = pcall(require, 'ffi');
    if ok then ffi = mod; end
    local ok2, mod2 = pcall(require, 'd3d8');
    if ok2 then d3d8 = mod2; end
end

local function G(name) return rawget(_G, name); end
local function has(name) return imgui ~= nil and type(imgui[name]) == 'function'; end

-- ---------------------------------------------------------------- constants
local JOBS = { 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG', 'SMN', 'BLU', 'COR', 'PUP' };
local JOB_ID = {};
for i, name in ipairs(JOBS) do JOB_ID[name] = i; end

-- The containers searched: every one your character can have (Ashita's container ids). One the character does not
-- have reports no room and is skipped. (3, the temporary items, never holds gear.)
local CONTAINERS = {
    { id = 0,  name = 'Inventory',   short = 'Inv' },
    { id = 1,  name = 'Mog Safe',    short = 'Safe' },
    { id = 9,  name = 'Mog Safe 2',  short = 'Safe2' },
    { id = 2,  name = 'Storage',     short = 'Stor' },
    { id = 4,  name = 'Mog Locker',  short = 'Lockr' },
    { id = 5,  name = 'Mog Satchel', short = 'Satch' },
    { id = 6,  name = 'Mog Sack',    short = 'Sack' },
    { id = 7,  name = 'Mog Case',    short = 'Case' },
    { id = 8,  name = 'Wardrobe',    short = 'W1' },
    { id = 10, name = 'Wardrobe 2',  short = 'W2' },
    { id = 11, name = 'Wardrobe 3',  short = 'W3' },
    { id = 12, name = 'Wardrobe 4',  short = 'W4' },
    { id = 13, name = 'Wardrobe 5',  short = 'W5' },
    { id = 14, name = 'Wardrobe 6',  short = 'W6' },
    { id = 15, name = 'Wardrobe 7',  short = 'W7' },
    { id = 16, name = 'Wardrobe 8',  short = 'W8' },
};
local CONTAINER_NAME = {};
for _, c in ipairs(CONTAINERS) do CONTAINER_NAME[c.id] = c.name; end

-- equip slot n = bit n of an item's slot mask (the game's numbering, the same as squad.lua's equipSlots)
local SLOT_NAME = { [0] = 'Main', 'Sub', 'Ranged', 'Ammo', 'Head', 'Body', 'Hands', 'Legs', 'Feet', 'Neck', 'Waist', 'Ear', 'Ear', 'Ring', 'Ring', 'Back' };
local SLOT_FILTERS = {
    { label = 'All slots', slots = nil },
    { label = 'Weapons',   slots = { 0, 1, 2, 3 } },
    { label = 'Main',      slots = { 0 } },
    { label = 'Sub',       slots = { 1 } },
    { label = 'Ranged',    slots = { 2 } },
    { label = 'Ammo',      slots = { 3 } },
    { label = 'Armor',     slots = { 4, 5, 6, 7, 8 } },
    { label = 'Head',      slots = { 4 } },
    { label = 'Body',      slots = { 5 } },
    { label = 'Hands',     slots = { 6 } },
    { label = 'Legs',      slots = { 7 } },
    { label = 'Feet',      slots = { 8 } },
    { label = 'Jewelry',   slots = { 9, 10, 11, 12, 13, 14, 15 } },
    { label = 'Neck',      slots = { 9 } },
    { label = 'Waist',     slots = { 10 } },
    { label = 'Earrings',  slots = { 11, 12 } },
    { label = 'Rings',     slots = { 13, 14 } },
    { label = 'Back',      slots = { 15 } },
};

local SAY_GAP     = 2.2;    -- seconds between two chat lines, or the game drops the second (servermenu's SAY_GAP)
local REPLY_WAIT  = 10;     -- seconds for the server's answer to a give or an equip
local PANEL_WAIT  = 8;      -- seconds after our own !squad panel in which its lines are ours to hide
local LOG_KEEP    = 8;

local COLORS = {
    good  = { 0.55, 0.85, 0.55, 1.0 },
    warn  = { 0.95, 0.75, 0.35, 1.0 },
    bad   = { 0.95, 0.45, 0.45, 1.0 },
    dim   = { 0.60, 0.60, 0.60, 1.0 },
    rare  = { 0.85, 0.70, 1.00, 1.0 },
    given = { 0.55, 0.75, 0.95, 1.0 },
};

-- ---------------------------------------------------------------- state
local S = {
    open = { false },
    search = { '' },
    where = nil, slotFilter = 1,   -- where: a container id, or nil for everywhere
    hideGiven = { false }, onlyWearable = { false }, quiet = { true },
    mates = {}, incoming = nil, matesAt = nil, mate = nil,
    caps = {}, incomingCaps = nil,
    channel = false, incomingChannel = nil,
    items = {}, scannedAt = -1000, present = {},
    checked = {},                   -- [item key] = { bool } (the checkbox's own table)
    queue = {}, cur = nil, queued = {},
    log = {},
    given = {},                     -- [item id] = 'given' | 'kept' (what this character's squad has, as far as we know)
    lastSay = -1000, lastSend = -1000, otherSayAt = -1000, ownSayAt = {},
    hideUntil = 0, panelHideUntil = 0, followHideUntil = 0,
    char = nil, renderError = false,
    -- (1.3) spells: which view, what the squad learned (!squad spells), scrolls in your bags
    view = 'gear',
    learned = {}, learnedAt = nil, scrollMode = nil, pendingLearn = nil, spellsAskUntil = 0, wantSpells = false,
    scrolls = {},                  -- [spell norm] = the scroll item (first one found)
    showLearned = { false }, spellSearch = { '' },
    -- (1.4) what each mate that is out really knows: its !squad sheet spell| lines (the engine's own list, as servermenu's Profile shows)
    known = {}, sheetIn = nil, sheetWant = {}, sheetHideUntil = 0,
};

local function now()
    if ashita and ashita.time and type(ashita.time.get_tick64) == 'function' then
        local ok, n = pcall(ashita.time.get_tick64);
        if ok and type(n) == 'number' then return n / 1000; end
    end
    return os.clock();
end

local function say(text) print('[squadtrade] ' .. tostring(text)); end

local function strip(message)
    -- (1.3.2) the game breaks a long line with \7 (and may use other control characters): those become spaces
    local text = tostring(message or ''):gsub('%z', ''):gsub('[\30\31].', ''):gsub('%c', ' '):gsub('^%s+', ''):gsub('%s+$', '');
    return text;
end

-- (1.3.1) a timestamp another add-on put in front of a line: "[19:38:01] ", "[19:38] ", "19:38:01 "
local function unstamp(text)
    local out = text:gsub('^%[%d+:%d+:?%d*%]%s*', ''):gsub('^%d+:%d+:%d+%s+', '');
    return out;
end

local function hasBit(mask, n)
    return math.floor((tonumber(mask) or 0) / (2 ^ n)) % 2 == 1;
end

local function installPath()
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if ok and type(base) == 'string' then
        if not base:match('[/\\]$') then base = base .. '/'; end
        return base;
    end
    return nil;
end

local function mkdir(dir)
    if ashita and ashita.fs and ashita.fs.create_directory then pcall(ashita.fs.create_directory, dir); end
end

local function charName()
    local ok, name = pcall(function() return AshitaCore:GetMemoryManager():GetParty():GetMemberName(0); end);
    name = (ok and tostring(name or '') or ''):match('^%s*(.-)%s*$') or '';
    return name ~= '' and name or nil;
end

-- ---------------------------------------------------------------- settings and the given list (per character)
local function cfgFile(name)
    local base = installPath();
    if base == nil or name == nil then return nil, nil; end
    local dir = base .. 'config/addons/squadtrade/';
    return dir, dir .. (name:gsub('[^%w_]', '_')) .. '.cfg';
end

local function loadCfg(name)
    S.given = {};
    local _, path = cfgFile(name);
    local f = path and io.open(path, 'r');
    if not f then return; end
    for line in f:lines() do
        local k, v = line:match('^%s*([%w_]+)%s*=%s*(.-)%s*$');
        if k == 'given' then
            for id, how in v:gmatch('(%d+):(%a+)') do S.given[tonumber(id)] = how; end
        elseif k == 'quiet' then S.quiet[1] = v ~= 'false';
        elseif k == 'hide_given' then S.hideGiven[1] = v == 'true';
        end
    end
    f:close();
end

local function saveCfg()
    local dir, path = cfgFile(S.char);
    if path == nil then return; end
    mkdir(dir);
    local f = io.open(path, 'w');
    if not f then return; end
    local ids = {};
    for id, how in pairs(S.given) do ids[#ids + 1] = string.format('%d:%s', id, how); end
    table.sort(ids);
    f:write('quiet=' .. tostring(S.quiet[1]) .. '\n');
    f:write('hide_given=' .. tostring(S.hideGiven[1]) .. '\n');
    f:write('given=' .. table.concat(ids, ',') .. '\n');
    f:close();
end

-- ---------------------------------------------------------------- the game's item data
local res = {};       -- [id] = { name, level, slots, jobs, rare, ex, desc } or false
local function itemRes(id)
    local cached = res[id];
    if cached ~= nil then return cached or nil; end
    local info = false;
    pcall(function()
        local item = AshitaCore:GetResourceManager():GetItemById(id);
        if item == nil then return; end
        local name = item.Name and item.Name[1] or nil;
        if name == nil or name == '' then return; end
        local flags = tonumber(item.Flags or 0) or 0;
        info = {
            name  = tostring(name),
            level = tonumber(item.Level or 0) or 0,
            slots = tonumber(item.Slots or 0) or 0,
            jobs  = tonumber(item.Jobs or 0) or 0,
            rare  = hasBit(flags, 15),     -- 0x8000
            ex    = hasBit(flags, 14),     -- 0x4000
            desc  = item.Description and item.Description[1] and tostring(item.Description[1]) or '',
        };
    end);
    res[id] = info;
    return info or nil;
end

local function slotText(slots)
    local seen, parts = {}, {};
    for n = 0, 15 do
        if hasBit(slots, n) and not seen[SLOT_NAME[n]] then
            seen[SLOT_NAME[n]] = true;
            parts[#parts + 1] = SLOT_NAME[n];
        end
    end
    return table.concat(parts, '/');
end

local function firstSlot(slots)
    for n = 0, 15 do if hasBit(slots, n) then return n; end end
    return 16;
end

-- The icons, from the game's own item bitmaps (the same way servermenu and the equipment monitor draw them).
local icons, iconTries = {}, {};
local function itemIcon(id)
    if ffi == nil or d3d8 == nil or not has('Image') then return nil; end
    local cached = icons[id];
    if cached then return cached; end
    if cached == false and os.time() - (iconTries[id] or 0) < 10 then return nil; end
    local ok, texture = pcall(function()
        local device = AshitaCore:GetDirect3DDevice();
        if type(d3d8.get_device) == 'function' then
            local got, value = pcall(d3d8.get_device);
            if got and value ~= nil then device = value; end
        end
        if device == nil then return nil; end
        local item = AshitaCore:GetResourceManager():GetItemById(id);
        if item == nil or item.Bitmap == nil or item.ImageSize == nil or item.ImageSize <= 0 then return nil; end
        local raw = ffi.new('IDirect3DTexture8*[1]');
        local result = ffi.C.D3DXCreateTextureFromFileInMemoryEx(
            ffi.cast('IDirect3DDevice8*', device), item.Bitmap, item.ImageSize,
            0xFFFFFFFF, 0xFFFFFFFF, 1, 0, ffi.C.D3DFMT_A8R8G8B8, ffi.C.D3DPOOL_MANAGED,
            ffi.C.D3DX_DEFAULT, ffi.C.D3DX_DEFAULT, 0xFF000000, nil, nil, raw);
        if result ~= 0 or raw[0] == nil then return nil; end
        local image = d3d8.gc_safe_release(ffi.cast('IDirect3DTexture8*', raw[0]));
        return { image = image, ptr = tonumber(ffi.cast('uint32_t', image)) };
    end);
    icons[id] = (ok and texture) or false;
    iconTries[id] = os.time();
    return icons[id] or nil;
end

-- ---------------------------------------------------------------- (1.3) the game's spell data
-- Magic types of the game's spell list. 8 (trust) and anything else is left out.
local SPELL_TYPE = { [1] = 'White', [2] = 'Black', [3] = 'Summoning', [4] = 'Ninjutsu', [5] = 'Song', [6] = 'Blue', [7] = 'Geomancy' };
local SCROLL_LEVEL = 18           -- squad.lua: below 18 spells come by themselves, from 18 they need the scroll

-- 'Scroll of Utsusemi: Ichi' / 'Utsusemi: Ichi' / the server's 'Utsusemi Ichi' -> 'utsusemiichi'
local function norm(name)
    local text = tostring(name or ''):lower():gsub('^scroll of ', ''):gsub('[^%w]', '');
    return text;
end

local spellList, spellByNorm, spellById = nil, {}, {};
local function loadSpells()
    if spellList then return spellList; end
    local okR, rm = pcall(function() return AshitaCore:GetResourceManager(); end);
    if not okR or rm == nil then return {}; end
    -- LevelRequired is indexed by job id; whether Lua sees it from 0 or from 1 is read off Cure (White Mage level 1, Warrior never).
    local off = 1;
    pcall(function()
        local lr = rm:GetSpellById(1).LevelRequired;
        if tonumber(lr[3 + 1]) == 1 then off = 1; elseif tonumber(lr[3]) == 1 then off = 0; end
    end);
    local list = {};
    for id = 1, 895 do          -- (the trusts start at 896)
        pcall(function()
            local sp = rm:GetSpellById(id);
            if sp == nil then return; end
            local name = sp.Name and sp.Name[1] or nil;
            if name == nil or name == '' or name == '.' then return; end
            local kind = tonumber(sp.Type or 0) or 0;
            local skill = tonumber(sp.Skill or 0) or 0;
            if skill == 43 then kind = 6; elseif skill == 39 then kind = 3; end   -- (blue magic, summoning: by skill too)
            if SPELL_TYPE[kind] == nil then return; end
            local levels, any = {}, false;
            for job = 1, #JOBS do
                local v = tonumber(sp.LevelRequired[job + off]);
                if v and v >= 1 and v <= 99 then levels[job] = v; any = true; end
            end
            if any then
                list[#list + 1] = { id = id, name = tostring(name), norm = norm(name), kind = kind, levels = levels };
            end
        end);
    end
    if #list > 0 then
        spellList = list;
        for _, sp in ipairs(list) do spellByNorm[sp.norm] = spellByNorm[sp.norm] or sp; spellById[sp.id] = sp; end
    end
    return list;
end

-- (1.3.2) The server writes a spell's name from its key (prettySpellName: 'LIGHTNING_THRENODY' -> 'Lightning Threnody'),
-- the game's list can shorten words ('Ltng. Threnody'). Same words, or a shortened word whose letters come in order in
-- the server's word with the same first letter. Returns the game spell's norm, or nil.
local function words(name, keepDots)
    local out = {};
    for w in tostring(name or ''):lower():gmatch('[^%s:%-]+') do
        local dotted = w:find('.', 1, true) ~= nil;
        out[#out + 1] = { text = w:gsub('[^%w]', ''), dotted = keepDots and dotted };
    end
    return out;
end

local function shortFor(short, long)
    if short == '' or short:sub(1, 1) ~= long:sub(1, 1) then return false; end
    local at = 1;
    for i = 1, #short do
        at = long:find(short:sub(i, i), at, true);
        if at == nil then return false; end
        at = at + 1;
    end
    return true;
end

local function serverSpell(name)
    local key = norm(name);
    if spellByNorm[key] then return key; end
    local sw = words(name, false);
    for _, sp in ipairs(loadSpells()) do
        sp.words = sp.words or words(sp.name, true);
        if #sp.words == #sw then
            local same = true;
            for i, w in ipairs(sp.words) do
                if not (w.text == sw[i].text or (w.dotted and shortFor(w.text, sw[i].text))) then same = false; break; end
            end
            if same then return sp.norm; end
        end
    end
    return nil;
end

-- a spell the server says the squad has: marked learned; true when it is one of the game's spells
local function markLearned(set, name)
    local key = serverSpell(name);
    set[key or norm(name)] = true;
    return key ~= nil;
end

-- ---------------------------------------------------------------- your bags
local function inventory()
    local ok, inv = pcall(function() return AshitaCore:GetMemoryManager():GetInventory(); end);
    return ok and inv or nil;
end

local function containerMax(inv, id)
    local ok, n = pcall(function() return inv:GetContainerCountMax(id); end);
    return ok and (tonumber(n) or 0) or 0;
end

local function containerItem(inv, id, index)
    local ok, item = pcall(function() return inv:GetContainerItem(id, index); end);
    if not ok or item == nil then return nil; end
    local itemId = tonumber(item.Id or 0) or 0;
    if itemId == 0 or itemId == 65535 then return nil; end   -- (empty, or the gil in inventory slot 0)
    return { id = itemId, count = tonumber(item.Count or 1) or 1, flags = tonumber(item.Flags or 0) or 0, index = index };
end

-- What flags say about a piece, shown next to its name only (it can still be given): 5 worn, 19 a worn linkshell, 25 in your bazaar.
local function stateTag(flags)
    if flags == 5 or flags == 19 then return 'worn'; end
    if flags == 25 then return 'in bazaar'; end
    return nil;
end

local function scan()
    local inv = inventory();
    local list, present, scrolls = {}, {}, {};
    if inv == nil then S.items, S.present = list, present; return; end
    loadSpells();
    for _, c in ipairs(CONTAINERS) do
        local max = containerMax(inv, c.id);
        if max > 0 then
            present[#present + 1] = c;
            for i = 1, math.min(max, 80) do
                local it = containerItem(inv, c.id, i);
                local r = it and itemRes(it.id) or nil;
                if r and r.slots > 0 then
                    list[#list + 1] = {
                        key = c.id .. ':' .. i, id = it.id, container = c.id, index = i, count = it.count,
                        tag = stateTag(it.flags), where = c.short, info = r,
                    };
                elseif r and it.id >= 4600 and it.id <= 7000 then
                    -- (1.3) a spell scroll: its name is the spell's (the game's scroll item ids are 4600 to 7000)
                    local sp = spellByNorm[norm(r.name)];
                    if sp and scrolls[sp.norm] == nil then
                        scrolls[sp.norm] = { key = 'scroll:' .. it.id, id = it.id, container = c.id, where = c.short, name = r.name, spell = sp };
                    end
                end
            end
        end
    end
    S.present = present;
    S.scrolls = scrolls;
    if S.where ~= nil and CONTAINER_NAME[S.where] then
        local still = false;
        for _, c in ipairs(present) do if c.id == S.where then still = true; end end
        if not still then S.where = nil; end
    end
    table.sort(list, function(a, b)
        local sa, sb = firstSlot(a.info.slots), firstSlot(b.info.slots);
        if sa ~= sb then return sa < sb; end
        if a.info.level ~= b.info.level then return a.info.level > b.info.level; end
        if a.info.name ~= b.info.name then return a.info.name < b.info.name; end
        return a.key < b.key;
    end);
    S.items = list;
    S.scannedAt = now();
end

-- ---------------------------------------------------------------- packets and chat
local function addPacket(id, bytes)
    local okM, pm = pcall(function() return AshitaCore:GetPacketManager(); end);
    if not okM or pm == nil then return false; end
    if pcall(pm.AddOutgoingPacket, pm, id, bytes) then return true; end
    return pcall(pm.AddOutgoingPacket, pm, id, #bytes, bytes) == true;
end

-- The addon channel packet (0x1F0), the same bytes servermenu builds: only used once the server said chan|1.
local CHANNEL_ID, CHANNEL_MAX = 0x1F0, 120;
local function channelBytes(text)
    text = tostring(text or ''):gsub('%c', ' ');
    if #text > CHANNEL_MAX then text = text:sub(1, CHANNEL_MAX); end
    local size = math.ceil((8 + #text + 1) / 4) * 4;
    local b = {};
    for i = 1, size do b[i] = 0; end
    b[1], b[2] = CHANNEL_ID % 256, (math.floor(CHANNEL_ID / 256) % 2) + (size / 4) * 2;
    b[5] = 1;
    for i = 1, #text do b[8 + i] = text:byte(i); end
    return b;
end

local function chatManager()
    local ok, chat = pcall(function() return AshitaCore:GetChatManager(); end);
    return ok and chat or nil;
end

local function typing(chat)
    local ok, open = pcall(function() return chat:IsInputOpen(); end);
    return ok and (open == true or (type(open) == 'number' and open ~= 0));
end

local function canSend(t)
    if t - S.lastSend < 0.6 then return false; end
    if S.channel then return true; end
    if t - S.lastSay < SAY_GAP or t - S.otherSayAt < SAY_GAP then return false; end
    local chat = chatManager();
    return chat ~= nil and not typing(chat);
end

-- text: a server command without the /say, e.g. "!squad give 12345"
local function send(text)
    local t = now();
    S.lastSend = t;
    S.hideUntil = t + REPLY_WAIT;
    if S.channel and addPacket(CHANNEL_ID, channelBytes(text)) then return true; end
    local chat = chatManager();
    if chat == nil then return false; end
    S.lastSay = t;
    S.ownSayAt[#S.ownSayAt + 1] = { text = '/say ' .. text, at = t };
    return pcall(function() chat:QueueCommand(1, '/say ' .. text); end);
end

local function askPanel()
    S.panelHideUntil = now() + PANEL_WAIT;
    S.wantPanel = true;
end

-- ---------------------------------------------------------------- the log
local function log(kind, text)
    table.insert(S.log, 1, { kind = kind, text = text, at = os.date('%H:%M:%S') });
    while #S.log > LOG_KEEP do table.remove(S.log); end
end

local function markGiven(id, how)
    if S.given[id] ~= how then
        S.given[id] = how;
        saveCfg();
    end
end

-- ---------------------------------------------------------------- the mates
local function mateBySlot(slot)
    for _, m in ipairs(S.mates) do if m.slot == slot then return m; end end
    return nil;
end

-- nil when the mate can wear it now, or why not
local function whyNot(mate, info)
    if mate == nil then return nil; end
    local job = JOB_ID[mate.main];
    if job and not hasBit(info.jobs, job) then return string.format('%s cannot wear it.', mate.main); end
    if info.level > (mate.level or 0) then
        return string.format('Needs level %d; %s is level %d as %s.', info.level, mate.name, mate.level or 0, mate.main);
    end
    return nil;
end

-- squadpanel:<slot>|<name>|<main>|<level>|<sub or ->|<sub level>|<role>|<mode>|<1 out>|<switch mask>  (servermenu's parseMate)
-- (1.4) squadsheet: lines (an answer to !squad sheet <slot>, ours or servermenu's Profile): slot|<n> first, vital| only
-- while the mate is out, spell|<name>|<MP> for every spell it can cast now (squad.cpp SquadKnownActions), end.
local function onSheet(payload, t)
    local key, rest = payload:match('^(%a+)|?(.*)$');
    if key == 'slot' then
        S.sheetIn = { slot = tonumber(rest), set = {}, live = false, n = 0, names = {} };
        return;
    end
    local d = S.sheetIn;
    if key == 'end' then
        S.sheetIn = nil;
        if d and d.slot then S.known[d.slot] = { set = d.set, live = d.live, at = t, n = d.n, names = d.names }; end
        return;
    end
    if d == nil then return; end
    if key == 'vital' then
        d.live = true;
    elseif key == 'spell' then
        local name = rest:match('^([^|]+)');
        if name then
            local k = serverSpell(name);
            d.set[k or norm(name)] = true;
            d.n = d.n + 1;
            if k == nil then d.names[#d.names + 1] = name; end
        end
    end
end

-- (1.41) servermenu asks for what changed only (server cap3 paneldiff): its short answers are read here as the whole answer
-- they stand for (panel_feed.lua, next to this file). This window's own ask is still for everything.
do
    local ok, feed = pcall(require, 'panel_feed');
    if ok and type(feed) == 'table' then S.feed = feed.new(); end
end

local function askSheets(mates)
    for _, m in ipairs(mates) do
        if m.out then
            local dup = false;
            for _, slot in ipairs(S.sheetWant) do if slot == m.slot then dup = true; end end
            if not dup then S.sheetWant[#S.sheetWant + 1] = m.slot; end
        end
    end
end

local function onPanel(payload)
    -- (1.3.3) the squad's learned spells as ids (squad.lua with the squadtrade patch, after !squad spells): exact, no names
    local ids = payload:match('^spl|([%d,]*)$');
    if ids then
        loadSpells();
        S.learnedIdSet = {};
        local set = {};
        for id in ids:gmatch('%d+') do
            S.learnedIdSet[tonumber(id)] = true;
            local sp = spellById[tonumber(id)];
            if sp then set[sp.norm] = true; end
        end
        S.learnedIds = set;
        S.scrollMode, S.learnedAt = true, now();
        for k in pairs(set) do S.learned[k] = true; end
        return;
    end
    local chanVersion = payload:match('^chan|(%d+)$');
    if chanVersion then S.incomingChannel = chanVersion == '1'; return; end
    local caps = payload:match('^cap|([%w_,]+)$');
    if caps then
        S.incomingCaps = {};
        for word in caps:gmatch('[%w_]+') do S.incomingCaps[word] = true; end
        return;
    end
    if payload == 'end' then
        S.mates = S.incoming or {};
        S.incoming = nil;
        S.caps = S.incomingCaps or S.caps;
        S.incomingCaps = nil;
        S.channel = S.incomingChannel == true;
        S.incomingChannel = nil;
        S.matesAt = now();
        if S.mate and not mateBySlot(S.mate) then S.mate = nil; end
        return;
    end
    local slot, name, mainJob, mainLevel, subJob, subLevel, _, _, called =
        payload:match('^(%d+)|([^|]+)|([^|]+)|(%d+)|([^|]+)|(%d+)|(%a+)|(%a+)|([01])');
    if slot then
        S.incoming = S.incoming or {};
        S.incoming[#S.incoming + 1] = { slot = tonumber(slot), name = name, main = mainJob, level = tonumber(mainLevel),
            sub = subJob, subLevel = tonumber(subLevel), out = called == '1' };
    end
end

-- ---------------------------------------------------------------- the work queue
-- A task: { id, name, container, index, count, mate (slot or nil), state, ... }, one at a time.
-- (1.2) a piece the squad already has is never given again: with a mate it is only put on, without one nothing is queued
local function queueItem(item, mateSlot)
    if S.queued[item.key] then return false; end
    if S.given[item.id] and mateSlot == nil then return false; end
    S.queued[item.key] = true;
    S.queue[#S.queue + 1] = { key = item.key, id = item.id, name = item.info.name, container = item.container, index = item.index,
        count = item.count, mate = mateSlot, state = 'start' };
    return true;
end

local function queueScroll(scroll)
    if S.queued[scroll.key] then return false; end
    S.queued[scroll.key] = true;
    S.queue[#S.queue + 1] = { key = scroll.key, id = scroll.id, name = scroll.spell.name, kind = 'scroll', spellNorm = scroll.spell.norm,
        container = scroll.container, state = 'start' };
    return true;
end

local function finish(task, kind, text)
    if text then log(kind, text); end
    S.queued[task.key] = nil;
    S.checked[task.key] = nil;
    S.cur = nil;
    S.scannedAt = -1000;   -- (look again: a given piece may be gone)
end

-- After the give: equip it on the mate, or done.
local function afterGive(task, t)
    if task.mate and task.reply ~= 'fail' then
        task.state = 'equip';
    else
        finish(task, task.reply == 'fail' and 'bad' or (task.reply == 'took' and 'good' or 'warn'), task.replyText);
    end
end

local function step(t)
    local task = S.cur;
    if task == nil then
        task = table.remove(S.queue, 1);
        if task == nil then return; end
        S.cur = task;
    end
    if task.wait and t < task.wait then return; end

    if task.state == 'start' then
        if task.kind == 'scroll' and S.learned[task.spellNorm] then
            finish(task, 'warn', 'Your squad already knows ' .. task.name .. '.');
            return;
        end
        if task.kind ~= 'scroll' and S.given[task.id] then
            -- (1.2) the squad has it already (given earlier, or by another row of the same batch): no second give
            task.reply, task.replyText = 'already', 'The squad already had ' .. task.name .. '.';
            if task.mate then task.state = 'equip'; else finish(task, 'warn', task.replyText); end
            return;
        end
        task.state = 'give';
    elseif task.state == 'give' then
        if canSend(t) then
            send('!squad give ' .. task.id);
            task.state, task.deadline = 'giveWait', t + REPLY_WAIT;
        end
    elseif task.state == 'giveWait' then
        if task.reply then
            afterGive(task, t);
        elseif t > task.deadline then
            task.reply, task.replyText = 'fail', task.name .. ': no answer from the server.';
            afterGive(task, t);
        end
    elseif task.state == 'equip' then
        if mateBySlot(task.mate) == nil then
            finish(task, 'warn', task.replyText .. ' (that mate is no longer in the list, so it was not put on)');
        elseif canSend(t) then
            task.equipReply = nil;
            send(string.format('!squad equip %d %d', task.mate, task.id));
            task.state, task.deadline = 'equipWait', t + REPLY_WAIT;
        end
    elseif task.state == 'equipWait' then
        if task.equipReply then
            local m = mateBySlot(task.mate);
            if task.equipReply == 'ok' then
                finish(task, 'good', string.format('%s given and put on %s.', task.name, m and m.name or ('mate ' .. task.mate)));
                S.needApply = S.needApply or {};
                S.needApply[task.mate] = true;
            else
                finish(task, 'warn', task.replyText .. ' But: ' .. task.equipText);
            end
        elseif t > task.deadline then
            finish(task, 'warn', task.replyText .. ' (no answer to the equip)');
        end
    end
end

local function stopAll()
    for _, task in ipairs(S.queue) do S.queued[task.key] = nil; end
    S.queue = {};
    log('warn', 'Stopped. The piece in hand (if any) still finishes.');
end

-- ---------------------------------------------------------------- the server's answers
-- (squad.lua's !squad give and !squad equip lines; unanchored, so a timestamp add-on in front of them changes nothing)
local GIVE_REPLIES = {
    { 'You give .- to your squad%. Every squad mate can wear it now', 'took' },
    { 'is one of a kind: your squad gets its own and you keep yours', 'kept' },
    { 'Your squad gets its own .- and you keep yours',              'kept' },
    { 'Your squad already has .-%. Every mate can wear it',          'already' },
    { 'You do not have .- with you%.',                                'fail' },
    { 'Your squad can only be given equipment',                       'fail' },
    { 'Item not found%.',                                             'fail' },
};
-- (1.3) a spell scroll given (squad.lua squadLearnScroll); the "by itself" line before the plain "learns" one
local SCROLL_REPLIES = {
    { 'Your squad learns .- by itself %(spells come automatically', 'auto' },
    { 'comes by itself %(spells below level 18 are automatic%)',    'auto' },
    { 'Your squad learns .-%. Every mate whose job and level fit',  'learned' },
    { 'Your squad already knows .-%.',                              'knows' },
    { 'Could not take the scroll%.',                                 'fail' },
    { 'You do not have .- with you%.',                               'fail' },
    { 'Your squad can only be given equipment',                      'fail' },
    { 'Item not found%.',                                            'fail' },
};
local EQUIP_OK = ' now wears .- as %a+%.';
local EQUIP_FAIL = {
    'needs level %d+, but', 'cannot be worn by', 'does not fit that slot', 'Could not find a slot for that item',
    'cannot wear that:', 'has not been given to your squad yet', 'That is not an equippable item', 'No squad mate in that slot',
};
local FOLLOW_UPS = { 'Auto%-equip stays on;', 'took off the Sub piece' };

-- true when the line is an answer we were waiting for (and may be kept out of the chat log)
local function onReply(text, t)
    local task = S.cur;
    -- (1.3) the answer to !squad spells: the switch is off, or a count and then the names, 12 a line.
    -- (1.3.3) read whenever it comes (also when you type !squad spells yourself), and loosely: whatever stands in front
    -- of a line (a timestamp in any form) is dropped, and the count line only has to say "squad has learned <n> spell".
    if text:find('Squad mates know every spell their jobs learn at their level', 1, true) then
        S.scrollMode, S.learnedAt, S.learned, S.pendingLearn = false, t, {}, nil;
        return t < S.spellsAskUntil;
    end
    local n = text:match('[Ss]quad has learned (%d+) spell');
    if n then
        S.pendingLearn = { left = tonumber(n), got = {}, total = tonumber(n), unmatched = {}, names = {}, deadline = t + 4, ours = t < S.spellsAskUntil };
        S.spellDebug = { header = text, lines = {} };
        if S.pendingLearn.left == 0 then
            S.learnedTotal, S.unmatched, S.learnedNames = 0, {}, {};
            S.scrollMode, S.learnedAt, S.learned, S.pendingLearn = true, t, S.learnedIds or {}, nil;
        end
        return S.spellDebug ~= nil and t < S.spellsAskUntil;
    end
    if S.pendingLearn and t < S.pendingLearn.deadline then
        local line = text;
        for _ = 1, 3 do   -- ("[17:18:01] ", "(5:18 PM) ", "17:18:01 PM ", ...)
            line = line:gsub('^%b[]%s*', ''):gsub('^%b()%s*', ''):gsub('^%d+:%d+:?%d*%s*[AaPp]?%.?[Mm]?%.?%s+', '');
        end
        if not line:find(':', 1, true) and line ~= '' then   -- (a chat line has "Name : "; spell names from the server never a colon)
            S.spellDebug.lines[#S.spellDebug.lines + 1] = line;
            for name in (line .. ','):gmatch('%s*(.-)%s*,') do
                if name ~= '' then
                    S.pendingLearn.names[#S.pendingLearn.names + 1] = name;
                    if not markLearned(S.pendingLearn.got, name) and not name:match('^%d+$') then
                        S.pendingLearn.unmatched[#S.pendingLearn.unmatched + 1] = name;
                    end
                    S.pendingLearn.left = S.pendingLearn.left - 1;
                end
            end
            S.pendingLearn.deadline = t + 2;
            local ours = S.pendingLearn.ours;
            if S.pendingLearn.left <= 0 then
                local pl = S.pendingLearn;
                S.learnedTotal, S.unmatched, S.learnedNames = pl.total, pl.unmatched, pl.names;
                -- the id line (when the server sends one) wins: the names only add to it
                for id in pairs(S.learnedIdSet or {}) do local sp = spellById[id]; if sp then pl.got[sp.norm] = true; end end
                S.scrollMode, S.learnedAt, S.learned, S.pendingLearn = true, t, pl.got, nil;
            end
            return ours;
        end
    end
    -- (1.3.2) learned outside this window: a scroll traded to a mate, or blue magic from a monster
    if not (task and task.kind == 'scroll' and task.state == 'giveWait') then
        local learnt = text:match('Your squad learns (.-)%. Every mate whose job and level fit')
            or text:match('learned the blue magic (.-)! %(from their next call%)');
        if learnt then markLearned(S.learned, learnt); return false; end
    end
    if task and task.kind == 'scroll' and task.state == 'giveWait' and not task.reply then
        for _, r in ipairs(SCROLL_REPLIES) do
            if text:find(r[1]) then
                if r[2] == 'learned' then
                    S.learned[task.spellNorm] = true;
                    task.reply, task.replyText = 'took', 'Your squad learned ' .. task.name .. '.';
                elseif r[2] == 'knows' then
                    S.learned[task.spellNorm] = true;
                    task.reply, task.replyText = 'already', 'Your squad already knew ' .. task.name .. ' (the scroll was kept).';
                elseif r[2] == 'auto' then
                    if text:find('spells come automatically') then S.scrollMode = false; end
                    task.reply, task.replyText = 'already', task.name .. ' comes by itself (the scroll was kept).';
                else
                    task.reply, task.replyText = 'fail', task.name .. ': ' .. text;
                end
                return true;
            end
        end
    elseif task and task.state == 'giveWait' and not task.reply then
        for _, r in ipairs(GIVE_REPLIES) do
            if text:find(r[1]) then
                task.reply = r[2];
                if r[2] == 'took' then
                    markGiven(task.id, 'given');
                    task.replyText = task.name .. ' given to the squad.';
                elseif r[2] == 'kept' then
                    markGiven(task.id, 'kept');
                    task.replyText = task.name .. ': the squad gets its own and you keep yours.';
                elseif r[2] == 'already' then
                    markGiven(task.id, S.given[task.id] or 'given');
                    task.replyText = 'The squad already had ' .. task.name .. '.';
                else
                    task.replyText = task.name .. ': ' .. text;
                end
                return true;
            end
        end
    elseif task and task.state == 'equipWait' and not task.equipReply then
        if text:find(EQUIP_OK) then
            task.equipReply = 'ok';
            S.followHideUntil = t + 3;
            return true;
        end
        for _, p in ipairs(EQUIP_FAIL) do
            if text:find(p) then
                task.equipReply, task.equipText = 'fail', text;
                return true;
            end
        end
    end
    if t < S.followHideUntil then
        for _, p in ipairs(FOLLOW_UPS) do
            if text:find(p) then log('warn', text); return true; end
        end
    end
    return false;
end

-- ---------------------------------------------------------------- drawing helpers
local function txt(s)
    s = tostring(s or '');
    if has('TextUnformatted') then imgui.TextUnformatted(s); else imgui.Text((s:gsub('%%', '%%%%'))); end
end

local function ctxt(color, s)
    local col = G('ImGuiCol_Text');
    if col ~= nil and has('PushStyleColor') then
        imgui.PushStyleColor(col, color);
        txt(s);
        imgui.PopStyleColor(1);
    else
        txt(s);
    end
end

local function tip(s)
    if not (has('IsItemHovered') and imgui.IsItemHovered()) then return; end
    if has('BeginTooltip') then
        imgui.BeginTooltip();
        if has('PushTextWrapPos') then imgui.PushTextWrapPos(imgui.GetFontSize() * 28); end
        txt(s);
        if has('PopTextWrapPos') then imgui.PopTextWrapPos(); end
        imgui.EndTooltip();
    elseif has('SetTooltip') then
        imgui.SetTooltip((tostring(s):gsub('%%', '%%%%')));
    end
end

local function combo(id, labels, current)
    local chosen = nil;
    if imgui.BeginCombo(id, labels[current] or '?') then
        for i, label in ipairs(labels) do
            if imgui.Selectable(label .. '##' .. id .. i, i == current) then chosen = i; end
        end
        imgui.EndCombo();
    end
    return chosen;
end

local function disabledButton(label, size)
    local col = G('ImGuiCol_Text');
    if col and has('PushStyleColor') then imgui.PushStyleColor(col, COLORS.dim); end
    imgui.Button(label, size);
    if col and has('PushStyleColor') then imgui.PopStyleColor(1); end
end

local function shown(item)
    local q = (S.search[1] or ''):lower();
    if q ~= '' and not item.info.name:lower():find(q, 1, true) then return false; end
    if S.where ~= nil and item.container ~= S.where then return false; end
    local f = SLOT_FILTERS[S.slotFilter];
    if f and f.slots then
        local any = false;
        for _, n in ipairs(f.slots) do if hasBit(item.info.slots, n) then any = true; break; end end
        if not any then return false; end
    end
    if S.hideGiven[1] and S.given[item.id] then return false; end
    if S.onlyWearable[1] and S.mate and whyNot(mateBySlot(S.mate), item.info) then return false; end
    return true;
end

-- ---------------------------------------------------------------- the window
local function drawRow(item, mate, fs)
    local key = item.key;
    local queued = S.queued[key];
    local had = S.given[item.id] ~= nil;   -- (1.2) the squad already has it: not tickable, no Give

    if had then S.checked[key] = nil; end
    if queued or had then
        imgui.Dummy({ fs * 1.35, fs * 1.35 });
    else
        S.checked[key] = S.checked[key] or { false };
        imgui.Checkbox('##pick' .. key, S.checked[key]);
    end
    imgui.SameLine();

    local icon = itemIcon(item.id);
    if icon then
        pcall(imgui.Image, icon.ptr, { fs * 1.6, fs * 1.6 });
    else
        imgui.Dummy({ fs * 1.6, fs * 1.6 });
    end
    imgui.SameLine();

    local why = whyNot(mate, item.info);
    local nameColor = mate and (why and COLORS.dim or COLORS.good) or nil;
    local name = item.info.name .. (item.count > 1 and (' x' .. item.count) or '');
    if nameColor then ctxt(nameColor, name); else txt(name); end
    local lines = { item.info.name };
    if item.info.desc ~= '' then lines[#lines + 1] = item.info.desc; end
    if mate then lines[#lines + 1] = why and ('\n' .. why) or ('\n' .. mate.name .. ' can wear it now.'); end
    lines[#lines + 1] = '\nIn your ' .. CONTAINER_NAME[item.container] .. (item.tag and (' (' .. item.tag .. ')') or '') .. '.';
    tip(table.concat(lines, '\n'));

    if item.tag then imgui.SameLine(); ctxt(COLORS.warn, item.tag); end
    if item.info.rare then imgui.SameLine(); ctxt(COLORS.rare, 'Rare'); end
    if item.info.ex then imgui.SameLine(); ctxt(COLORS.rare, 'Ex'); end
    local g = S.given[item.id];
    if g then
        imgui.SameLine();
        ctxt(COLORS.given, 'Given');
        tip(g == 'kept' and 'Your squad has its own copy (you kept yours).' or 'Your squad already has this piece: every mate can wear it. Giving it again changes nothing.');
    end

    imgui.SameLine(fs * 19);
    txt(item.info.level > 0 and ('Lv' .. item.info.level) or '');
    imgui.SameLine(fs * 22);
    txt(slotText(item.info.slots));
    imgui.SameLine(fs * 27.5);
    txt(item.where);
    imgui.SameLine(fs * 30);

    local bw = fs * 4;
    if queued then
        ctxt(COLORS.warn, (S.cur and S.cur.key == key) and 'working...' or 'queued');
    else
        if had then
            disabledButton('Give##givex' .. key, { bw, 0 });
            tip('Your squad already has this piece: every mate can wear it.');
        else
            if imgui.Button('Give##give' .. key, { bw, 0 }) then queueItem(item, nil); end
            tip('Give it to your squad (!squad give). Every mate can wear it afterwards.');
        end
        if mate then
            imgui.SameLine();
            if why then
                disabledButton('Equip##eqx' .. key, { bw, 0 });
                tip(why);
            else
                if imgui.Button('Equip##eq' .. key, { bw, 0 }) then queueItem(item, mate.slot); end
                tip(had and string.format('Your squad already has it: this only puts it on %s (!squad equip). With Auto-equip on, that slot is then locked to this piece.', mate.name)
                    or string.format('Give it to your squad and put it on %s (!squad equip). With Auto-equip on, that slot is then locked to this piece.', mate.name));
            end
        end
    end
end

-- (1.3) the Spells view: what the chosen mate (or any mate) can have at their level and the squad has not learned
-- (1.4) Does this mate have the spell? A mate that is out: its own sheet says (exact). 'pending': the squad learned it
-- (a scroll) but the mate has not been called since. A mate that is away: what !squad spells says the squad learned.
local function mateKnows(m, sp)
    local k = S.known[m.slot];
    if m.out and k and k.live and now() - k.at < 600 then
        if k.set[sp.norm] then return 'known', true; end
        if S.learned[sp.norm] then return 'pending', true; end
        return 'missing', true;
    end
    if S.scrollMode == false or S.learned[sp.norm] then return 'known', false; end
    return 'missing', false;
end

-- what the chosen mate (or any mate) can have at their level and the squad has not learned
local function spellRows(mates)
    local rows = {};
    for _, sp in ipairs(loadSpells()) do
        if sp.kind ~= 3 then   -- (summoning: avatars come from your pacts, not scrolls)
            local who, need, state, exact = {}, nil, 'known', true;
            for _, m in ipairs(mates) do
                local fits = false;
                for _, pair in ipairs({ { m.main, m.level, '' }, { m.sub, m.subLevel, ' (sub)' } }) do
                    local job = JOB_ID[pair[1] or ''];
                    local req = job and sp.levels[job] or nil;
                    if req and req >= SCROLL_LEVEL and req <= (pair[2] or 0) then
                        who[#who + 1] = string.format('%s: %s level %d%s', m.name, pair[1], req, pair[3]);
                        need = math.min(need or 99, req);
                        fits = true;
                    end
                end
                if fits then
                    local st, ex = mateKnows(m, sp);
                    exact = exact and ex;
                    if st == 'missing' then state = 'missing'; elseif st == 'pending' and state == 'known' then state = 'pending'; end
                end
            end
            if #who > 0 then
                rows[#rows + 1] = { spell = sp, who = who, need = need, state = state, exact = exact, learned = state ~= 'missing' };
            end
        end
    end
    table.sort(rows, function(a, b)
        if a.spell.kind ~= b.spell.kind then return a.spell.kind < b.spell.kind; end
        if a.need ~= b.need then return a.need < b.need; end
        return a.spell.name < b.spell.name;
    end);
    return rows;
end

local function drawSpells(mate, fs)
    -- (1.3.1) asked once by itself; after that only the button asks (no answer must not mean asking every 8 seconds)
    if S.learnedAt == nil and not S.spellsAsked then S.spellsAsked = true; S.wantSpells = true; askSheets(mate and { mate } or S.mates); end
    if imgui.Button('Ask again##spells', { 0, 0 }) then
        S.wantSpells = true; S.spellsNoAnswer = false; scan();
        askSheets(mate and { mate } or S.mates);
    end
    tip('Ask the server what your squad has learned again (!squad spells), and look through your bags for scrolls again.');
    imgui.SameLine();
    imgui.PushItemWidth(fs * 10);
    imgui.InputText('##spellsearch', S.spellSearch, 48);
    imgui.PopItemWidth();
    tip('Search by name');
    imgui.SameLine();
    imgui.Checkbox('Show learned too', S.showLearned);

    -- (1.4) every mate shown is out and its own sheet came in: that is exact, !squad spells is not needed
    local targets = mate and { mate } or S.mates;
    local allExact = #targets > 0;
    for _, m in ipairs(targets) do
        local k = S.known[m.slot];
        if not (m.out and k and k.live) then allExact = false; end
    end
    if S.scrollMode == false and not allExact then
        ctxt(COLORS.good, 'Nothing is missing: on this world squad mates know every spell their jobs learn at their level');
        ctxt(COLORS.dim, '(the launcher option "Squad mates learn spells from scrolls" is off).');
        return;
    elseif S.learnedAt == nil and not allExact then
        if S.spellsNoAnswer then
            ctxt(COLORS.bad, 'No answer from the server to !squad spells. Press Ask again.');
        else
            ctxt(COLORS.dim, 'Asking the server what your squad has learned...');
        end
        return;
    end
    if #S.mates == 0 then
        ctxt(COLORS.dim, S.matesAt and 'You have no squad mates yet.' or 'Asking the server for your squad mates...');
        return;
    end

    local mates = mate and { mate } or S.mates;
    local rows = spellRows(mates);
    local q = (S.spellSearch[1] or ''):lower();
    local missing, haveScroll, shownRows = 0, 0, {};
    for _, r in ipairs(rows) do
        local learned = r.learned;
        if not learned then
            missing = missing + 1;
            if r.spell.kind ~= 6 and S.scrolls[r.spell.norm] then haveScroll = haveScroll + 1; end
        end
        if (S.showLearned[1] or not learned) and (q == '' or r.spell.name:lower():find(q, 1, true)) then
            shownRows[#shownRows + 1] = r;
        end
    end
    if S.spellsShort and not S.learnedIdSet then
        ctxt(COLORS.warn, string.format('%d learned spell name(s) from !squad spells were not read. Type /sqtrade spells and send what it prints.', S.spellsShort));
    end
    if S.unmatched and #S.unmatched > 0 then
        ctxt(COLORS.warn, string.format('The server lists %d learned spell(s); %d of those names were not recognised (hover).', S.learnedTotal or 0, #S.unmatched));
        tip('These names from !squad spells did not match a spell in the game\'s list, so their spells may show as missing:\n' .. table.concat(S.unmatched, ', '));
    end
    ctxt(COLORS.dim, string.format('%s: %d spell(s) of level %d+ their jobs can have now are missing; you have the scroll for %d.',
        mate and mate.name or 'All your mates', missing, SCROLL_LEVEL, haveScroll));
    tip('Spells below level ' .. SCROLL_LEVEL .. ' come by themselves. A learned spell is the whole squad\'s: every mate whose job and level fit can cast it from their next call. Summoning is not listed: avatars come from your own pacts.');

    do
        local exactNames, guessNames = {}, {};
        for _, m in ipairs(targets) do
            local k = S.known[m.slot];
            if m.out and k and k.live then exactNames[#exactNames + 1] = m.name; else guessNames[#guessNames + 1] = m.name; end
        end
        if #exactNames > 0 then
            ctxt(COLORS.good, 'Read from the mate itself (out): ' .. table.concat(exactNames, ', '));
            tip('The spells a mate that is out can cast now, as the server reports them (the same list as the Profile\'s Spells and abilities).');
        end
        if #guessNames > 0 then
            ctxt(COLORS.dim, 'From !squad spells (call them for an exact list): ' .. table.concat(guessNames, ', '));
            tip('A mate that is away has no list of its own: what the squad learned from scrolls (!squad spells) is used. Call it, then Ask again.');
        end
    end

    local footer = fs * (4.2 + math.min(#S.log, 4) * 1.35);
    imgui.BeginChild('##spells', { 0, -footer }, G('ImGuiChildFlags_Borders') or G('ImGuiChildFlags_Border') or 1);
    if #shownRows == 0 then
        ctxt(COLORS.good, missing == 0 and 'Your squad has every spell its jobs can use at their levels.' or 'Nothing matches the search.');
    end
    local lastKind = nil;
    for _, r in ipairs(shownRows) do
        local sp = r.spell;
        if sp.kind ~= lastKind then
            lastKind = sp.kind;
            ctxt(COLORS.rare, (sp.kind == 6) and 'Blue magic (learned from monsters, not scrolls)' or (SPELL_TYPE[sp.kind] .. ' magic'));
        end
        local learned = r.learned;
        local scroll = S.scrolls[sp.norm];
        local icon = scroll and itemIcon(scroll.id) or nil;
        if icon then pcall(imgui.Image, icon.ptr, { fs * 1.3, fs * 1.3 }); else imgui.Dummy({ fs * 1.3, fs * 1.3 }); end
        imgui.SameLine();
        if learned then ctxt(COLORS.dim, sp.name); else txt(sp.name); end
        tip(table.concat(r.who, '\n'));
        imgui.SameLine(fs * 13);
        txt('Lv' .. r.need);
        imgui.SameLine(fs * 16);
        txt(r.who[1]:match('^.-: (%a+)') or '');
        if #r.who > 1 then imgui.SameLine(); ctxt(COLORS.dim, '+' .. (#r.who - 1)); tip(table.concat(r.who, '\n')); end
        imgui.SameLine(fs * 22);
        if r.state == 'pending' then
            ctxt(COLORS.warn, 'Learned: call again');
            tip('The squad learned it, but this mate was out before that: it can cast it from its next call (Apply now, or dismiss and call).');
        elseif learned then
            ctxt(COLORS.given, 'Learned');
            if r.exact then tip('The mate knows it: read from the mate itself while it is out.'); end
        elseif sp.kind == 6 then
            ctxt(COLORS.dim, 'missing: from monsters');
            tip('Blue magic is learned by a squad Blue Mage out with you when the party defeats a monster that uses it (a chance each time).');
        elseif S.queued['scroll:' .. (scroll and scroll.id or 0)] then
            ctxt(COLORS.warn, (S.cur and scroll and S.cur.key == scroll.key) and 'working...' or 'queued');
        elseif scroll then
            ctxt(COLORS.warn, 'scroll in ' .. scroll.where);
            imgui.SameLine();
            if imgui.Button('Give scroll##sc' .. sp.id, { fs * 6, 0 }) then queueScroll(scroll); end
            tip('Give the scroll to your squad (!squad give): the whole squad learns ' .. sp.name .. '.');
        else
            ctxt(COLORS.bad, 'missing: no scroll');
            tip('You do not have the scroll for ' .. sp.name .. ' in any bag.');
        end
    end
    imgui.EndChild();

    if haveScroll > 0 then
        if imgui.Button(string.format('Give all scrolls you have (%d)', haveScroll), { 0, 0 }) then
            for _, r in ipairs(rows) do
                local scroll = S.scrolls[r.spell.norm];
                if scroll and r.spell.kind ~= 6 and not r.learned then queueScroll(scroll); end
            end
        end
        tip('Give every scroll you have for a missing spell above, one at a time.');
    else
        disabledButton('Give all scrolls you have', { 0, 0 });
    end
    if S.cur or #S.queue > 0 then
        imgui.SameLine();
        if imgui.Button('Stop##spells', { 0, 0 }) then stopAll(); end
        imgui.SameLine();
        ctxt(COLORS.warn, string.format('Working on %s (%d more)', S.cur and S.cur.name or '...', #S.queue));
    end
    if imgui.Checkbox('Quiet chat##spells', S.quiet) then saveCfg(); end
    for i = 1, math.min(#S.log, 4) do
        local e = S.log[i];
        ctxt(COLORS[e.kind] or COLORS.dim, e.at .. '  ' .. e.text);
    end
end

local function viewButton(label, view)
    local col = G('ImGuiCol_Button');
    local on = S.view == view;
    if on and col and has('PushStyleColor') then imgui.PushStyleColor(col, { 0.30, 0.45, 0.70, 1.0 }); end
    if imgui.Button(label .. '##view', { 0, 0 }) then
        -- (1.3.2) opening Spells asks the server again, so scrolls given elsewhere show
        if view == 'spells' and S.view ~= 'spells' then
            S.wantSpells = true; S.spellsNoAnswer = false;
            local m = S.mate and mateBySlot(S.mate) or nil;
            askSheets(m and { m } or S.mates);
        end
        S.view = view;
    end
    if on and col and has('PushStyleColor') then imgui.PopStyleColor(1); end
end

local function drawWindow()
    if imgui == nil then return; end
    local t = now();
    if t - S.scannedAt > 1 then scan(); end

    local fs = imgui.GetFontSize();
    imgui.SetNextWindowSize({ fs * 42, fs * 34 }, G('ImGuiCond_FirstUseEver') or 4);
    if not imgui.Begin('Squad Trade###squadtrade', S.open, 0) then
        imgui.End();
        return;
    end

    -- the mate row
    local mate = S.mate and mateBySlot(S.mate) or nil;
    local labels, slots = { S.view == 'spells' and 'All mates' or 'Just give it to the squad' }, { false };
    local current = 1;
    for _, m in ipairs(S.mates) do
        labels[#labels + 1] = string.format('%d  %s  %s%d%s', m.slot, m.name, m.main, m.level or 0,
            (m.sub and m.sub ~= '-') and ('/' .. m.sub .. (m.subLevel or '')) or '');
        slots[#slots + 1] = m.slot;
        if S.mate == m.slot then current = #labels; end
    end
    viewButton('Gear', 'gear');
    imgui.SameLine();
    viewButton('Spells', 'spells');
    tip('Spells: the spells your mates can have at their levels that the squad has not learned yet, and the scrolls you have for them.');
    imgui.SameLine();
    txt(S.view == 'spells' and 'For' or 'Equip on');
    imgui.SameLine();
    imgui.PushItemWidth(fs * 16);
    local pick = combo('##mate', labels, current);
    imgui.PopItemWidth();
    if pick then
        S.mate = slots[pick] or nil; mate = S.mate and mateBySlot(S.mate) or nil;
        if S.view == 'spells' then askSheets(mate and { mate } or S.mates); end
    end
    tip('Pick a mate to put the gear on after it is given. Given gear belongs to the whole squad: every mate can wear it.');
    imgui.SameLine();
    if imgui.Button('Refresh', { 0, 0 }) then askPanel(); scan(); end
    tip('Ask the server for your squad mates again (!squad panel), and look through your bags again.');
    if mate and S.caps.reapply1 and S.view == 'gear' then
        imgui.SameLine();
        if imgui.Button('Apply now', { 0, 0 }) then
            S.applyNow = mate.slot;
            if S.needApply then S.needApply[mate.slot] = nil; end
        end
        tip(string.format('Gear changes show the next time %s is called. This sends %s off and calls them again now (!squad reapply).', mate.name, mate.name));
        if S.needApply and S.needApply[mate.slot] then imgui.SameLine(); ctxt(COLORS.warn, 'new gear waiting'); end
    end
    if S.view == 'spells' then
        drawSpells(mate, fs);
        imgui.End();
        return;
    end
    if #S.mates == 0 then
        ctxt(COLORS.dim, S.matesAt and 'You have no squad mates yet.' or 'Asking the server for your squad mates...');
    end

    -- the filters
    imgui.PushItemWidth(fs * 10);
    imgui.InputText('##search', S.search, 48);
    imgui.PopItemWidth();
    tip('Search by name');
    imgui.SameLine();
    imgui.PushItemWidth(fs * 10.5);
    local whereLabels, whereIds, whereCur = { 'Everywhere' }, { false }, 1;
    for _, c in ipairs(S.present) do
        whereLabels[#whereLabels + 1] = c.name;
        whereIds[#whereIds + 1] = c.id;
        if S.where == c.id then whereCur = #whereLabels; end
    end
    local w = combo('##where', whereLabels, whereCur);
    if w then S.where = whereIds[w] or nil; end
    imgui.SameLine();
    local labelsS = {};
    for i, f in ipairs(SLOT_FILTERS) do labelsS[i] = f.label; end
    local sf = combo('##slot', labelsS, S.slotFilter);
    if sf then S.slotFilter = sf; end
    imgui.PopItemWidth();
    if imgui.Checkbox('Hide given', S.hideGiven) then saveCfg(); end
    tip('Hide what your squad already has (as far as this window knows: what was given here, or answered "already has").');
    if mate then
        imgui.SameLine();
        imgui.Checkbox('Only what ' .. mate.name .. ' can wear', S.onlyWearable);
    end

    -- the list
    local footer = fs * (9.5 + math.min(#S.log, 4) * 1.35);
    -- (1.0.1) newer Ashita ImGui takes child flags (a number) here, not a border bool: the same lookup servermenu uses
    imgui.BeginChild('##list', { 0, -footer }, G('ImGuiChildFlags_Borders') or G('ImGuiChildFlags_Border') or 1);
    local count, picked = 0, 0;
    for _, item in ipairs(S.items) do
        if shown(item) then
            count = count + 1;
            drawRow(item, mate, fs);
        end
        if S.checked[item.key] and S.checked[item.key][1] and not S.given[item.id] then picked = picked + 1; end
    end
    if count == 0 then
        ctxt(COLORS.dim, #S.items == 0 and 'No gear in any of your bags.' or 'Nothing matches the filters.');
    end
    imgui.EndChild();

    -- the selection
    txt(string.format('%d shown, %d ticked.', count, picked));
    imgui.SameLine();
    if imgui.Button('Tick all shown', { 0, 0 }) then
        for _, item in ipairs(S.items) do
            if shown(item) and not S.queued[item.key] and not S.given[item.id] and not (mate and whyNot(mate, item.info)) then
                S.checked[item.key] = { true };
            end
        end
    end
    imgui.SameLine();
    if imgui.Button('Clear', { 0, 0 }) then S.checked = {}; end

    local function queueTicked(withMate)
        local n = 0;
        for _, item in ipairs(S.items) do
            local box = S.checked[item.key];
            if box and box[1] and not S.given[item.id] then
                local m = withMate and mate or nil;
                if m == nil or whyNot(m, item.info) == nil then
                    if queueItem(item, m and m.slot or nil) then n = n + 1; end
                end
            end
        end
        if n == 0 then log('warn', 'Nothing ticked' .. (withMate and (' that ' .. mate.name .. ' can wear') or '') .. '.'); end
    end
    if picked > 0 then
        if imgui.Button(string.format('Give ticked (%d)', picked), { 0, 0 }) then queueTicked(false); end
        tip('Give every ticked piece to your squad, one at a time.');
        if mate then
            imgui.SameLine();
            if imgui.Button('Give + equip ticked on ' .. mate.name, { 0, 0 }) then queueTicked(true); end
            tip(string.format('Give every ticked piece and put each on %s. Two pieces for the same slot: the last one stays on.', mate.name));
        end
    else
        disabledButton('Give ticked', { 0, 0 });
    end
    if S.cur or #S.queue > 0 then
        imgui.SameLine();
        if imgui.Button('Stop', { 0, 0 }) then stopAll(); end
        imgui.SameLine();
        ctxt(COLORS.warn, string.format('Working on %s (%d more)', S.cur and S.cur.name or '...', #S.queue));
    end

    if imgui.Checkbox('Quiet chat', S.quiet) then saveCfg(); end
    tip('Keep the server\'s answers to this window out of the chat log; they are shown below instead.');

    -- the log
    for i = 1, math.min(#S.log, 4) do
        local e = S.log[i];
        ctxt(COLORS[e.kind] or COLORS.dim, e.at .. '  ' .. e.text);
    end

    imgui.End();
end

-- ---------------------------------------------------------------- events
local function checkCharacter()
    local name = charName();
    if name ~= S.char then
        S.char = name;
        S.mates, S.matesAt, S.mate, S.caps, S.channel = {}, nil, nil, {}, false;
        S.queue, S.cur, S.queued, S.checked = {}, nil, {}, {};
        S.learned, S.learnedAt, S.scrollMode, S.pendingLearn, S.spellsAsked, S.spellsNoAnswer = {}, nil, nil, nil, false, false;
        S.known, S.sheetIn, S.sheetWant = {}, nil, {};
        S.learnedIds, S.learnedIdSet, S.spellDebug, S.unmatched, S.spellsShort, S.learnedNames = nil, nil, nil, nil, nil, nil;
        if name then loadCfg(name); end
        if name and S.open[1] then askPanel(); end
    end
    return name;
end

ashita.events.register('load', 'squadtrade_load', function()
    checkCharacter();
end);

ashita.events.register('d3d_present', 'squadtrade_present', function()
    local ok, err = pcall(function()
        local t = now();
        if checkCharacter() == nil then return; end
        -- (1.3.1) the !squad spells answer ran out: keep what came in (a names line we missed is better than asking forever)
        if S.pendingLearn and t > S.pendingLearn.deadline then
            local pl = S.pendingLearn;
            S.learnedTotal, S.unmatched, S.learnedNames = pl.total, pl.unmatched, pl.names;
            for id in pairs(S.learnedIdSet or {}) do local sp = spellById[id]; if sp then pl.got[sp.norm] = true; end end
            S.scrollMode, S.learnedAt, S.learned, S.pendingLearn = true, t, pl.got, nil;
            if pl.left > 0 then S.spellsShort = pl.left; else S.spellsShort = nil; end
        end
        if S.spellsAskUntil > 0 and t > S.spellsAskUntil and not S.wantSpells then
            if S.learnedAt == nil and S.pendingLearn == nil then
                S.spellsNoAnswer = true;
            end
            S.spellsAskUntil = 0;
        end
        -- a mate list is wanted when the window opens and none has come in yet (servermenu's own refreshes count too)
        if S.open[1] and S.matesAt == nil and not S.wantPanel and t > S.panelHideUntil then askPanel(); end
        if S.wantPanel and S.cur == nil and canSend(t) then
            S.wantPanel = false;
            S.panelHideUntil = t + PANEL_WAIT;
            send('!squad panel');
        elseif S.wantSpells and S.cur == nil and canSend(t) then
            S.wantSpells = false;
            S.spellsAskUntil = t + PANEL_WAIT;
            S.pendingLearn, S.learnedIdSet, S.learnedIds = nil, nil, nil;
            send('!squad spells');
        elseif S.sheetWant[1] and S.cur == nil and not S.wantPanel and not S.wantSpells and canSend(t) then
            local slot = table.remove(S.sheetWant, 1);
            S.sheetHideUntil = t + PANEL_WAIT;
            send('!squad sheet ' .. slot);
        elseif S.applyNow and canSend(t) then
            send('!squad reapply ' .. S.applyNow);
            S.applyNow = nil;
        else
            step(t);
        end
        if S.open[1] then drawWindow(); end
    end);
    if not ok and not S.renderError then
        S.renderError = true;
        say('the window hit a problem and was closed: ' .. tostring(err));
        S.open[1] = false;
    end
end);

ashita.events.register('text_in', 'squadtrade_text_in', function(e)
    local text = unstamp(strip(e.message_modified or e.message));
    local t = now();
    local sheetAt = text:find('squadsheet:', 1, true);
    if sheetAt then
        onSheet(text:sub(sheetAt + 11), t);
        if not e.blocked and t < S.sheetHideUntil then e.blocked = true; end
        return;
    end
    local at = text:find('squadpanel:', 1, true);
    if at then
        local payload = text:sub(at + 11);
        local lines = S.feed and S.feed:take(payload) or nil;
        if lines == nil then onPanel(payload); end
        for _, line in ipairs(lines or {}) do onPanel(line); end
        -- Only our own ask is hidden here, and only when no one has hidden it already: servermenu hides these lines
        -- itself, and stops reading a line another add-on has blocked.
        if not e.blocked and t < S.panelHideUntil then e.blocked = true; end
        return;
    end
    -- (1.3.3) answers are read even from a line another add-on hid already; only the hiding waits for an unhidden line
    local answer = onReply(text, t);
    if e.blocked then return; end
    if answer then
        if S.quiet[1] then e.blocked = true; end
        return;
    end
    if t < S.hideUntil then
        -- the echo of our own typed command, and the game's generic line after an add-on's /say
        if text:find('!squad give %d') or text:find('!squad equip %d') or text:find('!squad panel') or text:find('!squad spells') or text:find('!squad sheet %d') or text:find('!squad reapply %d') then
            e.blocked = true;
        elseif text:match('^%.%.%.%s*A command error occurred%.$') then
            e.blocked = true;
        end
    end
end);

ashita.events.register('command', 'squadtrade_command', function(e)
    local args = e.command:args();
    if #args == 0 then return; end
    local first = args[1]:lower();
    if first == '/say' or first == '/s' then
        -- another add-on's (or your own) chat line: wait SAY_GAP after it before typing ours (ours are not counted)
        local t = now();
        local own = false;
        for i = #S.ownSayAt, 1, -1 do
            local o = S.ownSayAt[i];
            if t - o.at > 5 then table.remove(S.ownSayAt, i);
            elseif not own and o.text == e.command then table.remove(S.ownSayAt, i); own = true; end
        end
        if not own then S.otherSayAt = t; end
        return;
    end
    if first ~= '/sqtrade' and first ~= '/squadtrade' then return; end
    e.blocked = true;
    local sub = (args[2] or ''):lower();
    if sub == 'spells' then
        -- (1.3.3) what the window read from the last !squad spells, and what it shows as missing
        local d = S.spellDebug;
        say(string.format('learned list: %s; server count %s; names read %d; ids line %s; matched %d spell(s).',
            S.scrollMode == false and 'switch off (nothing needs a scroll)' or (S.learnedAt and 'read' or 'not read yet'),
            tostring(S.learnedTotal or '?'), S.learnedNames and #S.learnedNames or 0, S.learnedIdSet and 'yes' or 'no',
            (function() local c = 0; for _ in pairs(S.learned) do c = c + 1; end return c; end)()));
        if d then
            say('count line: ' .. d.header);
            for i, l in ipairs(d.lines) do say('names line ' .. i .. ': ' .. l); end
        end
        if S.unmatched and #S.unmatched > 0 then say('not recognised: ' .. table.concat(S.unmatched, ', ')); end
        for _, m in ipairs(S.mates) do
            local k = S.known[m.slot];
            say(string.format('%s (slot %d, %s): %s', m.name, m.slot, m.out and 'out' or 'away',
                k and (k.live and string.format('sheet read %d s ago, %d spell(s)%s', math.floor(now() - k.at), k.n,
                    #k.names > 0 and ('; not matched: ' .. table.concat(k.names, ', ')) or '') or 'sheet without spells (not out)') or 'no sheet read'));
        end
        local mate = S.mate and mateBySlot(S.mate) or nil;
        local miss = {};
        for _, r in ipairs(spellRows(mate and { mate } or S.mates)) do
            if not r.learned then miss[#miss + 1] = r.spell.name .. ' (' .. r.spell.norm .. ')'; end
        end
        say('shown as missing for ' .. (mate and mate.name or 'all mates') .. ': ' .. (#miss > 0 and table.concat(miss, ', ') or 'none'));
        return;
    elseif sub == 'refresh' then
        S.open[1] = true;
        askPanel();
    elseif sub == 'show' then
        S.open[1] = true;
    elseif sub == 'hide' then
        S.open[1] = false;
    elseif sub == 'help' then
        say('/sqtrade  open or close the window  |  /sqtrade refresh  ask for your squad mates again');
    else
        S.open[1] = not S.open[1];
    end
    if S.open[1] then S.renderError = false; S.scannedAt = -1000; end
end);

ashita.events.register('unload', 'squadtrade_unload', function()
    saveCfg();
    icons = {};
end);
