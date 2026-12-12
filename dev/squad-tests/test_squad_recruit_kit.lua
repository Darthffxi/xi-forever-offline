-----------------------------------
-- Stand-in tests for modules/custom/lua/squad_recruit_kit.lua: what an enlisted squad mate brings to its character
-- (settings, outfit, ammunition, automaton) and what the bots' own systems leave alone. No game needed.
--   luajit test_squad_recruit_kit.lua <path to squad_recruit_kit.lua>
-----------------------------------
local MODULE = (arg and arg[1]) or 'squad_recruit_kit.lua'

local passed, failed = 0, 0
local function check(name, cond, detail)
    if cond then
        passed = passed + 1
    else
        failed = failed + 1
        print('FAIL  ' .. name .. (detail ~= nil and ('  -- ' .. tostring(detail)) or ''))
    end
end

-----------------------------------
-- the stand-in world
-----------------------------------
local ENT, MATES, OWNERS, LOG = {}, {}, {}, {}
local STACK = { [17320] = 99, [17340] = 99, [18000] = 12 }   -- arrows, bullets; an odd stack of 12
local SKILL = { [17320] = 25, [17340] = 26, [18000] = 27, [17188] = 25 } -- (17188: a bow, the ranged slot)
local EQUIPPED = 5

xi = { itemState = { EQUIPPED = EQUIPPED }, item = { HARLEQUIN_FRAME = 8224, VALOREDGE_FRAME = 8225, HARLEQUIN_HEAD = 8193, SOULSOOTHER_HEAD = 8196 },
    automaton = { frame = { HARLEQUIN = 32, VALOREDGE = 33 }, head = { HARLEQUIN = 1, SOULSOOTHER = 4 } } }
Module = { new = function() return {} end }
package.preload['modules/module_utils'] = function() return true end
function GetReadOnlyItem(id)
    return { getSkillType = function() return SKILL[id] or 0 end }
end

local function vars(e)
    e.vars = {}
    function e:getCharVar(k) return self.vars[k] or 0 end
    function e:setCharVar(k, v) if v == 0 then self.vars[k] = nil else self.vars[k] = v end end
    function e:getCharVarsWithPrefix(prefix)
        local out = {}
        for k, v in pairs(self.vars) do
            if k:sub(1, #prefix) == prefix then out[k] = v end
        end
        return out
    end
end

local function entity(id, name)
    local e = { id = id, name = name, said = {}, engaged = false, bag = {}, size = 30, worn = {}, locals = {}, attach = {}, frame = 0, head = 0 }
    vars(e)
    function e:getID() return self.id end
    function e:getName() return self.name end
    function e:isEngaged() return self.engaged end
    function e:printToPlayer(text) self.said[#self.said + 1] = text end
    function e:getLocalVar(k) return self.locals[k] or 0 end
    function e:setLocalVar(k, v) self.locals[k] = v end
    -- items: self.bag = { { id, qty, loc, slot (worn in) } }
    function e:getFreeSlotsCount()
        local n = 0
        for _, it in ipairs(self.bag) do if it.loc == 0 then n = n + 1 end end
        return self.size - n
    end
    function e:getItemCount(id)
        local n = 0
        for _, it in ipairs(self.bag) do if it.id == id then n = n + it.qty end end
        return n
    end
    -- as lua_base_entity.cpp addItem: stack after stack while the bag has room
    function e:addItem(id, qty)
        qty = qty or 1
        local stack = STACK[id] or 1
        local added = false
        while self:getFreeSlotsCount() > 0 and qty > 0 do
            self.bag[#self.bag + 1] = { id = id, qty = math.min(qty, stack), loc = 0 }
            qty = qty - stack
            added = true
        end
        LOG[#LOG + 1] = 'add ' .. id
        return added
    end
    function e:delItem(id, qty, loc)
        loc = loc or 0
        local have = 0
        for _, it in ipairs(self.bag) do if it.id == id and it.loc == loc and not it.slot then have = have + it.qty end end
        if have < qty then return false end
        for i = #self.bag, 1, -1 do
            local it = self.bag[i]
            if qty > 0 and it.id == id and it.loc == loc and not it.slot then
                local take = math.min(qty, it.qty)
                it.qty, qty = it.qty - take, qty - take
                if it.qty == 0 then table.remove(self.bag, i) end
            end
        end
        LOG[#LOG + 1] = 'del ' .. id
        return true
    end
    function e:findItems(id)
        local out = {}
        for _, it in ipairs(self.bag) do
            if it.id == id then
                out[#out + 1] = { getLocationID = function() return it.loc end, state = function() return it.slot and EQUIPPED or 0 end }
            end
        end
        return out
    end
    function e:getEquipID(slot) return self.worn[slot] or 0 end
    function e:unequipItem(slot)
        for _, it in ipairs(self.bag) do if it.slot == slot then it.slot = nil end end
        self.worn[slot] = nil
    end
    function e:equipItem(id, loc, slot)
        for _, it in ipairs(self.bag) do
            if it.id == id and it.loc == loc and not it.slot then
                self:unequipItem(slot)
                it.slot, self.worn[slot] = slot, id
                LOG[#LOG + 1] = 'equip ' .. id .. ' ' .. slot
                return
            end
        end
    end
    -- automaton
    function e:hasAttachment(item) return self.attach[item] == true end
    function e:unlockAttachment(item) self.attach[item] = true end
    function e:getAutomatonFrame() return self.frame end
    function e:setAutomatonFrame(v) self.frame = v end
    function e:getAutomatonHead() return self.head end
    function e:setAutomatonHead(v) self.head = v end
    ENT[id] = e
    return e
end
function GetPlayerByID(id) return ENT[id] end

local function said(player, part)
    for _, line in ipairs(player.said) do
        if line:find(part, 1, true) then return true end
    end
    return false
end

local GR, INV, LIVE, K
local ALLOW = false -- (2026-12-11) !recruit allowance on|off
local BAGS = {}     -- (2026-12-11, recruits' bags) [mate id] = the bot id whose own bags hold its things (R.bagOf)
local CRAFT, PARTY
local function start()
    ENT, MATES, OWNERS, LOG = {}, {}, {}, {}
    GR = { calls = {} }
    for _, name in ipairs({ 'check', 'equipOwned', 'catchUp', 'fillEmpty', 'weaponFirst', 'forRole', 'pullKit' }) do
        GR[name] = function(bot) GR.calls[#GR.calls + 1] = name .. ' ' .. bot:getID(); return 'base' end
    end
    GR.hasWeapon = function(bot) return bot.worn[0] ~= nil end
    INV = { needs = {}, addNeeds = function(name, fn) INV.needs[name] = fn end }
    INV.tidy = function(bot) return 'tidied' end
    INV.makeRoomFor = function(bot) return 'trashed' end
    INV.giveable = function(bot) return { { id = 1 } } end
    CRAFT = { sellables = function() return { 'x' } end, sellPlan = function() return { 'x' } end,
        hasSellables = function() return true end, sellNow = function() return 'sold' end }
    PARTY = {}
    package.loaded['modules/custom/lua/bots_craft'], package.loaded['modules/custom/lua/bots_party'] = CRAFT, PARTY
    ALLOW, BAGS = false, {}
    LIVE = { supplyMode = function(bot) return 'stocked' end }
    package.loaded['modules/custom/lua/bots_gear'], package.loaded['modules/custom/lua/bots_inventory'] = GR, INV
    package.loaded['modules/custom/lua/bots_live'] = LIVE
    xi.recruits = {
        tell = function(player, text) player:printToPlayer('[Recruit] ' .. text) end,
        mateOf = function(id) return MATES[id] and MATES[id].id or nil end,
        ownerOf = function(id) return OWNERS[id] end,
        isRecruit = function(id) return OWNERS[id] ~= nil end,
        allowanceOn = function() return ALLOW end,
        bagOf = function(ownerId, mateId) return BAGS[mateId] end,
        mateRow = function(ownerId, mateId) for _, mt in pairs(MATES) do if mt.id == mateId then return mt, true end end return nil, true end,
    }
    SQUAD_PUPPET, BotSetAttachments = nil, nil
    dofile(MODULE)
    K = xi.recruits.kit
    local me = entity(5, 'Hurami')
    local bot = entity(16000500, 'Aldric')
    local mate = { id = 31, name = 'Aldric', mjob = 11, sjob = 1, equip = { [11] = { [0] = 16535, [2] = 17188, [3] = 17320, [4] = 12432, [13] = 13514, [14] = 13514 }, [1] = { [0] = 16640, [1] = 12289 } } }
    MATES[bot.id], OWNERS[bot.id] = mate, 5
    return me, bot, mate, { owner = 5, name = 'Aldric', mate = 31 }
end

-----------------------------------
-- which variables are a mate's
-----------------------------------
start()
do
    local p, id, tail = K.mateVar('SQUAD_RANGE_31')
    check('var: a plain mate variable', p == 'SQUAD_RANGE_' and id == 31 and tail == '')
    check('var: the mate\'s merit record is not a setting', K.mateVar('SQUAD_RM_31_64') == nil and K.mateVar('SQUAD_RMS_31') == nil and
        K.mateVar('SQUAD_RMP_31') == nil and K.mateVar('SQUAD_RMX_31') ~= nil)
    p, id, tail = K.mateVar('SQUAD_RS_31_7')
    check('var: with a job tail', p == 'SQUAD_RS_' and id == 31 and tail == '_7')
    p, id, tail = K.mateVar('SQUAD_BAG_TOLD_31')
    check('var: a prefix of several words', p == 'SQUAD_BAG_TOLD_' and id == 31)
    p, id, tail = K.mateVar('SQUAD_PUPA_31_12')
    check('var: an automaton attachment slot', p == 'SQUAD_PUPA_' and id == 31 and tail == '_12')
    check('var: unlocked foods and saved Blue Mage builds are not a mate\'s', K.mateVar('SQUAD_FOODU_4381') == nil and K.mateVar('SQUAD_FOODX_3') == nil and
        K.mateVar('SQUAD_FOODD_4381') == nil and K.mateVar('SQUAD_BLUB_2_5') == nil)
    check('var: no number, another name', K.mateVar('SQUAD_IDLE_OFF') == nil and K.mateVar('BOTS_SUPPLIES') == nil and K.mateVar('SQUAD_RS_31_7_2') == nil and
        K.mateVar('SQUAD_PUP_OFF') == nil)
end

-----------------------------------
-- settings: the mate's side and the character's are kept the same
-----------------------------------
do
    local me, bot, mate, e = start()
    local function under(id)
        local n = 0
        for k in pairs(me.vars) do if k:find('_' .. id, 1, true) and (k:match('_' .. id .. '$') or k:match('_' .. id .. '_%d+$')) then n = n + 1 end end
        return n
    end
    me.vars = { SQUAD_RANGE_31 = 2, SQUAD_RS_31_11 = 4, SQUAD_RS_31_1 = 3, SQUAD_WSTP_31 = 150, SQUAD_PUPA_31_2 = 8449, SQUAD_RANGE_32 = 9,
        SQUAD_RS_310_11 = 8, SQUAD_FOODU_31 = 1, SQUAD_IDLE_OFF = 1, OTHER_31 = 7, SQUAD_RESTFIGHT_32 = 6,
        SQUAD_DELAY_16000500 = 5, SQUAD_RANGE_16000500 = 1 } -- (left over under the character id: the mate's side is the record)
    K.syncVars(me, bot.id, 31)
    check('first look: the mate\'s settings under its character id, each with its tail', me.vars.SQUAD_RANGE_16000500 == 2 and me.vars.SQUAD_RS_16000500_11 == 4 and
        me.vars.SQUAD_RS_16000500_1 == 3 and me.vars.SQUAD_WSTP_16000500 == 150 and me.vars.SQUAD_PUPA_16000500_2 == 8449)
    check('first look: what only the character had is gone', me.vars.SQUAD_DELAY_16000500 == nil and under(16000500) == 5, under(16000500))
    check('first look: the mate keeps its own', me.vars.SQUAD_RANGE_31 == 2 and me.vars.SQUAD_RS_31_11 == 4 and me.vars.SQUAD_DELAY_31 == nil)
    check('first look: not another mate\'s (32, 310), not what is no mate variable', me.vars.SQUAD_RANGE_32 == 9 and me.vars.SQUAD_RS_310_11 == 8 and
        me.vars.SQUAD_FOODU_16000500 == nil and me.vars.OTHER_16000500 == nil and me.vars.SQUAD_FOODU_31 == 1)
    check('nothing to do when both sides are the same', K.syncVars(me, bot.id, 31) == 0)

    me.vars.SQUAD_RANGE_31 = 5 -- (changed on the mate's own card)
    check('a change on the mate\'s card reaches the recruit', K.syncVars(me, bot.id, 31) == 1 and me.vars.SQUAD_RANGE_16000500 == 5)
    me.vars.SQUAD_WSTP_16000500 = 200 -- (changed for the recruit, as a party member)
    check('a change for the recruit reaches the mate', K.syncVars(me, bot.id, 31) == 1 and me.vars.SQUAD_WSTP_31 == 200)
    me.vars.SQUAD_POS_16000500 = 3 -- (a new setting for the recruit)
    K.syncVars(me, bot.id, 31)
    check('a new setting for the recruit reaches the mate', me.vars.SQUAD_POS_31 == 3)
    me.vars.SQUAD_AUTOATK_31 = 1 -- (a new one on the card)
    K.syncVars(me, bot.id, 31)
    check('a new setting on the card reaches the recruit', me.vars.SQUAD_AUTOATK_16000500 == 1)
    me.vars.SQUAD_POS_31 = nil -- (taken off on the card)
    K.syncVars(me, bot.id, 31)
    check('a setting taken off on the card goes on the recruit too', me.vars.SQUAD_POS_16000500 == nil)
    me.vars.SQUAD_AUTOATK_16000500 = nil -- (taken off for the recruit)
    K.syncVars(me, bot.id, 31)
    check('a setting taken off for the recruit goes on the mate too', me.vars.SQUAD_AUTOATK_31 == nil)
    me.vars.SQUAD_RANGE_31, me.vars.SQUAD_RANGE_16000500 = 7, 8 -- (both changed in the same minute)
    K.syncVars(me, bot.id, 31)
    check('changed on both sides: the mate\'s card wins', me.vars.SQUAD_RANGE_31 == 7 and me.vars.SQUAD_RANGE_16000500 == 7)
    check('other mates were never touched', me.vars.SQUAD_RANGE_32 == 9 and me.vars.SQUAD_RS_310_11 == 8 and me.vars.SQUAD_IDLE_OFF == 1 and me.vars.OTHER_31 == 7)
    check('another mate\'s setting never lands on this one', me.vars.SQUAD_RESTFIGHT_31 == nil and me.vars.SQUAD_RESTFIGHT_16000500 == nil and me.vars.SQUAD_RESTFIGHT_32 == 6)

    -- a co-op trip dropped what was under the character id
    for k in pairs(me.vars) do if k:find('16000500', 1, true) then me.vars[k] = nil end end
    K.forget(bot.id)
    K.syncVars(me, bot.id, 31)
    check('gone after a trip: written again from the mate', me.vars.SQUAD_RANGE_16000500 == 7 and me.vars.SQUAD_WSTP_16000500 == 200 and me.vars.SQUAD_RANGE_31 == 7)
    -- a dismissal inside the minute
    me.vars.SQUAD_DELAY_16000500 = 4
    check('settle: a change of its last minute still reaches the mate', K.settle(bot.id, me, 31) == 1 and me.vars.SQUAD_DELAY_31 == 4)
    K.forget(bot.id)
    check('settle: nothing without a look before (the mate\'s side would be written over)', K.settle(bot.id, me, 31) == 0)

    -- release
    K.syncVars(me, bot.id, 31)
    me.vars.SQUAD_RANGE_16000500 = 4
    local n = K.settingsOut(me, bot.id, 31)
    check('release: the last change is with the mate', me.vars.SQUAD_RANGE_31 == 4 and me.vars.SQUAD_DELAY_31 == 4)
    check('release: nothing stays under the character id', under(16000500) == 0 and n > 0, under(16000500))
    check('release: other mates untouched', me.vars.SQUAD_RANGE_32 == 9 and me.vars.SQUAD_RS_310_11 == 8 and me.vars.SQUAD_IDLE_OFF == 1)
    -- released while it was away (no look in this stay): the mate's side stands, leftovers go
    me.vars.SQUAD_RANGE_16000500, me.vars.SQUAD_POS_16000500 = 1, 2
    K.settingsOut(me, bot.id, 31)
    check('release while away: leftovers go, the mate\'s side stands', me.vars.SQUAD_RANGE_16000500 == nil and me.vars.SQUAD_RANGE_31 == 4 and
        me.vars.SQUAD_POS_16000500 == nil and me.vars.SQUAD_POS_31 == nil)
end

-----------------------------------
-- the outfit
-----------------------------------
do
    local me, bot, mate, e = start()
    local w = K.wanted(mate)
    check('wanted: the main job\'s pieces by slot', w[0] == 16535 and w[2] == 17188 and w[3] == 17320 and w[13] == 13514 and w[14] == 13514 and w[1] == nil)
    check('wanted: a mate without an outfit', next(K.wanted({ id = 1, mjob = 3, equip = {} })) == nil and next(K.wanted({ id = 1, mjob = 3 })) == nil)

    bot:addItem(16535, 1) -- (its starting sword happens to be the mate's)
    bot:equipItem(16535, 0, 0)
    bot:addItem(12600, 1); bot:equipItem(12600, 0, 5) -- (a starting tunic the outfit has nothing for)
    LOG = {}
    check('outfit: something was done', K.pass(bot, me, e, mate, 'apply') == true)
    check('outfit: every piece is worn', bot.worn[0] == 16535 and bot.worn[2] == 17188 and bot.worn[3] == 17320 and bot.worn[4] == 12432 and
        bot.worn[13] == 13514 and bot.worn[14] == 13514)
    check('outfit: two of the same ring are two rings', bot:getItemCount(13514) == 2)
    check('outfit: ammunition as a full stack in one place', bot:getItemCount(17320) == 99 and #bot:findItems(17320) == 1)
    check('outfit: a slot the outfit has nothing for is left as it is', bot.worn[5] == 12600)
    check('outfit: what it had already is not issued twice', bot:getItemCount(16535) == 1)
    local issued = K.issued(bot)
    -- (2026-12-11) the starting sword is the outfit's while it serves, but marked as its own (3)
    check('outfit: what was issued is written down (the starting sword as its own)', issued[16535] == 3 and issued[17188] == 1 and issued[13514] == 1 and issued[12432] == 1 and
        issued[17320] == 2 and issued[12600] == nil)
    LOG = {}
    check('outfit: nothing to do the next time', K.pass(bot, me, e, mate, 'sync') == false and #LOG == 0, LOG[1])

    -- ammunition is used up and filled again
    for _, it in ipairs(bot.bag) do if it.id == 17320 then it.qty = 60 end end
    K.pass(bot, me, e, mate, 'sync')
    check('ammo: not filled while there is plenty', bot:getItemCount(17320) == 60)
    for _, it in ipairs(bot.bag) do if it.id == 17320 then it.qty = 49 end end
    K.pass(bot, me, e, mate, 'sync')
    check('ammo: filled up to a stack when it runs low', bot:getItemCount(17320) == 99, bot:getItemCount(17320))
    -- (2026-12-12) a full bag: the game never adds to a stack, so it needs the slot the old arrows lie in
    for _ = 1, 50 do
        if bot:getItemCount(17320) > 7 then
            for _, it in ipairs(bot.bag) do if it.id == 17320 then it.qty = it.slot and 7 or 0 end end
        end
    end
    for i = #bot.bag, 1, -1 do if bot.bag[i].qty == 0 then table.remove(bot.bag, i) end end
    local size = bot.size
    bot.size = size - bot:getFreeSlotsCount()
    local _, short = K.outfit(bot, mate, false)
    check('ammo: filled up with a full bag too, and worn', bot:getFreeSlotsCount() == 0 and bot:getItemCount(17320) == 99 and bot.worn[3] == 17320 and (short or 0) == 0,
        bot:getItemCount(17320) .. ' ' .. tostring(bot.worn[3]))
    bot.size = size

    -- a piece fell off (the server took it off at a level sync)
    bot:unequipItem(4)
    K.pass(bot, me, e, mate, 'sync')
    check('outfit: a piece that came off is put on again', bot.worn[4] == 12432 and bot:getItemCount(12432) == 1)
    -- a puller's own pull weapon in the ranged slot is left alone at a look, not at a log in
    bot:addItem(17280, 1); bot:equipItem(17280, 0, 2)
    K.pass(bot, me, e, mate, 'sync')
    check('outfit: something else in the ranged slot stays at a look', bot.worn[2] == 17280)
    K.pass(bot, me, e, mate, 'apply')
    check('outfit: at its log in the outfit\'s own is put on', bot.worn[2] == 17188)

    -- in a fight nothing is touched
    bot:unequipItem(0)
    bot.engaged = true
    check('outfit: not in a fight', K.pass(bot, me, e, mate, 'apply') == false and bot.worn[0] == nil)
    bot.engaged = false

    -- the mate changes job: Warrior with sword and shield
    mate.mjob = 1
    check('job change: something was done', K.pass(bot, me, e, mate, 'sync') == true)
    check('job change: the new outfit is on', bot.worn[0] == 16640 and bot.worn[1] == 12289)
    check('job change: the old pieces are taken back', bot:getItemCount(17188) == 0 and bot:getItemCount(13514) == 0 and bot:getItemCount(17320) == 0 and
        bot:getItemCount(12432) == 0 and bot.worn[2] == nil and bot.worn[13] == nil)
    check('job change: its starting sword is taken off, not deleted (2026-12-11)', bot:getItemCount(16535) == 1 and bot.worn[0] ~= 16535 and
        K.issued(bot)[16535] == nil)
    check('job change: its own things stay', bot:getItemCount(12600) == 1 and bot.worn[5] == 12600 and bot:getItemCount(17280) == 1)
    issued = K.issued(bot)
    check('job change: the list of issued pieces follows', issued[16640] == 1 and issued[12289] == 1 and issued[17188] == nil and issued[17320] == nil)

    -- a piece that sits in a wardrobe (the bots' tidying moved it)
    bot:unequipItem(1)
    for _, it in ipairs(bot.bag) do if it.id == 12289 then it.loc = 8 end end
    K.pass(bot, me, e, mate, 'sync')
    check('outfit: put on from a wardrobe', bot.worn[1] == 12289)

    -- back to Ranger while it wears its own pull weapon: a job change puts the whole outfit on, the ranged slot too
    bot:equipItem(17280, 0, 2)
    mate.mjob = 11
    K.pass(bot, me, e, mate, 'sync')
    check('job change: the whole outfit, also over what is in the ranged slot', bot.worn[2] == 17188 and bot.worn[0] == 16535, bot.worn[2])
    mate.mjob = 1
    K.pass(bot, me, e, mate, 'sync')

    -- release
    check('strip: every issued piece is taken back', K.strip(bot) == 2 and bot:getItemCount(16640) == 0 and bot:getItemCount(12289) == 0 and
        bot.worn[0] == nil and bot.worn[1] == nil)
    check('strip: its own things stay', bot:getItemCount(12600) == 1 and bot:getItemCount(17280) == 1)
    check('strip: nothing is written down any more', next(K.issued(bot)) == nil)
end

-- (Squadmates V2, 2026-12-11, Gambits on bot bodies B) the WS gear set's pieces are issued with the outfit, not worn
-- (modules/custom/v2/wsset.lua puts them on for the weapon skill). squad_wsset.lua stands in: the set as the player keeps
-- it (SQUAD_WSX_<mate>_<job>_<slot>), every piece passing its rules unless named in WS_REFUSED.
local WS_REFUSED = {}
package.loaded['modules/custom/lua/squad_wsset'] = {
    get = function(player, mateId, job)
        local set = {}
        for slot = 4, 15 do
            local id = player:getCharVar(string.format('SQUAD_WSX_%d_%d_%d', mateId, job, slot))
            if id > 0 then
                set[slot] = id
            end
        end

        return set
    end,
    check = function(_, _, set)
        local keep = {}
        for slot, id in pairs(set) do
            if not WS_REFUSED[id] then
                keep[slot] = id
            end
        end

        return keep, {}
    end,
}
do
    local me, bot, mate, e = start()
    me.vars['SQUAD_WSX_31_11_4'] = 12500  -- (a head piece for the weapon skill)
    me.vars['SQUAD_WSX_31_11_13'] = 13515 -- (another ring)
    me.vars['SQUAD_WSX_31_11_14'] = 13514 -- (the same ring the outfit wears twice: no third copy)
    me.vars['SQUAD_WSX_31_11_15'] = 12999 -- (a piece that fails the set's rules now)
    me.vars['SQUAD_WSX_31_1_4'] = 12501   -- (the Warrior's set: not while it is a Ranger)
    WS_REFUSED[12999] = true
    K.pass(bot, me, e, mate, 'apply')
    check('ws set: its pieces are issued with the outfit', bot:getItemCount(12500) == 1 and bot:getItemCount(13515) == 1)
    check('ws set: ... but not worn (the outfit is)', bot.worn[4] == 12432 and bot.worn[13] == 13514 and bot.worn[14] == 13514)
    check('ws set: no extra copy of a piece the outfit already has enough of', bot:getItemCount(13514) == 2)
    check('ws set: a piece that fails the set\'s rules and another job\'s set are not issued', bot:getItemCount(12999) == 0 and bot:getItemCount(12501) == 0)
    local issued = K.issued(bot)
    check('ws set: written down as issued (taken back at release)', issued[12500] == 1 and issued[13515] == 1)
    LOG = {}
    check('ws set: nothing to do the next time', K.pass(bot, me, e, mate, 'sync') == false)

    -- a piece taken out of the set goes back
    me.vars['SQUAD_WSX_31_11_13'] = nil
    K.pass(bot, me, e, mate, 'sync')
    check('ws set: a piece taken out of the set is taken back', bot:getItemCount(13515) == 0 and bot:getItemCount(12500) == 1)

    -- a job change: the new job's set
    mate.mjob = 1
    K.pass(bot, me, e, mate, 'sync')
    check('ws set: a job change takes the old set back and issues the new one', bot:getItemCount(12500) == 0 and bot:getItemCount(12501) == 1 and
        bot.worn[4] ~= 12501)
    check('ws set: release takes it back', K.strip(bot) >= 1 and bot:getItemCount(12501) == 0)
    WS_REFUSED = {}
end
package.loaded['modules/custom/lua/squad_wsset'] = nil

-- ammunition that is not used up, an odd stack, a full bag
do
    local me, bot, mate, e = start()
    mate.equip[11] = { [3] = 15000 } -- (an ammunition-slot piece that only gives stats)
    K.pass(bot, me, e, mate, 'apply')
    check('ammo: a piece that is not used up is issued once', bot:getItemCount(15000) == 1 and bot.worn[3] == 15000 and K.issued(bot)[15000] == 1)
    mate.equip[11] = { [2] = 17320 } -- (arrows in the wrong slot: not a stack)
    K.pass(bot, me, e, mate, 'apply')
    check('ammo: only the ammunition slot gets a stack', bot:getItemCount(17320) == 1)

    me, bot, mate, e = start()
    mate.equip[11] = { [3] = 18000 } -- (ammunition that stacks to 12)
    K.pass(bot, me, e, mate, 'apply')
    K.pass(bot, me, e, mate, 'sync')
    check('ammo: a smaller stack size still gives 99, once', bot:getItemCount(18000) == 99 and bot.worn[3] == 18000, bot:getItemCount(18000))

    me, bot, mate, e = start()
    mate.equip[11] = { [0] = 16535, [4] = 12432, [5] = 12560 }
    bot.size = 2
    K.pass(bot, me, e, mate, 'apply')
    check('full bag: what fits is issued', #bot.bag == 2)
    check('full bag: the owner is told how many are missing', said(me, 'Aldric has no room for 1 piece of its outfit'), me.said[1])
    me.said = {}
    K.pass(bot, me, e, mate, 'sync')
    check('full bag: told once', #me.said == 0)
    bot.size = 30
    K.pass(bot, me, e, mate, 'sync')
    check('full bag: issued once there is room', bot.worn[0] == 16535 and bot.worn[4] == 12432 and bot.worn[5] == 12560)
end

-----------------------------------
-- release as squad_recruits.lua calls it
-----------------------------------
do
    local me, bot, mate, e = start()
    me.vars = { SQUAD_RANGE_31 = 2 }
    K.pass(bot, me, e, mate, 'apply')
    -- (Squadmates V2 step 3) its settings are read from its card (xi.v2.member.settingsId): nothing is copied
    check('pass: the outfit on, the settings left on the card', me.vars.SQUAD_RANGE_16000500 == nil and me.vars.SQUAD_RANGE_31 == 2 and
        bot.worn[0] == 16535)
    me.vars.SQUAD_RANGE_16000500 = 6 -- (an older server's copy)
    K.leave(bot.id, bot, me, e)
    check('leave: the card keeps its own, nothing under its id, gear back', me.vars.SQUAD_RANGE_31 == 2 and
        me.vars.SQUAD_RANGE_16000500 == nil and bot.worn[0] == nil and bot:getItemCount(16535) == 0)
    -- a new stay: what an older server left under its id goes home to the card once (the card's own value wins)
    bot.locals = {} -- (it logged out and in again: a new character object)
    me.vars.SQUAD_RANGE_16000500, me.vars.SQUAD_POS_16000500 = 1, 3
    K.pass(bot, me, e, mate, 'apply')
    check('pass: at a new log in leftovers go home (the card keeps its own, gets what it lacked)', me.vars.SQUAD_RANGE_31 == 2 and
        me.vars.SQUAD_POS_31 == 3 and me.vars.SQUAD_RANGE_16000500 == nil and me.vars.SQUAD_POS_16000500 == nil)
    me.vars.SQUAD_RANGE_16000500 = 9 -- (written under its id within the stay: read by nothing, not copied)
    K.pass(bot, me, e, mate, 'apply')
    check('pass: a job change in the same stay copies nothing', me.vars.SQUAD_RANGE_31 == 2)
    -- away at release: nothing stays under its id, its pieces wait on its character
    K.leave(bot.id, nil, me, e)
    check('leave: while it is away nothing stays under its id', me.vars.SQUAD_RANGE_16000500 == nil and me.vars.SQUAD_RANGE_31 == 2 and bot:getItemCount(16535) == 1)
end

-----------------------------------
-- the bots' own systems
-----------------------------------
do
    local me, bot, mate, e = start()
    local other = entity(16000001, 'Humef') -- a recruited bot player: no mate
    OWNERS[other.id] = 5
    local free = entity(16000002, 'Free') -- no recruit at all
    check('gear: before its outfit is on, the bots\' own dressing still runs', GR.equipOwned(bot) == 'base')
    GR.calls = {}
    K.pass(bot, me, e, mate, 'apply')
    check('gear: an enlisted mate is not shopped or dressed for', GR.check(bot) == false and GR.equipOwned(bot) == 0 and GR.catchUp(bot) == 0 and
        GR.fillEmpty(bot) == 0 and GR.weaponFirst(bot) == false and #GR.calls == 0, GR.calls[1])
    check('gear: its role\'s weapon is not bought either', GR.forRole(bot, 'tank') == true and #GR.calls == 0)
    check('gear: ... and the answer is whether it has a weapon', GR.forRole(bot, 'tank') == true)
    bot:unequipItem(0)
    check('gear: (no weapon: false)', GR.forRole(bot, 'tank') == false)
    bot:equipItem(16535, 0, 0)
    check('gear: a pull kit is still the bots\' own', GR.pullKit(bot) == 'base')
    GR.calls = {}
    check('gear: a recruited bot player and a free bot shop as before', GR.check(other) == 'base' and GR.equipOwned(free) == 'base' and GR.forRole(free, 'tank') == 'base' and
        #GR.calls == 3)
    K.wrap()
    GR.calls = {}
    GR.check(free)
    check('gear: wrapped once only', #GR.calls == 1)

    local needs = INV.needs['recruit kit'](bot)
    check('keep: every issued piece is on the bots\' keep list', needs[16535] == 2 and needs[13514] == 2 and needs[17320] == 99 and needs[12600] == nil, needs[17320])
    check('keep: nothing for a bot that is no enlisted mate', next(INV.needs['recruit kit'](free)) == nil and next(INV.needs['recruit kit'](other)) == nil)

    check('supplies: free for an enlisted mate', LIVE.supplyMode(bot) == 'free')
    check('supplies: free for a recruited bot player', LIVE.supplyMode(other) == 'free')
    check('supplies: a free bot as before', LIVE.supplyMode(free) == 'stocked')
    -- a mate with no outfit for its job is dressed by the bots' own lists
    mate.equip[11] = nil
    K.pass(bot, me, e, mate, 'sync')
    GR.calls = {}
    check('gear: a mate without an outfit for its job is dressed as any bot player', GR.equipOwned(bot) == 'base' and GR.check(bot) == 'base' and #GR.calls == 2)
    mate.equip[11] = { [0] = 16535 }
    K.pass(bot, me, e, mate, 'sync')
    check('gear: with an outfit again the bots keep off again', GR.equipOwned(bot) == 0)
    K.leave(bot.id, bot, me, e)
    check('gear: after release nothing is remembered', GR.equipOwned(bot) == 'base')
end

-----------------------------------
-- (2026-12-11) world level 3, "nothing is free": nothing is issued, what was issued goes back, supplies are bought
-----------------------------------
do
    local me, bot, mate, e = start()
    local other = entity(16000001, 'Humef') -- a recruited bot player
    OWNERS[other.id] = 5
    check('level 3: no bags module, not level 3', K.levelThree() == false)
    K.pass(bot, me, e, mate, 'apply')
    check('level 3: (issued at a free level first)', bot:getItemCount(17188) == 1 and K.issued(bot)[17188] == 1)
    local three = true
    package.loaded['modules/custom/lua/squad_bags'] = { worldOn = function() return three end }
    check('level 3: told by the bags module', K.levelThree() == true)
    check('level 3: what was issued is taken back', K.pass(bot, me, e, mate, 'sync') == true and next(K.issued(bot)) == nil and
        bot:getItemCount(17188) == 0 and bot:getItemCount(17320) == 0 and bot:getItemCount(16535) == 0 and bot.worn[0] == nil)
    check('level 3: nothing is issued again, at a log in either', K.pass(bot, me, e, mate, 'apply') == false and bot:getItemCount(16535) == 0)
    GR.calls = {}
    check('level 3: dressed by the bots\' own lists, as any bot player', GR.equipOwned(bot) == 'base' and #GR.calls == 1)
    check('level 3: supplies are bought, an enlisted mate\'s and a recruited bot player\'s', LIVE.supplyMode(bot) == 'stocked' and LIVE.supplyMode(other) == 'stocked')
    me.vars.SQUAD_RANGE_31 = 4
    K.pass(bot, me, e, mate, 'sync')
    check('level 3: its settings are the card\'s (read there, not copied)', me.vars.SQUAD_RANGE_16000500 == nil and me.vars.SQUAD_RANGE_31 == 4)
    bot.engaged = true
    three = true
    bot:addItem(12432, 1); bot:setCharVar('[RG]12432', 1)
    check('level 3: not taken back in a fight', K.pass(bot, me, e, mate, 'sync') == false and bot:getItemCount(12432) == 1)
    bot.engaged = false
    K.pass(bot, me, e, mate, 'sync')
    three = false
    check('levels 1-2 again: the outfit is issued again', K.pass(bot, me, e, mate, 'apply') == true and bot.worn[2] == 17188 and bot.worn[0] == 16535)
    check('levels 1-2 again: free supplies', LIVE.supplyMode(bot) == 'free')
    package.loaded['modules/custom/lua/squad_bags'] = nil
end

-----------------------------------
-- (2026-12-11) level 3: its owner pays for its job supplies (K.allowance)
-----------------------------------
do
    local me, bot, mate, e = start()
    local function purse(who, gil)
        who.gil = gil
        function who:getGil() return self.gil end
        function who:addGil(n) self.gil = self.gil + n end
        function who:delGil(n) if self.gil < n then return false end self.gil = self.gil - n; return true end
    end
    purse(me, 5000); purse(bot, 100)
    local need = { what = 'ammo', gil = 1200 }
    LIVE.supplyNeed = function(b) return need end
    check('allowance: nothing at levels 1-2', K.allowance(bot, me) == 0 and me.gil == 5000)
    local three = true
    package.loaded['modules/custom/lua/squad_bags'] = { worldOn = function() return three end }
    me.said = {}
    check('allowance: off by default (it uses what is in its bags)', K.allowance(bot, me) == 0 and me.gil == 5000 and #me.said == 0)
    ALLOW = true
    check('allowance: what it lacks comes from its owner', K.allowance(bot, me) == 1200 and me.gil == 3800 and bot.gil == 1300)
    check('allowance: the owner is told', said(me, '1200 gil from you for its ammunition'), me.said[1])
    need = nil
    check('allowance: nothing when it lacks nothing', K.allowance(bot, me) == 0 and me.gil == 3800)
    need = { what = 'shihei', gil = 9000 }
    me.said = {}
    check('allowance: an owner who cannot pay pays nothing', K.allowance(bot, me) == 0 and me.gil == 3800 and bot.gil == 1300)
    check('allowance: and is told', said(me, 'needs 9000 gil for its ninja tools'), me.said[1])
    me.said = {}
    K.allowance(bot, me)
    check('allowance: told once in a while, not at every look', #me.said == 0)
    need = { what = 'ammo', gil = 99999 }
    purse(me, 200000)
    check('allowance: one hand-out is capped', K.allowance(bot, me) == K.ALLOWANCE_MAX and me.gil == 200000 - K.ALLOWANCE_MAX)
    package.loaded['modules/custom/lua/squad_bags'] = nil
    LIVE.supplyNeed = nil
end

-----------------------------------
-- (2026-12-11) only what was issued is taken back: its own copies stay
-----------------------------------
do
    local me, bot, mate, e = start()
    K.pass(bot, me, e, mate, 'apply')
    check('own copy: (issued)', bot:getItemCount(17188) == 1 and bot:getCharVar('[RN]17188') == 1)
    bot:addItem(17188, 1) -- (its owner gave it a second bow)
    check('own copy: a strip takes the issued one only', K.strip(bot) > 0 and bot:getItemCount(17188) == 1 and bot.worn[2] == nil)
    check('own copy: two rings issued, two go', bot:getItemCount(13514) == 0)
    check('own copy: nothing is marked any more', next(K.issued(bot)) == nil and bot:getCharVar('[RN]17188') == 0)
end

-----------------------------------
-- its automaton
-----------------------------------
do
    local me, bot, mate, e = start()
    check('automaton: without the squad\'s puppet module the bots do their own', K.automaton(bot) == false)
    local asked = {}
    SQUAD_PUPPET = { record = function(owner, m)
        asked[#asked + 1] = owner:getID() .. ' ' .. m.id
        return { frame = 'valoredge', head = 'soulsoother', attach = { 8449, 8450, 8451 }, built = 'valoredge|soulsoother|8449,8450,8451' }
    end }
    check('automaton: without BotSetAttachments the bots do their own', K.automaton(bot) == false)
    local fits = {}
    BotSetAttachments = function(id, list, count) fits[#fits + 1] = { id = id, list = list, count = count } return #list end
    check('automaton: taken care of', K.automaton(bot) == true and asked[1] == '5 31')
    check('automaton: the mate\'s frame and head', bot.frame == 33 and bot.head == 4 and bot.attach[8225] == true and bot.attach[8196] == true)
    check('automaton: its attachments, unlocked and fitted in order', #fits == 1 and fits[1].id == bot.id and fits[1].count == 12 and
        fits[1].list[1] == 8449 and fits[1].list[3] == 8451 and bot.attach[8450] == true)
    check('automaton: the same setup is not fitted again', K.automaton(bot) == true and #fits == 1)
    SQUAD_PUPPET.record = function() return { frame = 'harlequin', head = 'harlequin', attach = {}, built = 'harlequin|harlequin|' } end
    check('automaton: a changed setup is', K.automaton(bot) == true and #fits == 2 and bot.frame == 32 and bot.head == 1 and #fits[2].list == 0)
    SQUAD_PUPPET.record = function() error('boom') end
    check('automaton: trouble there leaves it to the bots', K.automaton(bot) == false)
    local other = entity(16000001, 'Humef')
    OWNERS[other.id] = 5
    check('automaton: a recruited bot player keeps a bot\'s own', K.automaton(other) == false)
    ENT[5] = nil
    SQUAD_PUPPET.record = function() return { frame = 'valoredge', head = 'soulsoother', attach = {}, built = 'x' } end
    check('automaton: its owner not in the world', K.automaton(bot) == false)
end

-----------------------------------
-- (2026-12-11, recruits' bags) level 3: an enlisted mate whose own bags hold its owner's things
-----------------------------------
do
    local me, bot, mate, e = start()
    local three = true
    package.loaded['modules/custom/lua/squad_bags'] = { worldOn = function() return three end }
    check('owned: not before its bags are its own', K.owned(bot) == false and INV.tidy(bot) == 'tidied')
    BAGS[31] = bot.id
    check('owned: once they are', K.owned(bot) == true)
    -- its squad gear lies in its bags (moved in before its log in): put on, nothing issued
    for _, id in ipairs({ 16535, 17188, 12432, 13514 }) do bot:addItem(id, 1) end
    bot:addItem(17320, 40)
    me.said = {}
    check('owned: the outfit is put on from what it carries', K.pass(bot, me, e, mate, 'apply') == true and bot.worn[0] == 16535 and
        bot.worn[2] == 17188 and bot.worn[3] == 17320 and bot.worn[4] == 12432 and bot.worn[13] == 13514)
    check('owned: nothing is issued', next(K.issued(bot)) == nil and bot:getItemCount(17320) == 40 and bot:getItemCount(13514) == 1)
    check('owned: a piece it does not carry is named once', said(me, 'does not carry 1 piece of its outfit'), me.said[1])
    me.said = {}
    K.pass(bot, me, e, mate, 'apply')
    check('owned: and not at every log in', #me.said == 0)
    GR.calls = {}
    check('owned: the bots\' own dressing and shopping keep off', GR.equipOwned(bot) == 0 and GR.check(bot) == false and #GR.calls == 0)
    check('owned: no tidying, trashing or giving up', INV.tidy(bot) == 30 - #bot.bag and INV.makeRoomFor(bot, 1) == true and next(INV.giveable(bot)) == nil)
    check('owned: no room is not made by trashing', INV.makeRoomFor(bot, 99) == false)
    check('owned: no market sales', CRAFT.hasSellables(bot) == false and #CRAFT.sellables(bot) == 0 and CRAFT.sellNow(bot) == 30 - #bot.bag)
    local other = entity(16000001, 'Humef') -- a recruited bot player: as before
    OWNERS[other.id] = 5
    check('owned: a recruited bot player is tidied as before', INV.tidy(other) == 'tidied' and CRAFT.sellNow(other) == 'sold')
    -- food (D5): the mate's squad food settings
    me.vars.SQUAD_FOOD_31, me.vars.SQUAD_FOODM_31 = 4271, 1
    local rule = PARTY.foodRule(bot)
    check('food: the mate\'s pick and mode', rule and rule.pick == 4271 and rule.mode == 1)
    check('food: a recruited bot player eats as a bot', PARTY.foodRule(other) == nil)
    three = false
    check('food: levels 1-2 as a bot', PARTY.foodRule(bot) == nil)
    check('owned: at levels 1-2 its outfit is issued again', K.owned(bot) == true and K.pass(bot, me, e, mate, 'sync') ~= nil)
    package.loaded['modules/custom/lua/squad_bags'] = nil
end

print(string.format('%d passed, %d failed', passed, failed))
if failed > 0 then
    error('tests failed')
end
