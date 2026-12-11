-----------------------------------
-- Stand-in tests for modules/custom/lua/squad_recruits.lua, stage 2: enlisting a squad mate, its character built from
-- the squad row, the row applied at log in, the levels written back. No game needed.
--   luajit test_squad_recruits_record.lua <path to squad_recruits.lua>
-----------------------------------
local MODULE = (arg and arg[1]) or 'squad_recruits.lua'
local STATE  = (arg and arg[2]) or os.tmpname()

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
local BOTS, ENT, LOG, JOIN_OK, SQUADS, SV, REAL_NAMES, UNLOCKS, GROWTH, NEXT_ID, SQUAD_BROKEN, VENTURE

local function needed(level) return level * 1000 end

local function entity(id, name, job, lvl, cap)
    local e = { id = id, name = name, job = job, lvl = lvl, cap = cap or 75, sub = 0, zone = 100, ws = {}, said = {},
        engaged = false, mog = false, party = nil, jobs = { [job] = lvl }, exp = {}, subOpen = false, skills = {}, spells = {},
        vars = {}, gm = 0, trusts = {}, locals = {}, frozen = false }
    function e:getID() return self.id end
    function e:getName() return self.name end
    function e:getMainJob() return self.job end
    function e:getMainLvl() return self.lvl end
    function e:getSubJob() return self.sub end
    function e:getSubLvl() return self.sub ~= 0 and math.min(self.jobs[self.sub] or 0, math.floor(self.lvl / 2)) or 0 end
    function e:getLevelCap() return self.cap end
    function e:setLevelCap(v) self.cap = v end
    function e:hasLearnedWeaponskill(w) return self.ws[w] == true end
    function e:addLearnedWeaponskill(w) self.ws[w] = true end
    function e:delLearnedWeaponskill(w) self.ws[w] = nil end
    function e:getZoneID() return self.zone end
    function e:getPos() return { x = 10, y = 0, z = 20, rot = 64 } end
    function e:setPos(x, y, z, rot, zone) self.zone = zone end
    function e:isInMogHouse() return self.mog end
    function e:isEngaged() return self.engaged end
    function e:getParty() return self.party and self.party.members or { self } end
    function e:getPartyWithTrusts()
        local out = {}
        for _, mem in ipairs(self:getParty()) do out[#out + 1] = mem end
        for _, tr in ipairs(self.trusts) do out[#out + 1] = tr end
        return out
    end
    function e:getPartyLeader() return self.party and self.party.leader or nil end
    function e:printToPlayer(text) self.said[#self.said + 1] = text end
    function e:getGMLevel() return self.gm end
    function e:getLocalVar(k) return self.locals[k] or 0 end
    function e:setCharVar(k, v) self.vars[k] = v end
    -- jobs and levels, as lua_base_entity.cpp does them
    function e:unlockJob(j)
        if j == 0 then self.subOpen = true; j = 1 end
        if (self.jobs[j] or 0) == 0 then self.jobs[j] = 1 end
    end
    function e:hasJob(j) return (self.jobs[j] or 0) > 0 end
    function e:getJobLevel(j) return self.jobs[j] or 0 end
    function e:changeJob(j)
        self.job = j
        if (self.jobs[j] or 0) > 0 then self.lvl = self.jobs[j] end
        LOG[#LOG + 1] = string.format('changejob %d %d', self.id, j)
    end
    function e:changesJob(j) self.sub = j; LOG[#LOG + 1] = string.format('changesjob %d %d', self.id, j) end
    function e:setLevel(l)
        if self.frozen then return end
        self.lvl = l
        self.jobs[self.job] = l
        self.exp[self.job] = needed(l) - 1
        LOG[#LOG + 1] = string.format('setlevel %d %d %d', self.id, self.job, l)
    end
    function e:delExp(n)
        self.exp[self.job] = (self.exp[self.job] or 0) - n
        self.vars.expLost = n
        if self.exp[self.job] < 0 then LOG[#LOG + 1] = 'DELEVEL ' .. self.id end
    end
    function e:getMaxSkillLevel(level, job, skill)
        if job == 1 and skill <= 3 then return level * 3 end   -- (a Warrior: three weapon skills)
        if job == 3 and skill == 3 then return level * 5 end   -- (a White Mage 40 is better with the third than a Warrior 60)
        if job == 3 and skill == 33 then return level * 2 end  -- (and has healing magic)
        return 0
    end
    function e:setSkillLevel(skill, v) self.skills[skill] = v end
    function e:getCharSkillLevel(skill) return self.skills[skill] or 0 end
    function e:getTreasurePool()
        local items = self.party and self.party.pool
        if not items then return nil end
        return { getItems = function() return items end }
    end
    -- gil, as lua_base_entity.cpp does it (delGil: true only when there is that much)
    e.gil = 0
    function e:getGil() return self.gil end
    function e:addGil(n) self.gil = self.gil + n end
    function e:delGil(n)
        if self.gilLocked or n < 0 or self.gil < n then return false end
        self.gil = self.gil - n
        return true
    end
    function e:hasSpell(id) return self.spells[id] == true end
    function e:addSpell(id) self.spells[id] = true end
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
local function loadModule()
    xi.recruits = { STATE_PATH = STATE }
    dofile(MODULE)
    R = xi.recruits
end

local function world()
    BOTS, ENT, LOG, JOIN_OK, SQUADS, SV, REAL_NAMES, UNLOCKS = {}, {}, {}, true, {}, {}, {}, {}
    GROWTH, NEXT_ID, SQUAD_BROKEN, VENTURE = { calls = {} }, 16000500, false, nil
    package.preload['modules/module_utils'] = function() return true end
    package.loaded['modules/module_utils'] = nil
    package.loaded['modules/custom/lua/bots_growth'] = nil
    package.loaded['modules/custom/lua/bots_party'] = nil
    package.preload['modules/custom/lua/bots_growth'] = function()
        local G = {}
        for _, name in ipairs({ 'headStart', 'catchUp', 'seen' }) do
            G[name] = function(bot) GROWTH.calls[#GROWTH.calls + 1] = name .. ' ' .. bot:getID() end
        end
        GROWTH.module = G
        return G
    end
    package.preload['modules/custom/lua/bots_party'] = function()
        return { learn = function(bot) LOG[#LOG + 1] = 'learn ' .. bot:getID() end }
    end
    Module = { new = function() return { addOverride = function() end } end }
    xi = {
        msg = { channel = { SYSTEM_3 = 6 } },
        job = { NONE = 0, WAR = 1, MNK = 2, WHM = 3, BLM = 4, RDM = 5, THF = 6 },
        wsUnlock = { NONE = 0, ASURAN_FISTS = 1 },
        skill = { HANDBELL = 45 },
        module = { registerCommand = function(name, c) xi.testCommand = { name = name, c = c } end },
        squad = { ventures = { away = function(player, mate) return VENTURE end } },
    }
    GetPlayerByID = function(id)
        local e = ENT[id]
        if e and BOTS[id] and not BOTS[id].online then return nil end
        if e and e.offline then return nil end
        return e
    end
    GetServerVariable = function(k) return SV[k] or 0 end
    SetServerVariable = function(k, v) SV[k] = v end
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
    BotPlace = function(id, zone) LOG[#LOG + 1] = string.format('place %d %d', id, zone); return true end
    BotHeal = function() end
    BotPass = function(id, slot) LOG[#LOG + 1] = string.format('pass %d %d', id, slot); return true end
    BotJobExp = nil -- (an older map server: a character's exp cannot be read)
    -- as bots.cpp: a real character's or an online bot's name is taken; an OFFLINE bot with the name is DELETED
    BotCreate = function(name, race, face, job, nation, zone, x, y, z)
        LOG[#LOG + 1] = 'create ' .. name
        if not (type(name) == 'string' and #name >= 3 and #name <= 15 and name:match('^%u%l+$')) then
            return 0, 'name must be 3-15 letters, starting with a capital'
        end
        if REAL_NAMES[name] then return 0, 'that name is taken' end
        for id, b in pairs(BOTS) do
            if b.name == name then
                if b.online then return 0, 'that name is taken' end
                BOTS[id], ENT[id] = nil, nil
                LOG[#LOG + 1] = 'DELETED ' .. name
            end
        end
        NEXT_ID = NEXT_ID + 1
        BOTS[NEXT_ID] = { name = name, online = false, zone = zone }
        local e = entity(NEXT_ID, name, job, 1)
        e.race, e.face, e.nation = race, face, nation
        return NEXT_ID, 'created'
    end
    GetSquad = function(ownerId)
        if SQUAD_BROKEN then error('database away') end
        return SQUADS[ownerId] or {}
    end
    SetSquadJob = function(mateId, job, level, exp)
        LOG[#LOG + 1] = string.format('setsquadjob %d %d %d %d', mateId, job, level, exp)
        for _, squad in pairs(SQUADS) do
            for _, mate in ipairs(squad) do
                if mate.id == mateId then mate.jobs[job] = { level = level, exp = exp } end
            end
        end
    end
    GetSquadExpNeeded = needed
    GetSquadUnlocks = function(ownerId) return UNLOCKS end
    GetSpell = function(id)
        -- spell 20: White Mage 30; spell 21: White Mage 60; spell 22: Black Mage 10
        local levels = ({ [20] = { [3] = 30 }, [21] = { [3] = 60 }, [22] = { [4] = 10 } })[id]
        if not levels then return nil end
        return { getLevel = function(_, job) return levels[job] or 255 end }
    end
    os.remove(STATE); os.remove(STATE .. '.bak'); os.remove(STATE .. '.tmp')
    loadModule()
end

-- the module again, as after a server restart
local function restart()
    loadModule()
end

-- me (character 5) with one squad mate: Aldric, slot 2, WAR 60 / WHM 40 (sub WHM), a Mithra
local function squadOfOne(name)
    local me = entity(5, 'Hurami', 1, 75, 75)
    local mate = { id = 31, slot = 2, name = name or 'Aldric', race = 7, face = 4, nation = 2, mjob = 1, sjob = 3, template = 0,
        jobs = { [1] = { level = 60, exp = 12345 }, [3] = { level = 40, exp = 77 } }, equip = {} }
    SQUADS[5] = { mate }
    return me, mate
end

-- enlisted, logged in, built and in the party: its character
local function enlisted(me, mate)
    SV['[Recruit]Enlistment'] = 1
    assert(R.enlist(me, tostring(mate.slot)) == true, 'enlist failed')
    R.tick(1000) -- logs in
    R.tick(1003) -- joins
    R.tick(1008) -- the build, once its log in has settled
    local id = NEXT_ID
    return ENT[id], id
end

-----------------------------------
-- the switch
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    check('gate: off by default', R.enlistmentOn() == false)
    check('gate: enlist is refused while it is off', R.enlist(me, '2') == false and said(me, 'switched off in this world'))
    check('gate: nothing was made', not logged('create'))
    xi.testCommand.c.onTrigger(me, 'enlistment', 'on')
    check('gate: only a GM switches it on', R.enlistmentOn() == false and said(me, 'Only a GM'))
    me.gm = 1
    xi.testCommand.c.onTrigger(me, 'enlistment', 'on')
    check('gate: a GM switches it on', R.enlistmentOn() == true)
    me.gm = 0
    check('gate: then anyone of this world may enlist', R.enlist(me, '2') == true)
    me.gm = 1
    xi.testCommand.c.onTrigger(me, 'enlistment', 'off')
    check('gate: and off again', R.enlistmentOn() == false)
end

-----------------------------------
-- enlisting: the character is made from the row and built
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    UNLOCKS = { [60020] = true, [60021] = true, [60022] = true, [16500] = true }
    SV['[Recruit]Enlistment'] = 1
    check('enlist: accepted', R.enlist(me, '2') == true and said(me, 'Aldric is enlisted'))
    local id = NEXT_ID
    local b = ENT[id]
    check('enlist: a character with the mate\'s name, race, face and nation', b ~= nil and b.name == 'Aldric' and b.race == 7 and b.face == 4 and b.nation == 2)
    check('enlist: it is a recruit of mine, tied to the mate', R.isRecruit(id) and R.ownerOf(id) == 5 and R.mateOf(id) == 31)
    check('enlist: the roster would not have logged it in', BOTS[id].online == false)
    R.tick(1000)
    check('enlist: it logs in beside me', logged('place ' .. id .. ' 100') and logged('login ' .. id))
    R.tick(1003)
    check('build: not in the first seconds of its log in', b.lvl == 1 and b.party == me.party)
    R.tick(1008)
    check('build: its main job and level', b.job == 1 and b.lvl == 60)
    check('build: its other job', b.jobs[3] == 40)
    check('build: its support job (and the support job is open)', b.sub == 3 and b.subOpen == true)
    check('build: the exp of each job is the row\'s', b.exp[1] == 12345 and b.exp[3] == 77, tostring(b.exp[1]) .. ' ' .. tostring(b.exp[3]))
    check('build: no level was lost on the way', not logged('DELEVEL'))
    check('build: the exp taken off is not kept as "lost"', b.vars.expLost == 0)
    check('build: skills at the best cap of its jobs', b.skills[1] == 60 * 3 * 10 and b.skills[3] == 40 * 5 * 10 and b.skills[33] == 40 * 2 * 10)
    check('build: no skill its jobs do not have', b.skills[10] == nil)
    check('build: the spells a bot of its jobs knows', logged('learn ' .. id))
    check('build: a scroll the squad learned, at its level', b.spells[20] == true)
    check('build: not a scroll above its level, nor another job\'s', b.spells[21] == nil and b.spells[22] == nil)
    check('build: the owner is told', said(me, 'Aldric is ready: WAR60'))
    check('build: then it joins the party', b.party == me.party and said(me, 'joined your party'))
    check('build: the row was not written', not logged('setsquadjob'))
    check('build: no bot life of its own', #GROWTH.calls == 0)
    -- (2026-12-11) the mate's row for squad_recruit_kit.lua (its automaton): set below mateRow, so not nil
    check('kit: the mate\'s row is there for the automaton', type(R.mateRow) == 'function' and (R.mateRow(5, 31) or {}).id == 31)
    restart()
    check('restart: still enlisted and built', R.mateOf(id) == 31 and R.isRecruit(id))
    LOG = {}
    R.tick(2000)
    R.tick(2070)
    check('restart: a built character is not built again', not logged('setlevel') and not logged('changejob'))
    local f = io.open(STATE, 'r')
    local text = f:read('*a')
    f:close() -- (an open file cannot be removed on Windows: the next world() would find this state again)
    check('file: the mate, built and what its rows were', text:find('mate = 31, built = 1, off = 0', 1, true) ~= nil and
        text:find("snap = '1:60:12345;3:40:77'", 1, true) ~= nil)
end

-- the bots' own growth is still there for everyone else
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    local free = entity(16000001, 'Humef', 1, 10)
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    GROWTH.module.headStart(b)
    GROWTH.module.catchUp(b)
    GROWTH.module.seen(b)
    check('growth: head start, catch up and "seen" skip a recruit', #GROWTH.calls == 0)
    GROWTH.module.catchUp(free)
    check('growth: an ordinary bot still catches up', GROWTH.calls[1] == 'catchUp 16000001')
end

-----------------------------------
-- names
-----------------------------------
world()
do
    -- an offline bot player has the name: BotCreate would delete it. The name is never tried.
    local me, mate = squadOfOne()
    BOTS[16000002] = { name = 'Aldric', online = false, zone = 230 }
    entity(16000002, 'Aldric', 1, 20)
    SV['[Recruit]Enlistment'] = 1
    check('name: enlisted under another name', R.enlist(me, '2') == true and ENT[NEXT_ID].name == 'Aldrica')
    check('name: the bot player that has the name is NOT deleted', BOTS[16000002] ~= nil and not logged('DELETED'))
    check('name: BotCreate was never asked for the taken name', not logged('create Aldric\n') and LOG[1] == 'create Aldrica')
    check('name: the owner is told', said(me, 'as Aldrica: the name Aldric is taken'))
end

world()
do
    -- a real character has it, and a bot has the "a" form: "o"
    local me, mate = squadOfOne()
    REAL_NAMES.Aldric = true
    BOTS[16000002] = { name = 'aldrica', online = true, zone = 230 }
    SV['[Recruit]Enlistment'] = 1
    check('name: a, then o', R.enlist(me, '2') == true and ENT[NEXT_ID].name == 'Aldrico')
end

world()
do
    local me, mate = squadOfOne('Abcdefghijklmno') -- 15 letters
    REAL_NAMES.Abcdefghijklmno = true
    SV['[Recruit]Enlistment'] = 1
    check('name: 15 letters, the last one is replaced', R.enlist(me, '2') == true and ENT[NEXT_ID].name == 'Abcdefghijklmna')
end

world()
do
    local me, mate = squadOfOne('X1')
    SV['[Recruit]Enlistment'] = 1
    check('name: one the game refuses is not enlisted', R.enlist(me, '2') == false and said(me, 'could not be enlisted: name must be'))
    check('name: and nothing is kept of it', #R.of(5) == 0)
end

world()
do
    local me, mate = squadOfOne()
    REAL_NAMES.Aldric = true
    for _, l in ipairs({ 'a', 'o', 'e', 'i', 'u' }) do REAL_NAMES['Aldric' .. l] = true end
    SV['[Recruit]Enlistment'] = 1
    check('name: every form taken says so', R.enlist(me, '2') == false and said(me, 'that name is taken'))
end

-----------------------------------
-- when it may not be enlisted
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    SV['[Recruit]Enlistment'] = 1
    check('refused: no such mate', R.enlist(me, '7') == false and said(me, 'Usage: !recruit enlist'))
    me.trusts = { { getID = function() return 900 end, getLocalVar = function(_, k) return k == 'SQUAD_ID' and 31 or 0 end } }
    check('refused: while it is out as a squad mate', R.enlist(me, '2') == false and said(me, 'Dismiss Aldric first'))
    me.trusts = {}
    VENTURE = 'Aldric is away on a venture.'
    check('refused: while it is on a venture', R.enlist(me, 'aldric') == false and said(me, 'away on a venture'))
    VENTURE = nil
    me.mog = true
    check('refused: inside a Mog House', R.enlist(me, '2') == false and said(me, 'Mog House'))
    me.mog = false
    check('refused: nothing was made so far', not logged('create'))
    check('by name works too', R.enlist(me, 'ALDRIC') == true)
    check('refused: twice', R.enlist(me, '2') == false and said(me, 'enlisted already'))
end

-----------------------------------
-- the squad's Call
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local other = { id = 32, slot = 3, name = 'Other', race = 1, face = 0, nation = 0, mjob = 1, sjob = 0, jobs = { [1] = { level = 5, exp = 0 } } }
    SQUADS[5][2] = other
    check('callMate: a mate that is not enlisted is called as before', R.callMate(me, mate) == false)
    local b, id = enlisted(me, mate)
    R.dismiss(me, 'Aldric')
    R.tick(1100); R.tick(1105)
    check('dismissed: off', BOTS[id].online == false)
    me.said = {}
    check('callMate: an enlisted mate comes as its recruit', R.callMate(me, mate) == true and said(me, 'Aldric is on the way'))
    check('callMate: the other mate still as before', R.callMate(me, other) == false)
    R.tick(1200); R.tick(1203)
    check('callMate: it arrives', b.party == me.party)
end

-----------------------------------
-- (Squadmates V2 step 3, design 5.1) the row is the one home of its levels: nothing is read back from the character.
-- Its exp is paid into the row (modules/custom/v2/body.lua) and a fall is charged to it (the server's test_v2_body.lua);
-- a level the character shows that the row does not have is put back to the row's.
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    LOG = {}
    b.jobs[1], b.lvl = 61, 61
    R.tick(1100)
    check('record: a level only the character shows is not written to the row', not logged('setsquadjob') and mate.jobs[1].level == 60)
    check('record: the character is put back to the row\'s level', b.jobs[1] == 60 and b.lvl == 60, b.jobs[1])
    LOG = {}
    b.jobs[1], b.lvl = 59, 59
    R.tick(1200)
    check('record: a level it lost is not written either (a fall is charged to the row when it is noticed)', not logged('setsquadjob') and mate.jobs[1].level == 60)
    b.jobs[1], b.lvl, b.jobs[3] = 63, 63, 41
    LOG = {}
    R.dismiss(me, 'Aldric')
    check('record: nothing is written when it is dismissed', not logged('setsquadjob'))
end

world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    b.jobs[1], b.lvl = 62, 62
    me.offline = true
    LOG = {}
    R.tick(1100)
    R.tick(1170)
    check('record: nothing is written before it logs out after its owner (the row has it all)', not logged('setsquadjob') and logged('logout ' .. id))
end

world()
do
    -- a character that could not be built never writes its row
    local me, mate = squadOfOne()
    SV['[Recruit]Enlistment'] = 1
    R.enlist(me, '2')
    local id = NEXT_ID
    local b = ENT[id]
    b.frozen = true -- (setLevel does nothing)
    R.tick(1000); R.tick(1003); R.tick(1008)
    check('failed build: said so, the row untouched', said(me, 'could not be made ready') and mate.jobs[1].level == 60)
    b.jobs[1] = 70
    mate.sjob = 0 -- (the row's jobs change meanwhile)
    LOG = {}
    me.said = {}
    R.tick(1100); R.tick(1200)
    check('failed build: nothing is ever written from it', not logged('setsquadjob'))
    check('failed build: not tried again every minute', not logged('changejob') and not logged('changesjob') and not said(me, 'could not be made ready'))
    mate.sjob = 3
    R.dismiss(me, 'Aldric')
    R.tick(1300); R.tick(1305)
    b.frozen = false
    b.jobs[1] = 1
    R.call(me, 'Aldric')
    me.said = {}
    R.tick(1400); R.tick(1403); R.tick(1408)
    check('failed build: tried again at its next log in', b.lvl == 60 and said(me, 'Aldric is ready'))
end

-----------------------------------
-- the row at its log in
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    R.dismiss(me, 'Aldric')
    R.tick(1100); R.tick(1105)
    -- while it is away: a venture raised its White Mage, the launcher made it a White Mage / Warrior
    mate.jobs[3] = { level = 45, exp = 500 }
    mate.mjob, mate.sjob = 3, 1
    R.call(me, 'Aldric')
    LOG = {}
    R.tick(1200); R.tick(1203); R.tick(1208)
    check('log in: a job the row raised is raised, with the row\'s exp', b.jobs[3] == 45 and b.exp[3] == 500)
    check('log in: the row\'s main and support job', b.job == 3 and b.sub == 1 and b.lvl == 45)
    check('log in: a job that did not change is left alone', not logged('setlevel ' .. id .. ' 1 '))
    -- and the other way: the character is above its row. Once, when it first meets a server with one home (a level
    -- gained on an older server, before the minute's record caught up), the row takes it ([V2]Home); after that the
    -- character is put back to the row's level
    R.dismiss(me, 'Aldric')
    R.tick(1300); R.tick(1305)
    b.jobs[1] = 64
    b.getCharVar = function(self, k) return self.vars[k] or 0 end
    b.vars['[V2]Home'] = 0
    R.call(me, 'Aldric')
    LOG = {}
    R.tick(1400); R.tick(1403); R.tick(1408)
    check('log in: the first time, a character above its row is not lowered', b.jobs[1] == 64)
    check('log in: ... and the row takes its level, once', logged('setsquadjob 31 1 64 0') and b.vars['[V2]Home'] == 1)
    R.dismiss(me, 'Aldric')
    R.tick(1500); R.tick(1505)
    b.jobs[1] = 66
    R.call(me, 'Aldric')
    LOG = {}
    R.tick(1600); R.tick(1603); R.tick(1608)
    check('log in: after that the row is its home: put back to it', b.jobs[1] == 64 and not logged('setsquadjob'), b.jobs[1])
end

world()
do
    -- its job is changed in the squad while it is out: at the next look, but not in a fight
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    mate.mjob, mate.sjob = 3, 0
    b.engaged = true
    R.tick(1100)
    check('job change while out: not in the middle of a fight', b.job == 1)
    b.engaged = false
    R.tick(1200)
    check('job change while out: after it', b.job == 3 and b.sub == 0 and b.lvl == 40)
end

-----------------------------------
-- release: a squad mate again
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    me.ws[1] = true
    local b, id = enlisted(me, mate)
    R.tick(1100)
    check('borrowed: its owner\'s weapon skill', b.ws[1] == true)
    b.jobs[1], b.lvl = 62, 62
    LOG = {}
    check('release: accepted', R.release(me, 'Aldric') == true and said(me, 'is a squad mate again'))
    check('release: the row keeps its own levels (nothing is read back from the character)', mate.jobs[1].level == 60)
    check('release: what it borrowed went back', b.ws[1] == nil)
    check('release: not in my recruits any more', #R.of(5) == 0 and R.mateOf(id) == nil)
    check('release: the squad calls the mate as before', R.callMate(me, mate) == false)
    check('release: its character is kept from the roster', R.isRecruit(id) == true)
    R.tick(1200); R.tick(1205)
    check('release: its character logs out', BOTS[id].online == false)
    LOG = {}
    R.tick(1300); R.tick(1400)
    check('release: and stays off', #LOG == 0)
    restart()
    check('release: kept over a restart', R.isRecruit(id) == true and #R.of(5) == 0)
    -- enlisted again: the same character, built again from the row as it is now
    mate.jobs[1] = { level = 65, exp = 10 }
    LOG = {}
    check('again: accepted', R.enlist(me, '2') == true and said(me, 'enlisted again'))
    check('again: no second character', not logged('create') and NEXT_ID == id)
    R.tick(1500); R.tick(1503); R.tick(1508)
    check('again: built from the row as it is now', b.jobs[1] == 65 and b.exp[1] == 10 and b.party == me.party)
end

world()
do
    -- (2026-12-11) released while it is away: it logs in once by itself, gives back its issued gear and what it
    -- borrowed, and logs out
    local me, mate = squadOfOne()
    me.ws[1] = true
    local b, id = enlisted(me, mate)
    R.tick(1100)
    check('away release: (it borrowed a weapon skill)', b.ws[1] == true)
    local stripped, left = {}, {}
    R.kit = { strip = function(bot) stripped[#stripped + 1] = bot:getID(); return 1 end,
        leave = function(i, bot) left[#left + 1] = tostring(bot ~= nil) end }
    R.dismiss(me, 'Aldric')
    R.tick(1200); R.tick(1205)
    check('away release: (it is away)', BOTS[id].online == false)
    LOG = {}
    check('away release: accepted', R.release(me, 'Aldric') == true and left[1] == 'false')
    check('away release: not logged in at once', not logged('login'))
    restart() -- (the flag is kept over a restart)
    R.kit = { strip = function(bot) stripped[#stripped + 1] = bot:getID(); return 1 end }
    R.tick(1300)
    check('away release: it logs in for it', logged('login ' .. id) and BOTS[id].online == true)
    R.tick(1302)
    check('away release: not before its log in has settled', #stripped == 0 and b.ws[1] == true)
    R.tick(1306)
    check('away release: its issued gear and borrowed weapon skill go back', stripped[1] == id and b.ws[1] == nil)
    check('away release: then it logs out', logged('logout ' .. id) and BOTS[id].online == false)
    LOG = {}
    R.tick(1400); R.tick(1500)
    restart()
    R.tick(1600); R.tick(1700)
    check('away release: once only', #LOG == 0 and #stripped == 1)
    check('away release: still kept for the next enlistment', R.isRecruit(id) == true and #R.of(5) == 0)
end

world()
do
    -- released while it is in the world: as before, no extra log in
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    R.release(me, 'Aldric')
    R.tick(1200); R.tick(1205)
    LOG = {}
    R.tick(1300); R.tick(1400)
    check('present release: no log in afterwards', #LOG == 0)
end

-----------------------------------
-- its squad mate is deleted, or the squad cannot be read
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    SQUAD_BROKEN = true
    R.tick(1100)
    check('squad not readable: nothing is concluded', R.mateOf(id) == 31)
    SQUAD_BROKEN = false
    SQUADS[5] = {}
    me.said = {}
    R.tick(1200)
    check('mate deleted: it stays a recruit, without a record', R.mateOf(id) == nil and R.isRecruit(id) and #R.of(5) == 1)
    check('mate deleted: the owner is told once', said(me, 'has no squad mate any more'))
    me.said = {}
    R.tick(1300)
    check('mate deleted: not told again', #me.said == 0)
end

-----------------------------------
-- stage 3: a recruit takes no loot
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    me.party.pool = { { id = 4096, slotId = 0 }, { id = 0, slotId = 1 }, { id = 17440, slotId = 3 } }
    LOG = {}
    R.tick(1100)
    check('loot: it passes on every item in the pool', logged('pass ' .. id .. ' 0') and logged('pass ' .. id .. ' 3'))
    check('loot: an empty slot is left alone', not logged('pass ' .. id .. ' 1'))
    BotPass = nil
    R.tick(1200)
    check('loot: a map server without BotPass is no problem', b.party == me.party)
end

world()
do
    -- a recruited bot player (stage 1) passes too
    local me = entity(5, 'Hurami', 1, 40, 55)
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local b = entity(16000001, 'Humef', 3, 38, 40)
    joinParty(b, me)
    R.add(me, 'Humef')
    me.party.pool = { { id = 4096, slotId = 2 } }
    LOG = {}
    R.tick(1100)
    check('loot: a recruited bot player passes too', logged('pass 16000001 2'))
    R.release(me, 'Humef')
    LOG = {}
    R.tick(1200)
    check('loot: a released one is not passed for any more', not logged('pass'))
end

-----------------------------------
-- stage 3: the max skills setting
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    -- (Squadmates V2 step 5) max skills is the perk maxSkills: on with the preset "Squadmate comforts" (the default
    -- without a launcher config); a GM sets it apart from the preset (!recruit maxskills = !recruit perk maxSkills)
    check('max skills: on with the default preset (Squadmate comforts)', R.maxSkillsOn() == true)
    xi.testCommand.c.onTrigger(me, 'maxskills', 'off')
    check('max skills: only a GM switches it', R.maxSkillsOn() == true and said(me, 'Only a GM'))
    me.gm = 1
    xi.testCommand.c.onTrigger(me, 'maxskills', 'off')
    check('max skills: a GM switches it off', R.maxSkillsOn() == false)
    b.skills[1] = 100
    b.skills[2] = 99999
    b.skills[33] = 0
    R.tick(1100)
    check('max skills off: a skill stays where it is', b.skills[1] == 100)
    xi.testCommand.c.onTrigger(me, 'maxskills', 'on')
    check('max skills: a GM switches it on', R.maxSkillsOn() == true)
    R.tick(1200)
    check('max skills on: raised to the cap of its main and support job', b.skills[1] == 60 * 3 * 10 and b.skills[33] == 30 * 2 * 10,
        tostring(b.skills[1]) .. ' ' .. tostring(b.skills[33]))
    check('max skills on: never lowered', b.skills[2] == 99999)
    xi.testCommand.c.onTrigger(me, 'maxskills', 'off')
    b.skills[1] = 100
    R.tick(1300)
    check('max skills off again: nothing is raised', b.skills[1] == 100 and R.maxSkillsOn() == false)
end

-----------------------------------
-- stage 3: exp inside a level, on a map server that can read it (BotJobExp, the rebuild batch)
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    BotJobExp = function(id, job) return ENT[id] and (ENT[id].exp[job] or 0) or -1 end
    local b, id = enlisted(me, mate)
    check('exp: built with the row\'s exp', b.exp[1] == 12345)
    -- (Squadmates V2 step 3) the exp inside a level is the row's alone: the character's exp bar is not read back
    b.exp[1] = 20000
    LOG = {}
    R.tick(1100)
    check('exp: the character\'s exp is not written to the row', not logged('setsquadjob') and mate.jobs[1].exp == 12345)
    b.exp[1] = 15000
    LOG = {}
    R.tick(1200)
    check('exp: nor a loss on the character (a fall is charged when it is noticed)', not logged('setsquadjob') and mate.jobs[1].exp == 12345)
    mate.jobs[1] = { level = 61, exp = 250 } -- (a kill paid into the row: modules/custom/v2/body.lua)
    LOG = {}
    R.tick(1300)
    check('exp: a new level in the row is put on the character', b.jobs[1] == 61 and not logged('setsquadjob'), b.jobs[1])
    -- away; a venture adds exp to its row inside the level
    R.dismiss(me, 'Aldric')
    R.tick(1400); R.tick(1405)
    mate.jobs[1].exp = 9000
    R.call(me, 'Aldric')
    R.tick(1500); R.tick(1503); R.tick(1508)
    check('exp: a row ahead inside the level is not put on the character (its exp bar is not used)', b.jobs[1] == 61 and mate.jobs[1].exp == 9000, tostring(b.exp[1]))
    LOG = {}
    R.tick(1600)
    check('exp: and nothing is written back for it', not logged('setsquadjob'))
end

-----------------------------------
-- (Squadmates V2 step 3) a level the character lost is not a level the row lost: with the "keep its level" perk a
-- fall costs exp, never a level (the fall itself is charged to the row: the server's test_v2_body.lua)
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    BotJobExp = function(id, job) return ENT[id] and (ENT[id].exp[job] or 0) or -1 end
    local b, id = enlisted(me, mate)
    R.tick(1100)
    b.jobs[1], b.lvl, b.exp[1] = 59, 59, 58000 -- (the game took a level)
    LOG = {}
    R.tick(1200)
    check('lost level: not written to the row', not logged('setsquadjob') and mate.jobs[1].level == 60)
    R.dismiss(me, 'Aldric')
    R.tick(1300); R.tick(1305)
    R.call(me, 'Aldric')
    LOG = {}
    R.tick(1400); R.tick(1403); R.tick(1408)
    check('lost level: the character is the row\'s level again', b.jobs[1] == 60 and b.lvl == 60)
    check('lost level: the other job is untouched', mate.jobs[3].level == 40 and b.jobs[3] == 40)
end

world()
do
    -- a death, then a job change on the mate's card within the minute: the loss is written before the jobs are put on
    local me, mate = squadOfOne()
    BotJobExp = function(id, job) return ENT[id] and (ENT[id].exp[job] or 0) or -1 end
    local b, id = enlisted(me, mate)
    R.tick(1100)
    b.jobs[1], b.lvl, b.exp[1] = 59, 59, 100
    mate.mjob, mate.sjob = 3, 1
    R.tick(1200)
    check('lost level + job change: the row keeps its level, the new job is put on', mate.jobs[1].level == 60 and b.job == 3)
end

world()
do
    -- the row is ahead for another reason while it is out (the launcher): never written down
    local me, mate = squadOfOne()
    BotJobExp = function(id, job) return ENT[id] and (ENT[id].exp[job] or 0) or -1 end
    local b, id = enlisted(me, mate)
    R.tick(1100)
    mate.jobs[1] = { level = 62, exp = 0 }
    LOG = {}
    R.tick(1200)
    check('row ahead: not written down', not logged('setsquadjob') and mate.jobs[1].level == 62)
end

world()
do
    -- no BotJobExp (an older map server): a loss cannot be told apart, nothing is written down
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    R.tick(1100)
    b.jobs[1], b.lvl = 59, 59
    LOG = {}
    R.tick(1200)
    check('lost level without BotJobExp: not written', not logged('setsquadjob') and mate.jobs[1].level == 60)
end

-----------------------------------
-- (2026-12-11) level 3: gil its owner gave it for its supplies (squad_recruit_kit.lua K.allowance) is not handed back
-----------------------------------
world()
do
    local me = entity(5, 'Hurami', 1, 40, 55)
    me.gil = 1000
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local b = entity(16000001, 'Humef', 3, 38, 40)
    b.gil = 300
    joinParty(b, me)
    R.add(me, 'Humef')
    local give = 0
    R.kit = { allowance = function(bot, owner)
        if give > 0 and owner:delGil(give) then bot:addGil(give); local g = give; give = 0; return g end
        return 0
    end }
    R.tick(1100)
    give = 400
    R.tick(1200)
    check('allowance: the owner paid', me.gil == 600 and b.gil == 700)
    R.tick(1300)
    check('allowance: not handed back as earnings', me.gil == 600 and b.gil == 700)
    b.gil = b.gil + 50
    R.tick(1400)
    check('allowance: what it earns after that still goes to the owner', me.gil == 650 and b.gil == 700)
    R.kit = nil
end

-----------------------------------
-- (2026-12-11) the state file: written whole (.tmp, then put in place), the one before kept as .bak
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    check('save: no .tmp is left', io.open(STATE .. '.tmp', 'r') == nil)
    local f = io.open(STATE .. '.bak', 'r')
    check('save: the file before is kept as .bak', f ~= nil)
    if f then f:close() end
    -- stopped between its two renames: the file is missing, its .bak is read
    os.remove(STATE)
    restart()
    check('save: a missing file is read from its .bak', R.isRecruit(id) == true)
end

-----------------------------------
-- (2026-12-11) a strip log in that keeps failing: tried less often, not logged at every try
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    R.dismiss(me, 'Aldric')
    R.tick(1200); R.tick(1205)
    R.kit = { strip = function() return 1 end }
    R.release(me, 'Aldric')
    local tries, keepLogin = 0, BotLogin
    BotLogin = function(i) tries = tries + 1; return false, 'no room' end
    local t = 1300
    for _ = 1, 12 do
        R.tick(t)
        t = t + R.LOGIN_EVERY
    end

    check('strip retries: tried at the normal pace first', tries == R.STRIP_TRIES, tries)
    for _ = 1, 40 do
        R.tick(t)
        t = t + R.LOGIN_EVERY
    end

    check('strip retries: then only every few minutes', tries == R.STRIP_TRIES + 1, tries)
    BotLogin = keepLogin
    R.kit = nil
end

-----------------------------------
-- (2026-12-11) a character set aside (another squad mate in its place) gives back what it was issued
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    local stripped = 0
    R.kit = { strip = function() stripped = stripped + 1; return 1 end }
    -- now number 31 is another mate (a squad put back slot by slot)
    SQUADS[5][1] = { id = 31, slot = 2, name = 'Borin', race = 3, face = 1, nation = 0, mjob = 4, sjob = 0, template = 0,
        jobs = { [4] = { level = 20, exp = 0 } }, equip = {} }
    R.tick(1300)
    local sf = io.open(STATE, 'r'); local text = sf and sf:read('*a') or ''; if sf then sf:close() end
    local line = text:match('%[' .. id .. '%][^\n]*') or ''
    check('set aside: marked to give back its kit', line:find('strip = 1', 1, true) ~= nil, line)
    R.tick(1305); R.tick(1310); R.tick(1315); R.tick(1320)
    check('set aside: it gave it back and logged out', stripped == 1 and BOTS[id].online == false)
    R.kit = nil
end

-----------------------------------
-- (2026-12-11) a recruit that fell waits as a squad mate that fell (squad.lua xi.squad.fallenWait, stood in here)
-----------------------------------
local function fallable(...)
    for _, ent in ipairs({ ... }) do
        ent.dead, ent.pos = false, { x = 10, y = 0, z = 20, rot = 64 }
        function ent:isDead() return self.dead end
        function ent:getPos() return self.pos end
        function ent:getCharVar(k) return self.vars[k] or 0 end
    end
end

world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    fallable(me, b)
    local over = false
    xi.squad.fallenWait = function(player, m)
        if (player.vars['SQUAD_FELL_' .. m.id] or 0) > 0 and not over then
            return m.name .. ' fell and must wait'
        end
    end

    b.dead = true
    R.tick(1100)
    check('fall: noted on its owner, as a squad mate\'s', (me.vars.SQUAD_FELL_31 or 0) > 0)
    b.dead = false -- (a Raise where it fell)
    R.tick(1200)
    check('fall: a Raise ends the wait', me.vars.SQUAD_FELL_31 == 0)

    b.dead = true
    R.tick(1300)
    b.dead, b.zone, b.pos = false, 230, { x = -50, y = 0, z = 300, rot = 0 } -- (its Home Point)
    R.tick(1400)
    check('fall: at its Home Point the wait stands', (me.vars.SQUAD_FELL_31 or 0) > 0)
    check('fall: in the party, it waits there (the bots\' own way back held)', b.zone == 230 and (b.vars['[Bot]BackAt'] or 0) > 1400)
    leaveParty(b)
    R.tick(1500); R.tick(1510)
    check('fall: out of the party, it is not brought back while it waits', b.zone == 230 and b.party == nil)
    over = true
    R.tick(1600); R.tick(1610)
    check('fall: once the wait is over it comes back', b.zone == 100 and (b.vars['[Bot]BackAt'] or 0) <= 1600, tostring(b.zone) .. ' ' .. tostring(b.vars['[Bot]BackAt']))
end

world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    fallable(me, b)
    xi.squad.fallenWait = function(player, m)
        if (player.vars['SQUAD_FELL_' .. m.id] or 0) > 0 then
            return m.name .. ' fell and must wait'
        end
    end

    b.dead = true
    R.tick(1100)
    R.dismiss(me, 'Aldric')
    R.tick(1200); R.tick(1205)
    check('fall: (dismissed while down)', BOTS[id].online == false)
    me.said = {}
    LOG = {}
    R.call(me, 'Aldric')
    R.tick(1300); R.tick(1320)
    check('fall: !recruit call is refused while it waits', said(me, 'fell and must wait') and not logged('login'))
    me.said = {}
    R.callMate(me, mate)
    R.tick(1400)
    check('fall: and so is the squad\'s call', said(me, 'fell and must wait') and not logged('login'))
    me.vars.SQUAD_FELL_31 = 0
    R.call(me, 'Aldric')
    R.tick(1500)
    check('fall: called once the wait is over', logged('login ' .. id))
    xi.squad.fallenWait = nil
end

-----------------------------------
-- mob gil: what a recruit gains in its owner's party is handed to the owner (2026-12-10)
-----------------------------------
world()
do
    -- a recruited bot player with gil of its own
    local me = entity(5, 'Hurami', 1, 40, 55)
    me.gil = 1000
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local b = entity(16000001, 'Humef', 3, 38, 40)
    b.gil = 300
    joinParty(b, me)
    R.add(me, 'Humef')
    R.tick(1100)
    check('gil: what it had before stays its own', b.gil == 300 and me.gil == 1000)
    b.gil = b.gil + 120 -- (its share of a monster's gil)
    R.tick(1200)
    check('gil: its share goes to its owner', me.gil == 1120, me.gil)
    check('gil: and is taken from the recruit', b.gil == 300, b.gil)
    R.tick(1300)
    check('gil: handed once only', me.gil == 1120 and b.gil == 300)
    b.gil = 250 -- (it spent some)
    R.tick(1400)
    check('gil: gil it spent is not asked of anyone', me.gil == 1120 and b.gil == 250)
    b.gil = 260
    R.tick(1500)
    check('gil: counted from what it has left', me.gil == 1130 and b.gil == 250, me.gil)
    -- a full purse
    me.gil = 999999990
    b.gil = b.gil + 50
    R.tick(1600)
    check('gil: a full purse: nothing moves', me.gil == 999999990 and b.gil == 300)
    me.gil = 0
    R.tick(1700)
    check('gil: and it comes once there is room', me.gil == 50 and b.gil == 250)
    -- the game refuses to take it
    b.gilLocked = true
    b.gil = b.gil + 40
    R.tick(1800)
    check('gil: none is made when it cannot be taken', me.gil == 50 and b.gil == 290)
    b.gilLocked = false
    R.tick(1900)
    check('gil: taken at the next pass', me.gil == 90 and b.gil == 250)
    -- a map server whose characters cannot be asked
    local keep = b.getGil
    b.getGil = nil
    R.tick(2000)
    check('gil: a character that cannot be asked is no problem', b.party == me.party and me.gil == 90)
    b.getGil = keep
    -- out of the party for a while (the leader removed it): what it gains there is its own
    leaveParty(b)
    b.gil = b.gil + 1000
    R.tick(2010)
    R.tick(2020)
    check('gil: back in the party after it was removed', b.party == me.party)
    check('gil: gil gained outside the party is not handed over', me.gil == 90 and b.gil == 1250, me.gil)
    b.gil = b.gil + 5
    R.tick(2030)
    check('gil: its share after that is', me.gil == 95 and b.gil == 1250)
    b.gil = 250
    R.tick(2040)
    -- released: its gil is its own again
    R.release(me, 'Humef')
    b.gil = b.gil + 500
    R.tick(2100)
    check('gil: a released one keeps what it gains', me.gil == 95 and b.gil == 750)
end

world()
do
    -- an enlisted mate: gil gained while it is away is not handed over at its return
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    b.gil = b.gil + 75
    R.tick(1100)
    check('gil: an enlisted mate hands its share too', me.gil == 75 and b.gil == 0, me.gil)
    R.dismiss(me, 'Aldric')
    R.tick(1200); R.tick(1205)
    b.gil = 4000 -- (whatever happened to it while it was away)
    R.call(me, 'Aldric')
    R.tick(1300); R.tick(1303); R.tick(1308); R.tick(1400)
    check('gil: back in the party', b.party == me.party)
    check('gil: what it has when it comes back is not handed over', me.gil == 75 and b.gil == 4000, me.gil)
    b.gil = b.gil + 10
    R.tick(1500)
    check('gil: only what it gains from then on', me.gil == 85 and b.gil == 4000)
    -- another real player in the party gets nothing of it
    local friend = entity(6, 'Dan', 1, 75, 75)
    joinParty(friend, me)
    b.gil = b.gil + 30
    R.tick(1600)
    check('gil: it goes to the owner, not to another player in the party', me.gil == 115 and friend.gil == 0)
end

-----------------------------------
-- merits (squad_recruit_merits.lua): when it is asked, and the commands that go to it
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    SV['[Recruit]Enlistment'] = 1
    local calls, cmds, forgot = {}, {}, {}
    R.merits = {
        pass = function(id, bot, owner, e, t, together)
            calls[#calls + 1] = string.format('%d %d %s %d %s', id, owner:getID(), e.name, bot:getMainLvl(), tostring(together))
        end,
        command = function(player, action, words) cmds[#cmds + 1] = action .. ':' .. table.concat(words, ',') end,
        forget = function(id) forgot[#forgot + 1] = id end,
    }
    assert(R.enlist(me, '2') == true)
    local id = NEXT_ID
    R.tick(1000); R.tick(1003)
    check('merits: an enlisted mate is not asked before its row is on it', #calls == 0, calls[1])
    R.tick(1008)
    check('merits: asked once it is built, with whether it is in the party', calls[1] == id .. ' 5 Aldric 60 true', calls[1])
    local n = #calls
    R.tick(1100)
    check('merits: asked at every pass', #calls == n + 1)
    leaveParty(ENT[id])
    JOIN_OK = false
    R.tick(1200)
    check('merits: also while it is not in the party yet', calls[#calls] == id .. ' 5 Aldric 60 false', calls[#calls])
    JOIN_OK = true
    R.merits.pass = function() error('boom') end
    R.tick(1300)
    check('merits: a problem there does not stop the recruit', ENT[id].party == me.party)
    R.merits.pass = function() end
    xi.testCommand.c.onTrigger(me, 'merits', 'Aldric', 'job1', 'panel')
    xi.testCommand.c.onTrigger(me, 'merit', 'Aldric', 'hp', 'down', '2')
    check('merits: the two commands go to it with their words', cmds[1] == 'merits:Aldric,job1,panel' and cmds[2] == 'merit:Aldric,hp,down,2', cmds[2])
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'merits', 'Aldric', 'panel')
    check('merits: the recruit list is not sent with it', #me.said == 0)
    R.release(me, 'Aldric')
    check('merits: a released one is forgotten there', forgot[1] == id)
    R.merits = nil
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'merits', 'Aldric')
    check('merits: said when the module is not loaded', said(me, 'not loaded in this world'))
end

-----------------------------------
-- the kit (squad_recruit_kit.lua): when it is asked
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    SV['[Recruit]Enlistment'] = 1
    local calls, left = {}, {}
    R.kit = {
        pass = function(bot, owner, e, m, why) calls[#calls + 1] = string.format('%d %d %s %d %s %d', bot:getID(), owner:getID(), e.name, m.id, why, bot:getMainLvl()) end,
        leave = function(id, bot, owner, e) left[#left + 1] = string.format('%d %s %d %d', id, tostring(bot ~= nil), owner:getID(), e.mate) end,
    }
    assert(R.enlist(me, '2') == true)
    local id = NEXT_ID
    R.tick(1000); R.tick(1003)
    check('kit: not before its row is on the character', #calls == 0, calls[1])
    R.tick(1008)
    check('kit: asked right after the build, as a log in', calls[1] == id .. ' 5 Aldric 31 apply 60', calls[1])
    R.tick(1100)
    check('kit: asked at each look, as a look', calls[#calls] == id .. ' 5 Aldric 31 sync 60', calls[#calls])
    mate.mjob, mate.sjob = 3, 1 -- (its jobs were changed on the Squad tab)
    R.tick(1200)
    check('kit: a job change counts as a log in', calls[#calls] == id .. ' 5 Aldric 31 apply 40', calls[#calls])
    local n = #calls
    ENT[id].engaged = true
    mate.mjob, mate.sjob = 1, 3
    R.tick(1300)
    check('kit: not asked while a job change waits for the fight to end', #calls == n)
    ENT[id].engaged = false
    R.kit.pass = function() error('boom') end
    R.tick(1400)
    check('kit: a problem there does not stop the recruit', ENT[id].party == me.party and ENT[id].job == 1)
    R.release(me, 'Aldric')
    check('kit: told at release, with its character while it is in the world', left[1] == id .. ' true 5 31', left[1])
    check('kit: and it is a squad mate again', R.mateOf(id) == nil)
end

world()
do
    -- a build that failed: no kit
    local me, mate = squadOfOne()
    SV['[Recruit]Enlistment'] = 1
    local calls = {}
    R.kit = { pass = function() calls[#calls + 1] = 1 end }
    assert(R.enlist(me, '2') == true)
    ENT[NEXT_ID].frozen = true
    R.tick(1000); R.tick(1003); R.tick(1008); R.tick(1100)
    check('kit: not for a character whose build failed', #calls == 0)
    -- a recruited bot player has no kit
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local b = entity(16000001, 'Humef', 3, 38, 40)
    joinParty(b, me)
    R.add(me, 'Humef')
    R.tick(1200); R.tick(1300)
    check('kit: not for a recruited bot player', #calls == 0)
end

-----------------------------------
-- the squad's own card: Dismiss, dismiss all, "is it out"
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    check('card: an enlisted mate that is with you counts as out', R.mateOut(me, mate) == true)
    check('card: a mate that is not enlisted is not ours to dismiss', R.dismissMate(me, { id = 99, name = 'Other' }) == false and R.mateOut(me, { id = 99 }) == false)
    local settled = {}
    R.kit = { settle = function(botId, owner, mateId) settled[#settled + 1] = botId .. ' ' .. owner:getID() .. ' ' .. mateId end }
    check('card: Dismiss dismisses its recruit', R.dismissMate(me, mate) == true and said(me, 'Aldric'))
    check('card: nothing to settle (its settings are read from its card, not copied)', settled[1] == nil, settled[1])
    R.tick(1100); R.tick(1105)
    check('card: it left and logged out', b.party == nil and BOTS[id].online == false and R.mateOut(me, mate) == false)
    R.callMate(me, mate)
    R.tick(1200); R.tick(1203); R.tick(1208)
    check('card: Call brings it back', b.party == me.party and R.mateOut(me, mate) == true)
    -- a recruited bot player is not a squad mate: "dismiss all" leaves it
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local h = entity(16000001, 'Humef', 3, 38, 40)
    joinParty(h, me)
    R.add(me, 'Humef')
    check('card: dismiss all sends the enlisted mates off', R.dismissAllMates(me) == 1)
    R.tick(1300); R.tick(1305)
    check('card: ... and not a recruited bot player', b.party == nil and h.party == me.party)
    check('card: nothing left to dismiss', R.dismissAllMates(me) == 0)
end

-----------------------------------
-- the conversion: a world switch; every squad mate is enlisted when it is first called
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local second = { id = 32, slot = 3, name = 'Mira', race = 0, face = 2, nation = 1, mjob = 3, sjob = 0, template = 5,
        jobs = { [3] = { level = 30, exp = 5 } }, equip = {} }
    SQUADS[5][2] = second
    check('conversion: off by default', R.convertedOn() == false and R.enlistmentOn() == false)
    check('conversion: off, the squad\'s Call is the squad\'s own', R.callMate(me, mate) == false and not logged('create'))
    xi.testCommand.c.onTrigger(me, 'conversion', 'on')
    check('conversion: only a GM switches it', R.convertedOn() == false and said(me, 'Only a GM'))
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'conversion', 'check')
    check('check: each mate and what would happen', said(me, 'Aldric: becomes a recruit when you call it.') and
        said(me, 'Mira: becomes a recruit when you call it (it has a story character\'s look: as a recruit it is a Hume).'), me.said[2])
    check('check: the count and the switch', said(me, '2 squad mates. The conversion is off in this world.'))
    me.gm = 1
    xi.testCommand.c.onTrigger(me, 'conversion', 'on')
    me.gm = 0
    check('conversion: a GM switches it on', R.convertedOn() == true and said(me, 'The conversion is ON'))
    check('conversion: enlisting is open with it', R.enlistmentOn() == true)
    LOG = {}
    check('conversion: a mate is enlisted at its first call', R.callMate(me, mate) == true and logged('create Aldric') and R.mateOf(NEXT_ID) == 31)
    local id = NEXT_ID
    R.tick(1000); R.tick(1003); R.tick(1008)
    check('conversion: and comes as a character', ENT[id].party == me.party and ENT[id].lvl == 60)
    LOG = {}
    check('conversion: called again, it is not made again', R.callMate(me, mate) == true and not logged('create'))
    -- a mate on a venture is not enlisted, and an enlisted one is not called from it
    VENTURE = function(player, m) return m.id == 32 and 'Mira is away on a venture.' or nil end
    LOG = {}
    check('conversion: a mate on a venture stays the squad\'s to answer for', R.callMate(me, second) == false and not logged('create'))
    VENTURE = nil
    check('conversion: back from it, it is enlisted at its call (a story look becomes a Hume)', R.callMate(me, second) == true and ENT[NEXT_ID].name == 'Mira' and ENT[NEXT_ID].race == 1)
    local mira = NEXT_ID
    R.tick(1100); R.tick(1103); R.tick(1108)
    VENTURE = function(player, m) return m.id == 32 and 'Mira is away on a venture.' or nil end
    R.dismissMate(me, second)
    R.tick(1200); R.tick(1205)
    me.said = {}
    LOG = {}
    check('venture: an enlisted mate that is away on one is not called', R.callMate(me, second) == true and said(me, 'Mira is away on a venture.') and not logged('login ' .. mira))
    VENTURE = nil
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'conversion', 'check')
    check('check: recruits are named as such', said(me, 'Aldric: is a recruit already.') and said(me, 'The conversion is ON in this world.'))
    -- the way back (a recruited bot player is no squad mate: it stays a recruit)
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local h = entity(16000001, 'Humef', 3, 38, 40)
    joinParty(h, me)
    R.add(me, 'Humef')
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'conversion', 'undo')
    check('undo: while the switch is on it says so', R.mateOf(id) == nil and R.mateOf(mira) == nil and said(me, 'still ON'))
    check('undo: a recruited bot player stays your recruit', R.isRecruit(16000001) and R.ownerOf(16000001) == 5)
    me.gm = 1
    xi.testCommand.c.onTrigger(me, 'conversion', 'off')
    me.gm = 0
    check('conversion: off again', R.convertedOn() == false and R.enlistmentOn() == false)
    LOG = {}
    check('conversion: off, a released mate comes as a squad mate', R.callMate(me, mate) == false and not logged('create') and not logged('login'))
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'conversion', 'undo')
    check('undo: nothing left to undo', said(me, 'None of your squad mates is a recruit.'))
    me.said = {}
    xi.testCommand.c.onTrigger(me, 'conversion')
    check('conversion: the plain command says where it stands', said(me, 'The conversion is off in this world.'))
end

world()
do
    -- the limit of recruits: the mates over it stay squad mates
    local me = entity(5, 'Hurami', 1, 75, 75)
    SQUADS[5] = {}
    for i = 1, 19 do
        SQUADS[5][i] = { id = 40 + i, slot = i, name = 'Mate' .. string.char(96 + i), race = 1, face = 1, nation = 0, mjob = 1, sjob = 0, template = 0,
            jobs = { [1] = { level = 10, exp = 0 } }, equip = {} }
    end
    xi.testCommand.c.onTrigger(me, 'conversion', 'check')
    check('check: the mate over the limit is named', said(me, 'Mates: would stay a squad mate: you would have more than 18 recruits.') and
        said(me, 'Mater: becomes a recruit when you call it.'), me.said[19])
    me.said = {}
    SV['[Recruit]Converted'] = 1
    local made = 0
    for i = 1, 19 do
        if R.callMate(me, SQUADS[5][i]) then made = made + 1 end
    end
    check('conversion: at most eighteen recruits; the nineteenth mate comes as a squad mate', made == 18 and said(me, 'the most one adventurer may have'), made)
    me.said = {}
    SV['[Recruit]Converted'] = 0
    xi.testCommand.c.onTrigger(me, 'conversion', 'undo')
    check('undo: every one of them is a squad mate again', #R.of(5) == 0 and said(me, '18 squad mates back as squad mates.'), #R.of(5))
end

-----------------------------------
-- a venture that begins while it is out, and a visitor from another world
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    VENTURE = 'Aldric is away on a venture.'
    me.said = {}
    R.tick(1100)
    check('venture: an enlisted mate that is out heads off when its venture begins', said(me, 'Aldric heads off on a venture.'))
    R.tick(1105); R.tick(1110)
    check('venture: it left the party and logged out', b.party == nil and BOTS[id].online == false)
    VENTURE = nil
    mate.jobs[1].level, mate.jobs[1].exp = 62, 10 -- (what the venture gave its row)
    R.callMate(me, mate)
    R.tick(1200); R.tick(1203); R.tick(1208)
    check('venture: back, it has the levels the venture gave its row', b.party == me.party and b.lvl == 62, b.lvl)
end

-----------------------------------
-- travel: a visitor's squad mates are recruits in a converted world too
-----------------------------------
local function stateText()
    local f = io.open(STATE, 'r')
    if not f then return '' end
    local text = f:read('*a')
    f:close()
    return text
end

local function stateLine(id)
    return stateText():match('%[' .. id .. '%]%s*=%s*{(.-)}') or ''
end

-- a visitor (character `pid`) with one mate, in a converted world
local function visitor(pid, name, mateId, mateName)
    local me = entity(pid, name, 1, 75, 75)
    local mate = { id = mateId, slot = 2, name = mateName, race = 7, face = 4, nation = 2, mjob = 1, sjob = 3, template = 0,
        jobs = { [1] = { level = 60, exp = 12345 }, [3] = { level = 40, exp = 77 } }, equip = {} }
    SQUADS[pid] = { mate }
    return me, mate
end

world()
do
    SV['[Recruit]Converted'] = 1
    GUESTS = { [5] = true, [9] = true, [12] = true }
    xi.coop = { isGuest = function(player) return GUESTS[player:getID()] == true end }
    local me, mate = visitor(5, 'Hurami', 31, 'Aldric')
    LOG = {}
    check('travel: a visitor\'s squad mate is made a recruit in a converted world', R.callMate(me, mate) == true and logged('create Aldric'))
    local id = NEXT_ID
    R.tick(1000); R.tick(1003); R.tick(1008)
    local b = ENT[id]
    check('travel: it is built from the row that travelled', b.party == me.party and b.lvl == 60 and said(me, 'Aldric is ready: WAR60.'), b.lvl)
    check('travel: the entry says whose it is and what it was made from',
        stateLine(id):find("g = 1", 1, true) and stateLine(id):find("on = 'Hurami'", 1, true) and stateLine(id):find("mn = 'Aldric'", 1, true) and
        stateLine(id):find('lk = ' .. (7 * 256 + 4), 1, true), stateLine(id))

    -- a bot player of the host's world
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local host = entity(16000001, 'Humef', 1, 10, 10)
    joinParty(host, me)
    me.said = {}
    check('travel: a visitor cannot recruit the world\'s own bot players', R.add(me, 'Humef') == false and said(me, 'a visitor cannot recruit them') and
        not R.isRecruit(16000001))
    leaveParty(host)

    -- it gains a level (paid into its row as it is earned); its owner logs out to go home: nothing to write back
    mate.jobs[1].level = 61
    LOG = {}
    me.offline = true
    R.tick(1020)
    check('travel: its owner leaves the world: nothing is written back, the row has it', not logged('setsquadjob') and
        BOTS[id].online == true, table.concat(LOG, ' / '))
    R.tick(1050)
    check('travel: it stays a minute, as at home', BOTS[id].online == true)
    -- (the same visitor back within that minute, under new numbers: a character that is online is never taken over)
    GUESTS[20] = true
    local quick, mateQ = visitor(20, 'Hurami', 95, 'Aldric')
    LOG = {}
    R.callMate(quick, mateQ)
    check('travel: a character that is still online is not taken over', R.ownerOf(id) == 5 and logged('create Aldrica'), table.concat(LOG, ' / '))
    ENT[20], SQUADS[20] = nil, nil
    R.tick(1081)
    check('travel: then it logs out', BOTS[id].online == false)

    -- the next visit (and a server restart between): the visitor and its squad have new numbers here, the names are the same
    ENT[5], SQUADS[5] = nil, nil
    restart()
    local again, mate2 = visitor(9, 'Hurami', 77, 'Aldric')
    mate2.jobs[1].level = 63 -- (levelled at home meanwhile)
    LOG = {}
    check('travel: the next visit: its mate is called', R.callMate(again, mate2) == true)
    check('travel: no new character: the one of the last visit serves again', not logged('create') and R.ownerOf(id) == 9 and R.mateOf(id) == 77)
    R.tick(2000); R.tick(2003); R.tick(2008)
    check('travel: it is built again from the row as it is now', b.party == again.party and b.lvl == 63 and said(again, 'Aldric is ready: WAR63.'), b.lvl)
    check('travel: one recruit, not two', #R.of(9) == 1 and #R.of(5) == 0)
    -- a second mate, another name: never the first one's character
    SQUADS[9][2] = { id = 78, slot = 3, name = 'Borin', race = 3, face = 1, nation = 0, mjob = 4, sjob = 0, template = 0,
        jobs = { [4] = { level = 20, exp = 0 } }, equip = {} }
    R.dismissMate(again, mate2)
    R.tick(2100); R.tick(2103); R.tick(2106)
    check('travel: dismissed, it is off', BOTS[id].online == false)
    LOG = {}
    R.callMate(again, SQUADS[9][2])
    check('travel: a mate of another name gets a character of its own', logged('create Borin') and R.mateOf(id) == 77 and #R.of(9) == 2)

    -- another visitor whose mate has the same name, while the first one is here: a character of its own
    local other, mate3 = visitor(12, 'Dan', 80, 'Aldric')
    LOG = {}
    R.callMate(other, mate3)
    check('travel: another visitor\'s mate of the same name is not that character', logged('create Aldrico') and
        not logged('DELETED') and R.ownerOf(id) == 9 and R.ownerOf(NEXT_ID) == 12, table.concat(LOG, ' / '))
    local otherId = NEXT_ID

    -- the same visitor name, but its owner is in the world: never taken from under it
    GUESTS[14] = true
    local twin, mate4 = visitor(14, 'Hurami', 90, 'Borin')
    local borinId = nil
    for _, rid in ipairs(R.of(9)) do
        if R.mateOf(rid) == 78 then borinId = rid end
    end
    LOG = {}
    R.callMate(twin, mate4)
    check('travel: a character whose owner is in the world is never taken over', borinId ~= nil and R.ownerOf(borinId) == 9 and
        BOTS[borinId].online == false and logged('create Borina'), table.concat(LOG, ' / '))

    -- however long ago it was made: while its owner is in the world its name is its own
    R.GUEST_KEEP_S = -1
    GUESTS[15] = true
    local eve, mate5 = visitor(15, 'Eve', 91, 'Aldric')
    LOG = {}
    R.callMate(eve, mate5)
    local function loggedLine(line)
        for _, l in ipairs(LOG) do
            if l == line then return true end
        end
        return false
    end
    -- (Aldrica is the leftover of the visit that came and went within a minute. 2026-12-11, Squadmates V2 piece 5: a
    -- character is never removed for its name any more, so it keeps it and the new one gets the next free name)
    check('travel: no character is given away while its owner is in the world', not logged('DELETED') and R.ownerOf(id) == 9 and
        not loggedLine('create Aldric') and not loggedLine('create Aldrica') and logged('create Aldric'), table.concat(LOG, ' / '))
    R.GUEST_KEEP_S = 100 * 86400
end

-- a resident never takes a visitor's character over, and a visitor's long gone gives its name back
world()
do
    SV['[Recruit]Converted'] = 1
    GUESTS = { [5] = true, [8] = true }
    xi.coop = { isGuest = function(player) return GUESTS[player:getID()] == true end }
    local me, mate = visitor(5, 'Hurami', 31, 'Aldric')
    R.callMate(me, mate)
    local id = NEXT_ID
    R.tick(1000); R.tick(1003); R.tick(1008)
    me.offline = true
    R.tick(1100); R.tick(1170)
    check('gone: its owner left, it is off', BOTS[id].online == false)
    ENT[5], SQUADS[5] = nil, nil

    -- a resident with the same two names
    local home, mate2 = visitor(7, 'Hurami', 55, 'Aldric')
    LOG = {}
    R.callMate(home, mate2)
    check('gone: a resident with the same names gets a character of its own', logged('create Aldrica') and R.ownerOf(id) == 5 and not logged('DELETED'))
    check('gone: a resident\'s entry is not a visitor\'s', stateLine(NEXT_ID):find('g = 0', 1, true) ~= nil, stateLine(NEXT_ID))

    -- long after the visitor was last seen: (2026-12-11, Squadmates V2 piece 5) its character keeps its name; the new
    -- one gets the next free name
    local late, mate3 = visitor(8, 'Dan', 60, 'Aldric')
    LOG = {}
    R.GUEST_KEEP_S = -1
    R.callMate(late, mate3)
    check('gone: a visitor not seen for a long time: its character keeps its name, the new one is Aldrico', logged('create Aldrico') and
        not logged('DELETED') and stateLine(id) ~= '', table.concat(LOG, ' / '))
    local residentId = NEXT_ID - 1
    check('gone: the resident still has its own', R.ownerOf(residentId) == 7)
    home.offline = true
    GUESTS[10] = true
    local eve, mate4 = visitor(10, 'Eve', 61, 'Aldrica')
    LOG = {}
    R.callMate(eve, mate4)
    check('gone: a resident\'s character is never given away, however long its owner is off', R.ownerOf(residentId) == 7 and
        not logged('DELETED') and logged('create Aldricaa'), table.concat(LOG, ' / '))
    R.GUEST_KEEP_S = 100 * 86400
end

-- the same number, another mate (a squad put back slot by slot), and a mate that was only renamed
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    check('same: the entry knows its mate', stateLine(id):find("mn = 'Aldric'", 1, true) ~= nil)
    mate.name = 'Aldo' -- (!squad rename: the same race and face)
    LOG = {}
    R.dismissMate(me, mate)
    R.tick(1100); R.tick(1103); R.tick(1106)
    check('same: a renamed mate is still its recruit', BOTS[id].online == false and R.mateOf(id) == 31 and not logged('create'))
    R.callMate(me, mate)
    R.tick(1200); R.tick(1203); R.tick(1208)
    check('same: and comes when called, under the name its character has', b.party == me.party and R.mateOut(me, mate) == true and
        stateLine(id):find("mn = 'Aldo'", 1, true) ~= nil, stateLine(id))
    restart() -- (what it was made from is in the file, not only in memory)

    -- now number 31 is another mate
    SQUADS[5][1] = { id = 31, slot = 2, name = 'Borin', race = 3, face = 1, nation = 0, mjob = 4, sjob = 0, template = 0,
        jobs = { [4] = { level = 20, exp = 0 } }, equip = {} }
    local borin = SQUADS[5][1]
    me.said = {}
    LOG = {}
    R.tick(1300)
    check('same: another mate under its number: the character is set aside', said(me, 'it is set aside') and R.mateOf(id) == nil and
        not logged('setsquadjob'), table.concat(LOG, ' / '))
    R.tick(1305); R.tick(1310); R.tick(1315)
    check('same: it left and logged out, with nothing written to the other mate\'s row', BOTS[id].online == false and borin.jobs[4].level == 20 and
        borin.jobs[1] == nil)
    check('same: it is not in the list any more', #R.of(5) == 0 and R.mateOut(me, borin) == false)
    SV['[Recruit]Converted'] = 1
    LOG = {}
    R.callMate(me, borin)
    check('same: the new mate gets a character of its own', logged('create Borin') and not logged('login ' .. id))
    SQUADS[5][2] = { id = 32, slot = 3, name = 'Aldric', race = 7, face = 4, nation = 2, mjob = 1, sjob = 0, template = 0,
        jobs = { [1] = { level = 5, exp = 0 } }, equip = {} }
    LOG = {}
    R.callMate(me, SQUADS[5][2])
    -- (2026-12-11, Squadmates V2 piece 5: the character set aside keeps its name; the new one is Aldrica)
    check('same: the character set aside keeps its name', logged('create Aldrica') and not logged('DELETED') and
        stateLine(id) ~= '', table.concat(LOG, ' / '))
end

-- two players in one party: the member's recruit joins through the leader
world()
do
    local me, mate = squadOfOne()
    local friend = entity(6, 'Dan', 1, 75, 75)
    joinParty(me, friend)
    local plainJoin = BotJoinParty
    BotJoinParty = function(id, pid)
        -- as bots.cpp: only through the leader of the party
        if ENT[pid].party and ENT[pid].party.leader ~= ENT[pid] then
            LOG[#LOG + 1] = 'join refused ' .. id
            return false
        end
        return plainJoin(id, pid)
    end
    local b, id = enlisted(me, mate)
    check('party: a member\'s recruit joins the party it is in, through its leader', b.party == friend.party and b.party == me.party and
        not logged('join refused'), table.concat(LOG, ' / '))
    check('party: and is built', b.lvl == 60 and said(me, 'Aldric is ready'))
end

-- squad chat: a mate that is out as a recruit is still in the squad's conversation
world()
do
    local me, mate = squadOfOne()
    local polled = {}
    xi.squad.chatTickRecruit = function(player) polled[#polled + 1] = player:getID() end
    local names, chars = R.matesOut(me)
    check('chat: nobody out', #names == 0 and next(chars) == nil)
    SV['[Recruit]Enlistment'] = 1
    REAL_NAMES['Aldric'] = true -- (a character of the world has the name: the recruit is Aldrica)
    R.enlist(me, '2')
    local id = NEXT_ID
    R.tick(1000)
    names = R.matesOut(me)
    check('chat: not while it is on its way', #names == 0 and #polled == 0)
    R.tick(1003); R.tick(1008)
    names, chars = R.matesOut(me)
    check('chat: with its owner, it is named as the squad knows it', #names == 1 and names[1] == 'Aldric' and chars['Aldrica'] == true and
        chars['Aldric'] == nil, names[1])
    leaveParty(ENT[id])
    check('chat: in the world but not in the party: not in the conversation', #R.matesOut(me) == 0)
    joinParty(ENT[id], me)
    polled = {}
    R.tick(1009); R.tick(1010)
    check('chat: the chat helper is polled for its owner at every call, between the passes too', #polled == 2 and polled[1] == 5, #polled)
    -- a recruited bot player is not a squad mate
    BOTS[16000001] = { name = 'Humef', online = true, zone = 100 }
    local free = entity(16000001, 'Humef', 1, 10, 10)
    joinParty(free, me)
    R.add(me, 'Humef')
    names, chars = R.matesOut(me)
    check('chat: a recruited bot player is not in the squad\'s conversation', #names == 1 and chars['Humef'] == nil)
    R.dismissMate(me, mate)
    R.tick(1100); R.tick(1103); R.tick(1106); R.tick(1111)
    polled = {}
    R.tick(1112); R.tick(1113)
    names = R.matesOut(me)
    check('chat: dismissed, it is out of it and nothing is polled', #names == 0 and #polled == 0, #polled)
end

-- a state file from before travel: its entries are read and completed
world()
do
    local me, mate = squadOfOne()
    local b, id = enlisted(me, mate)
    local old = stateText():gsub(", g = %d+, seen = %d+, lk = %d+, on = '%a*', mn = '%a*'", '')
    check('old file: the travel fields are cut for this test', not old:find('mn =', 1, true) and old:find('built = 1', 1, true) ~= nil)
    local f = io.open(STATE, 'w')
    f:write(old)
    f:close()
    restart()
    check('old file: the recruit is still this player\'s, with its mate', R.ownerOf(id) == 5 and R.mateOf(id) == 31)
    LOG = {}
    R.tick(3000); R.tick(3100)
    check('old file: its owner\'s and its mate\'s names are noted', stateLine(id):find("on = 'Hurami'", 1, true) and
        stateLine(id):find("mn = 'Aldric'", 1, true) and not logged('create') and R.mateOf(id) == 31, stateLine(id))
end

os.remove(STATE); os.remove(STATE .. '.bak'); os.remove(STATE .. '.tmp')
-----------------------------------
-- (2026-12-11, recruits' bags) world level 3: its squad bag goes into its own bags before each log in; released, its
-- things go back once it is offline
-----------------------------------
world()
do
    local me, mate = squadOfOne()
    local FILL, EMPTY = { moved = 3, left = 1 }, { bag = 2, trove = 1, left = 0 }
    XiTroveRecruitFill = function(owner, id, mateId)
        LOG[#LOG + 1] = string.format('fill %d %d', id, mateId)
        return { ok = true, moved = FILL.moved, left = FILL.left }
    end
    XiTroveRecruitEmpty = function(owner, id, to)
        LOG[#LOG + 1] = string.format('empty %d %d', id, to)
        if BOTS[id].online then return { ok = false, code = 'out' } end
        return { ok = true, bag = EMPTY.bag, trove = EMPTY.trove, left = EMPTY.left }
    end
    R.kit = { levelThree = function() return true end }
    SV['[Recruit]Enlistment'] = 1
    LOG = {}
    R.enlist(me, '2')
    local id = NEXT_ID
    R.tick(1000)
    local fillAt, loginAt = 0, 0
    for i, l in ipairs(LOG) do
        if l == 'fill ' .. id .. ' 31' then fillAt = i end
        if l == 'login ' .. id then loginAt = i end
    end
    check('bags: its squad bag goes into its own bags before it logs in', fillAt > 0 and loginAt > fillAt, table.concat(LOG, ', '))
    check('bags: its owner is told what went in', said(me, 'put 3 stacks from its squad bag into its own bags'))
    check('bags: and what stayed in the squad bag', said(me, '1 stack stays in Aldric\'s squad bag'))
    check('bags: the Bag window finds its own bags', R.bagOf(5, 31) == id)
    R.tick(1003); R.tick(1008)
    LOG = {}
    R.tick(1100)
    check('bags: not again while it is in the world', not logged('fill'))
    R.dismiss(me, 'Aldric')
    R.tick(1200); R.tick(1205)
    check('bags: (dismissed: offline)', BOTS[id].online == false and R.bagOf(5, 31) == id)
    FILL.moved, FILL.left = 0, 0
    LOG = {}
    R.call(me, 'Aldric')
    R.tick(1300)
    check('bags: called again: what was put in its squad bag meanwhile goes in first', logged('fill ' .. id) and logged('login ' .. id))
    R.tick(1303); R.tick(1308)
    -- released while it is in the world: its things go back once it has logged out
    me.said = {}
    check('bags release: accepted', R.release(me, 'Aldric') == true and said(me, 'gives its things back into its squad bag once it has logged out'))
    LOG = {}
    R.tick(1400)
    check('bags release: never while it is online', not logged('empty') or BOTS[id].online == false)
    R.tick(1405); R.tick(1410)
    check('bags release: given back into the mate\'s squad bag', logged('empty ' .. id .. ' 31') and BOTS[id].online == false, table.concat(LOG, ', '))
    check('bags release: its owner is told where', said(me, 'gave its things back: 2 into its squad bag, 1 into your trove'))
    check('bags release: the squad bag again', R.bagOf(5, 31) == nil)
    LOG = {}
    R.tick(1500); R.tick(2500)
    check('bags release: once only', not logged('empty'))
    restart()
    check('bags release: done over a restart too', R.bagOf(5, 31) == nil)
end

world()
do
    -- (2026-12-11, recruits' bags) its things cannot all go back at once: it keeps them and tries again, and its
    -- character is never spared for a new one meanwhile
    local me, mate = squadOfOne()
    local LEFT = 2
    XiTroveRecruitFill = function() return { ok = true, moved = 1, left = 0 } end
    XiTroveRecruitEmpty = function(owner, id, to)
        LOG[#LOG + 1] = string.format('empty %d %d', id, to)
        return { ok = true, bag = 0, trove = 1, left = LEFT }
    end
    R.kit = { levelThree = function() return true end }
    local b, id = enlisted(me, mate)
    R.dismiss(me, 'Aldric')
    R.tick(1100); R.tick(1105)
    me.said = {}
    R.release(me, 'Aldric')
    LOG = {}
    R.tick(1200); R.tick(1210) -- (away at its release: it logs in once for its issued gear first, then out)
    R.tick(1220)
    check('bags full: after its own log in and out', logged('logout ' .. id) and BOTS[id].online == false)
    R.tick(1230)
    check('bags full: tried', logged('empty ' .. id .. ' 31'))
    check('bags full: its owner is told what stays', said(me, '2 stacks stay with Aldric for now'))
    LOG = {}
    R.tick(1300); R.tick(1400)
    check('bags full: not tried at every pass', not logged('empty'))
    LEFT = 0
    R.tick(1230 + R.GIVE_EVERY)
    check('bags full: tried again later', logged('empty ' .. id .. ' 31') and R.bagOf(5, 31) == nil)
    XiTroveRecruitFill, XiTroveRecruitEmpty = nil, nil
end
print(string.format('%d passed, %d failed', passed, failed))
if failed > 0 then
    error('tests failed')
end
