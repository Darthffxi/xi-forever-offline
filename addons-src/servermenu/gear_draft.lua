--[[
gear_draft.lua (servermenu 1.80, 2026-12-14): the Gear view's draft. A click on a piece no longer sends a command: it is
kept here, the view shows it at once, and Save sends everything together ("!squad gearsave", the server's
squad_gearsave.lua, capability gearsave1: one line for a whole outfit instead of one line and 2.2 seconds per piece).
A server without that word gets the lines it always got (!squad equip / unequip / lockstyle), one per piece.

Nothing here draws or sends: servermenu.lua does, and dev/duo-tests/test_gear_draft.lua runs this file on its own.

  kind      'e' what the mate wears (for its main job), 'l' its look (lockstyle)
  a draft   per mate slot: { job, e = { [equip slot] = { id, name, level } }, l = { ... }, why = { e = {}, l = {} } }
            id 0 = take off (look: show its own gear again)
]]
local D = {};

D.SLOT_KEY = { [0] = 'main', 'sub', 'range', 'ammo', 'head', 'body', 'hands', 'legs', 'feet', 'neck', 'waist', 'ear1', 'ear2', 'ring1', 'ring2', 'back' };
D.PER_LINE_CHANNEL = 16;   -- the addon channel carries 120 characters: "!squad gearsave 12 e1" and 16 pieces are 101
D.PER_LINE_TYPED = 10;     -- a typed chat line is kept shorter (71 characters); 16 pieces go as two lines
D.ANSWER_WAIT = 15;        -- seconds a Save waits for the server's answer before it may be pressed again

local DIGITS = '0123456789abcdefghijklmnopqrstuvwxyz';

local function hasBit(mask, n)
    return math.floor((tonumber(mask) or 0) / 2 ^ n) % 2 == 1;
end

-- one piece: the slot as a hex digit, the item id as four base 36 digits
function D.piece(eq, id)
    id = math.max(0, math.floor(tonumber(id) or 0));
    local text = '';
    for _ = 1, 4 do
        local d = id % 36;
        text = DIGITS:sub(d + 1, d + 1) .. text;
        id = math.floor(id / 36);
    end
    return string.format('%x', eq) .. text;
end

-- the lines of one Save: { '!squad gearsave 3 e0...', '!squad gearsave 3 e1...' }. changes: { [equip slot] = item id }
function D.lines(mateSlot, kind, changes, perLine)
    perLine = math.max(1, perLine or D.PER_LINE_CHANNEL);
    local slots = {};
    for eq in pairs(changes) do slots[#slots + 1] = eq; end
    table.sort(slots);
    local lines, at = {}, 1;
    while at <= #slots do
        local last = at + perLine > #slots;
        local parts = {};
        for i = at, math.min(#slots, at + perLine - 1) do parts[#parts + 1] = D.piece(slots[i], changes[slots[i]]); end
        lines[#lines + 1] = string.format('!squad gearsave %d %s%s%s', mateSlot, kind, last and '1' or '0', table.concat(parts));
        at = at + perLine;
    end
    return lines;
end

-- (1.81) the lines of a gear set's Save: '!squad gearset 3 save 2 1...' (the server takes each line by itself)
function D.setLines(mateSlot, setNo, changes, perLine)
    local out = {};
    for _, line in ipairs(D.lines(mateSlot, 'e', changes, perLine)) do
        out[#out + 1] = string.format('!squad gearset %d save %d %s', mateSlot, setNo, line:match(' e([01]%w*)$'));
    end
    return out;
end

-- for a server without gearsave1: the lines it always got. Take-offs first, so a Rare piece can move to another slot.
function D.oldLines(mateSlot, kind, changes)
    local offs, ons = {}, {};
    for eq = 0, 15 do
        local id = changes[eq];
        if id ~= nil then
            local key = D.SLOT_KEY[eq];
            if id == 0 then
                offs[#offs + 1] = kind == 'l' and string.format('!squad lockstyle %d off %s', mateSlot, key)
                    or string.format('!squad unequip %d %s', mateSlot, key);
            else
                ons[#ons + 1] = string.format(kind == 'l' and '!squad lockstyle %d %d %s' or '!squad equip %d %d %s', mateSlot, id, key);
            end
        end
    end
    for _, line in ipairs(ons) do offs[#offs + 1] = line; end
    return offs;
end

-- ---------------------------------------------------------------- the drafts
local Store = {};
Store.__index = Store;

function D.new()
    return setmetatable({ mates = {} }, Store);
end

function Store:entry(mate, make)
    local e = self.mates[mate];
    if e == nil and make then
        e = { e = {}, l = {}, why = { e = {}, l = {} }, sent = {} };
        self.mates[mate] = e;
    end
    return e;
end

-- (1.81) a kind is 'e', 'l', or 's<number>' for the pieces of a gear set (the Gear sets tab): made when first used
local function slots(e, kind)
    if e[kind] == nil then e[kind], e.why[kind] = {}, {}; end
    return e[kind];
end
local function kindsOf(e, kind)
    if kind ~= nil then return e.why[kind] ~= nil and { kind } or {}; end
    local out = {};
    for k in pairs(e.why) do out[#out + 1] = k; end
    table.sort(out);
    return out;
end

-- a click: this piece in this slot. item: { id, name, level }, or id 0 = take off. serverId: what is saved there now
-- (nil or 0 = nothing): choosing that again is no change. job: the mate's main job, as the sheet names it.
function Store:set(mate, kind, eq, item, serverId, job)
    local e = self:entry(mate, true);
    if job ~= nil then e.job = job; end
    local id = tonumber(type(item) == 'table' and item.id or item) or 0;
    slots(e, kind);
    e.why[kind][eq] = nil;
    if id == (tonumber(serverId) or 0) then
        e[kind][eq] = nil;
    else
        e[kind][eq] = { id = id, name = type(item) == 'table' and item.name or nil, level = type(item) == 'table' and item.level or nil };
    end
    self:tidy(mate);
end

function Store:tidy(mate)
    local e = self.mates[mate];
    if e == nil or next(e.sent) ~= nil then return; end
    for _, k in ipairs(kindsOf(e)) do
        if next(e[k]) ~= nil then return; end
    end
    self.mates[mate] = nil;
end

-- one mate's draft thrown away (kind nil: both), or everyone's (mate nil)
function Store:undo(mate, kind)
    if mate == nil then self.mates = {}; return; end
    local e = self.mates[mate];
    if e == nil then return; end
    for _, k in ipairs(kindsOf(e, kind)) do
        e[k], e.why[k], e.sent[k] = {}, {}, nil;
    end
    self:tidy(mate);
end

function Store:count(mate, kind)
    local n = 0;
    for slot, e in pairs(self.mates) do
        if mate == nil or slot == mate then
            for _, k in ipairs(kindsOf(e, kind)) do
                for _ in pairs(e[k]) do n = n + 1; end
            end
        end
    end
    return n;
end

-- the kinds a mate has unsaved changes of, in order ('e', 'l', then 's1' ...)
function Store:kinds(mate)
    local e = self.mates[mate];
    local out = {};
    if e == nil then return out; end
    for _, k in ipairs(kindsOf(e)) do
        if next(e[k]) ~= nil then out[#out + 1] = k; end
    end
    return out;
end

-- the mates that have unsaved changes, in slot order
function Store:who()
    local out = {};
    for slot, e in pairs(self.mates) do
        for _, k in ipairs(kindsOf(e)) do
            if next(e[k]) ~= nil then out[#out + 1] = slot; break; end
        end
    end
    table.sort(out);
    return out;
end

-- what a slot shows: the draft over what the server said. -> name, id, changed, why (a refusal's reason)
function Store:view(mate, kind, eq, serverName, serverId)
    local e = self.mates[mate];
    local d = e and e[kind] and e[kind][eq] or nil;
    if d == nil then return serverName, serverId, false, nil; end
    if d.id == 0 then return nil, nil, true, e.why[kind][eq]; end
    return d.name, d.id, true, e.why[kind][eq];
end

-- the item id a slot will hold once saved (0 = empty)
function Store:idAt(mate, kind, eq, serverId)
    local e = self.mates[mate];
    local d = e and e[kind] and e[kind][eq] or nil;
    if d ~= nil then return d.id; end
    return tonumber(serverId) or 0;
end

-- the sheet names another main job than the draft was made for: the draft is for gear the mate no longer wears
function Store:jobChanged(mate, job)
    local e = self.mates[mate];
    return e ~= nil and e.job ~= nil and job ~= nil and e.job ~= job;
end

-- Save: what goes out for one kind. -> { [equip slot] = id } or nil when there is nothing; remembered until the answer
function Store:send(mate, kind, t, most)
    local e = self.mates[mate];
    if e == nil or e[kind] == nil or next(e[kind]) == nil then return nil; end
    local changes = {};
    -- (most, 1.81: only that many slots go out now, lowest first; the others stay in the draft for the next Save)
    local order = {};
    for eq in pairs(e[kind]) do order[#order + 1] = eq; end
    table.sort(order);
    for i, eq in ipairs(order) do
        if most == nil or i <= most then changes[eq] = e[kind][eq].id; end
    end
    e.sent[kind] = { at = t, ids = changes };
    e.why[kind] = {};
    return changes;
end

function Store:waiting(mate, kind, t)
    local e = self.mates[mate];
    local s = e and e.sent[kind] or nil;
    if s == nil then return false; end
    if t - s.at > D.ANSWER_WAIT then
        e.sent[kind] = nil;
        self:tidy(mate);
        return false, true;   -- (no longer waiting; the answer never came)
    end
    return true;
end

-- gsr|<mate>|<kind>|<equip slot>|<item id>|<why>: a piece the server refused stays in the draft, with the reason
function Store:refused(mate, kind, eq, why)
    local e = self.mates[mate];
    if e == nil or e[kind] == nil or e[kind][eq] == nil then return; end
    e.why[kind][eq] = why;
end

-- gsv|<mate>|<kind>|<saved mask>|<refused mask>|...: what was saved leaves the draft, unless the slot was changed again
-- since the Save. -> the saved pieces { [equip slot] = { id, name } } (for the view, until the sheet is read again)
function Store:answered(mate, kind, savedMask)
    local e = self.mates[mate];
    local done = {};
    if e == nil or e[kind] == nil then return done; end
    local sent = e.sent[kind] and e.sent[kind].ids or {};
    e.sent[kind] = nil;
    for eq = 0, 15 do
        local d = e[kind][eq];
        if d ~= nil and hasBit(savedMask, eq) and sent[eq] == d.id then
            done[eq] = d;
            e[kind][eq], e.why[kind][eq] = nil, nil;
        end
    end
    self:tidy(mate);
    return done;
end

-- for a server without gearsave1: everything sent counts as saved (its chat lines say what it refused)
function Store:sentOld(mate, kind)
    local e = self.mates[mate];
    if e == nil or e[kind] == nil then return; end
    e[kind], e.why[kind], e.sent[kind] = {}, {}, nil;
    self:tidy(mate);
end

D.hasBit = hasBit;
return D;
