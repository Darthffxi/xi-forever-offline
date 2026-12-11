-----------------------------------
-- Recruits and the bot roster: the real bots_life.lua with the real squad_recruits.lua (recruits, stage 1).
-- The roster must leave a recruit alone (no log in, no log out, never "stopped playing"), and must run the recruits' own
-- pass. Run in an empty folder (bots_life writes modules/custom/lua/bots_retired.lua under it):
--   luajit test_recruits_roster.lua <folder with bots_life.lua> <path to squad_recruits.lua>
-----------------------------------
local DIR    = (arg and arg[1]) or '.'
local MODULE = (arg and arg[2]) or (DIR .. '/squad_recruits.lua')
local passes, failures = 0, 0
local function check(name, cond, detail)
    if cond then
        passes = passes + 1
    else
        failures = failures + 1
        print('FAIL ' .. name .. (detail and ('  -- ' .. tostring(detail)) or ''))
    end
end

os.execute('mkdir -p modules/custom/lua 2>/dev/null || mkdir modules\\custom\\lua')
local STATE = 'modules/custom/lua/squad_recruits_state_test.lua'
local T = 1800000000
os.time = function() return T end

xi = {
    crowds = { zoneSpots = function() return { { x = 1, y = 0, z = 1 } } end },
    msg = { channel = { SYSTEM_3 = 6 } }, job = { WAR = 1 }, wsUnlock = { NONE = 0 }, objType = { PC = 1 },
    module = { registerCommand = function() end },
}
Module = { new = function() return { addOverride = function() end } end }
package.preload['modules/module_utils'] = function() return true end
local CONFIG = { enabled = true, roster = 300, online = 50 }
package.preload['modules/custom/lua/bots_config'] = function() return CONFIG end

local vars = {}
GetServerVariable = function(k) return vars[k] or 0 end
SetServerVariable = function(k, v) vars[k] = v end
BotPlayerOnline = function() return true end
local list, logins, logouts, placed = {}, {}, {}, {}
BotList = function() return list end
BotIsBot = function(id) return list[id] ~= nil end
BotLogin = function(id) logins[#logins + 1] = id; list[id].online = true; return true end
BotLogout = function(id) logouts[#logouts + 1] = id; list[id].online = false end
BotPlace = function(id) placed[id] = true; return true end
BotHeal, BotCreate, BotLeaveParty = function() end, function() return 0 end, function() end
BotJoinParty = function() return true end
GetZone = function() return nil end

-- the owner (character 100000: not one of the bot ids) and one recruit that is out with it (bot 9)
local owner = { said = {} }
local out9 = {}
local party = { owner, out9 }
function owner:getID() return 100000 end
function owner:getName() return 'Hurami' end -- (2026-12-11: the recruits' pass notes its owner's name since travel)
function owner:getObjType() return 1 end
function owner:getParty() return party end
function owner:getPos() return { x = 0, y = 0, z = 0, rot = 0 } end
function owner:getZoneID() return 230 end
function owner:isInMogHouse() return false end
function owner:getLevelCap() return 50 end
function owner:hasLearnedWeaponskill() return false end
function owner:printToPlayer(text) self.said[#self.said + 1] = text end
function out9:getID() return 9 end
function out9:getParty() return party end
function out9:getName() return 'Out' end
function out9:getMainJob() return 1 end
function out9:getMainLvl() return 10 end
function out9:getSubJob() return 0 end
function out9:getSubLvl() return 0 end
function out9:getLevelCap() return 50 end
function out9:setLevelCap() end
function out9:hasLearnedWeaponskill() return false end
function out9:getPartyLeader() return owner end
function out9:getPartySize() return 2 end
function out9:isEngaged() return false end
function out9:getZoneID() return 230 end
function out9:getObjType() return 1 end
GetPlayerByID = function(id)
    if id == 100000 then return owner end
    if id == 9 and list[9] and list[9].online then return out9 end
    return nil
end

local function has(t, id)
    for _, v in ipairs(t) do
        if v == id then return true end
    end

    return false
end

-- 300 bots; 7 and 8 are dismissed recruits, 9 is a recruit that is out, 10 was released while away
for id = 1, 300 do list[id] = { name = 'B' .. id, online = false, zone = 230 } end
list[9].online = true
local f = assert(io.open(STATE, 'w'))
f:write("return {\n")
f:write("    [7] = { owner = 100000, at = 1, out = 0, name = 'Seven', mj = 1, ml = 10, sj = 0, sl = 0, ws = '' },\n")
f:write("    [8] = { owner = 100000, at = 2, out = 0, name = 'Eight', mj = 1, ml = 10, sj = 0, sl = 0, ws = '' },\n")
f:write("    [9] = { owner = 100000, at = 3, out = 1, name = 'Out', mj = 1, ml = 10, sj = 0, sl = 0, ws = '' },\n")
f:write("    [10] = { owner = 0, at = 4, out = 0, name = 'Free', mj = 1, ml = 10, sj = 0, sl = 0, ws = '3' },\n")
f:write("}\n")
f:close()

xi.recruits = { STATE_PATH = STATE }
dofile(MODULE)
local L = dofile(DIR .. '/bots_life.lua')
L.loadConfig()

-- the roster fills up to 50 online: never with a recruit
for _ = 1, 600 do T = T + 5; L.tick() end
check('the roster logs bots in', #logins >= 40, #logins)
check('... never a dismissed recruit', not has(logins, 7) and not has(logins, 8))
check('... a released one is an ordinary bot again', xi.recruits.isRecruit(10) == false)
check('a recruit that is out is not logged out by the roster', not has(logouts, 9))

-- the roster is turned down to nothing: everybody leaves, the recruit that is out stays
CONFIG.online = 0
L.loadConfig()
logouts = {}
for _ = 1, 400 do T = T + 5; L.tick() end
check('roster off: the bots leave', #logouts >= 40, #logouts)
check('roster off: the recruit that is out stays', not has(logouts, 9) and list[9].online == true)

-- the recruits' own pass runs from the roster's tick: a called recruit logs in
logins = {}
xi.recruits.call(owner, 'Eight')
for _ = 1, 4 do T = T + 5; L.tick() end
check('a called recruit is logged in by the recruits\' pass', has(logins, 8) and placed[8] == true)
check('... and nobody else is', #logins == 1, #logins)

-- 40 days of people stopping to play: never a recruit
CONFIG.online = 0
for id = 301, 1100 do list[id] = { name = 'B' .. id, online = false, zone = 230 } end
for id = 1, 300 do list[id].online = false end
local st = assert(io.open(STATE, 'w'))
st:write("return {\n")
for id = 1, 60 do
    st:write(string.format("    [%d] = { owner = 100000, at = %d, out = 0, name = 'R', mj = 1, ml = 10, sj = 0, sl = 0, ws = '' },\n", id, id))
end
st:write("}\n")
st:close()
xi.recruits = { STATE_PATH = STATE }
dofile(MODULE)
for _ = 1, 40 do
    vars['[Bots]TurnoverDay'] = math.floor(T / 86400) - 1
    vars['[Bots]Population'] = 1100
    T = T + 86400
    L.tick()
end

local rf = io.open('modules/custom/lua/bots_retired.lua')
local text = rf and rf:read('*a') or ''
if rf then rf:close() end
local retiredRecruit, retiredOthers = false, 0
for id in text:gmatch('%[(%d+)%] = true') do
    if tonumber(id) <= 60 then retiredRecruit = true else retiredOthers = retiredOthers + 1 end
end
check('bots stop playing as before (40 days)', retiredOthers > 100, retiredOthers)
check('a recruit never does (60 of them)', not retiredRecruit)

os.remove('modules/custom/lua/bots_retired.lua')
os.remove(STATE)
print(string.format('%d passed, %d failed', passes, failures))
if failures > 0 then
    error('tests failed')
end
