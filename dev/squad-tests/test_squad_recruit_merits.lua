-----------------------------------
-- Stand-in tests for modules/custom/lua/squad_recruit_merits.lua: a recruit's merits (the commands, the Squads menu's
-- lines, the owner's exp / limit points switch, the sheet and the wishes of the launcher and the app). No game needed.
--   luajit test_squad_recruit_merits.lua <path to squad_recruit_merits.lua>
-----------------------------------
local MODULE = (arg and arg[1]) or 'squad_recruit_merits.lua'
local SHEET  = os.tmpname()
local WISHES = os.tmpname()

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
local ENT, MODES, LIMITS, RECRUITS = {}, {}, {}, {}
local GROUP_LIMIT = 4 -- upgrades one group may hold (the server's own rule, here a small one)

xi = { settings = { map = { MAX_MERIT_POINTS = 30 } }, job = { WAR = 1, WHM = 3, SCH = 20, GEO = 21 },
    merit = { MAX_HP = 64, MAX_MP = 66, MAX_MERIT = 68, STR = 128, DEX = 130, SWORD_SKILL = 196, HEALING_MAGIC_SKILL = 258,
        ENMITY_INCREASE = 320, BERSERK_RECAST = 384, DOUBLE_ATTACK_RATE = 386, DIVINE_SEAL_RECAST = 512, GRIMOIRE_RECAST = 1600,
        FULL_CIRCLE_EFFECT = 1728, JUMP_RECAST = 1218, STRAFE_EFFECT = 1282, WARRIORS_CHARGE = 2048, MARTYR = 2176, ALTRUISM = 3264, MENDING_HALATION = 3392 } }
Module = { new = function() return {} end }
package.preload['modules/module_utils'] = function() return true end

local MAX = { [64] = 8, [68] = 5, [384] = 5 } -- (the others: 3)

local function entity(id, name, job, lvl)
    local e = { id = id, name = name, job = job, lvl = lvl, said = {}, points = 0, ups = {}, engaged = false, canRaise = true }
    function e:getID() return self.id end
    function e:getName() return self.name end
    function e:getMainJob() return self.job end
    function e:getMainLvl() return self.lvl end
    function e:isEngaged() return self.engaged end
    function e:printToPlayer(text) self.said[#self.said + 1] = text end
    function e:getMeritCount() return self.points end
    function e:getMerit(id) return self.ups[id] or 0 end
    local function known(id)
        for _, v in pairs(xi.merit) do
            if v == id then return true end
        end
        return false
    end
    local function inGroup(self, id)
        local n = 0
        for mid, c in pairs(self.ups) do
            if math.floor(mid / 64) == math.floor(id / 64) then n = n + c end
        end
        return n
    end
    function e:getMeritUpgrade(id)
        if not known(id) then return nil end
        local c = self.ups[id] or 0
        return { count = c, max = MAX[id] or 3, next = c + 1, group = inGroup(self, id) }
    end
    -- as lua_base_entity.cpp raiseMerit: the upgrade count afterwards, -1 for no such merit
    e.raiseMerit = function(self, id, lower)
        if not known(id) then return -1 end
        local c = self.ups[id] or 0
        if lower then
            if c > 0 then self.ups[id] = c - 1 end
        elseif c < (MAX[id] or 3) and self.points >= c + 1 and inGroup(self, id) < GROUP_LIMIT then
            self.ups[id] = c + 1
            self.points = self.points - (c + 1)
        end
        return self.ups[id] or 0
    end
    ENT[id] = e
    return e
end

function GetPlayerByID(id)
    local e = ENT[id]
    return (e and not e.away) and e or nil
end

local function said(player, part)
    for _, line in ipairs(player.said) do
        if line:find(part, 1, true) then return true end
    end
    return false
end

local function lines(player, prefix)
    local out = {}
    for _, line in ipairs(player.said) do
        if line:sub(1, #prefix) == prefix then out[#out + 1] = line end
    end
    return out
end

local function fileText(path)
    local f = io.open(path, 'r')
    if not f then return '' end
    local text = f:read('*a')
    f:close()
    return text
end

local function wish(text)
    local f = assert(io.open(WISHES, 'a'))
    f:write(text .. '\n')
    f:close()
end

local M
local function start()
    xi.recruits = { merits = { SHEET_PATH = SHEET, WISHES_PATH = WISHES } }
    xi.recruits.tell = function(player, text) player:printToPlayer('[Recruit] ' .. text) end
    xi.recruits.jobName = function(id)
        for name, v in pairs(xi.job) do
            if v == id then return name end
        end
        return '-'
    end
    xi.recruits.find = function(player, word)
        for id, e in pairs(RECRUITS) do
            if e.owner == player:getID() and (string.lower(e.name) == string.lower(tostring(word)) or tostring(id) == tostring(word)) then
                return id, e
            end
        end
        return nil
    end
    dofile(MODULE)
    M = xi.recruits.merits
end

local function world(withBuild)
    ENT, MODES, LIMITS, RECRUITS = {}, {}, {}, {}
    os.remove(SHEET)
    os.remove(WISHES)
    if withBuild == false then
        BotMeritMode, BotLimitPoints = nil, nil
    else
        BotMeritMode = function(id, on)
            if on ~= nil and id >= 16000000 then MODES[id] = on end
            return MODES[id] == true
        end
        BotLimitPoints = function(id) return LIMITS[id] or -1 end
    end
    start()
    local me = entity(5, 'Hurami', 1, 75)
    local bot = entity(16000001, 'Humef', 1, 75)
    RECRUITS[16000001] = { owner = 5, name = 'Humef' }
    return me, bot, RECRUITS[16000001]
end

-----------------------------------
-- the groups a job sees, and finding a merit by a word
-----------------------------------
world()
do
    check('groups: the five common ones', M.groupOf(1) == 'hp' and M.groupOf(2) == 'attributes' and M.groupOf(3) == 'combat' and
        M.groupOf(4) == 'magic' and M.groupOf(5) == 'others')
    check('groups: a Warrior\'s two', M.groupOf(6, 1) == 'job1' and M.groupOf(32, 1) == 'job2')
    check('groups: not another job\'s', M.groupOf(8, 1) == nil and M.groupOf(34, 1) == nil)
    check('groups: a White Mage\'s two', M.groupOf(8, 3) == 'job1' and M.groupOf(34, 3) == 'job2')
    check('groups: a Scholar\'s two', M.groupOf(25, 20) == 'job1' and M.groupOf(51, 20) == 'job2')
    check('groups: past Scholar the numbers skip one', M.groupOf(27, 21) == 'job1' and M.groupOf(53, 21) == 'job2' and M.groupOf(26, 21) == nil)
    check('find: by id', M.find('64').name == 'MAX_HP')
    check('find: hp and mp', M.find('hp').id == 64 and M.find('MP').id == 66)
    check('find: an exact name wins over others that hold it', M.find('str').id == 128)
    check('find: sword is the sword skill', M.find('sword').id == 196)
    check('find: healing magic, with a space', M.find('healing magic').id == 258)
    check('find: the only name that holds the word', M.find('berserk').id == 384)
    local it, hits = M.find('recast')
    check('find: a word several names hold names nobody', it == nil and #hits == 4, hits and #hits)
    check('find: nothing', M.find('zzz') == nil and M.find('') == nil)
end

-----------------------------------
-- the commands
-----------------------------------
world()
do
    local me, bot, e = world()
    bot.points = 10
    LIMITS[bot.id] = 4200
    bot.away = true
    check('away: told to call it', M.command(me, 'merits', { 'Humef' }) == false and said(me, 'Humef is away') and said(me, '!recruit call Humef'))
    bot.away = false
    me.said = {}
    M.command(me, 'merits', { 'Humef' })
    check('summary: its points, the most, its limit points', said(me, 'Humef: 10 merit points (the most it can hold: 30), 4200 of 10000 limit points'), me.said[1])
    check('summary: nothing bought yet', said(me, 'No merits bought yet.'))
    me.said = {}
    check('unknown recruit', M.command(me, 'merits', { 'Nobody' }) == false and said(me, 'no recruit called Nobody'))
    check('no name: the usage', M.command(me, 'merits', {}) == false and said(me, 'Usage: !recruit merits'))

    me.said = {}
    check('raise: one upgrade', M.command(me, 'merit', { 'Humef', 'hp' }) == true and bot.ups[64] == 1 and bot.points == 9)
    check('raise: told, with what is left', said(me, 'Humef: max hp is now 1. 9 merit points left.'), me.said[1])
    me.said = {}
    check('raise: several in one go', M.command(me, 'merit', { 'Humef', 'hp', '2' }) == true and bot.ups[64] == 3 and bot.points == 4)
    me.said = {}
    M.command(me, 'merit', { 'Humef', 'hp', '5' }) -- (the next costs 4, then 5: only one can be paid)
    check('raise: stops when the points run out', bot.ups[64] == 4 and bot.points == 0 and said(me, 'max hp is now 4') and
        said(me, 'stopped there: not enough merit points'), me.said[2])
    me.said = {}
    check('raise: nothing without points', M.command(me, 'merit', { 'Humef', 'str' }) == false and bot.ups[128] == nil and
        said(me, 'str was not raised: not enough merit points'))
    bot.points = 20
    me.said = {}
    M.command(me, 'merit', { 'Humef', 'str', '99' })
    check('raise: never more than 15 asked, and never past the maximum', bot.ups[128] == 3 and bot.points == 14, bot.points)
    me.said = {}
    M.command(me, 'merit', { 'Humef', 'dex', '3' })
    check('raise: the group\'s limit is the server\'s', bot.ups[130] == 1 and said(me, 'stopped there'), bot.ups[130])
    me.said = {}
    check('lower: one upgrade, no points back', M.command(me, 'merit', { 'Humef', 'str', 'down' }) == true and bot.ups[128] == 2 and bot.points == 13 and
        said(me, 'str is now 2 (lowered; the points are not given back)'), bot.points)
    me.said = {}
    M.command(me, 'merit', { 'Humef', 'str', 'down', '9' })
    check('lower: down to zero and no further', bot.ups[128] == 0 and said(me, 'stopped there: it has no upgrade left to lower'))
    me.said = {}
    check('lower: nothing to lower', M.command(me, 'merit', { 'Humef', 'str', 'down' }) == false and said(me, 'str was not lowered'))
    bot.engaged = true
    me.said = {}
    check('in a fight: not now', M.command(me, 'merit', { 'Humef', 'mp' }) == false and bot.ups[66] == nil and said(me, 'it is in a fight'))
    bot.engaged = false
    me.said = {}
    check('no such merit', M.command(me, 'merit', { 'Humef', 'zzz' }) == false and said(me, 'No merit called zzz'))
    me.said = {}
    check('several merits fit the word', M.command(me, 'merit', { 'Humef', 'recast' }) == false and said(me, 'Which merit? berserk recast'))
    me.said = {}
    check('no merit named', M.command(me, 'merit', { 'Humef' }) == false and said(me, 'No merit called ?'))

    -- another player's recruit is not mine
    local dan = entity(6, 'Dan', 1, 75)
    check('not the owner: no such recruit', M.command(dan, 'merit', { 'Humef', 'hp' }) == false and said(dan, 'no recruit called Humef'))

    me.said = {}
    M.command(me, 'merits', { 'Humef' })
    check('summary: where its upgrades are', said(me, 'Upgrades bought: HP and MP 4, Attributes 1.'), me.said[2])
    me.said = {}
    M.command(me, 'merits', { 'Humef', 'hp' })
    check('group: its merits with count, maximum and the next cost', said(me, 'Humef, HP and MP (13 merit points):') and
        said(me, '  max hp 4/8 (next: 5)') and said(me, '  max mp 0/3 (next: 1)') and said(me, '  max merit 0/5'))
    me.said = {}
    M.command(me, 'merits', { 'Humef', 'job1' })
    check('group: its own job\'s', said(me, 'berserk recast 0/5') and said(me, 'double attack rate') and not said(me, 'divine seal'))

    -- a map server without raiseMerit
    bot.raiseMerit = nil
    me.said = {}
    check('no raiseMerit: said so', M.command(me, 'merit', { 'Humef', 'mp' }) == false and said(me, 'needs a rebuild'))
end

-- at most 15 upgrades in one go
world()
do
    local me, bot = world()
    GROUP_LIMIT, MAX[196], bot.points = 99, 30, 500
    M.command(me, 'merit', { 'Humef', 'sword', '99' })
    check('raise: at most 15 in one go', bot.ups[196] == 15, bot.ups[196])
    GROUP_LIMIT, MAX[196] = 4, nil
end

-- under 75
world()
do
    local me, bot = world()
    bot.lvl = 60
    M.command(me, 'merits', { 'Humef' })
    check('under 75: told when it starts earning', said(me, 'It earns limit points from level 75 (it is 60).'))
end

-----------------------------------
-- the Squads menu's lines
-----------------------------------
world()
do
    local me, bot = world()
    bot.points, bot.ups[64], bot.ups[512] = 7, 2, 1 -- (512: bought when it was a White Mage)
    LIMITS[bot.id], MODES[bot.id] = 150, true
    M.command(me, 'merits', { 'Humef', 'panel' })
    check('panel: nothing but panel lines', #me.said == #lines(me, 'squadpanel:'))
    check('panel: the head line', me.said[1] == 'squadpanel:recm|16000001|Humef|7|30|150|1|WAR|75|1', me.said[1])
    local items = lines(me, 'squadpanel:recmi|')
    check('panel: one line per merit of its groups', #items == 11, #items)
    check('panel: a merit line', items[1] == 'squadpanel:recmi|16000001|64|hp|MAX_HP|2|8|3', items[1])
    local text = table.concat(me.said, '\n')
    check('panel: its job\'s groups by name', text:find('|384|job1|BERSERK_RECAST|', 1, true) ~= nil and text:find('|2048|job2|WARRIORS_CHARGE|', 1, true) ~= nil)
    check('panel: not another job\'s merits', text:find('DIVINE_SEAL', 1, true) == nil and text:find('MARTYR', 1, true) == nil)
    check('panel: the end line counts them', me.said[#me.said] == 'squadpanel:recmend|16000001|11')
    me.said = {}
    M.command(me, 'merit', { 'Humef', '64', 'panel' })
    check('panel: after a raise, the new numbers', bot.ups[64] == 3 and said(me, 'squadpanel:recmi|16000001|64|hp|MAX_HP|3|8|4') and
        said(me, 'squadpanel:recm|16000001|Humef|4|30|'))
    bot.away = true
    me.said = {}
    M.command(me, 'merits', { 'Humef', 'panel' })
    check('panel: away', me.said[1] == 'squadpanel:recm|16000001|Humef|0|0|-1|-1|-|0|0' and me.said[2] == 'squadpanel:recmend|16000001|0' and #me.said == 2, me.said[1])
end

-----------------------------------
-- exp or limit points: the owner's switch
-----------------------------------
world()
do
    local me, bot, e = world()
    MODES[5] = true
    M.pass(bot.id, bot, me, e, 1000, true)
    check('mode: the owner earns limit points, so does the recruit', MODES[bot.id] == true)
    MODES[5] = false
    M.pass(bot.id, bot, me, e, 1005, true)
    check('mode: back to exp with the owner', MODES[bot.id] == false)
    MODES[5] = true
    M.pass(bot.id, bot, me, e, 1010, false)
    check('mode: not while it is not in the party', MODES[bot.id] == false)
    me.lvl = 60 -- (the owner changed to a job that cannot use the switch: the game turned its own switch off)
    MODES[5], MODES[bot.id] = false, true
    M.pass(bot.id, bot, me, e, 1015, true)
    check('mode: an owner under 75 changes nothing', MODES[bot.id] == true)
end

world(false)
do
    local me, bot, e = world(false)
    local ok = pcall(M.pass, bot.id, bot, me, e, 1000, true)
    check('mode: a map server without BotMeritMode is no problem', ok)
    check('sheet: limit points and mode unknown there', fileText(SHEET):find('R|16000001|5|Humef|WAR|75|0|30|-1|-1|', 1, true) ~= nil, fileText(SHEET))
end

-----------------------------------
-- the sheet
-----------------------------------
world()
do
    local me, bot, e = world()
    bot.points, bot.ups[64], bot.ups[512] = 3, 2, 1
    LIMITS[bot.id] = 900
    check('sheet: none before it was seen', fileText(SHEET) == '')
    M.pass(bot.id, bot, me, e, 1000, true)
    local text = fileText(SHEET)
    check('sheet: its line (wishes count from now on)', text:find('R|16000001|5|Humef|WAR|75|3|30|900|0|1000000|1000\n', 1, true) ~= nil, text:sub(1, 80))
    check('sheet: a merit of its groups', text:find('M|16000001|64|1|MAX_HP|2|8|3\n', 1, true) ~= nil)
    check('sheet: one it has on another job too', text:find('M|16000001|512|8|DIVINE_SEAL_RECAST|1|3|2\n', 1, true) ~= nil)
    check('sheet: not what it has nothing of on another job', text:find('MARTYR', 1, true) == nil)
    local n = select(2, text:gsub('\n', '\n'))
    check('sheet: the end line counts the lines before it', text:find('\nE|' .. (n - 1) .. '\n', 1, true) ~= nil, n)
    bot.points = 4 -- (it earned a merit point)
    M.pass(bot.id, bot, me, e, 1005, true)
    check('sheet: read again only now and then', fileText(SHEET) == text)
    M.pass(bot.id, bot, me, e, 1031, true)
    check('sheet: then with the new point and time', fileText(SHEET):find('R|16000001|5|Humef|WAR|75|4|30|900|0|1000000|1031\n', 1, true) ~= nil)
    text = fileText(SHEET)
    M.pass(bot.id, bot, me, e, 1100, true)
    check('sheet: not written again when nothing changed', fileText(SHEET) == text)
    M.command(me, 'merit', { 'Humef', 'mp' })
    check('sheet: a command\'s change is written at once', fileText(SHEET):find('M|16000001|66|1|MAX_MP|1|3|2\n', 1, true) ~= nil and
        fileText(SHEET):find('|WAR|75|3|30|', 1, true) ~= nil)

    -- a second recruit; the first one away
    local b2 = entity(16000002, 'Mira', 3, 75)
    RECRUITS[16000002] = { owner = 5, name = 'Mira' }
    bot.away = true
    M.pass(16000002, b2, me, RECRUITS[16000002], 1200, true)
    text = fileText(SHEET)
    check('sheet: both recruits', text:find('R|16000001|', 1, true) ~= nil and text:find('R|16000002|5|Mira|WHM|75|', 1, true) ~= nil)
    check('sheet: a White Mage\'s own groups', text:find('M|16000002|512|8|DIVINE_SEAL_RECAST|0|3|1\n', 1, true) ~= nil and
        text:find('M|16000002|384|', 1, true) == nil)

    -- a restart: the one that is away keeps its lines
    start()
    b2.points = 9
    M.pass(16000002, b2, me, RECRUITS[16000002], 1300, true)
    text = fileText(SHEET)
    check('restart: the away recruit\'s lines are kept', text:find('R|16000001|5|Humef|WAR|75|3|30|900|0|1000000|', 1, true) ~= nil and
        text:find('M|16000001|64|1|MAX_HP|2|8|3\n', 1, true) ~= nil, text:sub(1, 120))
    check('restart: the other one is new', text:find('R|16000002|5|Mira|WHM|75|9|', 1, true) ~= nil)
    M.forget(16000001)
    text = fileText(SHEET)
    check('forget: a released recruit\'s lines go', text:find('16000001', 1, true) == nil and text:find('R|16000002|', 1, true) ~= nil)
end

-----------------------------------
-- wishes (the launcher and the app)
-----------------------------------
GROUP_LIMIT = 99
world()
do
    local me, bot, e = world()
    bot.points = 10
    wish('900000|16000001|5|64|+1') -- (made before this recruit was first seen: not for it)
    M.pass(bot.id, bot, me, e, 1000, true)
    check('wish: one from before it was a recruit is left alone', bot.ups[64] == nil)
    wish('1000001|16000001|5|64|+2')
    wish('1000002|16000001|5|128|+1')
    wish('1000003|16000002|5|64|+1') -- (another recruit's)
    M.pass(bot.id, bot, me, e, 1005, true)
    check('wish: carried out at the next pass', bot.ups[64] == 2 and bot.ups[128] == 1 and bot.points == 6, bot.points)
    local text = fileText(SHEET)
    check('wish: its result in the sheet', text:find('D|1000001|16000001|64|ok|2|1005\n', 1, true) ~= nil and
        text:find('D|1000002|16000001|128|ok|1|1005\n', 1, true) ~= nil, text)
    check('wish: the sheet has the new numbers and the last wish', text:find('R|16000001|5|Humef|WAR|75|6|30|-1|0|1000002|1005\n', 1, true) ~= nil and
        text:find('M|16000001|64|1|MAX_HP|2|8|3\n', 1, true) ~= nil)
    check('wish: another recruit\'s is not marked', text:find('1000003', 1, true) == nil)
    M.pass(bot.id, bot, me, e, 1010, true)
    check('wish: never twice', bot.ups[64] == 2 and bot.points == 6)

    wish('1000010|16000001|6|64|+1') -- (somebody else's character)
    M.pass(bot.id, bot, me, e, 1015, true)
    check('wish: not from another owner', bot.ups[64] == 2 and fileText(SHEET):find('D|1000010|16000001|64|notyours|0|1015\n', 1, true) ~= nil)

    wish('1000020|16000001|5|66|+3') -- (costs 1 + 2 + 3 = 6: all it has)
    wish('1000021|16000001|5|130|+2') -- (nothing left)
    bot.engaged = true
    M.pass(bot.id, bot, me, e, 1020, true)
    check('wish: waits while it fights', bot.ups[66] == nil and fileText(SHEET):find('1000020', 1, true) == nil)
    bot.engaged = false
    M.pass(bot.id, bot, me, e, 1025, true)
    text = fileText(SHEET)
    check('wish: then it is carried out', bot.ups[66] == 3 and bot.points == 0 and text:find('D|1000020|16000001|66|ok|3|1025\n', 1, true) ~= nil)
    check('wish: one the server refuses says so', bot.ups[130] == nil and text:find('D|1000021|16000001|130|refused|0|1025\n', 1, true) ~= nil, text)

    bot.points = 2
    wish('1000030|16000001|5|130|+3')
    wish('1000031|16000001|5|64|-1')
    wish('1000032|16000001|5|9999|+1')
    wish('this is not a wish')
    wish('1000033|16000001|5|64|+0')
    wish('1000034|16000001|5|64|+1.5')
    M.pass(bot.id, bot, me, e, 1030, true)
    text = fileText(SHEET)
    check('wish: as far as the points go', bot.ups[130] == 1 and text:find('D|1000030|16000001|130|part|1|1030\n', 1, true) ~= nil, bot.ups[130])
    check('wish: lowering', bot.ups[64] == 1 and text:find('D|1000031|16000001|64|ok|1|1030\n', 1, true) ~= nil)
    check('wish: a merit this world does not have', text:find('D|1000032|16000001|9999|nomerit|0|1030\n', 1, true) ~= nil)
    check('wish: lines that are no wishes are skipped', text:find('1000033', 1, true) == nil and text:find('1000034', 1, true) == nil)

    -- away, then back; a restart in between
    bot.points = 5
    bot.away = true
    wish('1000040|16000001|5|64|+1')
    start()
    bot.away = false
    M.pass(bot.id, bot, me, e, 1100, true)
    check('restart: a wish made while it was away is carried out when it is back', bot.ups[64] == 2 and bot.points == 3, bot.ups[64])
    check('restart: the earlier wishes are not carried out again', bot.ups[66] == 3 and bot.ups[130] == 1)
    text = fileText(SHEET)
    check('restart: the earlier results are still in the sheet', text:find('D|1000001|', 1, true) ~= nil and text:find('D|1000040|16000001|64|ok|2|1100\n', 1, true) ~= nil)

    -- not in the party (on its way): wishes are still carried out
    wish('1000050|16000001|5|64|+1')
    M.pass(bot.id, bot, me, e, 1105, false)
    check('wish: also while it is on its way to the party', bot.ups[64] == 3)

    -- only the last results are kept
    for i = 1, 60 do
        wish(string.format('%d|16000001|5|9999|+1', 1000100 + i))
    end
    M.pass(bot.id, bot, me, e, 1110, true)
    text = fileText(SHEET)
    local kept = select(2, text:gsub('\nD|', '\nD|'))
    check('results: only the last ones are kept', kept == 40 and text:find('D|1000160|', 1, true) ~= nil and text:find('D|1000001|', 1, true) == nil, kept)
    check('results: the end line still counts right', text:find('\nE|' .. (select(2, text:gsub('\n', '\n')) - 1) .. '\n', 1, true) ~= nil)
end

-----------------------------------
-- the merits in the record: an enlisted mate's merits are its owner's variables, and go where the mate goes
-----------------------------------
local POINTS_MOST = 30
-- what the record needs of a character: variables (a prefix search as the database does it: _ is any one letter),
-- local variables, setMerits (never more than the world's most)
local function withVars(e)
    e.vars, e.locals, e.prefixBroken = {}, {}, false
    function e:getCharVar(k) return self.vars[k] or 0 end
    function e:setCharVar(k, v) self.vars[k] = (v ~= 0) and v or nil end
    function e:getCharVarsWithPrefix(prefix)
        if self.prefixBroken then error('database away') end
        local pattern = '^' .. prefix:gsub('[%[%]%.%-%+%*%?%^%$%(%)%%]', '%%%0'):gsub('_', '.')
        local out = {}
        for k, v in pairs(self.vars) do
            if k:find(pattern) then out[k] = v end
        end
        return out
    end
    function e:getLocalVar(k) return self.locals[k] or 0 end
    function e:setLocalVar(k, v) self.locals[k] = v end
    function e:setMerits(n) self.points = math.min(n, POINTS_MOST) end
    return e
end

local function countVars(e, part)
    local n = 0
    for k in pairs(e.vars) do
        if k:find(part, 1, true) then n = n + 1 end
    end
    return n
end

GROUP_LIMIT = 99
do
    local me, bot = world()
    withVars(me); withVars(bot)
    local plain = RECRUITS[16000001]
    plain.mate, plain.built, plain.off = 0, 1, 0
    bot.points, bot.ups = 7, { [64] = 2 }
    M.pass(16000001, bot, me, plain, 1000, true)
    check('record: a recruited bot player has none', next(me.vars) == nil and bot.locals['[RM]in'] == nil)

    -- an enlisted mate (mate 31): the first time, the record is what its character has
    local e = { owner = 5, name = 'Humef', mate = 31, built = 1, off = 0 }
    RECRUITS[16000001] = e
    e.built = 0
    M.pass(16000001, bot, me, e, 1005, true)
    check('record: not before its character is built', next(me.vars) == nil)
    e.built = 1
    me.vars['SQUAD_RM_310_64'] = 5 -- (another mate's: 310)
    M.pass(16000001, bot, me, e, 1010, true)
    check('record: the first time it is written from its character', me.vars['SQUAD_RMS_31'] == 1 and me.vars['SQUAD_RMP_31'] == 7 and
        me.vars['SQUAD_RM_31_64'] == 2 and countVars(me, 'SQUAD_RM_31_') == 1 and bot.locals['[RM]in'] == 1)
    check('record: its character is not touched then', bot.points == 7 and bot.ups[64] == 2)

    -- raised in the game: 3 points for the third upgrade, 1 for the first of another
    bot:raiseMerit(64); bot:raiseMerit(128)
    M.pass(16000001, bot, me, e, 1015, true)
    check('record: a raise is in the record at the next pass', me.vars['SQUAD_RM_31_64'] == 3 and me.vars['SQUAD_RM_31_128'] == 1 and
        me.vars['SQUAD_RMP_31'] == 3, me.vars['SQUAD_RMP_31'])
    bot.points = bot.points + 1 -- (a merit point earned)
    M.pass(16000001, bot, me, e, 1020, true)
    check('record: a point earned too', me.vars['SQUAD_RMP_31'] == 4)
    bot:raiseMerit(128, true)
    bot.points = bot.points + 1 -- (the game gives the point back)
    M.pass(16000001, bot, me, e, 1025, true)
    check('record: a merit lowered to nothing leaves the record', me.vars['SQUAD_RM_31_128'] == nil and me.vars['SQUAD_RMP_31'] == 5)
    check('record: another mate\'s is never read or written', me.vars['SQUAD_RM_310_64'] == 5)
    local calls = 0
    local plainUp = bot.getMeritUpgrade
    bot.getMeritUpgrade = function(...) calls = calls + 1 return plainUp(...) end
    M.pass(16000001, bot, me, e, 1030, true)
    check('record: nothing changed, nothing is looked at', calls == 0 or me.vars['SQUAD_RMP_31'] == 5)
    bot.getMeritUpgrade = plainUp

    -- ANOTHER WORLD: the passport brought the owner's variables under the mate's number there (77), and the mate's
    -- character there is new
    local away = withVars(entity(9, 'Hurami', 1, 75))
    away.vars = { SQUAD_RMS_77 = 1, SQUAD_RMP_77 = 5, SQUAD_RM_77_64 = 3 }
    local there = withVars(entity(16000900, 'Humef', 1, 75))
    local e2 = { owner = 9, name = 'Humef', mate = 77, built = 1, off = 0 }
    RECRUITS[16000900] = e2
    there.engaged = true
    M.pass(16000900, there, away, e2, 2000, true)
    check('travel: never in a fight', there.ups[64] == nil and there.locals['[RM]in'] == nil)
    there.engaged = false
    away.prefixBroken = true
    M.pass(16000900, there, away, e2, 2005, true)
    check('travel: a record that cannot be read changes nothing', there.ups[64] == nil and there.locals['[RM]in'] == nil and away.vars['SQUAD_RMP_77'] == 5)
    away.prefixBroken = false
    M.pass(16000900, there, away, e2, 2010, true)
    check('travel: its character there is brought to the record', there.ups[64] == 3 and there.points == 5 and there.locals['[RM]in'] == 1, there.points)
    check('travel: the record is as it was', away.vars['SQUAD_RM_77_64'] == 3 and away.vars['SQUAD_RMP_77'] == 5 and countVars(away, 'SQUAD_RM_77_') == 1)
    check('travel: its sheet shows them at once', fileText(SHEET):find('M|16000900|64|', 1, true) ~= nil)
    there:raiseMerit(128)
    M.pass(16000900, there, away, e2, 2015, true)
    check('travel: what it does there is in the record', away.vars['SQUAD_RM_77_128'] == 1 and away.vars['SQUAD_RMP_77'] == 4)

    -- home again: the passport brought the variables back under its number at home
    M.pass(16000001, bot, me, e, 2995, true) -- (its sheet is read now, so not again for half a minute)
    me.vars = { SQUAD_RMS_31 = 1, SQUAD_RMP_31 = 4, SQUAD_RM_31_64 = 3, SQUAD_RM_31_128 = 1, SQUAD_RM_310_66 = 2 }
    bot.locals = {} -- (it logs in again)
    M.pass(16000001, bot, me, e, 3000, true)
    check('home: its character at home has what it did abroad', bot.ups[128] == 1 and bot.ups[64] == 3 and bot.points == 4, bot.points)
    check('home: another mate\'s record is not this one\'s (mate 310 is not mate 31)', bot.ups[66] == nil and me.vars['SQUAD_RM_31_66'] == nil)
    check('home: its sheet shows it at once', fileText(SHEET):find('R|16000001|5|Humef|WAR|75|4|', 1, true) ~= nil, fileText(SHEET))

    -- a world with lower limits: it has what that world allows, and the record keeps the rest
    MAX[64] = 1
    local low = withVars(entity(11, 'Hurami', 1, 75))
    low.vars = { SQUAD_RMS_40 = 1, SQUAD_RMP_40 = 4, SQUAD_RM_40_64 = 3, SQUAD_RM_40_128 = 1 }
    local small = withVars(entity(16000950, 'Humef', 1, 75))
    local e3 = { owner = 11, name = 'Humef', mate = 40, built = 1, off = 0 }
    M.pass(16000950, small, low, e3, 4000, true)
    check('limits: it has what this world allows', small.ups[64] == 1 and small.ups[128] == 1 and small.points == 4)
    check('limits: the record keeps what the world cannot hold', low.vars['SQUAD_RM_40_64'] == 3)
    small.points = small.points + 2
    M.pass(16000950, small, low, e3, 4005, true)
    check('limits: and still takes what is earned there', low.vars['SQUAD_RMP_40'] == 6 and low.vars['SQUAD_RM_40_64'] == 3)
    MAX[64] = 8

    -- its character has MORE than the record (the record was lowered elsewhere): it comes down, the points are the record's
    local home2 = withVars(entity(12, 'Hurami', 1, 75))
    home2.vars = { SQUAD_RMS_50 = 1, SQUAD_RMP_50 = 9, SQUAD_RM_50_64 = 1 }
    local big = withVars(entity(16000960, 'Humef', 1, 75))
    big.points, big.ups = 0, { [64] = 3, [130] = 2 }
    local e4 = { owner = 12, name = 'Humef', mate = 50, built = 1, off = 0 }
    M.pass(16000960, big, home2, e4, 5000, true)
    check('down: a character with more than the record comes down to it', big.ups[64] == 1 and (big.ups[130] or 0) == 0 and big.points == 9, big.points)

    -- a map server without the calls: nothing is touched
    local old = withVars(entity(16000970, 'Humef', 1, 75))
    old.setMerits = nil
    old.points, old.ups = 2, { [64] = 2 }
    home2.vars = { SQUAD_RMS_50 = 1, SQUAD_RMP_50 = 9, SQUAD_RM_50_64 = 1 }
    M.pass(16000970, old, home2, e4, 6000, true)
    check('old server: without setMerits neither side is changed', old.ups[64] == 2 and old.points == 2 and home2.vars['SQUAD_RMP_50'] == 9 and
        old.locals['[RM]in'] == nil)

    -- a wish from the launcher is carried out on the record's merits, and lands in the record
    wish('1700000000001|16000001|5|130|+1')
    M.pass(16000001, bot, me, e, 7000, true)
    M.pass(16000001, bot, me, e, 7005, true)
    check('wish: a wish from the launcher is in the record too', bot.ups[130] == 1 and me.vars['SQUAD_RM_31_130'] == 1 and me.vars['SQUAD_RMP_31'] == 3,
        me.vars['SQUAD_RMP_31'])

    -- released for good and enlisted again: the same record
    M.forget(16000001)
    bot.ups, bot.points = {}, 0 -- (say its kept character lost them; it is still in the world)
    M.pass(16000001, bot, me, e, 1800000000, true) -- (a real time: the old wish is older than this stay)
    check('again: the record is as it was', me.vars['SQUAD_RM_31_64'] == 3 and me.vars['SQUAD_RM_31_130'] == 1 and me.vars['SQUAD_RMP_31'] == 3)
    check('again: enlisted again, it has its record', bot.ups[64] == 3 and bot.ups[130] == 1 and bot.points == 3, string.format('%s %s %s %s', tostring(bot.ups[64]), tostring(bot.ups[130]), tostring(bot.points), tostring(bot.locals['[RM]in'])))
end

os.remove(SHEET)
os.remove(WISHES)
print(string.format('%d passed, %d failed', passed, failed))
if failed > 0 then
    error('tests failed')
end
