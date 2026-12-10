--[[
craftzilla 1.0  (XI: Forever Offline, 2026-12-03)

Craftzilla in the game: the XIFO app's Crafting screen in a window. Biscuit (the kit's own pitbull, in an apron this
time) holds a crystal that shimmers through the elements, goes white-hot and bursts into glitter; half a minute later
the thing you asked for is in your inventory. It uses the materials you carry (inventory, Mog Satchel, Mog Sack, Mog
Case; never what you wear), and can buy what is missing: guild and NPC shop prices or the auction house's, whichever
is lower (hardcore characters: shops only).

  /craftzilla            the window, open / shut          /craftzilla show, /craftzilla hide        (also /cz)
  /craftzilla find TEXT  recipes with TEXT in their name (/craftzilla find alone shows them all again)
  /craftzilla stop       stop auto-crafting
  /craftzilla size N     how big the workshop is drawn: 2, 2.5 (default), 3 or 4

One craft takes 30 seconds. The numbers are the game's own: success and break chances, high quality tiers, what a
break loses, skill-ups and guild rank caps, with your plain skill (no gear, food or guild support). The server does
the crafting (modules/custom/late/craftzilla.lua): the window sends "!craftzilla craft <recipe>" for you when
the crystal is ready and shows what came back. Auto-craft goes on until the materials or the gil run out, with the
window open or shut, for as long as this add-on is loaded.

The launcher copies this add-on into Ashita but does not start it: it is off until a player turns it on in
OPTIONS > Addons (or types /addon load craftzilla). data.lua and rules.lua are copies of the kit's
dev/craftzilla/craftzilla_data.lua and craftzilla_rules.lua (the server reads the same two files);
assets\*.png come from the XIFO app's art/make_pixel_craft.py --addon.
]]

addon.name    = 'craftzilla';
addon.author  = 'XI: Forever Offline';
addon.version = '1.0.1';
addon.desc    = 'Craftzilla: Biscuit crafts for you with the materials in your bags. Auto-craft, auto-rebuy, the real crafting odds.';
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
    if not ok or mod == nil then error('craftzilla: ' .. name .. '.lua could not be loaded: ' .. tostring(mod), 0); end
    return mod;
end
local gfx = part('gfx');
local R = part('rules');
local D = part('data');

local function has(name) return type(imgui[name]) == 'function'; end
local function G(name) return rawget(_G, name); end
local function now() return os.clock(); end

local function say(text)
    print('\31\200[\31\05Craftzilla\31\200]\30\01 ' .. text);
end

local function configDir()
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' or base == '' then return nil; end
    if not base:match('[\\/]$') then base = base .. '\\'; end
    return base .. 'config\\addons\\craftzilla\\';
end

local function makeDir(path)
    if ashita and ashita.fs and ashita.fs.create_directory then pcall(ashita.fs.create_directory, path); end
end

-----------------------------------------------------------------------
-- the recipes, by craft
-----------------------------------------------------------------------
local SECONDS = R.CRAFT_SECONDS;
local CARRIED = { 0, 5, 6, 7, 1, 2, 4, 9 };        -- inventory, Mog Satchel, Mog Sack, Mog Case; then (2026-12-08, FalconX51) Mog Safe, Storage, Mog Locker, Mog Safe 2
local RANKS = { [0] = 'Amateur', 'Recruit', 'Initiate', 'Novice', 'Apprentice', 'Journeyman', 'Craftsman', 'Artisan', 'Adept', 'Veteran', 'Expert' };
local ELEMENT_COLORS = { [0] = '#FF5A3C', '#8FE3FF', '#6FE06A', '#E0B050', '#C77DFF', '#4C8DFF', '#FFF6C8', '#7A5CC8' };

local function itemName(id)
    local item = D.items[id];
    return item and item[1] or ('Item ' .. tostring(id));
end

local BY_ID, BY_CRAFT, INFO = {}, {}, {};
for c = 0, 7 do BY_CRAFT[c] = {}; end
for _, recipe in ipairs(D.recipes) do
    local craft, level = R.mainOf(recipe);
    BY_ID[recipe[1]] = recipe;
    INFO[recipe] = { craft = craft, level = level, name = itemName(recipe[6][1]) };
    local list = BY_CRAFT[craft];
    list[#list + 1] = recipe;
end
for c = 0, 7 do
    table.sort(BY_CRAFT[c], function(a, b)
        local ia, ib = INFO[a], INFO[b];
        if ia.level ~= ib.level then return ia.level < ib.level; end
        if ia.name ~= ib.name then return ia.name < ib.name; end
        return a[1] < b[1];
    end);
end

-- "3 Copper Ore, Tin Ore": a recipe's ingredients, written once
local function ingredients(recipe)
    local info = INFO[recipe];
    if info.needs == nil then
        local need, ids, names = R.needOf(recipe), {}, {};
        for id in pairs(need) do ids[#ids + 1] = id; end
        table.sort(ids);
        for _, id in ipairs(ids) do names[#names + 1] = (need[id] > 1 and (need[id] .. ' ') or '') .. itemName(id); end
        info.needs = table.concat(names, ', ');
    end
    return info.needs;
end

local function fmtSkill(tenths)
    return string.format('%d.%d', math.floor(tenths / 10), tenths % 10);
end

local function commas(n)
    local s = tostring(math.floor(n));
    local out = s:reverse():gsub('(%d%d%d)', '%1,'):reverse();
    return (out:gsub('^,', ''));
end

-----------------------------------------------------------------------
-- what the window knows
-----------------------------------------------------------------------
local Z = {
    open = { false },
    cfg = { size = 2.5, rebuy = false, tab = 0, recipe = nil, all = false },
    view = 'bench',
    world = nil, skills = nil, gil = 0,      -- from the server's hello (and every answer after it)
    helloAt = nil, helloTries = 0, stale = true, me = nil,
    run = nil,                               -- { recipe, at, auto, tries }: a craft on the bench
    waiting = nil,                           -- when the craft was asked of the server
    burst = nil,                             -- { at, kind, item, label }
    total = 0, hq = 0, breaks = 0,
    feed = {},                               -- the last few lines: { text, kind }
    queue = {}, sentAt = -10,
    find = '',
    resize = nil,
};
local SIZES = { 2, 2.5, 3, 4 };

local function loadSettings()
    local dir = configDir();
    local f = dir and io.open(dir .. 'settings.txt', 'r');
    if not f then return; end
    for line in f:lines() do
        local k, v = line:match('^%s*(%w+)%s*=%s*(.-)%s*$');
        if k == 'size' then Z.cfg.size = math.max(2, math.min(4, tonumber(v) or 2.5));
        elseif k == 'rebuy' then Z.cfg.rebuy = (v == 'on');
        elseif k == 'tab' then Z.cfg.tab = math.max(0, math.min(7, math.floor(tonumber(v) or 0)));
        elseif k == 'recipe' then Z.cfg.recipe = BY_ID[tonumber(v) or 0] and tonumber(v) or nil;
        elseif k == 'all' then Z.cfg.all = (v == 'on'); end
    end
    f:close();
end

local function saveSettings()
    local dir = configDir();
    if not dir then return; end
    makeDir(dir);
    local f = io.open(dir .. 'settings.txt', 'w');
    if not f then return; end
    f:write('size = ' .. tostring(Z.cfg.size) .. '\n');
    f:write('rebuy = ' .. (Z.cfg.rebuy and 'on' or 'off') .. '\n');
    f:write('tab = ' .. tostring(Z.cfg.tab) .. '\n');
    if Z.cfg.recipe then f:write('recipe = ' .. tostring(Z.cfg.recipe) .. '\n'); end
    f:write('all = ' .. (Z.cfg.all and 'on' or 'off') .. '\n');
    f:close();
end

local function tell(text, kind)
    table.insert(Z.feed, 1, { text = text, kind = kind or 'info' });
    while #Z.feed > 5 do table.remove(Z.feed); end
    if not Z.open[1] and kind ~= 'info' then say(text); end       -- (the window is shut: the chat log gets what was made, lost and learnt)
end

-----------------------------------------------------------------------
-- the game: who is logged in, what is in the bags
-----------------------------------------------------------------------
local function call(obj, method, ...)
    if obj == nil then return nil; end
    local ok, fn = pcall(function() return obj[method]; end);
    if not ok or fn == nil then return nil; end
    local good, value = pcall(fn, obj, ...);
    if good then return value; end
    return nil;
end

local function memory()
    local ok, m = pcall(function() return AshitaCore:GetMemoryManager(); end);
    return ok and m or nil;
end

local function loggedIn()
    local party = call(memory(), 'GetParty');
    local zone = call(party, 'GetMemberZone', 0);
    return type(zone) == 'number' and zone > 0;
end

-- { item = how many } in the bags the character carries, less what is worn; looked up twice a second at most
local BAGS = { at = -10, have = {}, gil = nil };
local function bags()
    local t = now();
    if t - BAGS.at < 0.4 then return BAGS.have, BAGS.gil; end
    BAGS.at = t;
    local have, gil = {}, nil;
    local inv = call(memory(), 'GetInventory');
    if inv ~= nil then
        local worn = {};
        for slot = 0, 15 do
            local eq = call(inv, 'GetEquippedItem', slot);
            local index = eq and tonumber(eq.Index) or 0;
            if index > 0 then worn[index % 65536] = true; end          -- container * 256 + slot
        end
        for _, bag in ipairs(CARRIED) do
            local size = call(inv, 'GetContainerCountMax', bag);
            if type(size) == 'number' then
                for slot = 1, math.min(size, 120) do
                    local item = call(inv, 'GetContainerItem', bag, slot);
                    local id = item and tonumber(item.Id) or 0;
                    if id > 0 and id < 65535 and not worn[bag * 256 + slot] then
                        have[id] = (have[id] or 0) + (tonumber(item.Count) or 0);
                    end
                end
            end
        end
        local purse = call(inv, 'GetContainerItem', 0, 0);
        if purse and tonumber(purse.Count) then gil = tonumber(purse.Count); end
    end
    BAGS.have, BAGS.gil = have, gil;
    return have, gil;
end

local function gilNow()
    local _, gil = bags();
    return gil or Z.gil or 0;
end

-- nil when the game cannot say (the server knows, and says so when the craft is asked for)
local function hasKey(id)
    local player = call(memory(), 'GetPlayer');
    local v = call(player, 'HasKeyItem', id);
    if v == nil then return nil; end
    return v == true or v == 1;
end

-----------------------------------------------------------------------
-- talking to the server: "!craftzilla ..." out, "cz|..." lines back
-----------------------------------------------------------------------
local function ask(command, delay)
    Z.queue[#Z.queue + 1] = { at = now() + (delay or 0), command = '/say !craftzilla ' .. command };
end

local function pump()
    local t = now();
    if #Z.queue == 0 or t - Z.sentAt < 1.0 then return; end
    for i, item in ipairs(Z.queue) do
        if item.at <= t then
            table.remove(Z.queue, i);
            Z.sentAt = t;
            local chat = AshitaCore:GetChatManager();
            if chat then pcall(function() chat:QueueCommand(1, item.command); end); end
            return;
        end
    end
end

local function hello()
    Z.helloAt = now();
    Z.helloTries = Z.helloTries + 1;
    ask('hello');
end

local function odds(recipe)
    if not Z.skills or not Z.world then return nil; end
    return R.odds(recipe, Z.skills, Z.world);
end

-- why a recipe cannot be made right now: 'content', 'key', 'skill', 'rare' or nil
local function blocked(recipe)
    if not Z.world or not Z.skills then return nil; end
    if not Z.world.tags[recipe[8]] then return 'content'; end
    if recipe[2] ~= 0 and hasKey(recipe[2]) == false then return 'key'; end
    if not R.skillOk(recipe, Z.skills) then return 'skill'; end
    local result = D.items[recipe[6][1]];
    if result and result[3] % 2 == 1 and (bags()[recipe[6][1]] or 0) > 0 then return 'rare'; end
    return nil;
end

-- the crystal a craft would use: the HQ crystal when it is the only one at hand
local function crystalFor(recipe)
    local have = bags();
    local crystal = recipe[4];
    if (have[crystal] or 0) < 1 and (have[crystal + R.HQ_CRYSTAL_STEP] or 0) > 0 then return crystal + R.HQ_CRYSTAL_STEP; end
    return crystal;
end

-- what one craft is missing: the list { item, short }, what buying it costs (nil when some of it is not sold)
local function shortFor(recipe)
    local have = bags();
    local need = R.needOf(recipe);
    local crystal = crystalFor(recipe);
    need[crystal] = (need[crystal] or 0) + 1;
    local missing, cost = {}, 0;
    for item, count in pairs(need) do
        local short = count - (have[item] or 0);
        if short > 0 then
            missing[#missing + 1] = { item, short };
            local source, price = R.offerOf(D.items[item], Z.world or { ah = false, ahRate = 1 });
            if source and cost then cost = cost + price * short; else cost = nil; end
        end
    end
    return missing, cost;
end

local WHY = {
    recipe = "The server does not know that recipe. Update the kit, press PLAY and try again.",
    dead = "You can't craft while you are knocked out.",
    wait = 'Biscuit needs 30 seconds for each craft.',
    content = 'That recipe belongs to content that is switched off in your world.',
    key = 'That recipe needs a guild key item you do not have.',
    skill = 'That recipe is more than 15 levels above your skill.',
    rare = 'You already have that Rare item.',
    materials = 'The materials ran out.',
    gil = 'The gil ran out.',
    full = 'Your inventory is full.',
    busy = 'The game is using one of the materials right now (a trade, a synthesis). Nothing was used.',
    unsold = 'Nobody sells that to you.',
    enough = 'You already have enough for that.',
};

local function stopRun(text, kind)
    Z.run, Z.waiting = nil, nil;
    if text then tell(text, kind); end
end

local function begin(recipe, auto, tries)
    Z.run = { recipe = recipe[1], at = now(), auto = auto, tries = tries or 0 };
    Z.waiting = nil;
end

local function split(line)
    local out = {};
    for field in (line .. '|'):gmatch('([^|]*)|') do out[#out + 1] = field; end
    return out;
end

local function numbers(csv)
    local out = {};
    for v in tostring(csv or ''):gmatch('[^,]+') do out[#out + 1] = tonumber(v) or 0; end
    return out;
end

-- one of the server's lines, without its "cz|"
local function onLine(line)
    local f = split(line);
    local verb = f[1];
    if verb == 'hello' then
        Z.stale, Z.helloTries = false, 0;
        local tags = {};
        for _, i in ipairs(numbers(f[10])) do tags[i] = true; end
        Z.world = { rate = tonumber(f[2]) or 1, hq = tonumber(f[3]) or 1, cap = tonumber(f[4]) or 600, spec = tonumber(f[5]) or 400,
                    modern = f[6] == '1', ahRate = tonumber(f[7]) or 1, ah = f[8] == '1', mode = tonumber(f[9]) or 0, tags = tags };
        Z.gil = tonumber(f[11]) or 0;
        SECONDS = math.max(5, tonumber(f[12]) or R.CRAFT_SECONDS);
    elseif verb == 'skills' then
        local s, r = numbers(f[2]), numbers(f[3]);
        local skills = { skill = {}, rank = {} };
        for c = 0, 7 do skills.skill[c] = s[c + 1] or 0; skills.rank[c] = r[c + 1] or 0; end
        Z.skills = skills;
    elseif verb == 'bought' then
        local id, count, price = tonumber(f[2]) or 0, tonumber(f[3]) or 0, tonumber(f[4]) or 0;
        Z.gil = tonumber(f[6]) or Z.gil;
        BAGS.at = -10;
        tell(string.format('Bought %d %s for %s gil (%s).', count, itemName(id), commas(count * price), f[5] == 'ah' and 'auction house' or 'shop'), 'info');
    elseif verb == 'stocked' then
        Z.gil = tonumber(f[5]) or Z.gil;
        BAGS.at = -10;
        tell(string.format('Stocked up for %d craft%s: %s gil.', tonumber(f[3]) or 0, f[3] == '1' and '' or 's', commas(tonumber(f[4]) or 0)), 'info');
    elseif verb == 'result' then
        local recipe = BY_ID[tonumber(f[2]) or 0];
        local outcome, item, qty = f[3], tonumber(f[4]) or 0, tonumber(f[5]) or 0;
        Z.gil = tonumber(f[8]) or Z.gil;
        BAGS.at = -10;
        for pair in tostring(f[7] or ''):gmatch('[^,]+') do
            local c, amount = pair:match('^(%d+):(-?%d+)$');
            c, amount = tonumber(c), tonumber(amount);
            if c and amount and amount > 0 then
                tell(R.CRAFTS[c] .. ' skill rises ' .. fmtSkill(amount) .. '.', 'skill');
            elseif c and amount then
                tell(R.CRAFTS[c] .. ' skill falls ' .. fmtSkill(-amount) .. ' (crafting specialization).', 'bad');
            end
        end
        Z.total = Z.total + 1;
        if outcome == 'fail' then
            Z.breaks = Z.breaks + 1;
            local names = {};
            for _, id in ipairs(numbers(f[6])) do names[#names + 1] = itemName(id); end
            tell('The synthesis failed. ' .. (#names > 0 and ('Lost: ' .. table.concat(names, ', ') .. '.') or 'Only the crystal was lost.'), 'bad');
            Z.burst = { at = now(), kind = 'fail' };
        else
            local hq = outcome ~= 'nq';
            if hq then Z.hq = Z.hq + 1; end
            tell((hq and 'High quality! ' or '') .. 'Made ' .. qty .. ' ' .. itemName(item) .. '.', 'good');
            Z.burst = { at = now(), kind = hq and 'hq' or 'nq', item = item, label = itemName(item) .. (qty > 1 and (' x' .. qty) or '') .. (hq and ' +' .. (#outcome > 2 and outcome:sub(3) or '1') or '') };
        end
        -- on to the next one, or done
        local run = Z.run;
        Z.waiting = nil;
        if run and run.auto and recipe and run.recipe == recipe[1] then
            begin(recipe, true);
        else
            Z.run = nil;
        end
    elseif verb == 'stop' then
        local why = f[2] or '';
        local run = Z.run;
        if why == 'wait' and run and Z.waiting and run.tries < 2 then
            begin(BY_ID[run.recipe], run.auto, run.tries + 1);         -- (asked a moment too soon: once more round)
            return;
        end
        local text = WHY[why] or ('The server said no (' .. why .. ').');
        if (why == 'materials' or why == 'unsold') and Z.world and not Z.world.ah then
            text = text .. ' Hardcore characters buy only what guild and NPC shops sell.';
        end
        if run and Z.waiting then text = 'Crafting stopped: ' .. text:sub(1, 1):lower() .. text:sub(2); end
        stopRun(text, (why == 'enough') and 'info' or 'bad');
    end
end

local VERBS = { hello = true, skills = true, bought = true, stocked = true, result = true, stop = true };

local function strip(message)
    local text = tostring(message or ''):gsub('%z', ''):gsub('[\30\31].', ''):gsub('^%s+', ''):gsub('%s+$', '');
    return text;
end

-- a chat line: true when it was one of the server's (and so is kept out of the chat log)
local function onText(message)
    local text = strip(message);
    -- (2026-12-04, Josh, Quaiton, Yumainai, Phenomffxi: "The game server has not answered") the stock timestamp add-on
    -- puts "[hh:mm:ss] " in front of every line, so "cz|" sat past the 8th character and every answer was taken for chat:
    -- the window reads the original line now, and a time in front is taken off as well
    text = text:gsub('^%[[%d:%.%s]+[AaPp]?[Mm]?%]%s*', '');
    local at = text:find('cz|', 1, true);
    if not at or at > 8 then return false; end
    local rest = text:sub(at + 3);
    local verb = rest:match('^(%a+)|') or rest:match('^(%a+)$');
    if not verb or not VERBS[verb] then return false; end
    local ok, err = pcall(onLine, rest);
    if not ok and Z.lastError ~= err then
        Z.lastError = err;
        say('could not read the server: ' .. tostring(err));
    end
    return true;
end

-- every frame: send what is due, ask for the craft when the crystal is ready, give up on a server that does not answer
local function tick()
    local t = now();
    -- another character: nothing of the last one's is kept
    local name = call(call(memory(), 'GetParty'), 'GetMemberName', 0);
    if type(name) == 'string' and name ~= '' then
        if Z.me ~= nil and Z.me ~= name then
            Z.run, Z.waiting, Z.world, Z.skills, Z.burst = nil, nil, nil, nil, nil;
            Z.total, Z.hq, Z.breaks, Z.feed, Z.queue = 0, 0, 0, {}, {};
            Z.stale, Z.helloTries, Z.helloAt = true, 0, nil;
        end
        Z.me = name;
    end
    -- the server is asked what it knows when the window shows (a few times at most: an old server never answers)
    if Z.open[1] and loggedIn() and (Z.stale or Z.world == nil) and Z.helloTries < 3 and (Z.helloAt == nil or t - Z.helloAt > 6) then hello(); end
    local run = Z.run;
    if run and Z.waiting then
        if t - Z.waiting > 8 then
            if run.auto and run.tries < 2 then
                tell('No answer from the server. Trying again.', 'info');
                begin(BY_ID[run.recipe], true, run.tries + 1);
            else
                stopRun('Crafting stopped: the server did not answer.', 'bad');
            end
        end
    elseif run and t - run.at >= SECONDS then
        Z.waiting = t;
        ask(string.format('craft %d %d', run.recipe, Z.cfg.rebuy and 1 or 0));
    end
    pump();
end

-----------------------------------------------------------------------
-- drawing helpers
-----------------------------------------------------------------------
local U = { k = 1, ids = 0 };
local C = {
    bar = '#2A2140', gold = '#C9A048', yellow = '#FFE36A', white = '#FFFFFF', dim = '#A8A4C0', ink = '#E9ECF7', bad = '#FF8A7A',
    good = '#8FE39A', skill = '#9EE8FF', card = '#1C1930', cardEdge = '#3A3550', chip = '#24203A', chipOn = '#C9A048',
    chipText = '#E9ECF7', chipTextOn = '#241800', line = 'rgba(140,150,200,0.18)', off = '#5A566E',
};
local FEED = { good = C.good, bad = C.bad, skill = C.skill, info = C.dim };

local function px(n) return n * U.k; end

-- an invisible button over a box (nothing happens while the window lays itself out)
local function hit(x, y, w, h)
    U.ids = U.ids + 1;
    if gfx.dry then return false, false; end
    imgui.SetCursorScreenPos({ x, y });
    local clicked = imgui.InvisibleButton('##cz' .. U.ids, { math.max(1, w), math.max(1, h) });
    return clicked, (has('IsItemHovered') and imgui.IsItemHovered()) or false;
end

-- a button `w` wide (or as wide as its label); kind: 'primary', 'on', 'off' (cannot be pressed) or nil. Returns clicked, width.
local function button(x, y, label, kind, w)
    local h = px(24);
    w = w or (gfx.width(label, px(13), true) + px(22));
    local clicked, hover = hit(x, y, w, h);
    local fill, text = C.chip, C.chipText;
    if kind == 'primary' or kind == 'on' then fill, text = C.chipOn, C.chipTextOn;
    elseif kind == 'off' then fill, text = '#1C1A28', C.off; clicked = false;
    elseif hover then fill = '#322C4C'; end
    if hover and (kind == 'primary' or kind == 'on') then fill = '#E0B85C'; end
    gfx.rect(x, y, x + w, y + h, gfx.col(fill), px(5));
    local lw = gfx.width(label, px(13), true);
    gfx.text(x + (w - lw) / 2, y + (h - px(13) * 1.15) / 2, gfx.col(text), label, px(13), true);
    return clicked, w;
end

-- text over several lines; returns the height used
local function para(x, y, w, text, size, colour)
    local lines, line = {}, '';
    for word in tostring(text):gmatch('%S+') do
        local try = line == '' and word or (line .. ' ' .. word);
        if gfx.width(try, size) > w and line ~= '' then lines[#lines + 1] = line; line = word; else line = try; end
    end
    lines[#lines + 1] = line;
    for i, l in ipairs(lines) do gfx.text(x, y + (i - 1) * size * 1.3, colour, l, size); end
    return #lines * size * 1.3;
end

local function bar(x, y, w, title, right)
    gfx.rect(x, y, x + w, y + px(26), gfx.col(C.bar), 4);
    gfx.text(x + px(10), y + px(5), gfx.col(C.yellow), gfx.fit(title, px(14), w - px(20) - (right and (gfx.width(right, px(12)) + px(10)) or 0), true), px(14), true);
    if right then gfx.text(x + w - px(10) - gfx.width(right, px(12)), y + px(6), gfx.col(C.dim), right, px(12)); end
    return px(26);
end

-- an item's own picture from the game; a plain tile until it is there
local function itemIcon(id, x, y, size)
    local tex = gfx.item(id);
    if tex then
        gfx.image(tex, x, y, x + size, y + size);
    else
        gfx.rect(x, y, x + size, y + size, gfx.col(C.card), 3);
    end
end

-----------------------------------------------------------------------
-- the workshop: Biscuit, the crystal, the burst (the app's src/crafting/Scene.tsx, on a 160x120 grid)
-----------------------------------------------------------------------
local SHOP = { w = 1024, h = 512, pw = 640, ph = 480 };
local DOG = { w = 2048, h = 512, fw = 256, fh = 320, cols = 7, cw = 256, ch = 320, ox = 0, oy = 0 };       -- 7 frames, 64x80 at 4x
local DOG_FRAMES = { hold0 = 0, hold1 = 1, work0 = 2, work1 = 3, wow = 4, cheer = 5, oops = 6 };
local DOG_AT = { x = 48, y = 34, w = 64, h = 80 };
local CRY = { w = 128, h = 1024, fw = 64, fh = 96, cols = 2, cw = 64, ch = 96, ox = 0, oy = 0 };            -- 9 colours x 2 frames, 16x24 at 4x
local CRY_AT = { x = DOG_AT.x + 24, y = DOG_AT.y + 50, w = 16, h = 24, white = 8 };
local CX, CY = CRY_AT.x + CRY_AT.w / 2, CRY_AT.y + CRY_AT.h / 2;
local GLITTER = { [0] = '#FFFFFF', '#FFE27A', '#FFB3E6', '#9EE8FF' };
local BURST = 1.7;

-- a filled circle in rows one workshop pixel high (rows cut by the scene's edge stay round)
local function disc(cx, cy, r, P, col)
    local rows = math.max(4, math.floor(2 * r / P + 0.5));
    local step = 2 * r / rows;
    for i = 0, rows - 1 do
        local dy = -r + (i + 0.5) * step;
        local half = math.sqrt(math.max(0, r * r - dy * dy));
        gfx.rect(cx - half, cy - r + i * step, cx + half, cy - r + (i + 1) * step, col);
    end
end

local function diamond(x, y, r, col)
    if not gfx.triangle(x, y - r, x + r, y, x, y + r, col) then
        gfx.rect(x - r * 0.7, y - r * 0.7, x + r * 0.7, y + r * 0.7, col);
        return;
    end
    gfx.triangle(x, y - r, x - r, y, x, y + r, col);
end

-- phase 'idle' or 'work'; k how far through the craft (0-1); element 0-7; burst { at, kind, item, label } or nil
local function scene(x, y, P, phase, k, element, burst)
    local t = now();
    local ms = t * 1000;
    local w, h = 160 * P, 120 * P;
    local colour = ELEMENT_COLORS[element] or ELEMENT_COLORS[0];
    local since = burst and (t - burst.at) or math.huge;
    local bursting = since >= 0 and since < BURST;
    gfx.clip(x, y, x + w, y + h);
    gfx.rect(x, y, x + w, y + h, gfx.col('#4A382C'));
    gfx.image(gfx.tex(ASSETS .. 'workshop.png'), x, y, x + w, y + h, 0, 0, SHOP.pw / SHOP.w, SHOP.ph / SHOP.h);
    if phase == 'work' then gfx.rect(x, y, x + w, y + h, gfx.col(colour, 0.05 + 0.1 * k)); end

    -- Biscuit: calm when idle, tongue out at work, wide-eyed for the last moments, then a cheer or an "oops"
    local frame = (math.floor(ms / 600) % 2 == 1) and 'hold1' or 'hold0';
    if phase == 'work' then frame = k > 0.9 and 'wow' or ((math.floor(ms / 280) % 2 == 1) and 'work1' or 'work0'); end
    if burst and since < BURST + 0.9 then frame = burst.kind == 'fail' and 'oops' or 'cheer'; end

    -- the crystal: it shimmers through the other elements' colours, quicker as the craft goes on, and ends white-hot
    local speed = 1 + k * 5;
    local cycle = t * speed;
    local other = (element + 1 + (math.floor(cycle / 2) % 7)) % 8;
    local blend = phase == 'work' and (0.5 - 0.5 * math.cos(cycle * math.pi)) * (0.35 + 0.5 * k) or 0;
    local hot = (phase == 'work' and k > 0.85) and (k - 0.85) / 0.15 or 0;
    local bob = phase == 'work' and math.floor(math.sin(ms / (260 - 140 * k)) * (1 + k) + 0.5) or math.floor(math.sin(ms / 700) + 0.5);
    local pulse = phase == 'work' and (1 + 0.08 * math.sin(ms / (160 - 90 * k)) + 0.18 * hot) or 1;
    local shimmer = math.floor(ms / (phase == 'work' and 220 or 700)) % 2;
    local showCrystal = not (burst and since < BURST + 0.9);
    if showCrystal then
        local glow = phase == 'work' and (0.18 + 0.3 * k + 0.12 * math.sin(ms / 200)) or 0.1;
        local size = (26 + 30 * k + 14 * hot) * P;
        local gx, gy = x + CX * P, y + (CY + bob) * P;
        local halo = gfx.col(hot > 0.5 and '#FFFFFF' or colour, math.max(0, glow) * 0.6);
        disc(gx, gy, size / 2, P, halo);
        disc(gx, gy, size / 3, P, halo);
    end
    local dogTex = gfx.tex(ASSETS .. 'biscuit.png');
    gfx.sprite(dogTex, DOG, DOG_FRAMES[frame], x + DOG_AT.x * P, y + DOG_AT.y * P, x + (DOG_AT.x + DOG_AT.w) * P, y + (DOG_AT.y + DOG_AT.h) * P);
    if showCrystal then
        local tex = gfx.tex(ASSETS .. 'crystal.png');
        local cw, ch = CRY_AT.w * P * pulse, CRY_AT.h * P * pulse;
        local x0 = math.floor(x + CX * P - cw / 2 + 0.5);
        local y0 = math.floor(y + (CY + bob) * P - ch / 2 + 0.5);
        gfx.sprite(tex, CRY, element * 2 + shimmer, x0, y0, x0 + cw, y0 + ch, gfx.col('#FFFFFF', phase == 'idle' and 0.9 or 1));
        if blend > 0.02 then gfx.sprite(tex, CRY, other * 2 + shimmer, x0, y0, x0 + cw, y0 + ch, gfx.col('#FFFFFF', blend)); end
        if hot > 0 then gfx.sprite(tex, CRY, CRY_AT.white * 2 + shimmer, x0, y0, x0 + cw, y0 + ch, gfx.col('#FFFFFF', math.min(1, hot))); end
    end

    if burst then
        local fail = burst.kind == 'fail';
        -- a ring that opens, then glitter that flies out and falls (a break: grey puffs that drift up)
        if not fail and since >= 0 and since < 0.52 then
            local ring = since / 0.52;
            local rr = (8 + 44 * ring) * P;
            local col = gfx.col(burst.kind == 'hq' and '#FFD24A' or '#FFFFFF', 0.9 * (1 - ring));
            local dot = math.max(1, 2 * P * (1 - ring));
            for i = 0, 35 do
                local a = i / 36 * 2 * math.pi;
                local dx, dy = x + CX * P + math.cos(a) * rr, y + CY * P + math.sin(a) * rr;
                gfx.rect(dx - dot, dy - dot, dx + dot, dy + dot, col);
            end
        end
        if bursting then
            local n = fail and 9 or (burst.kind == 'hq' and 120 or 76);
            local seed = math.floor(burst.at * 1000) % 7;
            for i = 0, n - 1 do
                local a = i * 2.39996 + seed;
                local v = fail and (6 + (i % 4) * 3) or (14 + ((i * 37) % 46));
                local bx = CX + math.cos(a) * v * since * (fail and 0.6 or 1);
                local by = fail and (CY - 6 - (10 + i * 1.5) * since) or (CY + math.sin(a) * v * since - 22 * since + 30 * since * since);
                local life = fail and 1.1 or (1.0 + (i % 5) * 0.16);
                if since <= life then
                    local size = (fail and (4 + (i % 3)) or (2 + (i % 3))) * (1 - 0.4 * (since / life));
                    local twinkle = fail and 1 or ((math.floor(ms / 70 + i) % 3 == 0) and 0.35 or 1);
                    local alpha = math.min(1, 2.4 * (1 - since / life)) * twinkle;
                    local sx, sy, r = x + bx * P, y + by * P, size * P / 2;
                    if fail then
                        gfx.rect(sx - r, sy - r, sx + r, sy + r, gfx.col('#B8B4C4', alpha), r);
                    else
                        local c = (i % 3 == 0) and colour or ((burst.kind == 'hq' and i % 3 == 1) and '#FFD24A' or GLITTER[i % 4]);
                        diamond(sx, sy, r * 1.3, gfx.col(c, alpha));
                    end
                end
            end
        end
        if not fail and since >= 0 and since < 0.26 then gfx.rect(x, y, x + w, y + h, gfx.col('#FFFFFF', 0.85 * (1 - since / 0.26))); end
        -- what was made pops up at the top
        if not fail and since >= 0.25 and since < BURST + 0.9 then
            local pop = math.min(1, (since - 0.25) / 0.22);
            local scale = pop < 1 and (0.3 + 0.9 * pop) or (1 + 0.2 * math.max(0, 1 - (since - 0.47) / 0.18));
            local size = 16 * P * scale;
            local fade = math.min(1, pop * 2);
            if burst.item then
                local tex = gfx.item(burst.item);
                if tex then gfx.image(tex, x + w / 2 - size / 2, y + 6 * P, x + w / 2 + size / 2, y + 6 * P + size, 0, 0, 1, 1, gfx.col('#FFFFFF', fade)); end
            end
            if burst.label then
                local fs = math.max(11, 7 * P);
                local label = gfx.fit(burst.label, fs, w - 8 * P, true);
                local lw = gfx.width(label, fs, true);
                gfx.shadowed(x + (w - lw) / 2, y + 6 * P + 16 * P + 2, gfx.col(burst.kind == 'hq' and '#FFE27A' or '#FFFFFF', fade),
                    gfx.col('#2A1840', fade), label, fs, true);
            end
        end
    end
    gfx.clip();
    return h;
end

-----------------------------------------------------------------------
-- the workbench
-----------------------------------------------------------------------
local function recipeTitle(recipe)
    local info = INFO[recipe];
    return info.name .. (recipe[7][1] > 1 and (' x' .. recipe[7][1]) or '');
end

local function bench(x, y, w)
    local y0 = y;
    local recipe = Z.cfg.recipe and BY_ID[Z.cfg.recipe] or nil;
    local info = recipe and INFO[recipe] or nil;
    local have = bags();
    local run = (Z.run and recipe and Z.run.recipe == recipe[1]) and Z.run or nil;
    local t = now();

    -- header: what you are making, and the way to the recipe list
    local label = 'Recipes >';
    local bw = gfx.width(label, px(13), true) + px(22);
    y = y + bar(x, y, w - bw - px(6), recipe and recipeTitle(recipe) or 'Craftzilla');
    if button(x + w - bw, y - px(25), label, nil, bw) then Z.view = 'recipes'; end
    y = y + px(6);

    -- skill, gil, how it went
    local line = commas(gilNow()) .. ' gil';
    if info and Z.skills then
        local c = info.craft;
        line = R.CRAFTS[c] .. ' ' .. fmtSkill(Z.skills.skill[c]) .. '  (' .. (RANKS[Z.skills.rank[c]] or 'Amateur') .. ', cap ' .. ((Z.skills.rank[c] + 1) * 10) .. ')   -   ' .. line;
    end
    gfx.text(x + px(2), y, gfx.col(C.ink), gfx.fit(line, px(12), w - px(4)), px(12));
    y = y + px(16);
    if Z.total > 0 then
        gfx.text(x + px(2), y, gfx.col(C.dim), string.format('%d crafted  -  %d HQ  -  %d failed', Z.total, Z.hq, Z.breaks), px(12));
        y = y + px(16);
    end
    y = y + px(4);

    -- the workshop
    local P = w / 160;
    local k = 0;
    if run then k = Z.waiting and 1 or math.max(0, math.min(1, (t - run.at) / SECONDS)); end
    local element = recipe and R.elementOf(crystalFor(recipe)) or 6;
    y = y + scene(x, y, P, run and 'work' or 'idle', k, element, Z.burst) + px(8);

    if not loggedIn() then
        y = y + para(x, y, w, 'Log in with a character first.', px(13), gfx.col(C.dim)) + px(8);
        return y - y0;
    end
    if Z.world == nil or Z.skills == nil then
        local waited = Z.helloAt and (t - Z.helloAt) or 0;
        y = y + para(x, y, w, waited > 5 and "The game server has not answered. Craftzilla needs the kit's own server, up to date: update the kit and press PLAY."
            or 'Asking the game server about your crafting skills...', px(13), gfx.col(waited > 5 and C.bad or C.dim)) + px(8);
        return y - y0;
    end
    if not recipe then
        y = y + para(x, y, w, 'Biscuit is ready to work. Pick a recipe: he uses the materials in your bags, or you can buy them here.', px(13), gfx.col(C.ink)) + px(8);
        if button(x, y, 'Pick a recipe', 'primary') then Z.view = 'recipes'; end
        y = y + px(30);
        return y - y0;
    end

    -- the meter and the seconds left
    local left = run and (Z.waiting and 0 or math.max(0, math.ceil(SECONDS - (t - run.at)))) or SECONDS;
    local secs = tostring(left) .. 's';
    local mw = w - gfx.width('00s', px(13), true) - px(10);
    gfx.rect(x, y + px(3), x + mw, y + px(13), gfx.col('#100E1A'), px(5));
    if k > 0 then gfx.rect(x, y + px(3), x + math.max(px(6), mw * k), y + px(13), gfx.col(ELEMENT_COLORS[element]), px(5)); end
    gfx.text(x + w - gfx.width(secs, px(13), true), y, gfx.col(C.ink), secs, px(13), true);
    y = y + px(20);

    -- the odds
    local parts = {};
    for _, s in ipairs(recipe[3]) do parts[#parts + 1] = R.CRAFTS[s[1]] .. ' ' .. s[2] .. ' (you ' .. fmtSkill(Z.skills.skill[s[1]]) .. ')'; end
    local success, hq = odds(recipe);
    local oddsLine = table.concat(parts, '  -  ') .. '  -  success ' .. math.floor(success + 0.5) .. '%';
    if hq > 0 then oddsLine = oddsLine .. '  -  HQ ' .. (hq < 10 and string.format('%.1f', hq) or tostring(math.floor(hq + 0.5))) .. '%'; end
    y = y + para(x, y, w, oddsLine, px(12), gfx.col(C.dim)) + px(4);
    local why = blocked(recipe);
    if why then
        local text = "Can't be made: " .. WHY[why]:sub(1, 1):lower() .. WHY[why]:sub(2);
        if why == 'key' then text = text .. ' (' .. (D.keyItems[recipe[2]] or 'key item') .. ')'; end
        y = y + para(x, y, w, text, px(12), gfx.col(C.bad)) + px(4);
    end

    -- Craft, Auto-craft, Stop; auto-rebuy
    local half = (w - px(6)) / 2;
    if run then
        if button(x, y, run.auto and 'Stop auto-craft' or 'Stop', 'primary', w) then
            stopRun(Z.waiting and 'Stopped after this one.' or 'Stopped. Nothing was used.', 'info');
        end
    else
        if button(x, y, 'Craft', why and 'off' or 'primary', half) then begin(recipe, false); end
        if button(x + half + px(6), y, 'Auto-craft', why and 'off' or nil, half) then begin(recipe, true); end
    end
    y = y + px(30);
    if button(x, y, 'Auto-rebuy: ' .. (Z.cfg.rebuy and 'on' or 'off'), Z.cfg.rebuy and 'on' or nil, half) then
        Z.cfg.rebuy = not Z.cfg.rebuy;
        saveSettings();
    end
    local missing, cost = shortFor(recipe);
    if #missing > 0 then
        local note = cost and ('missing: ' .. commas(cost) .. ' gil') or 'missing: not all of it is sold';
        gfx.text(x + half + px(12), y + px(5), gfx.col(cost and C.dim or C.bad), gfx.fit(note, px(12), half - px(8)), px(12));
    end
    y = y + px(32);

    -- the materials: have / need, the price, +1 and +12
    y = y + bar(x, y, w, 'Materials') + px(4);
    local crystal = crystalFor(recipe);
    local need = R.needOf(recipe);
    local rows = { { crystal, 1 } };
    local ids = {};
    for id in pairs(need) do ids[#ids + 1] = id; end
    table.sort(ids);
    for _, id in ipairs(ids) do rows[#rows + 1] = { id, need[id] }; end
    for _, row in ipairs(rows) do
        local id, n = row[1], row[2];
        local mine = have[id] or 0;
        local source, price = R.offerOf(D.items[id], Z.world);
        local rh = px(34);
        itemIcon(id, x + px(2), y + px(3), px(26));
        local tw = w - px(36) - (source and px(84) or 0);
        gfx.text(x + px(34), y + px(2), gfx.col(mine >= n and C.ink or C.bad), gfx.fit(itemName(id), px(13), tw, true), px(13), true);
        local sub = 'have ' .. mine .. ' / need ' .. n;
        if source then sub = sub .. '  -  ' .. commas(price) .. ' gil (' .. (source == 'ah' and 'auction' or 'shop') .. ')';
        else sub = sub .. (Z.world.ah and '  -  not sold' or '  -  not sold in shops'); end
        gfx.text(x + px(34), y + px(18), gfx.col(C.dim), gfx.fit(sub, px(11), tw), px(11));
        if source then
            if button(x + w - px(80), y + px(5), '+1', nil, px(36)) then ask('buy ' .. id .. ' 1'); end
            if button(x + w - px(40), y + px(5), '+12', nil, px(40)) then ask('buy ' .. id .. ' 12'); end
        end
        gfx.rect(x, y + rh - 1, x + w, y + rh, gfx.col(C.line));
        y = y + rh;
    end
    y = y + px(6);
    if button(x, y, 'Buy for 1 craft', nil, half) then ask('stock ' .. recipe[1] .. ' 1'); end
    if button(x + half + px(6), y, 'Buy for 12 crafts', nil, half) then ask('stock ' .. recipe[1] .. ' 12'); end
    y = y + px(30);
    if Z.world.mode >= 1 and Z.world.mode <= 3 then
        y = y + para(x, y, w, 'Hardcore: you buy only what guild and NPC shops sell (no auction house).', px(12), gfx.col(C.dim)) + px(2);
    end

    -- what happened lately
    if #Z.feed > 0 then
        y = y + px(4);
        for i, item in ipairs(Z.feed) do
            y = y + para(x, y, w, item.text, px(12), gfx.col(FEED[item.kind] or C.dim, i == 1 and 1 or 0.6)) + px(1);
        end
    end
    y = y + px(6);
    y = y + para(x, y, w, 'One craft takes ' .. SECONDS .. ' seconds and uses what you carry: inventory, Mog Satchel, Mog Sack and Mog Case, never what you wear. '
        .. 'Results go to your inventory. The odds are the game\'s own, with your plain skill.', px(11), gfx.col(C.dim, 0.8));
    return y - y0;
end

-----------------------------------------------------------------------
-- the recipe list
-----------------------------------------------------------------------
local function recipes(x, y, w)
    local y0 = y;
    local label = '< Workbench';
    local bw = gfx.width(label, px(13), true) + px(22);
    y = y + bar(x, y, w - bw - px(6), 'Recipes');
    if button(x + w - bw, y - px(25), label, nil, bw) then Z.view = 'bench'; end
    y = y + px(6);
    if Z.world == nil or Z.skills == nil then
        y = y + para(x, y, w, 'Asking the game server about your crafting skills...', px(13), gfx.col(C.dim)) + px(8);
        return y - y0;
    end

    -- the eight crafts, with your skill in each
    local cx, cy = x, y;
    for c = 0, 7 do
        local text = R.CRAFTS[c] .. ' ' .. fmtSkill(Z.skills.skill[c]);
        local cw = gfx.width(text, px(13), true) + px(22);
        if cx > x and cx + cw > x + w then cx, cy = x, cy + px(28); end
        if button(cx, cy, text, Z.cfg.tab == c and 'on' or nil, cw) then
            Z.cfg.tab = c;
            saveSettings();
        end
        cx = cx + cw + px(5);
    end
    y = cy + px(30);

    local tab = Z.cfg.tab;
    local mine = math.floor(Z.skills.skill[tab] / 10);
    local find = Z.find:lower();
    local clicked, used = button(x, y, Z.cfg.all and 'All levels' or 'Near my level', nil);
    if clicked then
        Z.cfg.all = not Z.cfg.all;
        saveSettings();
    end
    if find ~= '' then
        if button(x + used + px(6), y, 'Find: ' .. Z.find .. '  x', 'on') then Z.find = ''; end
    else
        gfx.text(x + used + px(10), y + px(5), gfx.col(C.dim), gfx.fit('/craftzilla find <name> looks for a recipe', px(12), w - used - px(12)), px(12));
    end
    y = y + px(30);
    y = y + para(x, y, w, R.CRAFTS[tab] .. ' ' .. fmtSkill(Z.skills.skill[tab]) .. ', ' .. (RANKS[Z.skills.rank[tab]] or 'Amateur') .. ' (cap ' .. ((Z.skills.rank[tab] + 1) * 10)
        .. '). Skill rises only on recipes above your level.', px(12), gfx.col(C.dim)) + px(4);

    local shown = 0;
    for _, recipe in ipairs(BY_CRAFT[tab]) do
        local info = INFO[recipe];
        local fits;
        if find ~= '' then fits = info.name:lower():find(find, 1, true) ~= nil;
        else fits = Z.cfg.all or (info.level >= mine - 5 and info.level <= mine + 15); end
        if fits and Z.world.tags[recipe[8]] then
            shown = shown + 1;
            if shown > 150 then break; end
            local why = blocked(recipe);
            local rh = px(36);
            local clickedRow, hover = hit(x, y, w, rh);
            local fade = why == 'skill' and 0.45 or 1;
            if hover and why ~= 'skill' then gfx.rect(x, y, x + w, y + rh, gfx.col('#24203A'), 4); end
            gfx.rect(x + px(4), y + px(8), x + px(12), y + px(16), gfx.col(ELEMENT_COLORS[R.elementOf(recipe[4])], fade), px(4));
            local success = odds(recipe);
            local pct = math.floor(success + 0.5) .. '%';
            local pw = gfx.width(pct, px(13), true);
            local title = info.level .. '  ' .. recipeTitle(recipe);
            gfx.text(x + px(18), y + px(3), gfx.col(C.ink, fade), gfx.fit(title, px(13), w - px(28) - pw, true), px(13), true);
            gfx.text(x + w - px(4) - pw, y + px(3), gfx.col(success >= 90 and C.good or (success >= 50 and C.yellow or C.bad), fade), pct, px(13), true);
            local tag = nil;
            if why == 'skill' then tag = 'too hard';
            elseif why == 'key' then tag = 'needs ' .. (D.keyItems[recipe[2]] or 'a key item');
            elseif why == 'rare' then tag = 'you have one';
            else
                for _, s in ipairs(recipe[3]) do
                    if s[2] > math.floor(Z.skills.skill[s[1]] / 10) and Z.skills.skill[s[1]] < (Z.skills.rank[s[1]] + 1) * 100 then tag = 'skill up'; end
                end
            end
            local tagW = tag and (gfx.width(tag, px(11)) + px(8)) or 0;
            gfx.text(x + px(18), y + px(19), gfx.col(C.dim, fade), gfx.fit(ingredients(recipe), px(11), w - px(26) - tagW), px(11));
            if tag then gfx.text(x + w - px(4) - tagW + px(8), y + px(19), gfx.col(tag == 'skill up' and C.skill or C.bad, fade), tag, px(11)); end
            gfx.rect(x, y + rh - 1, x + w, y + rh, gfx.col(C.line));
            if clickedRow and why ~= 'skill' then
                if Z.run then stopRun('Stopped. Nothing was used.', 'info'); end
                Z.cfg.recipe = recipe[1];
                Z.view = 'bench';
                saveSettings();
            end
            y = y + rh;
        end
    end
    if shown == 0 then
        y = y + para(x, y, w, find ~= '' and ('No ' .. R.CRAFTS[tab] .. ' recipe with "' .. Z.find .. '" in its name.') or 'No recipes near your level. Try "All levels".', px(13), gfx.col(C.dim)) + px(6);
    elseif shown > 150 then
        y = y + px(4) + para(x, y + px(4), w, 'Only the first 150 are shown: /craftzilla find <name> narrows it down.', px(12), gfx.col(C.dim));
    end
    return y - y0;
end

-----------------------------------------------------------------------
-- the window
-----------------------------------------------------------------------
local STYLE = {
    { 'ImGuiCol_WindowBg', 'rgba(20,18,30,0.97)' }, { 'ImGuiCol_Border', '#3A3550' }, { 'ImGuiCol_Text', '#E9ECF7' },
    { 'ImGuiCol_TitleBg', '#1A1628' }, { 'ImGuiCol_TitleBgActive', '#2A2140' }, { 'ImGuiCol_TitleBgCollapsed', '#1A1628' },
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

local function widthFor(size) return math.floor(160 * size + PAD * 2 + 16); end

local function render()
    local cond = G('ImGuiCond_FirstUseEver') or 4;
    if Z.resize then
        Z.cfg.size = sizeNear(Z.resize);
        Z.resize = nil;
        saveSettings();
        cond = G('ImGuiCond_Always') or 1;
    end
    imgui.SetNextWindowSize({ widthFor(Z.cfg.size), 720 }, cond);
    if has('SetNextWindowSizeConstraints') then imgui.SetNextWindowSizeConstraints({ widthFor(2), 260 }, { widthFor(4) + 40, 4000 }); end
    local colours, vars = pushStyle();
    local flags = (G('ImGuiWindowFlags_AlwaysVerticalScrollbar') or 16384) + (G('ImGuiWindowFlags_NoCollapse') or 32);
    local shown = imgui.Begin('Craftzilla###xifo_craftzilla', Z.open, flags);
    local ok, err = pcall(function()
        if not shown then return; end
        gfx.sweep();
        gfx.begin(os.clock());
        U.k = math.max(0.8, math.min(2.5, gfx.base() / 13));
        local ax = gfx.pair(imgui.GetContentRegionAvail());
        local x0, y0 = gfx.pair(imgui.GetCursorScreenPos());
        -- the workshop at one of the sizes that keep its pixels even; everything is as wide as it is
        local S = SIZES[1];
        for _, s in ipairs(SIZES) do
            if 160 * s <= ax + 0.5 then S = s; end
        end
        local w = 160 * S;
        local x = math.floor(x0 + math.max(0, (ax - w) / 2));
        local function lay()
            U.ids = 0;
            if Z.view == 'recipes' then return recipes(x, y0, w); end
            return bench(x, y0, w);
        end
        local view = Z.view;
        gfx.dry = true;
        lay();
        gfx.dry = false;
        local total = lay();
        imgui.SetCursorScreenPos({ x0, y0 });
        imgui.Dummy({ math.max(1, ax), math.max(1, total) });
        if view ~= Z.view and has('SetScrollY') then pcall(imgui.SetScrollY, 0); end      -- (another page: from its top)
    end);
    gfx.dry = false;
    gfx.clip();
    pcall(gfx.finish);
    imgui.End();
    popStyle(colours, vars);
    if not ok and Z.lastError ~= err then
        Z.lastError = err;
        say('the window ran into a problem: ' .. tostring(err));
    end
end

-----------------------------------------------------------------------
-- events
-----------------------------------------------------------------------
ashita.events.register('load', 'craftzilla_load', function()
    loadSettings();
end);

ashita.events.register('unload', 'craftzilla_unload', function()
    gfx.release();
end);

-- a zone-in (or a login): the server is asked again the next time the window shows
ashita.events.register('packet_in', 'craftzilla_packet_in', function(e)
    if e.id == 0x00A then
        Z.stale, Z.helloTries = true, 0;
        Z.helloAt = now() - 3;         -- (a few seconds for the zone to settle)
        BAGS.at = -10;
    end
end);

ashita.events.register('text_in', 'craftzilla_text_in', function(e)
    -- (2026-12-09, Hasuko: "The game server has not answered" with XI:HQ) a chat add-on that draws its own chat window
    -- blocks every line from the game's log before Craftzilla sees it, and Craftzilla skipped blocked lines, so it never
    -- heard the server. A blocked line is read too now (blocking it again changes nothing).
    if onText(e.message or e.message_modified) then e.blocked = true; end     -- (the original line: other add-ons change the shown one)
end);

ashita.events.register('command', 'craftzilla_command', function(e)
    local args = e.command:args();
    if #args == 0 then return; end
    local cmd = args[1]:lower();
    if cmd ~= '/craftzilla' and cmd ~= '/cz' then return; end
    e.blocked = true;
    local sub = (args[2] or ''):lower();
    if Z.world == nil then Z.helloTries = 0; end        -- (asked for by hand: the server is asked again)
    if sub == '' or sub == 'toggle' then
        Z.open[1] = not Z.open[1];
    elseif sub == 'show' or sub == 'open' then
        Z.open[1] = true;
    elseif sub == 'hide' or sub == 'close' then
        Z.open[1] = false;
    elseif sub == 'stop' then
        if Z.run then stopRun(Z.waiting and 'Stopped after this one.' or 'Stopped. Nothing was used.', 'info'); else say('nothing is being crafted.'); end
    elseif sub == 'find' then
        local words = {};
        for i = 3, #args do words[#words + 1] = args[i]; end
        Z.find = table.concat(words, ' ');
        Z.view = 'recipes';
        Z.open[1] = true;
    elseif sub == 'size' then
        local v = tonumber(args[3] or '');
        if v then
            Z.resize = v;
            Z.open[1] = true;
        end
        say('size ' .. tostring(v and sizeNear(v) or Z.cfg.size) .. ' (/craftzilla size 2, 2.5, 3 or 4)');
    else
        say('/craftzilla (the window; also show, hide), /craftzilla find <name>, /craftzilla stop, /craftzilla size <2-4>');
    end
end);

ashita.events.register('d3d_present', 'craftzilla_present', function()
    local ok, err = pcall(tick);
    if not ok and Z.lastError ~= err then
        Z.lastError = err;
        say('ran into a problem: ' .. tostring(err));
    end
    if Z.open[1] then render(); end
end);

-- (for the tests: the parts they look into)
return { Z = Z, gfx = gfx, D = D, R = R, onText = onText, bags = bags, BY_ID = BY_ID, render = render };
