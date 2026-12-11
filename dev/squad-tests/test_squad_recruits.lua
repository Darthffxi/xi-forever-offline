-----------------------------------
-- Stand-in tests for modules/custom/lua/squad_recruits.lua (recruits, stage 1). No game needed.
--   luajit test_squad_recruits.lua <path to squad_recruits.lua>
-----------------------------------
local MODULE = (arg and arg[1]) or 'squad_recruits.lua'
local STATE  = (arg and arg[2]) or os.tmpname()

local passed, failed = 0, 0
local function check(name, cond)
    if cond then
        passed = passed + 1
    else
        failed = failed + 1
        print('FAIL  ' .. name)
    end
end

-----------------------------------
-- the stand-in world
-----------------------------------
local BOTS, ENT, LOG, JOIN_OK

local function entity(id, name, job, lvl, cap)
    local e = { id = id, name = name, job = job, lvl = lvl, cap = cap or 50, sub = 0, slvl = 0, zone = 100, ws = {}, said = {},
        engaged = false, mog = false, party = nil }
    function e:getID() return self.id end
    function e:getName() return self.name end
    function e:getMainJob() return self.job end
    function e:getMainLvl() return self.lvl end
    function e:getSubJob() return self.sub end
    function e:getSubLvl() return self.slvl end
    function e:getLevelCap() return self.cap end
    function e:setLevelCap(v) self.cap = v end
    function e:hasLearnedWeaponskill(w) return self.ws[w] == true end
    function e:addLearnedWeaponskill(w) self.ws[w] = true end
    function e:delLearnedWeaponskill(w) self.ws[w] = nil end
    function e:getZoneID() return self.zone end
    function e:getPos() return { x = 10, y = 0, z = 20, rot = 64 } end
    function e:setPos(x, y, z, rot, zone) self.zone = zone; LOG[#LOG + 1] = 'setpos ' .. self.id end
    function e:isInMogHouse() return self.mog end
    function e:isEngaged() return self.engaged end
    function e:getParty() return self.party and self.party.members or { self } end
    function e:getPartyLeader() return self.party and self.party.leader or nil end
    function e:printToPlayer(text) self.said[#self.said + 1] = text end
    ENT[id] = e
    return e
end

local function partyOf(leader)
    leader.party = leader.party or { leader = leader, members = { leader } }
    return leader.party
end

local function joinParty(member, leader)
    local p = partyOf(leader)
    p.members[#p.members + 1] = member
    member.party = p
end

local function leaveParty(member)
    local p = member.party
    if not p then return end
    for i, mem in ipairs(p.members) do
        if mem == member then table.remove(p.members, i) break end
    end
    member.party = nil
end

local function said(player, part)
    for _, line in ipairs(player.said) do
        if line:find(part, 1, true) then return true end
    end
    return false
end

local function logged(part)
    for _, line in ipairs(LOG) do
        if line:find(part, 1, true) then return true end
    end
    return false
end

local R
local function world()
    BOTS, ENT, LOG, JOIN_OK = {}, {}, {}, true
    package.preload['modules/module_utils'] = function() return true end
    package.loaded['modules/module_utils'] = nil
    Module = { new = function() return { addOverride = function() end } end }
    xi = {
        msg = { channel = { SYSTEM_3 = 6 } },
        job = { NONE = 0, WAR = 1, MNK = 2, WHM = 3, BLM = 4, RDM = 5, THF = 6 },
        wsUnlock = { NONE = 0, ASURAN_FISTS = 1, EVISCERATION = 2, SAVAGE_BLADE = 3 },
        module = { registerCommand = function(name, c) xi.testCommand = { name = name, c = c } end },
    }
    GetPlayerByID = function(id)
        local e = ENT[id]
        if e and BOTS[id] and not BOTS[id].online then return nil end
        if e and e.offline then return nil end
        return e
    end
    BotIsBot = function(id) return BOTS[id] ~= nil end
    BotList = function()
        local out = {}
        for id, b in pairs(BOTS) do out[id] = { name = b.name, online = b.online, zone = b.zone } end
        return out
    end
    BotJoinParty = function(id, pid)
        LOG[#LOG + 1] = 'join ' .. id
        if not JOIN_OK then return false end
        joinParty(ENT[id], ENT[pid])
        return true
    end
    BotLeaveParty = function(id) LOG[#LOG + 1] = 'leave ' .. id; leaveParty(ENT[id]) end
    BotLogin = function(id) LOG[#LOG + 1] = 'login ' .. id; BOTS[id].online = true; return true end
    BotLogout = function(id) LOG[#LOG + 1] = 'logout ' .. id; BOTS[id].online = false; if ENT[id] then leaveParty(ENT[id]) end end
    BotPlace = function(id, zone, x, y, z, rot) LOG[#LOG + 1] = string.format('place %d %d', id, zone); if ENT[id] then ENT[id].zone = zone end return true end
    BotHeal = function() end
    os.remove(STATE); os.remove(STATE .. '.bak'); os.remove(STATE .. '.tmp')
    xi.recruits = { STATE_PATH = STATE }
    dofile(MODULE)
    R = xi.recruits
end

-- the module again, as after a server restart (what it knows comes from the file)
local function restart()
    local keep = { STATE_PATH = STATE }
    xi.recruits = keep
    dofile(MODULE)
    R = xi.recruits
end

local function bot(id, name, job, lvl, cap)
    BOTS[id] = { name = name, online = true, zone = 100 }
    return entity(id, name, job, lvl, cap)
end

-- a player with one bot in the party
local function pair()
    local me = entity(5, 'Hurami', 1, 40, 55)
    local b = bot(16000001, 'Aldric', 3, 38, 40)
    joinParty(b, me)
    return me, b
end

-----------------------------------
-- recruiting
-----------------------------------
world()
do
    local me, b = pair()
    check('add: a bot in the party becomes a recruit', R.add(me, 'aldric') == true)
    check('add: it is a recruit', R.isRecruit(16000001) == true and R.ownerOf(16000001) == 5)
    check('add: listed for its owner', #R.of(5) == 1 and R.of(5)[1] == 16000001)
    check('add: the owner is told', said(me, 'is your recruit now'))
    check('add: twice says so', R.add(me, 'Aldric') == false and said(me, 'your recruit already'))
    restart()
    check('restart: still a recruit', R.isRecruit(16000001) == true and R.ownerOf(16000001) == 5)
    check('restart: its name and job were kept', #R.of(5) == 1)
    me.said = {}
    R.panel(me)
    check('panel: its line', me.said[1] == 'squadpanel:rec|16000001|Aldric|WHM|38|-|0|1')
    -- (Squadmates V2 step 5) the world's perks before the end line: all on with the default preset
    check('panel: the perks line', me.said[2] == 'squadpanel:recperks|comforts|supplies,sharedGear,spells,maxSkills,keepLevel,callBack,fastRest,noShare,noPlace,ownerMerits,ownerProgress,jobAnywhere,levelLimit',
        tostring(me.said[2]))
    check('panel: the end line', me.said[3] == 'squadpanel:recend|1|18')
end

world()
do
    local me = entity(5, 'Hurami', 1, 40, 55)
    local other = entity(6, 'Kurami', 1, 40, 55)
    local loose = bot(16000002, 'Humef', 1, 20, 20)
    joinParty(other, me)
    check('add: not a bot in my party', R.add(me, 'Humef') == false and not R.isRecruit(16000002))
    check('add: a real player is never a recruit', R.add(me, 'Kurami') == false and not R.isRecruit(6))
    check('add: no name', R.add(me, nil) == false)
    joinParty(loose, me)
    check('add: now it works', R.add(me, 'Humef') == true)
    -- somebody else cannot take it
    local you = entity(7, 'Other', 1, 40, 50)
    leaveParty(loose)
    joinParty(loose, you)
    check('add: not another adventurer\'s recruit', R.add(you, 'Humef') == false and R.ownerOf(16000002) == 5)
end

world()
do
    local me = entity(5, 'Hurami', 1, 40, 55)
    for i = 1, 19 do
        local b = bot(16000100 + i, 'Bot' .. string.char(64 + i), 1, 10, 10)
        joinParty(b, me)
    end
    local n = 0
    for i = 1, 19 do
        if R.add(me, 'Bot' .. string.char(64 + i)) then n = n + 1 end
    end
    check('add: eighteen at most', n == 18 and #R.of(5) == 18)
    check('add: the nineteenth is told why', said(me, 'the most one adventurer may have'))
end

-----------------------------------
-- borrowed: level cap and quested weapon skills
-----------------------------------
world()
do
    local me, b = pair() -- me cap 55, bot level 38 cap 40
    me.ws[1], me.ws[3] = true, true
    b.ws[2] = true -- one it earned itself
    R.add(me, 'Aldric')
    check('sync: the owner\'s level cap', b.cap == 55)
    check('sync: the owner\'s weapon skills', b.ws[1] == true and b.ws[3] == true)
    check('sync: its own weapon skill stays', b.ws[2] == true)
    me.cap = 60
    me.ws[2] = true
    R.sync(b, me, { ws = {} })
    check('sync: a new limit break follows', b.cap == 60)
    restart()
    check('release: works after a restart', R.release(me, 'Aldric') == true and not R.isRecruit(16000001))
    check('release: borrowed weapon skills go back', b.ws[1] == nil and b.ws[3] == nil)
    check('release: its own weapon skill stays', b.ws[2] == true)
    check('release: forgotten', #R.of(5) == 0)
end

world()
do
    local me = entity(5, 'Hurami', 1, 40, 50)
    local high = bot(16000003, 'Oldhand', 1, 62, 65)
    joinParty(high, me)
    R.add(me, 'Oldhand')
    check('sync: never under the limit breaks of its own level', high.cap == 65)
    local low = bot(16000004, 'Newbie', 1, 48, 60)
    joinParty(low, me)
    R.add(me, 'Newbie')
    check('sync: a cap above the owner\'s comes down to it', low.cap == 50)
end

-----------------------------------
-- dismiss and call
-----------------------------------
world()
do
    local me, b = pair()
    R.add(me, 'Aldric')
    LOG = {}
    check('dismiss: accepted', R.dismiss(me, 'Aldric') == true and said(me, 'goes home'))
    check('dismiss: it leaves the party first', logged('leave 16000001') and not logged('logout 16000001'))
    R.tick(1000)
    check('dismiss: then it logs out', logged('logout 16000001') and BOTS[16000001].online == false)
    check('dismiss: still a recruit', R.isRecruit(16000001))
    me.said = {}
    R.panel(me)
    check('panel: away', me.said[1] == 'squadpanel:rec|16000001|Aldric|WHM|38|-|0|0')
    R.tick(1010)
    LOG = {}
    R.tick(1020)
    check('dismissed: stays off', #LOG == 0)

    -- call
    check('call: accepted', R.call(me, 'Aldric') == true and said(me, 'on the way'))
    R.tick(1030)
    check('call: placed beside the owner and logged in', logged('place 16000001 100') and logged('login 16000001'))
    me.said = {}
    R.panel(me)
    check('panel: on its way', me.said[1] == 'squadpanel:rec|16000001|Aldric|WHM|38|-|0|2')
    R.tick(1033)
    check('call: joins the party', logged('join 16000001') and b.party == me.party and said(me, 'joined your party'))
    LOG = {}
    R.tick(1040)
    R.tick(1050)
    check('call: in the party nothing more happens', not logged('join') and not logged('login') and not logged('logout'))
    me.said = {}
    check('call: already there', R.call(me, 'Aldric') == false and said(me, 'with you already'))
    check('call: unknown name', R.call(me, 'Nobody') == false and said(me, 'Usage: !recruit call'))
end

world()
do
    local me, b = pair()
    R.add(me, 'Aldric')
    R.dismiss(me, 'Aldric')
    R.tick(1000)
    me.mog = true
    me.said = {}
    check('call: not inside a Mog House', R.call(me, 'Aldric') == false and said(me, 'Mog House'))
    LOG = {}
    R.tick(1010)
    check('call: nothing logs in there', not logged('login'))
end

world()
do
    -- the party is full: it gives up and goes home
    local me, b = pair()
    R.add(me, 'Aldric')
    R.dismiss(me, 'Aldric')
    R.tick(1000)
    JOIN_OK = false
    R.call(me, 'Aldric')
    local t = 1010
    R.tick(t) -- logs in
    me.said = {}
    for _ = 1, R.JOIN_TRIES + 2 do
        t = t + 5
        R.tick(t)
    end
    check('call: gives up when it cannot join', said(me, 'could not join your party'))
    t = t + 5
    R.tick(t)
    t = t + 5
    R.tick(t)
    check('call: and goes home', BOTS[16000001].online == false)
    restart()
    LOG = {}
    R.tick(t + 100)
    check('call: giving up was saved (no log in after a restart)', not logged('login'))
end

world()
do
    -- called while it is online in another area: it is brought over, then joins
    local me = entity(5, 'Hurami', 1, 40, 55)
    local b = bot(16000001, 'Aldric', 3, 38, 40)
    joinParty(b, me)
    R.add(me, 'Aldric')
    leaveParty(b)
    b.zone = 230
    R.tick(1000)
    check('called: brought to the owner\'s area', logged('setpos 16000001') and b.zone == 100)
    R.tick(1005)
    check('called: then it joins', b.party == me.party)
end

world()
do
    -- a party of its own goes first
    local me = entity(5, 'Hurami', 1, 40, 55)
    local b = bot(16000001, 'Aldric', 3, 38, 40)
    joinParty(b, me)
    R.add(me, 'Aldric')
    leaveParty(b)
    partyOf(b)
    R.tick(1000)
    check('called: leaves its own party first', logged('leave 16000001') and not logged('join 16000001'))
    R.tick(1005)
    check('called: then joins', logged('join 16000001') and b.party == me.party)
end

-----------------------------------
-- the owner is gone
-----------------------------------
world()
do
    local me, b = pair()
    R.add(me, 'Aldric')
    me.offline = true
    LOG = {}
    R.tick(1000)
    R.tick(1030)
    check('owner gone: a short absence (a zone change) changes nothing', not logged('logout'))
    R.tick(1061)
    check('owner gone: after a minute it logs out', logged('logout 16000001'))
    me.offline = false
    leaveParty(b)
    LOG = {}
    R.tick(1070)
    check('owner back: it logs in again by itself', logged('login 16000001'))
    R.tick(1075)
    check('owner back: and joins', b.party == me.party)
end

world()
do
    local me, b = pair()
    R.add(me, 'Aldric')
    me.offline = true
    b.engaged = true
    R.tick(1000)
    R.tick(1100)
    check('owner gone: not in the middle of a fight', not logged('logout'))
    b.engaged = false
    R.tick(1105)
    check('owner gone: after the fight', logged('logout 16000001'))
end

-----------------------------------
-- release while away, and the roster's question
-----------------------------------
world()
do
    local me, b = pair()
    me.ws[1] = true
    R.add(me, 'Aldric')
    R.dismiss(me, 'Aldric')
    R.tick(1000)
    check('release away: accepted', R.release(me, 'Aldric') == true)
    check('release away: the roster may have it at once', R.isRecruit(16000001) == false and R.ownerOf(16000001) == nil)
    check('release away: not listed', #R.of(5) == 0)
    check('release away: what it borrowed is still on it', b.ws[1] == true)
    restart()
    BOTS[16000001].online = true
    R.tick(2000)
    check('release away: taken back when it is next on', b.ws[1] == nil)
    restart()
    LOG = {}
    R.tick(3000)
    check('release away: then forgotten for good', not logged('logout') and not logged('login'))
end

world()
do
    local me, b = pair()
    R.add(me, 'Aldric')
    BOTS[16000001] = nil -- (a restored database: the character is gone)
    LOG = {}
    R.tick(1000)
    check('gone: nothing is done with it', #LOG == 0)
    me.said = {}
    R.panel(me)
    check('gone: the menu is told', me.said[1] == 'squadpanel:rec|16000001|Aldric|WHM|38|-|0|3')
    check('gone: call says so', R.call(me, 'Aldric') == false and said(me, 'not in this world any more'))
    check('gone: release forgets it', R.release(me, 'Aldric') == true and #R.of(5) == 0)
end

-----------------------------------
-- the state file and the command
-----------------------------------
world()
do
    local f = io.open(STATE, 'w')
    f:write('this is not a state file { [ } os.exit(1)\n[12] = { nothing = 1 },\n')
    f:close()
    restart()
    check('file: a damaged file is no recruits, and nothing is run', R.isRecruit(12) == false and #R.of(5) == 0)
    local me, b = pair()
    R.add(me, 'Aldric')
    local f = io.open(STATE, 'r')
    local text = f:read('*a')
    f:close() -- (an open file cannot be removed on Windows)
    check('file: written as plain rows', text:find("[16000001] = { owner = 5,", 1, true) ~= nil and text:find("name = 'Aldric'", 1, true) ~= nil)
end

world()
do
    local me, b = pair()
    check('command: registered as !recruit', xi.testCommand and xi.testCommand.name == 'recruit' and xi.testCommand.c.cmdprops.permission == 0)
    xi.testCommand.c.onTrigger(me, 'add', 'Aldric', 'panel')
    check('command: add with panel', R.isRecruit(16000001) and said(me, 'squadpanel:recend|1|18'))
    me.said = {}
    xi.testCommand.c.onTrigger(me, nil)
    check('command: no word lists them', said(me, 'Aldric WHM38: with you'))
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'dance')
    check('command: an unknown word shows the usage', said(me, '!recruit add <Name>'))
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'dismiss', 'all')
    check('command: dismiss all', said(me, 'Aldric goes home'))
    xi.coop = { blockGuest = function() return true end }
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'call', 'all')
    check('command: a co-op visitor is refused', #me.said == 0)
end

os.remove(STATE); os.remove(STATE .. '.bak'); os.remove(STATE .. '.tmp')
print(string.format('%d passed, %d failed', passed, failed))
if failed > 0 then
    error('tests failed')
end
