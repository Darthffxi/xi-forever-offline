-- Gambits job expansion (2026-11-21): stand-in tests, no game, no server, no Ashita.
--   luajit test_gambits_jobexp.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--                                  <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <work folder> <server root>
-- What runs for real (Lua, executed): squad_jobs.lua (Rule Set analysis, Sneak/Trick Attack positioning, the weapon
-- skill hold's Lua side, song recipients, party roles, pet care), gambits_squad.lua (!gsq v6: MOD_LT, the new target,
-- content filters, catm "jm"), squad_rulesets.lua (MOD_LT checks), squad_ability_rules.lua (content), the addon's
-- squad_editor.lua (MOD_LT editing, advanced conditions, the job templates) - with the server's REAL enums
-- (effect, mod, magic, job_ability) and data tables, and stand-in entities.
-- What does NOT run here: the C++ (gambits_container.cpp, trust_controller.cpp, battle_entity.cpp). Section 9 holds
-- Lua SPECIFICATIONS of what the C++ is meant to do and reads the C++ source for the code shapes it relies on.
-- Gameplay is proven only in game.
local LUA_DIR, GAMBITS, JA_ENUM, ADDON_DIR, WORK, SERVER_ROOT = arg[1], arg[2], arg[3], arg[4], arg[5], arg[6]
assert(LUA_DIR and GAMBITS and JA_ENUM and ADDON_DIR and WORK and SERVER_ROOT,
       'usage: test_gambits_jobexp.lua lua-dir gambits.lua job_ability.lua addon-dir work-dir server-root')
package.path = ADDON_DIR .. '/?.lua;' .. package.path
local passed, failed = 0, 0
local function check(c, l) if c then passed = passed + 1 else failed = failed + 1; io.write('FAIL: ', l, '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function readAll(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local loadChunk = loadstring or load

-- ---------------------------------------------------------------- the server bits, from the server's own files
dofile(GAMBITS)
xi = rawget(_G, 'xi') or {}
dofile(SERVER_ROOT .. '/scripts/enum/effect.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/mod.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/magic.lua')
dofile(JA_ENUM)
xi.effectFlag = xi.effectFlag or { DISPELABLE = 1 }
xi.objType = { PC = 1, TRUST = 2 }
xi.msg = { channel = { SYSTEM_3 = 121 } }
xi.recast = { ABILITY = 1 }
xi.settings = { main = { RESTRICT_CONTENT = 1, ENABLE_COP = 1, ENABLE_ROTZ = 1, ENABLE_TOAU = 1, ENABLE_WOTG = 0, ENABLE_ABYSSEA = 0 } }
SquadOwnerMerit = function() return 0 end

-- the job expansion's map server (squad.cpp registers these); engineOff() is a v0.1.55 / batch xi_map
local function engine2On() SquadJobExpansionEngine = function() return 1 end end
local function engine2Off() SquadJobExpansionEngine = nil end
SquadRoleFilterEngine = function() return 1 end -- (0.3.3) the map server of this batch also reads role filters (the Basic Bard starter uses them)
SquadApplyWeaponSkills = function() return true end
GetSquadWeaponSkillIds = function() return {} end
engine2On()

-- abilities of switched-off content are not loaded (ability.cpp): GetAbility gives nil. Wings of the Goddess here.
local WOTG_ABILITIES = { [xi.ja.YONIN] = true, [xi.ja.INNIN] = true, [xi.ja.SEKKANOKI] = true, [xi.ja.PIANISSIMO] = true,
                         [xi.ja.FOOTWORK] = true }
local function wotgOn() return xi.settings.main.ENABLE_WOTG == 1 or xi.settings.main.RESTRICT_CONTENT == 0 end
GetAbility = function(id)
    if WOTG_ABILITIES[id] and not wotgOn() then return nil end
    return { id = id }
end

-- GetSpell(id):getSpellFamily() from the real spell data (name -> family by the family names the server has)
local SPELL_FAMILY = {}
do
    local fam = xi.magic.spellFamily
    local byName = { VALOR_MINUET = 'VALOR_MINUET', VALOR_MINUET_II = 'VALOR_MINUET', ADVANCING_MARCH = 'MARCH', VICTORY_MARCH = 'MARCH',
                     MAGES_BALLAD = 'MAGES_BALLAD', MAGES_BALLAD_II = 'MAGES_BALLAD', KNIGHTS_MINNE = 'KNIGHTS_MINNE',
                     BATTLEFIELD_ELEGY = 'ELEGY', FOE_REQUIEM = 'FOE_REQUIEM', CURE = 'CURE' }
    for spellName, famName in pairs(byName) do
        SPELL_FAMILY[xi.magic.spell[spellName]] = fam[famName]
    end
end
GetSpell = function(id) return { getSpellFamily = function() return SPELL_FAMILY[id] or 0 end } end

package.preload['modules/custom/lua/squad_rulesets'] = function() return dofile(LUA_DIR .. '/squad_rulesets.lua') end
package.preload['modules/custom/lua/squad_ability_rules'] = function() return dofile(LUA_DIR .. '/squad_ability_rules.lua') end
package.preload['modules/custom/lua/squad_ja_jobs_data'] = function() return dofile(LUA_DIR .. '/squad_ja_jobs_data.lua') end
package.preload['modules/custom/lua/squad_rulesets_store'] = function() return dofile(LUA_DIR .. '/squad_rulesets_store.lua') end
package.preload['modules/custom/lua/squad_spell_jobs_data'] = function() return dofile(LUA_DIR .. '/squad_spell_jobs_data.lua') end
package.preload['modules/custom/lua/squad_ws'] = function() return dofile(LUA_DIR .. '/squad_ws.lua') end
package.preload['modules/custom/lua/squad_rulesets_data'] = function() return { format = 'xifo-ruleset-store', version = 1, sets = {} } end
local R = require('modules/custom/lua/squad_rulesets')
local A = require('modules/custom/lua/squad_ability_rules')
local J = dofile(LUA_DIR .. '/squad_jobs.lua')

-- xi.squad.levelsFor from squad.lua itself (the catalog asks it for a mate's levels)
do
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local a = assert(src:find('local function jobLevel%('))
    local b = assert(src:find('\nxi%.squad%.levelsFor = levelsFor', a))
    xi.squad = xi.squad or {}
    xi.squad.levelsFor = assert(loadChunk('local SUB_UNLOCK_LEVEL = ' .. src:match('local SUB_UNLOCK_LEVEL = (%d+)')
        .. '\n' .. src:sub(a, b) .. '\nreturn levelsFor', '=squad.lua levelsFor'))()
end
squadScrollsOn = function() return false end
GetSquadUnlocks = function() return {} end

local function playerOf()
    local p = { cv = {}, lv = {}, printed = {}, party = {} }
    function p:getID() return 1 end
    function p:getCharVar(k) return self.cv[k] or 0 end
    function p:setCharVar(k, v) self.cv[k] = v end
    function p:getLocalVar(k) return self.lv[k] or 0 end
    function p:setLocalVar(k, v) self.lv[k] = v end
    function p:printToPlayer(text) self.printed[#self.printed + 1] = text end
    function p:getPartyWithTrusts() return self.party end
    function p:getMainLvl() return 75 end
    function p:getMainJob() return 1 end
    function p:hasJob() return true end
    function p:getObjType() return xi.objType.PC end
    return p
end

-- a stand-in battle entity (mate, enemy, pet)
local function ent(o)
    o = o or {}
    local e = { vars = {}, id = o.id or 1, job = o.job or 6, lvl = o.lvl or 75, tp = o.tp or 0, hpp = o.hpp or 100,
                effects = o.effects or {}, alive = o.alive ~= false, dist = o.dist or {}, behind = o.behind or false,
                target = o.target, master = o.master, recast = o.recast or {}, calls = {} }
    function e:getID() return self.id end
    function e:getLocalVar(k) return self.vars[k] or 0 end
    function e:setLocalVar(k, v) self.vars[k] = v end
    function e:getMainJob() return self.job end
    function e:getMainLvl() return self.lvl end
    function e:getSubJob() return self.sjob or 0 end
    function e:getSubLvl() return self.slvl or 0 end
    function e:isEngaged() return self.target ~= nil end
    function e:getTP() return self.tp end
    function e:getHPP() return self.hpp end
    function e:hasStatusEffect(id) return self.effects[id] == true end
    function e:getTarget() return self.target end
    function e:isAlive() return self.alive end
    function e:isBehind() return self.behind end
    function e:checkDistance(other) return self.dist[other:getID()] or 1 end
    function e:getMaster() return self.master end
    function e:hasRecast(_, id) return self.recast[id] == true end
    function e:petAttack(t) self.calls[#self.calls + 1] = { 'petAttack', t:getID() } end
    return e
end

local G = dofile(LUA_DIR .. '/gambits_squad.lua')
local srv = playerOf()
-- one mate per job of the expansion, level 75, no sub job (slot = index)
local JOB_IDS = { MNK = 2, BLM = 4, THF = 6, DRK = 8, BST = 9, BRD = 10, RNG = 11, SAM = 12, NIN = 13, DRG = 14, BLU = 16, COR = 17 }
local JOB_ORDER = { 'MNK', 'BLM', 'THF', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG', 'BLU', 'COR' }
local squad = {}
for i, job in ipairs(JOB_ORDER) do
    squad[i] = { slot = i, id = 100 + i, name = 'Mate' .. job, mjob = JOB_IDS[job], sjob = 0, jobs = { [JOB_IDS[job]] = { level = 75 } } }
end
GetSquad = function() return squad end
local function run(line) srv.printed = {}; G.handle(srv, line); return srv.printed end
local function F(line) return G.splitPlain(line, '|') end
local function catEntries(lines, kind)
    local out = {}
    for _, l in ipairs(lines) do
        local ff = F(l)
        if ff[3] == 'cat' and ff[5] == kind then for e in (ff[6] .. ','):gmatch('([^,]+),') do out[#out + 1] = e end end
    end
    return out
end
local function has(list, entry) for _, e in ipairs(list) do if e == entry then return true end end return false end
local function hasPrefix(list, prefix) for _, e in ipairs(list) do if e:sub(1, #prefix) == prefix then return true end end return false end
local function problems(rule) return table.concat(R.ruleProblems(rule), '; ') end

-- ================================================================= 1. MOD_LT: the shadow count condition (server side)
section('MOD_LT: Utsusemi shadows / Blink images below a number (squad_rulesets.lua, gambits_squad.lua)')
do
    check(ai.c.MOD_LT == 43, 'gambits.lua has MOD_LT = 43 (the same value as gambits_container.h)')
    check(xi.mod.UTSUSEMI ~= nil and xi.mod.BLINK ~= nil and xi.mod.STONESKIN == nil,
          'the real mod enum has UTSUSEMI and BLINK; there is no STONESKIN mod (its HP left is the effect\'s power)')
    local function rule(cond) return { id = 'r1', on = true, target = 'SELF', cond = cond, action = { 'spell', 'UTSUSEMI_NI' } } end
    check(problems(rule({ 'MOD_LT', { mod = 'UTSUSEMI', below = 2 } })) == '', 'MOD_LT { UTSUSEMI, below 2 } is a valid condition')
    check(problems(rule({ 'MOD_LT', { mod = 'BLINK', below = 1 } })) == '', 'MOD_LT { BLINK, below 1 } is valid')
    check(problems(rule({ 'MOD_LT', { mod = 'UTSUSEMI', below = 9 } })) ~= '', 'below 9 shadows is refused (1-7)')
    check(problems(rule({ 'MOD_LT', { mod = 'STONESKIN', below = 100 } })):find('only UTSUSEMI, BLINK', 1, true),
          'STONESKIN is refused with the reason: ' .. problems(rule({ 'MOD_LT', { mod = 'STONESKIN', below = 100 } })))
    check(problems(rule({ 'MOD_LT', { mod = 'DEF', below = 1 } })) ~= '', 'any other mod (DEF) is refused: a whitelist')
    check(problems(rule({ 'MOD_LT', 2 })):find('needs', 1, true), 'a bare number is refused')
    check(R.modArg({ mod = 'UTSUSEMI', below = 2 }) == xi.mod.UTSUSEMI + 2 * 65536,
          'the engine argument is mod id + below * 65536 (gambits_container.cpp: arg & 0xFFFF, arg >> 16)')
    check(R.modArg({ mod = 'STONESKIN', below = 2 }) == nil and R.modArg(nil) == nil, 'no engine argument for anything else')
    engine2Off()
    check(problems(rule({ 'MOD_LT', { mod = 'UTSUSEMI', below = 2 } })):find('needs the updated map server', 1, true),
          'on a xi_map without the job expansion MOD_LT is refused (the engine would not know condition 43)')
    engine2On()
    local wire = G.encodeRule({ id = 'r1', on = true, target = 'SELF', cond = { 'MOD_LT', { mod = 'UTSUSEMI', below = 2 } },
                                action = { 'spell', 'UTSUSEMI_NI' } }, 1)
    local back = G.decodeRule(wire, 1)
    check(wire == '1,SELF,MOD_LT,UTSUSEMI.2,,,s,UTSUSEMI_NI,' and type(back.cond[2]) == 'table' and back.cond[2].mod == 'UTSUSEMI'
          and back.cond[2].below == 2, 'the codec carries MOD_LT as "UTSUSEMI.2" both ways: ' .. tostring(wire))
    check(G.encodeRule({ id = 'r1', on = true, target = 'SELF', cond = { 'MOD_LT', { mod = 'UTSUSEMI', below = 2, extra = 1 } },
                         action = { 'spell', 'UTSUSEMI_NI' } }, 1) == nil, 'an argument with any other key is not carried (no silent loss)')
end

-- ================================================================= 2. the catalog: target, flags, content
section('catalog v6: Check Self -> Act on Enemy, catm "jm", content switched off')
do
    local o = run('hello 1')
    check(o[1] == 'GSQ|1|hello|12|32|120|64|live', 'hello: version 12 (capability words since 10) - ' .. tostring(o[1]))
    local t = catEntries(run('catm 2 9 jm'), 't')
    check(has(t, 'TRIGGER_SELF_ACTION_TARGET') and t[#t] == 'TRIGGER_SELF_ACTION_TARGET', 'the target TRIGGER_SELF_ACTION_TARGET is offered (last)')
    local cJM = catEntries(run('catm 3 9 jm'), 'c')
    local cJ = catEntries(run('catm 4 9 j'), 'c')
    local cPlain = catEntries(run('catm 5 9'), 'c')
    check(has(cJM, 'MOD_LT:m') and has(cJM, 'JA_ON_COOLDOWN:j'), 'catm "jm" (this addon): MOD_LT:m and JA_ON_COOLDOWN:j')
    check(not hasPrefix(cJ, 'MOD_LT') and has(cJ, 'JA_ON_COOLDOWN:j'), 'catm "j" (Gambits 0.2.1): no MOD_LT, so its catalog check still passes')
    local OLD_C = '^[A-Z][A-Z0-9_]*:[nrej][:%d]*$' -- (Gambits 0.2.1's entry check: one unknown kind rejects the whole catalog)
    local oldOk = true
    for _, e in ipairs(cJ) do oldOk = oldOk and e:match(OLD_C) ~= nil end
    for _, e in ipairs(cPlain) do oldOk = oldOk and e:match('^[A-Z][A-Z0-9_]*:[nre][:%d]*$') ~= nil end
    check(oldOk, 'every condition entry sent to an older addon is one it reads')
    engine2Off()
    check(not hasPrefix(catEntries(run('catm 6 9 jm'), 'c'), 'MOD_LT'), 'without the job expansion\'s xi_map MOD_LT is not offered')
    engine2On()

    -- content: Wings of the Goddess off (RESTRICT_CONTENT 1, ENABLE_WOTG 0)
    check(G.contentEnabled(nil) and G.contentEnabled('') and G.contentEnabled('ROTZ') and not G.contentEnabled('WOTG'),
          'contentEnabled: no tag = on; ROTZ on; WOTG off')
    local nin = catEntries(run('catm 7 9 jm'), 'j') -- slot 9 = NIN
    check(not hasPrefix(nin, 'YONIN:') and not hasPrefix(nin, 'INNIN:'), 'NIN with WotG off: no Yonin / Innin offered')
    local sam = catEntries(run('catm 8 8 jm'), 'j') -- slot 8 = SAM
    check(not hasPrefix(sam, 'SEKKANOKI:') and hasPrefix(sam, 'HASSO:'), 'SAM with WotG off: no Sekkanoki; Hasso (ToAU, on) stays')
    local brd = catEntries(run('catm 9 6 jm'), 'j') -- slot 6 = BRD
    check(not hasPrefix(brd, 'PIANISSIMO:'), 'BRD with WotG off: no Pianissimo')
    local mnk = catEntries(run('catm 10 1 jm'), 'j')
    check(not hasPrefix(mnk, 'FOOTWORK:') and hasPrefix(mnk, 'CHAKRA:'), 'MNK with WotG off: no Footwork; Chakra stays')
    local fams = catEntries(run('catm 11 2 jm'), 'f')
    check(not has(fams, 'CURA') and not has(fams, 'ESUNA') and not has(fams, 'REPOSE') and has(fams, 'CURE') and has(fams, 'UTSUSEMI')
          and has(fams, 'VALOR_MINUET') and has(fams, 'DRAIN') and has(fams, 'ELEGY') and has(fams, 'FOE_REQUIEM'),
          'families: Cura/Esuna/Repose (WotG) left out; Cure, Utsusemi, Minuet, Drain, Elegy, Requiem offered')
    local okA, whyA = pcall(A.reason, { job = 13, level = 75, subJob = 0, subLevel = 0 }, xi.ja.YONIN, 'YONIN')
    check(okA and type(whyA) == 'string' and whyA:find('switched off', 1, true), 'U13: Yonin is refused for a NIN 75 with WotG off: ' .. tostring(whyA))
    xi.settings.main.ENABLE_WOTG = 1
    nin = catEntries(run('catm 12 9 jm'), 'j')
    fams = catEntries(run('catm 13 2 jm'), 'f')
    check(hasPrefix(nin, 'YONIN:') and hasPrefix(nin, 'INNIN:') and has(fams, 'CURA'), 'WotG on again: Yonin, Innin and Cura are back')
    xi.settings.main.ENABLE_WOTG = 0
    -- spells: Stun is a Rise of the Zilart spell (content tag ROTZ in sql/spell_list.sql)
    local drk = catEntries(run('catm 14 4 jm'), 's')
    check(hasPrefix(drk, 'STUN:'), 'DRK: Stun offered with RotZ on')
    xi.settings.main.ENABLE_ROTZ = 0
    drk = catEntries(run('catm 15 4 jm'), 's')
    check(not hasPrefix(drk, 'STUN:') and hasPrefix(drk, 'DRAIN:'), 'RotZ off: Stun left out, Drain (no tag) stays')
    xi.settings.main.ENABLE_ROTZ = 1
    local spells = dofile(LUA_DIR .. '/squad_spell_jobs_data.lua')
    local tagged, stunTag = 0, nil
    for id, row in pairs(spells.spells) do
        if row.ct then tagged = tagged + 1 end
        if row[1] == 'STUN' then stunTag = row.ct end
    end
    check(spells.version == 3 and tagged > 100 and stunTag == 'ROTZ', string.format('spell data v3 carries content tags (%d spells, Stun %s)', tagged, tostring(stunTag)))
end

-- ================================================================= 3. what a Rule Set asks for (J.analyse)
section('squad_jobs.analyse: SA/TA management, the weapon skill hold, songs by role')
do
    local function sv(r) return G.decodeRule(r, 1) end
    local mob = ent({ id = 501, job = 6 })
    J.analyse(mob, { sv('1,SELF,NOT_STATUS,SNEAK_ATTACK,,,j,SNEAK_ATTACK,') })
    check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 1 and mob:getLocalVar('SQUAD_SATA_WSHOLD') == 0,
          'a rule with Sneak Attack: managed by Gambits; no TP condition: no weapon skill hold')
    J.analyse(mob, { sv('1,SELF,TP_GTE,1000,NOT_STATUS,TRICK_ATTACK,j,TRICK_ATTACK,') })
    check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 1 and mob:getLocalVar('SQUAD_SATA_WSHOLD') == 1,
          'Trick Attack with TP at least 1000: managed, and the weapon skill may wait for it (opt-in by the rule)')
    J.analyse(mob, { sv('0,SELF,TP_GTE,1000,,,j,SNEAK_ATTACK,') })
    check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 0 and mob:getLocalVar('SQUAD_SATA_WSHOLD') == 0, 'a switched-off rule asks for nothing')
    mob:setLocalVar('SQUAD_SATA_REQ', 44); mob:setLocalVar('SQUAD_WS_HOLD_UNTIL', 99)
    J.analyse(mob, nil)
    check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 0 and mob:getLocalVar('SQUAD_SATA_REQ') == 0 and mob:getLocalVar('SQUAD_WS_HOLD_UNTIL') == 0,
          'no Rule Set (job rules): every var cleared - squadThiefTick decides on its own, as in v0.1.55')
    engine2Off()
    J.analyse(mob, { sv('1,SELF,TP_GTE,1000,,,j,SNEAK_ATTACK,') })
    check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 0, 'without the job expansion\'s xi_map nothing is set (the C++ that reads it is not there)')
    engine2On()

    local bard = ent({ id = 502, job = 10 })
    J.analyse(bard, { sv('1,MELEE,NOT_STATUS,MINUET,,,f,VALOR_MINUET,'), sv('1,CASTER,NOT_STATUS,BALLAD,,,f,MAGES_BALLAD,'),
                      sv('1,PARTY,NOT_STATUS,PAEON,,,f,ARMYS_PAEON,'), sv('1,TARGET,NOT_STATUS,ELEGY,,,f,ELEGY,') })
    check(bard:getLocalVar('SQUAD_SONG_ROLES') == 1, 'songs for roles: SQUAD_SONG_ROLES on (battle_entity.cpp filters the recipients)')
    local war, whm, pld, rng = ent({ id = 601, job = 1 }), ent({ id = 602, job = 3 }), ent({ id = 603, job = 7 }), ent({ id = 604, job = 11 })
    local minuet, ballad, paeon = xi.magic.spell.VALOR_MINUET, xi.magic.spell.MAGES_BALLAD, xi.magic.spell.ARMYS_PAEON
    check(J.songRecipient(bard, war, minuet) and not J.songRecipient(bard, whm, minuet) and not J.songRecipient(bard, pld, minuet)
          and not J.songRecipient(bard, rng, minuet), 'Minuet for Melee: WAR gets it; PLD (Tank by job since 2026-12-01), WHM and RNG do not')
    check(J.songRecipient(bard, whm, ballad) and not J.songRecipient(bard, war, ballad), 'Ballad for Mage: WHM yes, WAR no')
    check(J.songRecipient(bard, war, paeon) and J.songRecipient(bard, whm, paeon), 'Paeon for Party: everyone, as before')
    check(J.songRecipient(bard, war, xi.magic.spell.VICTORY_MARCH), 'a song the rules do not name (March): everyone, as before')
    rng:setLocalVar('SQUAD_ROLE', 2)
    whm:setLocalVar('SQUAD_ROLE', 2)
    check(J.songRecipient(bard, rng, minuet) and J.songRecipient(bard, whm, minuet) and not J.songRecipient(bard, whm, ballad),
          'party role override: an RNG and a WHM set to melee get Minuet; the WHM no longer counts as a mage')
    local plain = ent({ id = 503, job = 10 })
    J.analyse(plain, { sv('1,PARTY,NOT_STATUS,MINUET,,,f,VALOR_MINUET,') })
    check(plain:getLocalVar('SQUAD_SONG_ROLES') == 0 and J.songRecipient(plain, whm, minuet), 'a Bard singing for the party: no filtering at all')
    check(xi.squad.songRecipient(bard, war, minuet) == true and xi.squad.songRecipient(bard, nil, minuet) == true,
          'the global wrapper battle_entity.cpp calls: the same answer; a missing target never takes a song away')
    local broken = { getID = function() error('boom') end }
    check(xi.squad.songRecipient(broken, war, minuet) == true, 'an error inside never takes a song away')
end

-- ================================================================= 4. party roles (!squad partyrole)
section('party roles: !squad partyrole and the engine\'s role local var')
do
    local said = {}
    -- (2026-11-21) the REAL findMate from squad.lua (it compares mate.slot, a number, with its argument) and the real
    -- dispatch: chat arguments arrive as strings ('sssss'). The earlier stand-in compared strings and hid the bug.
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local fa = assert(src:find('local function findMate%(squad, slot%)'))
    local fb = assert(src:find('\nend\n', fa, true))
    local realFindMate = assert(loadChunk(src:sub(fa, fb + 4) .. '\nreturn findMate', '=squad.lua findMate'))()
    check(src:find("parameters = 'sssss'", 1, true) ~= nil, 'squad.lua\'s !squad takes string arguments (cmdprops sssss)')
    -- (0.4.21, Gambits-only plan: roles only in Gambits) the chat command only points to the editor's Party roles; the
    -- setter itself (J.partyRoleCommand / J.setRole, tested below) is what the editor's prs request uses
    check(src:find('J.partyRoleCommand(player, squad, arg1, arg2', 1, true) == nil
          and src:find("say(player, 'Party roles are set in Gambits now:", 1, true) ~= nil,
          'squad.lua: !squad partyrole no longer sets a role, it points to Gambits (Party roles)')
    check(realFindMate({ { slot = 2, name = 'X' } }, '2') == nil and realFindMate({ { slot = 2, name = 'X' } }, 2) ~= nil,
          'the real findMate finds slot 2 by the NUMBER 2, not by the string "2" (the cause of the bug)')
    local h = { say = function(_, text) said[#said + 1] = text end, findMate = realFindMate }
    local p = playerOf()
    -- slots as GetSquad gives them (numbers, not 1..n: a gap after a deleted mate)
    local sq = { { slot = 1, id = 11, name = 'Rook' }, { slot = 2, id = 12, name = 'Dame' }, { slot = 4, id = 14, name = 'Testwar' } }
    J.partyRoleCommand(p, sq, '1', 'tank', h)
    check(p.cv.SQUAD_PROLE_11 == 1 and said[#said]:find('Rook counts as tank', 1, true), 'slot "1" (a chat string) -> tank, stored per mate: ' .. said[#said])
    J.partyRoleCommand(p, sq, '4', 'mage', h)
    check(p.cv.SQUAD_PROLE_14 == 3 and said[#said]:find('Testwar counts as mage', 1, true), 'slot "4" after a gap -> Testwar, mage')
    J.partyRoleCommand(p, sq, 'Dame', 'melee', h)
    check(p.cv.SQUAD_PROLE_12 == 2 and said[#said]:find('Dame counts as melee', 1, true), 'a name: Dame -> melee')
    J.partyRoleCommand(p, sq, 'testWAR', 'ranged', h)
    check(p.cv.SQUAD_PROLE_14 == 4, 'a name in any case: testWAR -> Testwar, ranged')
    J.partyRoleCommand(p, sq, 'TESTWAR', 'MAGE', h)
    check(p.cv.SQUAD_PROLE_14 == 3, 'upper case name and role: TESTWAR MAGE -> mage')
    local before = { p.cv.SQUAD_PROLE_11, p.cv.SQUAD_PROLE_12, p.cv.SQUAD_PROLE_14 }
    local function unchanged() return p.cv.SQUAD_PROLE_11 == before[1] and p.cv.SQUAD_PROLE_12 == before[2] and p.cv.SQUAD_PROLE_14 == before[3] end
    J.partyRoleCommand(p, sq, '9', 'melee', h)
    check(unchanged() and said[#said - 1]:find('No squad mate 9 (see !squad list)', 1, true) and said[#said]:find('<slot|name|me>', 1, true),
          'an unknown slot is refused, with where to look and the usage; nothing stored')
    J.partyRoleCommand(p, sq, '3', 'melee', h)
    check(unchanged() and said[#said - 1]:find('No squad mate 3', 1, true), 'the gap slot 3 (no mate) is refused')
    J.partyRoleCommand(p, sq, 'Bob', 'melee', h)
    check(unchanged() and said[#said - 1]:find('No squad mate Bob', 1, true), 'an unknown name is refused')
    J.partyRoleCommand(p, sq, 'Test', 'melee', h)
    check(unchanged(), 'a partial name is not a match (exact name only, as the other !squad commands)')
    J.partyRoleCommand(p, sq, '2', 'support', h)
    check(unchanged() and said[#said]:find('<slot|name|me> tank|melee|mage|ranged|healer|auto', 1, true), 'an unknown role is refused with the usage (healer is a role since 2026-12-03)')
    J.partyRoleCommand(p, sq, 'me', 'ranged', h)
    check(p.cv.SQUAD_PROLE_ME == 4 and p.lv.SQUAD_ROLE == 4 and unchanged(), 'me -> ranged, stored and live; the mates untouched')
    J.partyRoleCommand(p, sq, 'ME', 'auto', h)
    check(p.cv.SQUAD_PROLE_ME == 0 and p.lv.SQUAD_ROLE == 0, 'ME (any case) -> auto')
    J.partyRoleCommand(p, sq, 'me', 'ranged', h)
    J.partyRoleCommand(p, sq, nil, nil, h)
    local list = said[#said - 3] -- (the list, the usage, the auto note, the Squad Role note)
    check(list:find('you ranged', 1, true) and list:find('[1] Rook tank', 1, true) and list:find('[2] Dame melee', 1, true)
          and list:find('[4] Testwar mage', 1, true), 'the list shows each mate\'s slot: ' .. list)
    check(said[#said - 2]:find('<slot|name|me>', 1, true) and said[#said - 2]:find('!squad list', 1, true) and #said[#said - 2] <= 140,
          'the usage explains <slot|name|me> and points to !squad list (fits a chat line): ' .. said[#said - 2])
    -- a role set by slot reaches the engine and a role-song Bard (BRD role-override test)
    local whmMate = ent({ id = 703, job = 3, master = p })
    whmMate:setLocalVar('SQUAD_ID', 14)
    J.partyRoleCommand(p, sq, '4', 'melee', h)
    J.applyRoles(whmMate)
    local bard = ent({ id = 704, job = 10 })
    J.analyse(bard, { G.decodeRule('1,MELEE,NOT_STATUS,MINUET,,,f,VALOR_MINUET,', 1), G.decodeRule('1,CASTER,NOT_STATUS,BALLAD,,,f,MAGES_BALLAD,', 2) })
    check(whmMate:getLocalVar('SQUAD_ROLE') == 2 and J.songRecipient(bard, whmMate, xi.magic.spell.VALOR_MINUET)
          and not J.songRecipient(bard, whmMate, xi.magic.spell.MAGES_BALLAD), 'a WHM mate set to melee by slot: gets Minuet, no Ballad')
    J.partyRoleCommand(p, sq, 'testwar', 'mage', h)
    J.applyRoles(whmMate)
    check(whmMate:getLocalVar('SQUAD_ROLE') == 3 and J.songRecipient(bard, whmMate, xi.magic.spell.MAGES_BALLAD)
          and not J.songRecipient(bard, whmMate, xi.magic.spell.VALOR_MINUET), 'set to mage by name: Ballad, no Minuet')
    J.partyRoleCommand(p, sq, '4', 'auto', h)
    J.partyRoleCommand(p, sq, '1', 'tank', h)
    local mob = ent({ id = 701, job = 1, master = p })
    mob:setLocalVar('SQUAD_ID', 11)
    J.applyRoles(mob)
    check(mob:getLocalVar('SQUAD_ROLE') == 1 and p.lv.SQUAD_ROLE == 4, 'applyRoles: the mate and you get the stored roles')
    J.partyRoleCommand(p, sq, '1', 'auto', h)
    J.applyRoles(mob)
    check(mob:getLocalVar('SQUAD_ROLE') == 0 and J.inRole(mob, 2) and not J.inRole(mob, 1), 'auto: back to the main job (WAR = melee, not tank)')
    local pld = ent({ id = 702, job = 7 })
    check(J.inRole(pld, 1) and not J.inRole(pld, 2) and not J.inRole(pld, 3), 'a PLD by job: tank only (one role per job since 2026-12-01)')
    pld:setLocalVar('SQUAD_ROLE', 3)
    check(J.inRole(pld, 3) and not J.inRole(pld, 1), 'a PLD set to mage: only mage')
end

-- ================================================================= 4b. party roles: one setter, at once, effective roles
section('party roles: J.setRole (UI and chat), live for your own summoned mate, auto vs set, the Aldric case')
do
    -- every job's auto targets: the same groups as J.inRole (and the engine, checked against the C++ source below)
    -- (2026-12-01, the owner) one role per job: PLD / RUN tank, BLU mage
    local want = { [1] = 'M', [2] = 'M', [3] = 'CH', [4] = 'C', [5] = 'C', [6] = 'M', [7] = 'T', [8] = 'M', [9] = 'M', [10] = 'C',
                   [11] = 'R', [12] = 'M', [13] = 'M', [14] = 'M', [15] = 'C', [16] = 'C', [17] = 'R', [18] = 'M', [19] = 'M',
                   [20] = 'C', [21] = 'C', [22] = 'T' }
    local bad, agree = {}, true
    for job, letters in pairs(want) do
        if J.autoTargets(job) ~= letters then bad[#bad + 1] = job .. '=' .. J.autoTargets(job) end
        local e = ent({ job = job })
        for i, l in ipairs(J.TARGET_LETTER) do
            agree = agree and (J.inRole(e, i) == (string.find(letters, l, 1, true) ~= nil))
        end
    end
    check(#bad == 0, 'autoTargets for all 22 jobs: WAR M, PLD T, RUN T, BLU C, COR R ... ' .. table.concat(bad, ' '))
    check(agree, 'autoTargets agrees with J.inRole for every job and role (role auto)')
    check(J.effectiveTargets(0, 7) == 'T' and J.effectiveTargets(1, 7) == 'T' and J.effectiveTargets(1, 1) == 'T'
          and J.effectiveTargets(2, 7) == 'M' and J.effectiveTargets(3, 1) == 'C' and J.effectiveTargets(21, 22) == 'TC'
          and J.effectiveTargets(16, 16) == 'C', 'effectiveTargets: auto PLD = Tank; a set role replaces the job; 21 = Tank + Mage; 16 alone = by job')
    check(J.roleText(0, 1) == 'by job (melee)' and J.roleText(0, 7) == 'by job (tank)' and J.roleText(3, 1) == 'mage (set)'
          and J.roleText(21, 22) == 'tank + mage (set)',
          'chat text: "by job (melee)", "by job (tank)", "mage (set)", "tank + mage (set)"')
    check(J.parseRoles({ 'tank', 'mage' }) == 21 and J.parseRoles({ 'tank,mage' }) == 21 and J.parseRoles({ 'mage' }) == 3
          and J.parseRoles({ 'auto' }) == 0 and J.parseRoles({ 'tank', 'x' }) == nil and J.validRole(21) and not J.validRole(16)
          and not J.validRole(6) and J.validRole(5) and J.parseRoles({ 'healer' }) == 5 and J.parseRoles({ 'mage', 'healer' }) == 36,
          'several roles: "tank mage" = 16 + 1 + 4; one role stays 1-5 (5 healer, 2026-12-03); mage + healer = 36; auto 0; bad words refused')
    -- the C++ groups (the engine) are the Lua groups
    local src = SERVER_ROOT .. '/src/map/ai/helpers/'
    local gc, gh = readAll(src .. 'gambits_container.cpp'), readAll(src .. 'gambits_container.h')
    local function setOf(name)
        local body = gh and gh:match('std::set<xi::Job> ' .. name .. ' = {(.-)};')
        local s = {}
        for j in string.gmatch(body or '', 'xi::Job::(%u+)') do s[j] = true end
        return s
    end
    local JOBID = { WAR = 1, MNK = 2, WHM = 3, BLM = 4, RDM = 5, THF = 6, PLD = 7, DRK = 8, BST = 9, BRD = 10, RNG = 11, SAM = 12, NIN = 13,
                    DRG = 14, SMN = 15, BLU = 16, COR = 17, PUP = 18, DNC = 19, SCH = 20, GEO = 21, RUN = 22 }
    -- (2026-12-01) the engine's one role per job is squad_party_role.h ByJob: each job's case sits under the same role here
    local ph = readAll(src .. 'squad_party_role.h') or ''
    local byJob = ph:match('constexpr auto ByJob%(.-%)(.-)\n}') or ''
    local roleOfCase, pending = {}, {}
    for line in string.gmatch(byJob, '[^\n]+') do
        local n = line:match('case (%d+):')
        if n then pending[#pending + 1] = tonumber(n) end
        local r = line:match('return (%a+);') or (line:match('return Mage | Healer;') and 'MageHealer')
        if r then
            for _, id in ipairs(pending) do roleOfCase[id] = r end
            pending = {}
        end
    end
    local LETTER_OF = { Tank = 'T', Mage = 'C', Ranged = 'R', MageHealer = 'CH' } -- (2026-12-03: a WHM is Mage and Healer)
    local same = next(roleOfCase) ~= nil
    for _, id in pairs(JOBID) do
        same = same and ((LETTER_OF[roleOfCase[id] or ''] or 'M') == want[id])
    end
    check(same and gc and gc:find('return squad::partyrole::Has(squadRole(', 1, true) and gc:find('InRole(PMember, squad::partyrole::Tank)', 1, true),
          'the C++ roles are the Lua roles: squad_party_role.h ByJob, and the targets read InRole')
    check(gc and gc:find('GetLocalVar("SQUAD_ROLE")', 1, true), 'the engine reads the live SQUAD_ROLE (so setting it on a summoned mate works at once)')

    -- the setter: a summoned mate of yours (master = you) gets it at once; one of another character with the same SQUAD_ID does not
    local p = playerOf()
    xi.objType = xi.objType or { PC = 1, TRUST = 2 }
    local function trust(o)
        local e = ent(o)
        function e:getObjType() return xi.objType.TRUST end
        e:setLocalVar('SQUAD_ID', o.squadId)
        return e
    end
    local dual = playerOf()
    function dual:getID() return 2 end
    local aldric = trust({ id = 801, job = 1, lvl = 20, master = p, squadId = 21 })
    local lyra = trust({ id = 802, job = 3, lvl = 30, master = p, squadId = 22 })
    local other = trust({ id = 803, job = 1, master = dual, squadId = 21 })
    p.party = { p, aldric, lyra, dual, other }
    check(J.ownTrust(p, 21) == aldric and J.ownTrust(dual, 21) == nil and J.ownTrust(p, 99) == nil, 'ownTrust: only a trust whose master is you')
    local st = J.setRole(p, { id = 21, slot = 1, name = 'Aldric', mjob = 1 }, 1)
    check(st and st.set == 1 and st.live == 1 and st.out and aldric:getLocalVar('SQUAD_ROLE') == 1 and other:getLocalVar('SQUAD_ROLE') == 0,
          'setRole on your summoned Aldric: stored and live at once; the other character\'s mate (same SQUAD_ID) untouched')
    st = J.setRole(p, { id = 23, slot = 3, name = 'Hild', mjob = 7 }, 3)
    check(st and st.set == 3 and st.live == nil and not st.out and p.cv.SQUAD_PROLE_23 == 3, 'setRole on a mate not out: stored only (from the next call)')
    st = J.setRole(p, nil, 4)
    check(st and st.set == 4 and st.live == 4 and p.lv.SQUAD_ROLE == 4, 'setRole on you: stored and live')
    st = J.setRole(p, { id = 21, slot = 1, name = 'Aldric', mjob = 1 }, 0)
    check(st and st.set == 0 and st.live == 0 and aldric:getLocalVar('SQUAD_ROLE') == 0, 'back to auto on a summoned mate: stored 0 and live 0 at once')
    local snap = p.cv.SQUAD_PROLE_21
    for _, v in ipairs({ 6, -1, 1.5, 'tank', nil }) do
        local r, why = J.setRole(p, { id = 21 }, v)
        check(r == nil and why ~= nil and p.cv.SQUAD_PROLE_21 == snap, 'setRole refuses ' .. tostring(v) .. ' and writes nothing')
    end

    -- the chat command uses the same setter: "now" when out, "from the next call" when not
    local said = {}
    local h = { say = function(_, text) said[#said + 1] = text end, findMate = function(sq, slot) for _, m in ipairs(sq) do if m.slot == slot then return m end end end }
    local sq = { { slot = 1, id = 21, name = 'Aldric', mjob = 1 }, { slot = 3, id = 23, name = 'Hild', mjob = 7 } }
    J.partyRoleCommand(p, sq, '1', 'tank', h)
    check(said[#said] == 'Aldric counts as tank for Rule Sets now.' and aldric:getLocalVar('SQUAD_ROLE') == 1, 'chat partyrole 1 tank while out: "now", live at once')
    J.partyRoleCommand(p, sq, '3', 'melee', h)
    check(said[#said] == 'Hild counts as melee for Rule Sets from the next call.' and p.cv.SQUAD_PROLE_23 == 2, 'chat partyrole for a mate not out: "from the next call"')
    J.partyRoleCommand(p, sq, '1', 'auto', h)
    check(aldric:getLocalVar('SQUAD_ROLE') == 0 and p.cv.SQUAD_PROLE_21 == 0, 'chat partyrole 1 auto: live and stored back to auto')
    J.partyRoleCommand(p, sq, nil, nil, h)
    check(said[#said - 3]:find('[1] Aldric by job (melee)', 1, true) and said[#said - 3]:find('[3] Hild melee (set)', 1, true)
          and said[#said]:find('Squad menu\'s Role', 1, true), 'chat list: "[1] Aldric by job (melee)", "[3] Hild melee (set)", and the Squad Role note')
    for _, l in ipairs(said) do check(#l <= 140 or l:find('Party roles', 1, true), 'a chat line fits (' .. #l .. ')') end
    -- the !squad role hint (the Squad AI Role itself is not changed by party roles)
    check(J.squadRoleHint(p, sq[1], 'tank', '1'):find('!squad partyrole 1 tank', 1, true), '!squad role 1 tank on a WAR (auto): the hint')
    p.cv.SQUAD_PROLE_21, p.cv.SQUAD_PROLE_23 = 1, 0
    check(J.squadRoleHint(p, sq[1], 'tank', '1') == nil and J.squadRoleHint(p, sq[2], 'tank', '3') == nil and J.squadRoleHint(p, sq[1], 'healer', '1') == nil,
          'no hint when it already counts as tank (set, or PLD by job on auto), or for another Role')
    p.cv.SQUAD_PROLE_23 = 2
    check(J.squadRoleHint(p, sq[2], 'tank', '3') ~= nil, 'a PLD whose party role is melee: the hint (it is not a Tank target now)')
    p.cv.SQUAD_PROLE_21 = 0

    -- the Aldric case: WAR 20 out, a WHM's Rule Set "Tank -> missing Regen -> Regen". The Tank target is the engine's rule
    -- (J.inRole(member, 1) = role 1, or role 0 and PLD/RUN); nobody else in the party is PLD/RUN.
    local function tanks()
        local out = {}
        for _, m in ipairs({ aldric, lyra }) do if J.inRole(m, 1) then out[#out + 1] = m:getID() end end
        return out
    end
    check(#tanks() == 0, 'Aldric: WAR on auto is not a Tank target (no Regen for the Tank rule)')
    J.setRole(p, { id = 21, slot = 1, name = 'Aldric', mjob = 1 }, 1)
    check(#tanks() == 1 and tanks()[1] == 801 and not J.inRole(aldric, 2),
          'set to tank while out: Aldric is the Tank target AT ONCE (no recall), and no longer Melee')
    J.setRole(p, { id = 21, slot = 1, name = 'Aldric', mjob = 1 }, 0)
    check(#tanks() == 0 and J.inRole(aldric, 2), 'back to auto: not a Tank target again, Melee again')
    -- a respawn keeps the stored role (applyRoles unchanged)
    J.setRole(p, { id = 21, slot = 1, name = 'Aldric', mjob = 1 }, 1)
    aldric:setLocalVar('SQUAD_ROLE', 0)
    J.applyRoles(aldric)
    check(aldric:getLocalVar('SQUAD_ROLE') == 1, 'a new call (applyRoles) gives Aldric the stored tank again')
    -- Bard role songs follow the live role at once: "Tank -> March", "Melee -> Minuet"
    local bard = ent({ id = 805, job = 10 })
    J.analyse(bard, { G.decodeRule('1,TANK,NOT_STATUS,MARCH,,,f,MARCH,', 1), G.decodeRule('1,MELEE,NOT_STATUS,MINUET,,,f,VALOR_MINUET,', 2) })
    check(J.songRecipient(bard, aldric, xi.magic.spell.ADVANCING_MARCH) and not J.songRecipient(bard, aldric, xi.magic.spell.VALOR_MINUET),
          'Aldric set to tank: gets the Tank song (March), not the Melee one (Minuet)')
    J.setRole(p, { id = 21, slot = 1, name = 'Aldric', mjob = 1 }, 0)
    check(not J.songRecipient(bard, aldric, xi.magic.spell.ADVANCING_MARCH) and J.songRecipient(bard, aldric, xi.magic.spell.VALOR_MINUET),
          'back to auto (no recall): the Melee song again, not the Tank one')
end

-- ================================================================= 5. Sneak Attack / Trick Attack under the Rule Set
section('THF: Gambits decides SA/TA, the squad positions (J.thiefManaged)')
do
    local now = 1000
    local tank = ent({ id = 2, job = 7 })
    local enemy = ent({ id = 50, target = tank })
    local thf = ent({ id = 3, job = 6 })
    thf:setLocalVar('SQUAD_SATA_MANAGED', 1)
    local function ask(id, at) thf:setLocalVar('SQUAD_SATA_REQ', id); thf:setLocalVar('SQUAD_SATA_REQ_AT', at or now) end
    check(J.thiefManaged(thf, 75, enemy, now) == 0 and thf:getLocalVar('SQUAD_SATA_READY') == 0, 'no request: no flank, nothing ready')
    ask(J.SA)
    check(J.thiefManaged(thf, 75, enemy, now) == 1 and thf:getLocalVar('SQUAD_SATA_READY') == 0 and thf:getLocalVar('SQUAD_SATA_TGT') == 50,
          'Sneak Attack asked for: move behind the enemy (flank 1), not ready yet, the target remembered')
    thf.behind, thf.dist[50] = true, 2
    check(J.thiefManaged(thf, 75, enemy, now + 1) == 1 and thf:getLocalVar('SQUAD_SATA_READY') == J.SA, 'behind it within 4: ready (the engine may use it)')
    local other = ent({ id = 51, target = tank })
    J.thiefManaged(thf, 75, other, now + 2)
    check(thf:getLocalVar('SQUAD_SATA_REQ') == 0 and thf:getLocalVar('SQUAD_SATA_READY') == 0, 'the target changed: the request is cancelled')
    ask(J.SA, now)
    thf:setLocalVar('SQUAD_SATA_TGT', 0)
    thf.behind = false
    J.thiefManaged(thf, 75, enemy, now + 9)
    check(thf:getLocalVar('SQUAD_SATA_REQ') == 0 and thf:getLocalVar('SQUAD_SATA_BLOCK') == now + 9 + J.BACKOFF_SECS,
          'not in place after 8 s: cancelled, and new requests wait 10 s (no endless retries)')
    ask(J.SA, now + 10)
    J.thiefManaged(thf, 75, enemy, now + 10)
    check(thf:getLocalVar('SQUAD_SATA_REQ') == 0, 'a request during the wait is cancelled at once')
    thf:setLocalVar('SQUAD_SATA_BLOCK', 0)
    enemy.target = thf
    ask(J.SA, now + 30)
    J.thiefManaged(thf, 75, enemy, now + 30)
    check(thf:getLocalVar('SQUAD_SATA_REQ') == 0 and thf:getLocalVar('SQUAD_SATA_BLOCK') > 0, 'the THF has the enemy\'s attention: Sneak Attack cannot be placed - cancelled')
    enemy.target = tank
    thf:setLocalVar('SQUAD_SATA_BLOCK', 0)
    ask(J.SA, now + 40)
    J.thiefManaged(thf, 14, enemy, now + 40)
    check(thf:getLocalVar('SQUAD_SATA_REQ') == 0, 'level 14 (Level Sync below 15): Sneak Attack cancelled')
    thf:setLocalVar('SQUAD_SATA_BLOCK', 0)
    ask(J.TA, now + 50)
    local f = J.thiefManaged(thf, 75, enemy, now + 50)
    check(f == 2 and thf:getLocalVar('SQUAD_SATA_READY') == 0, 'Trick Attack: move behind the tank (flank 2)')
    thf.dist[2], thf.dist[50] = 1, 3
    tank.dist[50] = 1; enemy.dist[2] = 1; enemy.dist[3] = 3
    J.thiefManaged(thf, 75, enemy, now + 51)
    check(thf:getLocalVar('SQUAD_SATA_READY') == J.TA, 'close behind the tank, the tank nearer the enemy: Trick Attack ready')
    enemy.target = nil
    thf:setLocalVar('SQUAD_SATA_BLOCK', 0)
    ask(J.TA, now + 60)
    J.thiefManaged(thf, 75, enemy, now + 60)
    check(thf:getLocalVar('SQUAD_SATA_REQ') == 0, 'no one else holds the enemy (no TA partner): Trick Attack cancelled')
    enemy.target = tank
    thf:setLocalVar('SQUAD_SATA_BLOCK', 0)
    ask(J.SA, now + 70)
    thf.effects[xi.effect.SNEAK_ATTACK] = true
    check(J.thiefManaged(thf, 75, enemy, now + 70) == 1 and thf:getLocalVar('SQUAD_SATA_REQ') == 0,
          'Sneak Attack is on: keep the place behind until the hit uses it; the request is done')
    thf.effects[xi.effect.SNEAK_ATTACK] = nil
    ask(J.SA, now + 80)
    J.thiefManaged(thf, 75, nil, now + 80)
    check(thf:getLocalVar('SQUAD_SATA_REQ') == 0 and thf:getLocalVar('SQUAD_SATA_BLOCK') == 0, 'the enemy died / no target: cancelled, no wait')
    ask(J.SA, now + 85)
    thf.recast[J.SA] = true
    check(J.thiefManaged(thf, 75, enemy, now + 85) == 0 and thf:getLocalVar('SQUAD_SATA_REQ') == 0 and thf:getLocalVar('SQUAD_SATA_BLOCK') == 0,
          'Sneak Attack on recast (by ability id, as trusts keep it): no flank, the request is dropped without a wait')
    thf.recast[J.SA] = nil

    -- the weapon skill hold's Lua side (the hold itself is HoldWeaponSkill in gambits_container.cpp)
    thf:setLocalVar('SQUAD_SATA_WSHOLD', 1)
    thf.tp = 1500
    thf:setLocalVar('SQUAD_WS_HOLD_UNTIL', now + 100 + 8) -- (started at now + 100)
    J.thiefManaged(thf, 75, enemy, now + 103)
    check(thf:getLocalVar('SQUAD_WS_HOLD_UNTIL') == now + 108, 'the hold runs while the rules get their evaluation (3 s)')
    J.thiefManaged(thf, 75, enemy, now + 104)
    check(thf:getLocalVar('SQUAD_WS_HOLD_UNTIL') == 1, 'nothing asked for after 4 s: the hold ends early (the weapon skill may go)')
    thf:setLocalVar('SQUAD_WS_HOLD_UNTIL', now + 208)
    ask(J.SA, now + 204)
    J.thiefManaged(thf, 75, enemy, now + 205)
    check(thf:getLocalVar('SQUAD_WS_HOLD_UNTIL') == now + 208, 'a Sneak Attack is being prepared: the hold keeps its hard 8 s limit, no more')
    enemy.target = thf
    J.thiefManaged(thf, 75, enemy, now + 206)
    check(thf:getLocalVar('SQUAD_WS_HOLD_UNTIL') == 1, 'the THF took the enemy\'s attention: the hold ends at once')
    enemy.target = tank
    thf.tp = 200
    J.thiefManaged(thf, 75, enemy, now + 207)
    check(thf:getLocalVar('SQUAD_WS_HOLD_UNTIL') == 0, 'after the weapon skill (TP below 1000) the hold may start again')
end

-- ================================================================= 5b. squadThiefTick itself (squad.lua), unmanaged and managed
section('THF: squad.lua squadThiefTick - Sneak Attack recast by ability id (unmanaged), managed path unchanged')
do
    -- the real function from squad.lua (a global there; jobIds is a squad.lua local, given here)
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local a = assert(src:find('\nfunction squadThiefTick%(mob%)'))
    local b = assert(src:find('\nend\n', a, true))
    check(not src:sub(a, b):find('ABILITY, 64)', 1, true) and src:sub(a, b):find('hasRecast(xi.recast.ABILITY, xi.jobAbility.SNEAK_ATTACK)', 1, true),
          'squadThiefTick checks the Sneak Attack recast by ability id (44), not the recast id 64 a trust never has')
    check(not src:sub(a, b):find('ABILITY, 66)', 1, true) and src:sub(a, b):find('hasRecast(xi.recast.ABILITY, xi.jobAbility.TRICK_ATTACK)', 1, true),
          'squadThiefTick checks the Trick Attack recast by ability id (76), not the recast id 66 a trust never has')
    assert(loadChunk('local jobIds = { THF = 6 }\n' .. src:sub(a + 1, b + 4), '=squad.lua squadThiefTick'))()
    package.loaded['modules/custom/lua/squad_jobs'] = J
    local used = {}
    SquadUseAbility = function(_, mate, id) used[#used + 1] = { mate:getID(), id }; return 'ok' end
    local master = playerOf()
    local tank = ent({ id = 2, job = 7 })
    local enemy = ent({ id = 60, target = tank })
    local function thief(lvl)
        local t = ent({ id = 30, job = 6, lvl = lvl or 75, master = master, target = enemy })
        t.dist[60], t.dist[2] = 2, 5
        return t
    end
    local function flank(t) return t:getLocalVar('SQUAD_FLANK') end
    local SA, TA = xi.jobAbility.SNEAK_ATTACK, xi.jobAbility.TRICK_ATTACK
    check(SA == 44 and TA == 76, 'xi.jobAbility: Sneak Attack 44, Trick Attack 76 (the ids trust recasts are kept by)')

    -- unmanaged (no Rule Set with SA/TA): v0.1.55 behaviour, now with the right recast
    local t = thief()
    squadThiefTick(t)
    check(flank(t) == 1 and #used == 0, 'unmanaged, SA ready, not behind yet: flank 1 (move behind), no attempt yet')
    t.behind = true
    squadThiefTick(t)
    check(#used == 1 and used[1][2] == SA and flank(t) == 1, 'unmanaged, behind within 4: Sneak Attack used')
    used = {}
    t = thief(25) -- (no Trick Attack below 30)
    t.behind, t.recast[SA] = true, true
    squadThiefTick(t)
    check(flank(t) == 0 and #used == 0, 'REGRESSION: unmanaged, SA on recast: no Sneak Attack attempt and no flank (before: flank 1 and a try every 3 s)')
    t.vars.SQUAD_THF_T = 0
    for _ = 1, 3 do squadThiefTick(t) end
    check(flank(t) == 0 and #used == 0, 'and it stays so on later ticks')
    t.recast[64] = true -- (the recast id: never set for a trust; it must not matter)
    t.recast[SA] = nil
    squadThiefTick(t)
    check(flank(t) == 1 and #used == 1 and used[1][2] == SA, 'SA off recast again: flank 1 and Sneak Attack, whatever recast 64 says')
    used = {}
    t = thief(75)
    t.recast[SA] = true
    squadThiefTick(t)
    check(flank(t) == 2 and #used == 0, 'unmanaged, SA on recast at 75 with a tank: on to Trick Attack (flank 2 behind the tank), no SA attempt')
    -- Trick Attack on recast too (unmanaged): no TA attempt and no TA positioning behind the tank
    t.dist[2] = 1; enemy.dist[2] = 1; enemy.dist[30] = 3 -- (in the TA spot: it would be used if it were ready)
    t.vars.SQUAD_THF_T = 0
    t.recast[TA] = true
    squadThiefTick(t)
    check(flank(t) == 0 and #used == 0, 'REGRESSION: unmanaged, SA and TA on recast: no flank (before: flank 2 behind the tank) and no attempt')
    for _ = 1, 3 do squadThiefTick(t) end
    check(flank(t) == 0 and #used == 0, 'and it stays so on later ticks')
    t.recast[TA] = nil
    t.recast[66] = true -- (the recast id: never set for a trust; it must not matter)
    squadThiefTick(t)
    check(flank(t) == 2 and #used == 1 and used[1][2] == TA, 'TA off recast, in place behind the tank: Trick Attack used, whatever recast 66 says')
    used = {}
    t.recast[66], t.recast[SA] = nil, nil
    t.vars.SQUAD_THF_T = 0
    t.behind, t.dist[60] = true, 2
    squadThiefTick(t)
    check(flank(t) == 1 and #used == 1 and used[1][2] == SA, 'both ready: Sneak Attack first, as before (flank 1, used from behind)')
    used = {}
    local low = thief(29) -- (Trick Attack from 30)
    low.recast[SA] = true
    low.dist[2] = 1; enemy.dist[30] = 3
    squadThiefTick(low)
    check(flank(low) == 0 and #used == 0, 'level 29, SA on recast: no Trick Attack positioning (unchanged level rule)')
    t.recast[TA] = nil
    t.effects[xi.effect.SNEAK_ATTACK] = true
    t.recast[SA] = true
    squadThiefTick(t)
    check(flank(t) == 1, 'SA already on: keep the place behind (unchanged)')

    -- managed (the Rule Set uses SA/TA): J.thiefManaged decides; squadThiefTick never uses an ability itself
    used = {}
    t = thief(75)
    J.analyse(t, { G.decodeRule('1,SELF,TP_GTE,1000,NOT_STATUS,SNEAK_ATTACK,j,SNEAK_ATTACK,', 1) })
    check(t:getLocalVar('SQUAD_SATA_MANAGED') == 1 and t:getLocalVar('SQUAD_SATA_WSHOLD') == 1, 'managed: set up by the Rule Set (with the WS hold)')
    squadThiefTick(t)
    check(flank(t) == 0 and #used == 0, 'managed, nothing requested: no flank, no ability (the rule decides when)')
    t:setLocalVar('SQUAD_SATA_REQ', SA); t:setLocalVar('SQUAD_SATA_REQ_AT', os.time())
    squadThiefTick(t)
    check(flank(t) == 1 and t:getLocalVar('SQUAD_SATA_READY') == 0 and #used == 0, 'managed, SA requested: flank 1, not ready yet, no direct use')
    t.behind = true
    squadThiefTick(t)
    check(t:getLocalVar('SQUAD_SATA_READY') == SA and #used == 0, 'managed, in place: READY for the engine; squad.lua still uses nothing itself')
    t.recast[SA] = true
    squadThiefTick(t)
    check(flank(t) == 0 and t:getLocalVar('SQUAD_SATA_REQ') == 0 and t:getLocalVar('SQUAD_SATA_READY') == 0, 'managed, SA on recast: request dropped, no flank')
    -- the optional WS hold, through squadThiefTick
    t.recast[SA] = nil
    t.tp = 1500
    local now = os.time()
    t:setLocalVar('SQUAD_WS_HOLD_UNTIL', now + 8)
    squadThiefTick(t)
    check(t:getLocalVar('SQUAD_WS_HOLD_UNTIL') == now + 8, 'managed WS hold: still running at its start')
    t:setLocalVar('SQUAD_WS_HOLD_UNTIL', now + 3) -- (started 5 s ago, nothing requested)
    squadThiefTick(t)
    check(t:getLocalVar('SQUAD_WS_HOLD_UNTIL') == 1, 'managed WS hold: ends early when nothing is prepared after 4 s (unchanged)')
    t.tp = 200
    squadThiefTick(t)
    check(t:getLocalVar('SQUAD_WS_HOLD_UNTIL') == 0, 'managed WS hold: reset after the weapon skill (unchanged)')
    package.loaded['modules/custom/lua/squad_jobs'] = nil
    squadThiefTick = nil
end

-- ================================================================= 6. pets
section('pets: BST follows its master\'s target; DRG Spirit Link via the squad\'s own pet inspection')
do
    local enemy, other = ent({ id = 50 }), ent({ id = 51 })
    local bst = ent({ id = 10, job = 9 })
    local pet = ent({ id = 11, target = other })
    J.petCare(bst, pet, enemy, 100)
    check(#bst.calls == 1 and bst.calls[1][2] == 50, 'the jug pet fights another enemy: sent to the master\'s target')
    pet.target = enemy
    J.petCare(bst, pet, enemy, 101)
    check(#bst.calls == 1, 'already on it: nothing')
    pet.target = nil
    J.petCare(bst, pet, enemy, 102)
    check(#bst.calls == 1, 'an idle pet: left to SquadPetAttack (squad.lua petTick), as before')

    local used = {}
    SquadUseAbility = function(master, mate, id) used[#used + 1] = { mate:getID(), id }; return 'ok' end
    local p = playerOf()
    local drg = ent({ id = 20, job = 14, hpp = 80, master = p })
    local wyvern = ent({ id = 21, hpp = 30 })
    J.analyse(drg, nil)
    J.petCare(drg, wyvern, enemy, 200)
    check(#used == 1 and used[1][2] == xi.ja.SPIRIT_LINK and drg:getLocalVar('SQUAD_SLINK_NEXT') == 205,
          'wyvern at 30 %, DRG at 80 %: Spirit Link through squad.cpp\'s own ability path (its checks apply)')
    J.petCare(drg, wyvern, enemy, 203)
    check(#used == 1, 'at most one try every 5 s')
    drg.recast[xi.ja.SPIRIT_LINK] = true
    J.petCare(drg, wyvern, enemy, 206)
    check(#used == 1, 'Spirit Link on recast: not tried')
    drg.recast[xi.ja.SPIRIT_LINK] = nil
    drg.hpp = 50
    J.petCare(drg, wyvern, enemy, 212)
    check(#used == 1, 'the DRG below 60 %: it keeps its own HP')
    drg.hpp, wyvern.hpp = 90, 70
    J.petCare(drg, wyvern, enemy, 220)
    check(#used == 1, 'the wyvern at 70 %: nothing to do')
    wyvern.hpp = 20
    J.analyse(drg, { G.decodeRule('1,SELF,ALWAYS,,,,j,SPIRIT_LINK,', 1) })
    J.petCare(drg, wyvern, enemy, 230)
    check(#used == 1, 'the Rule Set uses Spirit Link itself: the rule decides, the squad does not')
    J.analyse(drg, nil)
    drg.lvl = 24
    J.petCare(drg, wyvern, enemy, 240)
    check(#used == 1, 'below level 25 (no Spirit Link yet): nothing')
    drg.lvl = 75
    engine2Off()
    J.petCare(drg, wyvern, enemy, 250)
    J.petCare(bst, ent({ id = 12, target = other }), enemy, 250)
    check(#used == 1 and #bst.calls == 1, 'without the job expansion\'s xi_map: pets exactly as before')
    engine2On()
end

-- ================================================================= 7. the editor: MOD_LT, advanced conditions, labels
section('editor: MOD_LT value, advanced conditions ("More conditions"), new target and action kinds')
local M = dofile(ADDON_DIR .. '/squad_editor.lua')
local sent, clock = {}, 100
M.init({ now = function() return clock end, queue_command = function(l) sent[#sent + 1] = l end })
local S = M._S
S.server = { version = 6, maxRules = 32, maxLine = 120, maxChunks = 64 }
local function catalogFor(slot, flags)
    local lines = run('catm 30 ' .. slot .. (flags and (' ' .. flags) or ''))
    local items, endF = {}, nil
    for _, l in ipairs(lines) do local ff = F(string.sub(l, 1, 150)); if ff[3] == 'end' then endF = ff else items[#items + 1] = ff end end
    return M.parse_catalog(items, endF)
end
do
    local cat = catalogFor(9, 'jm')
    check(cat ~= nil and cat.conds.MOD_LT and cat.conds.MOD_LT.kind == 'm', 'the v6 catalog parses, MOD_LT with the kind m')
    check(M.mod_parse('UTSUSEMI.2') == 'UTSUSEMI' and select(2, M.mod_parse('BLINK.3')) == 3 and M.mod_parse('STONESKIN.5') == nil
          and M.mod_parse('UTSUSEMI') == nil and M.mod_parse('utsusemi.2') == nil, 'mod_parse: NAME.number, known names only')
    check(M.mod_problem('UTSUSEMI.2') == nil and M.mod_problem('UTSUSEMI.8') ~= nil and M.mod_problem('BLINK.0') ~= nil and M.mod_problem('X.1') ~= nil,
          'mod_problem: the ranges of the server (Utsusemi 1-7, Blink 1-3)')
    check(M.cond_text('MOD_LT', 'UTSUSEMI.2', cat) == 'Utsusemi shadows below 2' and M.cond_short('MOD_LT', 'BLINK.1', cat) == 'Images < 1',
          'readable: "' .. M.cond_text('MOD_LT', 'UTSUSEMI.2', cat) .. '", "' .. M.cond_short('MOD_LT', 'BLINK.1', cat) .. '"')
    local r = { on = true, target = 'SELF', cond = 'HPP_LT', arg = '50', kind = 'spell', name = 'UTSUSEMI_NI' }
    M.set_condition(r, 1, 'MOD_LT', cat)
    check(r.arg == 'UTSUSEMI.2', 'choosing Shadows starts at "Utsusemi shadows below 2"')
    local d = { name = 'Test', job = 'NIN', rules = { r } }
    check(M.check_draft(d, cat) == nil, 'the draft passes the editor\'s checks')
    r.arg = 'UTSUSEMI.9'
    check((M.check_draft(d, cat) or ''):find('1-7', 1, true), 'a number out of range is caught before the save: ' .. tostring(M.check_draft(d, cat)))
    r.arg = 'UTSUSEMI.2'
    check(M.decode_rule(M.encode_rule(r)).arg == 'UTSUSEMI.2', 'the editor codec keeps "UTSUSEMI.2"')

    local function keys(list) local out = {} for _, s in ipairs(list) do out[#out + 1] = s.key end return table.concat(out, ',') end
    local basic = keys(M.subjects_for(1, 'TARGET', cat, false))
    local more = keys(M.subjects_for(1, 'TARGET', cat, true))
    check(not basic:find('SKILLCHAIN', 1, true) and not basic:find('LEVEL', 1, true) and more:find('SKILLCHAIN', 1, true)
          and more:find('LEVEL', 1, true) and more:find('TIMER', 1, true) and more:find('RANDOM', 1, true),
          'advanced subjects only with "More conditions": ' .. more)
    check(basic:find('SHADOWS', 1, true) ~= nil, 'Shadows / images is a common subject (the Ninja template needs it)')
    check(not keys(M.subjects_for(1, 'SELF', cat, true)):find('SKILLCHAIN', 1, true), 'Skillchain only with the target Enemy')
    local old = catalogFor(9, 'j')
    check(not keys(M.subjects_for(1, 'SELF', old, true)):find('SHADOWS', 1, true), 'a catalog without MOD_LT: Shadows not offered')
    -- every server condition has a class; hidden ones are still shown in a saved rule
    local unclassified = {}
    for name in pairs(R.CONDITIONS) do
        if M.CONDITION_CLASS[name] == nil then unclassified[#unclassified + 1] = name end
    end
    table.sort(unclassified)
    check(#unclassified == 0, 'every Rule Set condition is common, advanced or hidden; unclassified: ' .. table.concat(unclassified, ','))
    check(M.CONDITION_CLASS.MOD_LT == 'common' and M.CONDITION_CLASS.MB_AVAILABLE == 'advanced' and M.CONDITION_CLASS.NO_SAMBA == 'hidden'
          and M.CONDITION_CLASS.CASTING_DEBUFF == 'hidden', 'MOD_LT common, MB_AVAILABLE advanced, NO_SAMBA / CASTING_DEBUFF hidden')
    local saved = { on = true, target = 'TARGET', cond = 'CASTING_DEBUFF', kind = 'spell', name = 'STUN' }
    check(M.protected(saved, cat) == nil and M.rule_summary(saved, cat) ~= '' and M.check_draft({ name = 'X', job = 'DRK', rules = { saved } }, cat) == nil,
          'a saved rule with a hidden condition is shown, editable and saved unchanged')
    check(M.target_label('TRIGGER_SELF_ACTION_TARGET') == 'Enemy, checked on this mate (old)' and M.TARGET_SHORT.TRIGGER_SELF_ACTION_TARGET == 'Self->Enemy'
          and M.TARGET_HELP.TRIGGER_SELF_ACTION_TARGET:find('checked on the squad mate itself', 1, true), 'the new target\'s label, short name and help')
    local kinds = table.concat(M.NEW_KINDS, ',')
    -- (0.4.3) pact: Blood Pacts, only with the server's pact1 and for a Summoner mate
    -- (0.4.21, Gambits-only plan) ws (server cap ws1) and pet (cap pet1; Beastmaster, Dragoon, Puppetmaster)
    -- (0.4.28) curefit and cleanse (server cap smart1) come right after the spell kinds
    check(kinds == 'family,spell,curefit,cleanse,erase,ja,ws,ranged,nuke,gaweak,enweak,burst,burstcap,pact,pet,item' and M.CAP_KINDS.ws == 'ws1' and M.CAP_KINDS.pet == 'pet1'
          and M.kind_job_ok('pet', 'BST') and M.kind_job_ok('pet', 'PUP') and not M.kind_job_ok('pet', 'WAR') and M.kind_job_ok('pact', 'SMN')
          and not M.kind_job_ok('pact', 'WHM') and M.KIND_HELP.ws and M.KIND_HELP.pet and M.CAP_KINDS.item == 'item1' and M.KIND_HELP.item and M.CAP_KINDS.gaweak == 'gaweak' and M.CAP_KINDS.enweak == 'healer1' and M.KIND_HELP.enweak and M.KIND_HELP.gaweak and M.LATE_KINDS.burstcap and M.KIND_HELP.burstcap and M.KIND_HELP.burst and M.KIND_HELP.nuke and M.KIND_HELP.ranged
          and M.CAP_KINDS.pact == 'pact1' and M.JOB_KINDS.pact == 'SMN' and M.KIND_HELP.pact,
          'new rules may use ranged, nuke, burst and (Summoner) Blood Pacts, each with its explanation')
    check(M.check_draft({ name = 'X', job = 'RNG', rules = { { on = true, target = 'TARGET', cond = 'ALWAYS', kind = 'ranged' } } }, cat) == nil,
          'a ranged rule passes the checks')
    -- (0.4.14, squad bags step 5) "Use item": named, Self only, round trip through the wire codec; enweak decodes again
    local useItem = { on = true, target = 'SELF', cond = 'STATUS', arg = 'SILENCE', kind = 'item', name = 'ECHO_DROPS' }
    check(M.check_draft({ name = 'X', job = 'WHM', rules = { useItem } }, cat) == nil, 'a Use item rule on Self passes the checks')
    local wrongTarget = { on = true, target = 'PARTY', cond = 'ALWAYS', kind = 'item', name = 'REMEDY' }
    local why = M.check_draft({ name = 'X', job = 'WHM', rules = { wrongTarget } }, cat)
    check(why ~= nil and why:find('target Self', 1, true), 'a Use item rule on someone else is refused: ' .. tostring(why))
    check(M.check_draft({ name = 'X', job = 'WHM', rules = { { on = true, target = 'SELF', cond = 'ALWAYS', kind = 'item' } } }, cat) ~= nil,
          'a Use item rule without an item is refused')
    check(M.CODE_KIND.i == 'item' and M.KIND_CODE.item == 'i' and M.CODE_KIND.e == 'enweak', 'the codes i (item) and e (enweak) decode')
    local back = M.decode_rule('1,SELF,STATUS,SILENCE,,,i,ECHO_DROPS')
    check(back ~= nil and back.kind == 'item' and back.name == 'ECHO_DROPS' and back.target == 'SELF', 'an item rule from the server decodes')
    local en = M.decode_rule('1,SELF,ALWAYS,,,,e,')
    check(en ~= nil and en.kind == 'enweak', 'an enweak rule from the server decodes (was nil before 0.4.14)')
    check(M.action_text(useItem) == 'Use Echo Drops', 'the rule line says ' .. tostring(M.action_text(useItem)))
    local r = { kind = 'spell', name = 'CURE', target = 'PARTY' }
    M.set_action(r, 'item')
    check(r.kind == 'item' and r.target == 'SELF' and r.name == nil, 'choosing Use item sets the target Self')
    check(#M.ITEM_CHOICES == 23, 'twenty-three items offered (0.4.15: + Potion / Ether / Elixir)')
    -- (0.4.15, D25) the HP/MP items carry the server's names (squad_meds.lua restores: name -> NAME as squad_item_rule.lua)
    local offered = {}
    for _, c in ipairs(M.ITEM_CHOICES) do offered[c[1]] = true end
    local hpmp = true
    for _, n in ipairs({ 'POTION', 'HI_POTION', 'X_POTION', 'ETHER', 'HI_ETHER', 'SUPER_ETHER', 'ELIXIR', 'HI_ELIXIR' }) do
        if not offered[n] then hpmp = false end
    end
    check(hpmp, 'Potion, Hi-Potion, X-Potion, Ether, Hi-Ether, Super Ether, Elixir, Hi-Elixir offered')
    local medsSrc = io.open(LUA_DIR .. '/squad_meds.lua'):read('*a')
    check(medsSrc:find("name = 'Hi-Potion'", 1, true) and medsSrc:find("name = 'Super Ether'", 1, true) and medsSrc:find("restores = 'HPMP'", 1, true),
          'the server\'s squad_meds.lua has the same HP/MP items')
end

-- ================================================================= 8. the job templates against the server's tables
section('job templates: every name and level from the server\'s data; valid; never applied by themselves')
do
    local spells = dofile(LUA_DIR .. '/squad_spell_jobs_data.lua')
    local function spellLevel(name, job)
        for _, row in pairs(spells.spells) do if row[1] == name then return row[2][job], row.ct end end
        return nil
    end
    -- the first spell of each family the templates use (a family action uses the best tier the mate has)
    local FAMILY_FIRST = { CURE = 'CURE', BIO = 'BIO', VALOR_MINUET = 'VALOR_MINUET', MARCH = 'ADVANCING_MARCH', MAGES_BALLAD = 'MAGES_BALLAD',
                           KNIGHTS_MINNE = 'KNIGHTS_MINNE', ELEGY = 'BATTLEFIELD_ELEGY', FOE_REQUIEM = 'FOE_REQUIEM' }
    -- the levels each template's "about" text states ('sub' = only with a sub job, said so in the text)
    local EXPECT = {
        MNK = { CHAKRA = 35, DODGE = 15, FOCUS = 25, BOOST = 5 },
        BLM = { ASPIR = 25, BIO = 10 },
        THF = { SNEAK_ATTACK = 15, TRICK_ATTACK = 30, STEAL = 5, MUG = 35 },
        DRK = { STUN = 37, DRAIN = 10, ASPIR = 20, LAST_RESORT = 15, BIO = 15 },
        BST = { CURE = 'sub', BERSERK = 'sub' },
        BRD = { VALOR_MINUET = 3, MARCH = 29, MAGES_BALLAD = 25, KNIGHTS_MINNE = 1, ELEGY = 39, FOE_REQUIEM = 7 },
        RNG = { SHARPSHOT = 1, BARRAGE = 30 },
        SAM = { HASSO = 25, SEIGAN = 35, THIRD_EYE = 15, MEDITATE = 30 },
        NIN = { UTSUSEMI_NI = 37, UTSUSEMI_ICHI = 12, PROVOKE = 'sub', KURAYAMI_ICHI = 19, HOJO_ICHI = 23 },
        DRG = { HIGH_JUMP = 35, JUMP = 10 },
        BLU = { HEALING_BREEZE = 16, POLLEN = 1, HEAD_BUTT = 12, COCOON = 8, METALLIC_BODY = 8, REFUELING = 48 },
        COR = { CHAOS_ROLL = 14, HUNTERS_ROLL = 11 },
    }
    local familyList = {}
    for _, f in ipairs(catEntries(run('catm 40 1 jm'), 'f')) do familyList[f] = true end
    STOCK_ENGINES = { 'SquadCondSubjectEngine', 'SquadEcosystemEngine', 'SquadNotEcoEngine', 'SquadHealerEngine', 'SquadRoleCondEngine',
                      'SquadRoleNotEngine', 'SquadLogicEngine', 'SquadRoleFilterEngine', 'SquadCorEngine', 'SquadPactEngine',
                      'SquadItemEngine', 'SquadAlsoOocEngine', 'SquadStatusTierEngine', 'SquadJobExpansionEngine',
                      'SquadDmgTakeEngine', 'SquadFeedbackEngine', 'SquadWsRuleEngine', 'SquadPetRuleEngine',
                      'SquadWsOnlyRulesEngine' }
    for slot, job in ipairs(JOB_ORDER) do
        local jobId = JOB_IDS[job]
        local list = M.starters_for(job)
        check(#list >= 1, job .. ': has a starter template (' .. tostring(list[1] and list[1].name) .. ')')
        local cat = catalogFor(slot, 'jm')
        for ti, t in ipairs(list) do
            -- (DEV preview) the stock sets are made for today's server: subjects, Erasable, ecosystem, version 12 (subj)
            local savedEnv
            if t.stock then
                -- (r65) the Stock sets are made for today's map server: every engine marker, and the caps words the
                -- server would then send (hello + caps lines)
                savedEnv = { S.server.version, S.server.caps, xi.ecosystem, {} }
                for _, e in ipairs(STOCK_ENGINES) do savedEnv[4][e] = rawget(_G, e); _G[e] = function() return 1 end end
                S.server.version = 12
                local words = { subj = true }
                for _, line in ipairs({ G.caps(), G.capsMore() }) do
                    for w in tostring(line):gmatch('[^%s,%.]+') do words[w] = true end
                end
                S.server.caps = setmetatable(words, { __index = savedEnv[2] or {} })
                xi.ecosystem = xi.ecosystem or { DRAGON = 9, UNDEAD = 18, ARCANA = 3 }
            end
            local cat = t.stock and catalogFor(slot, 'jmfsohg') or cat -- (0.4.21: pet and weapon skill rows too)
            check(#t.name <= M.NAME_MAX and t.name:match('^[%w %-]+$') and type(t.about) == 'string' and #t.about > 40,
                  job .. ': "' .. t.name .. '" has a valid name and an explanation')
            sent = {}
            local d, why = M.new_from_template(job, ti, cat)
            check(d and #d.rules == #t.rules and d.num == 0 and d.dirty and #sent == 0,
                  job .. ' / ' .. t.name .. ': a new, unsaved draft with every rule (nothing sent, saved, assigned) - ' .. tostring(why))
            check(d and M.check_draft(d, cat) == nil, job .. ' / ' .. t.name .. ': passes the editor\'s checks - ' .. tostring(d and M.check_draft(d, cat)))
            local set = { format = 'xifo-ruleset', version = 1, num = 1, id = 'tpl.' .. job, name = t.name, job = job, rules = {} }
            for i, r in ipairs(t.rules) do
                set.rules[i] = G.decodeRule(M.encode_rule(r), i)
                local p = set.rules[i] and problems(set.rules[i]) or 'not decoded'
                check(p == '', string.format('%s rule %d passes the server\'s Rule Set checks: %s', t.name, i, p))
                for _, pair in ipairs({ { r.cond, r.arg }, { r.cond2, r.arg2 } }) do
                    if pair[1] == 'STATUS' or pair[1] == 'NOT_STATUS' then
                        check(xi.effect[pair[2]] ~= nil, string.format('%s rule %d: the effect %s exists', t.name, i, tostring(pair[2])))
                    end
                end
                local want = EXPECT[job] and EXPECT[job][r.name or '']
                if t.stock then
                    -- (DEV preview) the built-in job rules: every name must exist on the server (levels are the built-in ones)
                    if r.kind == 'ja' then
                        check(R.jaInfo(r.name) ~= nil, string.format('%s: the ability %s exists', t.name, r.name))
                    elseif r.kind == 'family' then
                        check(familyList[r.name] and xi.magic.spellFamily[r.name] ~= nil, string.format('%s: the family %s is offered', t.name, r.name))
                    elseif r.kind == 'spell' then
                        check(xi.magic.spell[r.name] ~= nil, string.format('%s: the spell %s exists', t.name, r.name))
                    end
                elseif r.kind == 'ja' then
                    local info = R.jaInfo(r.name)
                    if want == 'sub' then
                        check(info and info.job ~= jobId, string.format('%s: %s comes from a sub job (said so in the text)', t.name, r.name))
                    else
                        check(info and info.job == jobId and info.level == want,
                              string.format('%s: %s is a %s ability of level %s (expected %s)', t.name, r.name, job, tostring(info and info.level), tostring(want)))
                    end
                    check(r.name ~= 'YONIN' and r.name ~= 'INNIN' and r.name ~= 'SEKKANOKI' and r.name ~= 'PIANISSIMO',
                          t.name .. ': no Wings of the Goddess ability (may be switched off)')
                elseif r.kind == 'family' or r.kind == 'spell' then
                    if r.kind == 'family' then
                        check(familyList[r.name] and xi.magic.spellFamily[r.name] ~= nil, string.format('%s: the family %s is offered', t.name, r.name))
                    end
                    local lvl = spellLevel(r.kind == 'family' and FAMILY_FIRST[r.name] or r.name, jobId)
                    if want == 'sub' then
                        check(lvl == nil, string.format('%s: %s is not a %s spell (it comes from the sub job, said so)', t.name, r.name, job))
                    else
                        check(lvl == want, string.format('%s: %s is a %s spell from level %s (expected %s)', t.name, r.name, job, tostring(lvl), tostring(want)))
                    end
                end
            end
            local usable = R.usableRules(set, { job = jobId, level = 75, subJob = 0, subLevel = 0, owner = srv })
            check(#usable >= 1, string.format('%s 75 with no sub job: %d of %d rules usable', t.name, #usable, #set.rules))
            local mob = ent({ id = 800 + slot * 10 + ti, job = jobId })
            J.analyse(mob, set.rules)
            if t.stock then
                -- (2026-12-08) Stock Thief has the Sneak / Trick Attack rows, so its set decides when (no weapon skill hold)
                if job == 'THF' then
                    -- (0.4.23) Sneak / Trick Attack ask for 1000 TP: paired with the weapon skill (the hold is on)
                    check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 1 and mob:getLocalVar('SQUAD_SATA_WSHOLD') == 1,
                          t.name .. ': SA/TA managed by the set and paired with the weapon skill')
                else
                    check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 0, t.name .. ': no SA/TA handling')
                end
                S.server.version, S.server.caps, xi.ecosystem = savedEnv[1], savedEnv[2], savedEnv[3]
                for _, e in ipairs(STOCK_ENGINES) do _G[e] = savedEnv[4][e] end
            elseif job == 'THF' then
                check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 1 and mob:getLocalVar('SQUAD_SATA_WSHOLD') == (ti == 2 and 1 or 0),
                      t.name .. ': SA/TA managed; the weapon skill hold ' .. (ti == 2 and 'on (TP rules)' or 'off'))
            elseif job == 'BRD' then
                check(mob:getLocalVar('SQUAD_SONG_ROLES') == 1, t.name .. ': its songs go by role')
            else
                check(mob:getLocalVar('SQUAD_SATA_MANAGED') == 0 and mob:getLocalVar('SQUAD_SONG_ROLES') == 0, t.name .. ': no THF/BRD handling')
            end
        end
    end
    local function hasRanged(job) for _, r in ipairs(M.TEMPLATES[job][1].rules) do if r.kind == 'ranged' then return true end end return false end
    check(hasRanged('RNG') and hasRanged('COR'), 'RNG and COR keep an explicit ranged attack (a Rule Set replaces v0.1.55\'s automatic one)')
    local nin = M.TEMPLATES.NIN[1].rules
    check(nin[1].cond == 'MOD_LT' and nin[1].arg == 'UTSUSEMI.2' and nin[1].name == 'UTSUSEMI_NI' and nin[2].arg == 'UTSUSEMI.1'
          and nin[2].name == 'UTSUSEMI_ICHI' and nin[3].on == false and nin[3].name == 'PROVOKE',
          'Basic Ninja: Ni below 2 shadows, Ichi at none, Provoke there but switched off')
    local blm = M.TEMPLATES.BLM[1].rules
    check(blm[1].cond == 'MB_AVAILABLE' and blm[1].kind == 'burst' and blm[2].target == 'TARGET' and blm[2].of1 == 'SELF' and blm[4].kind == 'nuke',
          'Basic Black Mage: magic burst first, Aspir by its own MP, nuke last')
    -- (0.4.31, 2026-12-11, Discord Jaymz) no starter uses the old "Enemy, checked on this mate" target any more: Enemy with
    -- its own conditions on This mate (of1 / of2 SELF) does the same
    local oldTarget = {}
    for _, group in ipairs({ M.TEMPLATES, M.STOCK_TEMPLATES }) do
        for job, list in pairs(group) do
            for _, t in ipairs(list.rules and { list } or list) do
                for i, r in ipairs(t.rules or {}) do
                    if r.target == 'TRIGGER_SELF_ACTION_TARGET' then oldTarget[#oldTarget + 1] = job .. ' ' .. tostring(t.name) .. ' row ' .. i end
                end
            end
        end
    end
    check(#oldTarget == 0, 'no Basic or Stock starter uses the old target (' .. table.concat(oldTarget, ', ') .. ')')
    check(#M.templates_for('SMN') == 0 and #M.templates_for('PUP') == 0, 'no SMN or PUP template (see the report)')

    -- an older server (no TRIGGER_SELF_ACTION_TARGET, no MOD_LT): the rules it cannot hold are left out, never changed
    local oldCat = catalogFor(9, 'j')
    oldCat.targets = { 'SELF', 'PARTY', 'TANK', 'CASTER', 'MELEE', 'RANGED', 'TOP_ENMITY', 'TARGET', 'MASTER' }
    -- (r65) the starter is now Stock Ninja / Stock Dragoon (the Basic starters are gone)
    local ninStock = M.starters_for('NIN')[1]
    local dn = M.new_from_template('NIN', 1, oldCat)
    check(ninStock.stock and dn and #dn.rules >= 1 and #dn.rules < #ninStock.rules and S.message:find('left out', 1, true) and S.messageWarn,
          'Stock Ninja on an older server: the rules it cannot hold are left out, and the player is told: ' .. tostring(S.message))
    for _, r in ipairs(dn and dn.rules or {}) do
        check(r.cond ~= 'MOD_LT' and r.target ~= 'TRIGGER_SELF_ACTION_TARGET', 'Stock Ninja on an older server: no rule the server lacks (' .. tostring(r.name) .. ')')
    end
    local drgStock = M.starters_for('DRG')[1]
    local dd = M.new_from_template('DRG', 1, oldCat)
    check(drgStock.stock and (dd == nil or #dd.rules < #drgStock.rules), 'Stock Dragoon on an older server: rules needing the new targets/conditions are left out')
    check(M.TEMPLATES.NIN[1].rules[1].cond == 'MOD_LT', 'the template itself is never changed')
end

-- ================================================================= 8b. (r65) Stock only; NOT_ENEMY_ECOSYSTEM; sub job rows
section('r65: only Stock starters (Basic for THF/BST); "Enemy is not" an ecosystem; rows for a sub job')
do
    local saved = { S.server.version, S.server.caps, xi.ecosystem, {} }
    for _, e in ipairs(STOCK_ENGINES) do saved[4][e] = rawget(_G, e); _G[e] = function() return 1 end end
    S.server.version = 12
    local words = { subj = true }
    for _, line in ipairs({ G.caps(), G.capsMore() }) do
        for w in tostring(line):gmatch('[^%s,%.]+') do words[w] = true end
    end
    words.pact2 = words.pact1 -- (this stand-in cannot require squad_summoner; the server sends pact2 with pact1, test_gambits_smn_wsset.lua)
    words.pact3 = words.pact1 -- (0.4.39: the Weakness pacts, sent with them too; Stock Summoner needs pact3)
    S.server.caps = words
    xi.ecosystem = xi.ecosystem or { DRAGON = 9, UNDEAD = 18, ARCANA = 3 }
    check(words.noteco1 == true, 'the caps line carries noteco1 with the r65 map server')

    -- (2026-12-08, phase 1) every job a squad mate can have (1-18) has its Stock starter now, THF, BST and PUP included
    for _, job in ipairs({ 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG', 'SMN',
                           'BLU', 'COR', 'PUP' }) do
        local list = M.starters_for(job)
        check(#list == 1 and list[1].stock and list[1] == M.STOCK_TEMPLATES[job], job .. ': exactly one starter, Stock (' .. tostring(list[1] and list[1].name) .. ')')
    end
    for _, rule in ipairs(M.STOCK_TEMPLATES.NIN.rules) do
        check(rule.name ~= 'YONIN' and rule.name ~= 'INNIN', 'Stock Ninja: no Yonin / Innin (Wings of the Goddess, off on DEV): ' .. tostring(rule.name))
    end

    -- DRK: Drain on an enemy that is NOT undead
    local drain
    for _, r in ipairs(M.STOCK_TEMPLATES.DRK.rules) do if r.name == 'DRAIN' then drain = r end end
    check(drain and M.cond_pairs(drain)[1] and (drain.cond == 'NOT_ENEMY_ECOSYSTEM' or drain.cond2 == 'NOT_ENEMY_ECOSYSTEM'),
          'Stock Dark Knight: Drain when the enemy is not undead')
    local back = drain and G.decodeRule(M.encode_rule(drain), 1)
    check(back and problems(back) == '', 'the server accepts it with the r65 map server: ' .. (back and problems(back) or 'not decoded'))
    local wire = drain and M.encode_rule(drain) or ''
    check(wire:find('NOT_ENEMY_ECOSYSTEM', 1, true) and wire:find('UNDEAD', 1, true), 'on the wire: NOT_ENEMY_ECOSYSTEM with UNDEAD: ' .. wire)
    check(M.cond_text('NOT_ENEMY_ECOSYSTEM', 'UNDEAD', nil):find('not', 1, true) ~= nil, 'readable: ' .. tostring(M.cond_text('NOT_ENEMY_ECOSYSTEM', 'UNDEAD', nil)))
    _G.SquadNotEcoEngine = nil
    check(back and problems(back):find('updated map server', 1, true), 'an older map server: refused with the reason (' .. (back and problems(back) or '') .. ')')
    local catOld = catalogFor(7, 'jmfsoh')
    check(catOld and catOld.conds.NOT_ENEMY_ECOSYSTEM == nil and catOld.conds.ENEMY_ECOSYSTEM ~= nil, '... and its catalog offers only "is" (not "is not")')
    _G.SquadNotEcoEngine = function() return 1 end
    local catNew = catalogFor(7, 'jmfsoh')
    check(catNew and catNew.conds.NOT_ENEMY_ECOSYSTEM ~= nil, 'the r65 map server: the catalog offers "is not" too')

    -- (r67, the owner) RDM Refresh: the mages, the tank AND the healers (a member set only as Healer, e.g. a /WHM RDM)
    local refresh
    for _, r in ipairs(M.STOCK_TEMPLATES.RDM.rules) do if r.name == 'REFRESH' then refresh = r end end
    check(refresh and refresh.target == 'CASTER' and refresh.rolesIn == 'TANK.HEALER', 'Stock Red Mage: Refresh for Mage, Tank and Healer')
    local rb = refresh and G.decodeRule(M.encode_rule(refresh), 1)
    check(rb and problems(rb) == '' and R.roleMasks(rb, ai.t.CASTER) == ai.t.CASTER + 1 * 256 + 64,
          'the server accepts it and packs Tank (bit 8) + Healer (bit 6): ' .. tostring(rb and R.roleMasks(rb, ai.t.CASTER)))
    local function draftRefresh()
        local d = M.new_from_template('RDM', 1, nil)
        for _, r in ipairs(d and d.rules or {}) do if r.name == 'REFRESH' then return r end end
    end
    check((draftRefresh() or {}).rolesIn == 'TANK.HEALER', 'a new Stock Red Mage keeps Tank + Healer with noteco1')
    words.noteco1 = nil
    check((draftRefresh() or {}).rolesIn == 'TANK' and refresh.rolesIn == 'TANK.HEALER',
          'without noteco1 the Healer part is left out of the draft (Tank stays); the template is unchanged')
    words.noteco1 = true
    -- (r67, the owner) BRD Mage's Ballad: the mages and the healers, never a melee member
    local ballad
    for _, r in ipairs(M.STOCK_TEMPLATES.BRD.rules) do if r.name == 'MAGES_BALLAD' then ballad = r end end
    check(ballad and ballad.target == 'CASTER' and ballad.rolesIn == 'HEALER' and ballad.rolesOut == 'MELEE', 'Stock Bard: Ballad for Mage and Healer, not Melee')
    local bb = ballad and G.decodeRule(M.encode_rule(ballad), 1)
    check(bb and problems(bb) == '' and R.roleMasks(bb, ai.t.CASTER) == ai.t.CASTER + 2 * 4096 + 64,
          'the server accepts it: Healer included (bit 6), Melee excluded (bit 13): ' .. tostring(bb and R.roleMasks(bb, ai.t.CASTER)))
    -- who gets it, through the real song recipients (squad_jobs.lua): a member set only as Healer now does; a Healer who is also Melee does not
    local Jb = dofile(LUA_DIR .. '/squad_jobs.lua')
    local bard = { vars = {}, getID = function() return 991 end }
    function bard:getLocalVar(k) return self.vars[k] or 0 end
    function bard:setLocalVar(k, v) self.vars[k] = v end
    Jb.analyse(bard, { bb })
    local function member(job, stored)
        local m = { vars = { SQUAD_ROLE = stored or 0 } }
        function m:getLocalVar(k) return self.vars[k] or 0 end
        function m:getMainJob() return job end
        return m
    end
    local HEAL = Jb.roleValue and Jb.roleValue(16) or 5
    local MELHEAL = Jb.roleValue and Jb.roleValue(2 + 16) or 18
    check(Jb.songRecipient(bard, member(3), xi.magic.spell.MAGES_BALLAD) and Jb.songRecipient(bard, member(4), xi.magic.spell.MAGES_BALLAD),
          'Ballad: a WHM and a BLM (by job) get it, as before')
    check(Jb.songRecipient(bard, member(5, HEAL), xi.magic.spell.MAGES_BALLAD), 'Ballad: an RDM set only as Healer now gets it')
    check(not Jb.songRecipient(bard, member(1), xi.magic.spell.MAGES_BALLAD) and not Jb.songRecipient(bard, member(5, MELHEAL), xi.magic.spell.MAGES_BALLAD),
          'Ballad: a WAR, and a member set as Melee + Healer, do not')

    -- rows for a sub job (SJ-A): an ability of the sub job is left out without it (the server's own check); a spell family
    -- of the sub job (Cure, Utsusemi) has no tier the mate can cast without it, so the rule never fires
    local IDS = { WAR = 1, WHM = 3, PLD = 7, NIN = 13, SMN = 15 }
    local function usableWith(job, sub, subLevel)
        local t = M.STOCK_TEMPLATES[job]
        local set = { format = 'xifo-ruleset', version = 1, num = 1, id = 'stock.' .. job, name = t.name, job = job, rules = {} }
        for i, r in ipairs(t.rules) do set.rules[i] = G.decodeRule(M.encode_rule(r), i) end
        local names = {}
        for _, u in ipairs(R.usableRules(set, { job = IDS[job], level = 75, subJob = sub, subLevel = subLevel, owner = srv })) do
            names[(u.action and u.action[2]) or '?'] = true
        end
        return names
    end
    local pldAlone, pldWar = usableWith('PLD', 0, 0), usableWith('PLD', IDS.WAR, 37)
    check(not pldAlone.PROVOKE and pldWar.PROVOKE and pldAlone.SENTINEL, 'Stock Paladin: Provoke only with /WAR; its own rules alone')
    local spells = dofile(LUA_DIR .. '/squad_spell_jobs_data.lua')
    local function spellJobs(name) for _, row in pairs(spells.spells) do if row[1] == name then return row[2] end end return {} end
    local smnCure
    for _, r in ipairs(M.STOCK_TEMPLATES.SMN.rules) do if r.name == 'CURE' then smnCure = r end end
    check(smnCure and smnCure.kind == 'family' and spellJobs('CURE')[IDS.SMN] == nil and spellJobs('CURE')[IDS.WHM] ~= nil,
          'Stock Summoner: Cure (SJ-A) is a WHM spell only, so it works with /WHM and never fires without it')
    local last = M.STOCK_TEMPLATES.SMN.rules[#M.STOCK_TEMPLATES.SMN.rules]
    check(last == smnCure and last.target == 'PARTY' and last.cond == 'HPP_LT' and last.arg == '50', 'Stock Summoner: the /WHM Cure row comes last of its own rows (party below 50 %)')
    local function lastIsNin(job)
        local rules = M.STOCK_TEMPLATES[job].rules
        for i, r in ipairs(rules) do if r.name and r.name:find('^UTSUSEMI') then return spellJobs(r.name)[IDS[job] or 0] == nil and i > 1 end end
        return false
    end
    check(lastIsNin('WAR') and lastIsNin('PLD'), 'Stock Warrior / Paladin: Utsusemi rows come after their own rules and are /NIN spells')

    -- (2026-12-08, phase 1) Stock Thief / Beastmaster / Puppetmaster
    IDS.THF, IDS.BST, IDS.PUP = 6, 9, 18
    local thfAlone, thfWar = usableWith('THF', 0, 0), usableWith('THF', IDS.WAR, 37)
    check(thfAlone.SNEAK_ATTACK and thfAlone.TRICK_ATTACK and thfAlone.STEAL and thfAlone.MUG and not thfAlone.BERSERK
          and thfWar.BERSERK and thfWar.WARCRY, 'Stock Thief: SA, TA, Steal and Mug on its own; Berserk / Warcry only with /WAR')
    local ta
    for _, r in ipairs(M.STOCK_TEMPLATES.THF.rules) do if r.name == 'TRICK_ATTACK' then ta = r end end
    check(ta and ta.cond == 'TP_GTE' and ta.arg == '1000' and ta.cond3 == 'PT_HAS_TANK', 'Stock Thief: Trick Attack from 1000 TP, only while the party has a tank')
    local thfRules = M.STOCK_TEMPLATES.THF.rules
    check(thfRules[1].name == 'SNEAK_ATTACK' and thfRules[1].cond == 'TP_GTE' and thfRules[1].arg == '1000' and thfRules[2].name == 'TRICK_ATTACK'
          and thfRules[3].kind == 'ws', 'Stock Thief: Sneak and Trick Attack (from 1000 TP) stand before the weapon skill rows')
    local bstAlone, bstWar = usableWith('BST', 0, 0), usableWith('BST', IDS.WAR, 37)
    check(not bstAlone.BERSERK and not bstAlone.WARCRY and bstWar.BERSERK and bstWar.WARCRY,
          'Stock Beastmaster: Berserk / Warcry only with /WAR')
    local pupAlone, pupWar = usableWith('PUP', 0, 0), usableWith('PUP', IDS.WAR, 37)
    check(not pupAlone.BERSERK and not pupAlone.WARCRY and pupWar.BERSERK and pupWar.WARCRY,
          'Stock Puppetmaster: Berserk / Warcry only with /WAR')
    -- (0.4.21, Gambits-only plan 2c / 2b) the automaton and the weapon skills are rows now, before the sub-job rows
    local function kindsOf(job)
        local out = {}
        for _, r in ipairs(M.STOCK_TEMPLATES[job].rules) do
            if r.kind == 'pet' or r.kind == 'ws' then out[#out + 1] = r.kind .. ':' .. r.name end
        end
        return table.concat(out, ' ')
    end
    check(kindsOf('PUP') == 'pet:CALL pet:FIGHT pet:REPAIR pet:MANEUVER ws:BEST ws:BEST ws:BEST' and M.STOCK_TEMPLATES.PUP.rules[1].ooc == true,
          'Stock Puppetmaster: call (also out of combat), deploy, repair, maneuver, then three weapon skill rows - ' .. kindsOf('PUP'))
    check(kindsOf('BST') == 'pet:CALL pet:FIGHT pet:REWARD ws:BEST ws:BEST ws:BEST' and kindsOf('DRG') == 'pet:CALL ws:BEST ws:BEST ws:BEST'
          and kindsOf('WHM') == 'ws:BEST' and kindsOf('WAR') == 'ws:BEST ws:BEST ws:BEST',
          'Stock Beastmaster / Dragoon: their pet rows; a mage one weapon skill row, a melee job three')
    local reward = M.STOCK_TEMPLATES.BST.rules[3]
    check(reward.cond == 'HPP_LT' and reward.arg == '50' and reward.of1 == 'PET' and reward.retry == '90'
          and M.encode_rule(reward) == '1,SELF,HPP_LT.P,50,,,t,REWARD,90,,,,,,,', 'Stock Beastmaster: Reward below 50 % of its pet\'s HP, on the wire as HPP_LT.P and kind t - ' .. M.encode_rule(reward))
    local back = M.decode_rule(M.encode_rule(reward))
    check(back and back.of1 == 'PET' and back.kind == 'pet' and back.name == 'REWARD', 'the editor reads it back (the subject Its pet, a pet command)')
    local opener = M.STOCK_TEMPLATES.WAR.rules[3] -- (0.4.26: the /THF Sneak Attack row stands before the weapon skill rows)
    check(opener.kind == 'ws' and opener.cond3 == 'SC_PARTNER_READY' and opener.cond2 == 'NOT_SC_AVAILABLE' and opener.of2 == 'ENEMY'
          and M.rule_short and M.action_text(opener) == 'Weapon skill (best)', 'Stock Warrior: opens a skillchain when none is open and a partner is ready to close')
    -- (0.4.22, owner 2026-12-07) the ranged attack of a mate at a range is the last Stock row; normal attacks are the set's
    -- own setting; weapon skills only by rules, with "Add weapon skill rules"
    local warRules = M.STOCK_TEMPLATES.WAR.rules
    -- (0.4.23, the owner: "unnecessary") no Stock set ends with the ranged attack out of melee reach any more; the rule
    -- is in the Examples list instead
    local function reachRows(job)
        local n = 0
        for _, r in ipairs(M.STOCK_TEMPLATES[job].rules) do if r.cond == 'NOT_IN_MELEE_REACH' then n = n + 1 end end
        return n
    end
    check(reachRows('WAR') == 0 and reachRows('WHM') == 0 and reachRows('THF') == 0 and reachRows('RNG') == 0,
          'no Stock set has a "ranged attack out of melee reach" row')
    local shot
    for _, ex in ipairs(M.RULE_EXAMPLES) do if ex.key == 'reach' then shot = ex.rules[1] end end
    check(shot and shot.kind == 'ranged' and shot.cond == 'NOT_IN_MELEE_REACH' and shot.retry == '3' and shot.target == 'TARGET',
          'the Examples list has: enemy out of my melee reach -> ranged attack, every 3 s at most')
    local shotBack = shot and G.decodeRule(M.encode_rule(shot), 1)
    check(shotBack and problems(shotBack) == '' and M.cond_text('NOT_IN_MELEE_REACH', nil, nil):find('reach', 1, true) ~= nil,
          'the server accepts it; readable: ' .. tostring(M.cond_text('NOT_IN_MELEE_REACH', nil, nil)))
    _G.SquadWsOnlyRulesEngine = nil
    check(shotBack and problems(shotBack):find('updated map server', 1, true) and catalogFor(1, 'jmfsohg').conds.NOT_IN_MELEE_REACH == nil,
          'a map server without the condition: refused with the reason, and not offered')
    _G.SquadWsOnlyRulesEngine = function() return 1 end
    check(catalogFor(1, 'jmfsohg').conds.NOT_IN_MELEE_REACH ~= nil and catalogFor(1, 'jmfsohg').conds.IN_MELEE_REACH ~= nil
          and catalogFor(1, 'jmfsoh').conds.NOT_IN_MELEE_REACH == nil, 'offered to an editor that knows it (catm ... g) with that map server')
    -- (this stand-in has no Stock sets file: with it, as on the server, the caps line carries the three words)
    package.preload['modules/custom/lua/squad_default_sets'] = function() return dofile(LUA_DIR .. '/squad_default_sets.lua') end
    for w in tostring(G.capsMore()):gmatch('[^%s,%.]+') do words[w] = true end
    package.preload['modules/custom/lua/squad_default_sets'] = nil
    check(words.stock1 == true and words.setopt1 == nil and words.stock2 == true and words.wsonly1 == true,
          'with the Stock sets the caps line carries stock1, stock2 and wsonly1 (no setopt1: normal attacks are the mate\'s setting): ' .. tostring(G.capsMore()))
    words.stock2, words.wsonly1 = true, true
    -- (0.4.23) "Normal attacks" is not a Rule Set's setting: a Stock set carries none, and Save sends the 5-field header
    check(M.STOCK_TEMPLATES.BLM.attack == nil and M.draft_attack == nil and not M.STOCK_TEMPLATES.BLM.about:find('Normal attacks', 1, true),
          'no "Normal attacks" on a Rule Set or in a Stock text')
    local blmDraft = M.new_from_template('BLM', 1, nil)
    local lines = blmDraft and M.pack_save(blmDraft, '77') or {}
    check(blmDraft and blmDraft.attack == nil and tostring(lines[1]):find(',Stock_Black_Mage;', 1, true) ~= nil, 'Save sends the 5-field header: ' .. tostring(lines[1]))
    local hOld, hSix = G.decodeHeader('0,-,BLM,3,Stock_Black_Mage'), G.decodeHeader('0,-,BLM,3,Stock_Black_Mage,N')
    check(hOld and hOld.attack == nil and hSix and hSix.attack == nil and G.decodeHeader('0,-,BLM,3,Stock_Black_Mage,X') == nil,
          'the server still accepts r79\'s 6th field (A / N) and does not read it')
    -- (0.4.23) the Stock set opens as it is: nothing unsaved until a rule is changed, then a Rule Set of the player's own
    words.stock1 = true
    M._S.draft = nil
    local view = M.open_stock('WAR', nil)
    check(view and view.stockView == true and view.dirty == false and view.num == 0 and #view.rules == #warRules and view.name == 'Stock Warrior',
          'open_stock: the Stock Warrior rules in the editor, not unsaved')
    local stBar = view and M.bar_state(view, { name = 'Lina', slot = 1, job = 'WAR', chosen = 0, out = false })
    check(stBar and #stBar.actions == 0 and tostring(stBar.state):find('Used by Lina', 1, true) ~= nil, 'the bar: nothing to save; it says the member uses it: ' .. tostring(stBar and stBar.state))
    check(view and M.stock_touched(view) == false, 'looking at it changes nothing')
    if view then M.toggle_rule(view, 1) end
    check(view and view.dirty == true and M.stock_touched(view) == true and view.stockView == nil and view.name == 'My WAR rules'
          and M.stock_touched(view) == false, 'the first change makes it a Rule Set of your own ("My WAR rules"), once')
    check(M.STOCK_TEMPLATES.WAR.rules[1].on == true, 'the Stock set itself is unchanged')
    check(M.open_stock('SCH', nil) == nil, 'no Stock set for a job without one')
    M._S.draft = nil
    check(M.role_columns ~= nil and #M.role_columns().boxes == #M.role_bits(), 'the Party roles table has a column per role')
    check(#M.stock_ws_rows('WAR') == 3 and #M.stock_ws_rows('WHM') == 1 and M.stock_ws_rows('WAR')[1] ~= warRules[1],
          'stock_ws_rows: three rows for a job that chains, one for the others (new tables each time)')
    local bare = { num = 0, job = 'WAR', name = 'Bare', rules = { { on = true, target = 'SELF', cond = 'ALWAYS', kind = 'ja', name = 'BERSERK' } } }
    check(M.has_ws_rule(bare) == false and M.has_ws_rule(M.STOCK_TEMPLATES.WAR) == true, 'has_ws_rule: a set without / with a weapon skill rule')
    local added = M.add_ws_rules(bare)
    check(added == 3 and #bare.rules == 4 and bare.rules[1].kind == 'ws' and bare.rules[4].name == 'BERSERK' and bare.dirty == true and M.has_ws_rule(bare),
          'Add weapon skill rules: the three rows first, the rest after, marked unsaved')
    local full = { num = 0, job = 'WAR', name = 'Full', rules = {} }
    for i = 1, M.MAX_RULES - 1 do full.rules[i] = { on = true, target = 'SELF', cond = 'ALWAYS', kind = 'ja', name = 'BERSERK' } end
    local none, whyFull = M.add_ws_rules(full)
    check(none == 0 and tostring(whyFull):find('remove 2 first', 1, true) ~= nil and #full.rules == M.MAX_RULES - 1, 'a full set: refused, with how many to remove - ' .. tostring(whyFull))
    -- (r79 on DEV: Squads menu 1.62 did not load, "attempt to index global 'X'") every use of the menu's X table comes
    -- after its declaration: a use above it is a global, nil in the game
    do
        local fh = io.open(ADDON_DIR .. '/../servermenu/servermenu.lua', 'rb')
        local menu = fh and fh:read('*a') or ''
        if fh then fh:close() end
        local decl = menu:find('\nlocal X = {', 1, true)
        local first = menu:find('[^%w_%.]X[%.%[]')
        check(decl ~= nil and first ~= nil and decl < first, 'servermenu.lua: X is declared before its first use')
        local chunk = loadstring(menu, 'servermenu')
        local globalX = false
        if chunk and jit and jit.util then
            local function scan(fn)
                local n = 0
                while true do
                    local k = jit.util.funck(fn, -n - 1)
                    if k == nil then break end
                    if k == 'X' then
                        -- a string constant "X": only a global access or a field named X makes one; the menu has no field X
                        globalX = true
                    elseif type(k) == 'proto' then
                        scan(k)
                    end
                    n = n + 1
                end
            end
            scan(chunk)
        end
        check(chunk ~= nil and not globalX, 'servermenu.lua compiles and never reads a global named X')
    end
    check(M.smn_mode_label(0) == 'By rules' and M.smn_mode_label(2) == 'By rules' and M.smn_mode_label(1) == 'Off' and M.smn_mode_shown(0) == 2
          and #M.smn_mode_values() == 2 and M.smn_mode_help('rage'):find('no automatic choice', 1, true) ~= nil,
          'Summoner Rage / Ward mode with stock2: By rules or Off (a stored Auto is shown as By rules)')
    -- (0.4.24, the sweep) a pet command may name its jug pet / avatar / maneuver; Call waits 120 s; the skillchain-only warning
    local pc, pw = M.pet_split('CALL__TIGER_FAMILIAR')
    check(pc == 'CALL' and pw == 'TIGER_FAMILIAR' and M.pet_join('CALL', nil) == 'CALL' and M.pet_join('MANEUVER', 'LIGHT') == 'MANEUVER__LIGHT',
          'pet_split / pet_join')
    check(M.action_text({ kind = 'pet', name = 'CALL__TIGER_FAMILIAR' }) == 'Call pet: Tiger Familiar' and M.action_text({ kind = 'pet', name = 'CALL' }) == 'Call pet',
          'readable: ' .. tostring(M.action_text({ kind = 'pet', name = 'CALL__TIGER_FAMILIAR' })))
    check(#M.pet_choices('CALL', 'BST') == 25 and #M.pet_choices('CALL', 'SMN') == 8 and #M.pet_choices('MANEUVER', 'PUP') == 8
          and M.pet_choices('CALL', 'DRG') == nil and M.pet_choices('FIGHT', 'BST') == nil, 'which commands take a name, per job')
    local named = { on = true, target = 'SELF', cond = 'NOT_HAS_PET', kind = 'pet', name = 'CALL__TIGER_FAMILIAR', retry = '120' }
    local namedBack = G.decodeRule(M.encode_rule(named), 1)
    check(namedBack and namedBack.action[2] == 'CALL__TIGER_FAMILIAR' and problems(namedBack) == '' and (M.decode_rule(M.encode_rule(named)) or {}).name == 'CALL__TIGER_FAMILIAR',
          'a named Call goes over the wire and back, and the server accepts it: ' .. M.encode_rule(named))
    check(M.STOCK_TEMPLATES.BST.rules[1].retry == '120' and M.STOCK_TEMPLATES.DRG.rules[1].retry == '120' and M.STOCK_TEMPLATES.PUP.rules[1].retry == '120',
          'Stock Beastmaster / Dragoon / Puppetmaster: Call waits 120 s')
    check(M.ws_only_chains({ rules = { { on = true, kind = 'ws', cond = 'TP_GTE', arg = '1000', cond2 = 'SC_AVAILABLE' } } }) == true
          and M.ws_only_chains(M.STOCK_TEMPLATES.WAR) == false and M.ws_only_chains({ rules = { { on = true, kind = 'ja', cond = 'ALWAYS' } } }) == false,
          'the warning: every weapon skill rule waits for a skillchain (the Stock sets have the 1500 TP rule)')
    local pupCure
    for _, r in ipairs(M.STOCK_TEMPLATES.PUP.rules) do if r.name == 'CURE' then pupCure = r end end
    check(pupCure.name == 'CURE' and pupCure.kind == 'family' and pupCure.target == 'SELF' and spellJobs('CURE')[IDS.PUP] == nil
          and spellJobs('CURE')[IDS.WHM] ~= nil, 'Stock Puppetmaster: Cure itself (SJ-A) is a WHM spell, so it fires only with /WHM')
    check(lastIsNin('THF') and lastIsNin('BST') and lastIsNin('PUP'), 'Stock Thief / Beastmaster / Puppetmaster: Utsusemi comes last and is a /NIN spell')
    S.server.version, S.server.caps, xi.ecosystem = saved[1], saved[2], saved[3]
    for _, e in ipairs(STOCK_ENGINES) do _G[e] = saved[4][e] end
end

-- ================================================================= 9. the C++: specifications and source shapes
section('C++ (specification tables and source shapes, NOT the C++ itself)')
do
    -- resonanceOf (gambits_container.cpp): a tier 0 skillchain effect's power holds up to 3 properties, one nibble each;
    -- a tier > 0 effect (Light, Darkness, Light II, Darkness II ...) holds its skillchain TYPE. The old closer decode
    -- read nibbles from Darkness II's 16 and found Transfixion-like garbage, so no closer matched.
    local function resonanceOf(power, tier)
        if tier > 0 then return { power } end
        local out = {}
        for shift = 0, 8, 4 do
            local v = math.floor(power / (2 ^ shift)) % 16
            if v ~= 0 then out[#out + 1] = v end
        end
        return out
    end
    local DARKNESS_II = 16
    check(#resonanceOf(DARKNESS_II, 2) == 1 and resonanceOf(DARKNESS_II, 2)[1] == DARKNESS_II, 'Darkness II (tier 2): one property, Darkness II')
    local old = resonanceOf(DARKNESS_II, 0)
    check(#old == 1 and old[1] == 1, 'the old nibble decode of 16 gives property 1 (not Darkness II): the bug this fixes')
    local three = resonanceOf(1 + 2 * 16 + 3 * 256, 0)
    check(#three == 3 and three[1] == 1 and three[2] == 2 and three[3] == 3, 'tier 0: three nibbles, in order')

    -- BestBurstSpell: of the damage spells of the window's elements that are available, cast in time (cast + 0.5 s margin
    -- <= what is left of the window): the lowest resistance rank, then the highest id (the strongest tier), then the
    -- shorter cast. Nothing fits: no spell (the rule waits).
    local function best(cands, remaining)
        local pick
        for _, c in ipairs(cands) do
            if c.available and c.cast + 0.5 <= remaining then
                if pick == nil or c.rank < pick.rank or (c.rank == pick.rank and (c.id > pick.id or (c.id == pick.id and c.cast < pick.cast))) then
                    pick = c
                end
            end
        end
        return pick and pick.id or nil
    end
    local fire3 = { id = 146, rank = 0, cast = 3.0, available = true }
    local fire2 = { id = 145, rank = 0, cast = 2.5, available = true }
    local thunder3 = { id = 166, rank = -1, cast = 3.0, available = true }
    check(best({ fire2, fire3 }, 6) == 146, 'the highest tier when it fits')
    check(best({ fire2, fire3 }, 3.2) == 145, 'Fire III does not end in time (3.0 + 0.5 > 3.2): Fire II')
    check(best({ fire2, fire3, thunder3 }, 6) == 166, 'the element the enemy resists least wins')
    check(best({ fire2, fire3 }, 2.5) == nil, 'nothing ends in time: no spell')
    fire3.available = false
    check(best({ fire2, fire3 }, 6) == 145, 'Fire III on recast / not enough MP: Fire II')

    local src = SERVER_ROOT .. '/src/map'
    local gc = assert(readAll(src .. '/ai/helpers/gambits_container.cpp'), 'gambits_container.cpp')
    local gh = assert(readAll(src .. '/ai/helpers/gambits_container.h'), 'gambits_container.h')
    local tc = assert(readAll(src .. '/ai/controllers/trust_controller.cpp'), 'trust_controller.cpp')
    local be = assert(readAll(src .. '/entities/battle_entity.cpp'), 'battle_entity.cpp')
    local sc = assert(readAll(SERVER_ROOT .. '/modules/custom/cpp/squad.cpp'), 'squad.cpp')
    local function count(text, needle) local n, at = 0, 1 while true do local i = text:find(needle, at, true) if not i then return n end n, at = n + 1, i + 1 end end
    check(gh:find('MOD_LT%s*=%s*43') and gc:find('case G_CONDITION::MOD_LT', 1, true), 'MOD_LT = 43 in the header; the engine handles it')
    check(gc:find('MagicBurstReaction = std::chrono::seconds(1)', 1, true) and count(gc, 'GetStartTime() + MagicBurstReaction') == 2,
          'the magic burst reaction is 1 s (MB_AVAILABLE and the Lunge burst)')
    local scBlock = gc:match('case G_CONDITION::SC_AVAILABLE(.-)case G_CONDITION::NOT_SC_AVAILABLE') or ''
    check(scBlock:find('3s', 1, true) ~= nil and scBlock:find('MagicBurstReaction', 1, true) == nil, 'the weapon skill chaining window keeps 3 s')
    check(count(gc, 'resonanceProperties = resonanceOf(PSCEffect)') == 4, 'all four weapon skill closers decode with resonanceOf (native, Custom, close-only, a rule row)')
    check(gc:find('BestBurstSpell(resolvedTarget, action.select_arg)', 1, true) and gc:find('auto CGambitsContainer::BestBurstSpell', 1, true),
          'the magic burst spell is chosen by BestBurstSpell (one decider, in C++)')
    check(gc:find('SQUAD_SATA_MANAGED', 1, true) and gc:find('SQUAD_SATA_READY', 1, true) and gc:find('if (HoldWeaponSkill(target))', 1, true),
          'SA/TA wait for the squad\'s position; TryTrustSkill asks HoldWeaponSkill first')
    local req = gc:match('SQUAD_SATA_MANAGED"%) != 0 &&(.-)SetLocalVar%("SQUAD_SATA_REQ"') or ''
    check(req:find('HasRecast(xi::RecastType::Ability, static_cast<xi::Recast>(abilityId), 0s)', 1, true) ~= nil,
          'an SA/TA on recast is not requested at all (the thief does not move for it)')
    check(gc:find('GetTier() == 0 && PSCEffect->GetStartTime() + 3s < timer::now()', 1, true) and gc:find('health.tp >= 3000', 1, true),
          'the hold never gives up a closing window and never holds at 3000 TP')
    check(tc:find('songOnSelf', 1, true) and tc:find('HasStatusEffect(xi::StatusEffect::Pianissimo)', 1, true)
          and tc:find('(validTargets == TARGET_SELF || songOnSelf) ? EntityId(POwner) : target', 1, true),
          'trust_controller.cpp: a party song is sung on the Bard itself (not with Pianissimo)')
    check(be:find('xi.squad.songRecipient', 1, true) and be:find('SQUAD_SONG_ROLES', 1, true) and be:find('TYPE_TRUST', 1, true),
          'battle_entity.cpp: the recipients of a squad Bard\'s song are filtered only when its rules sing by role')
    check(sc:find('"SquadJobExpansionEngine"', 1, true), 'squad.cpp registers SquadJobExpansionEngine (the Lua side\'s gate)')
end

io.write(string.format('\npassed %d, failed %d\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
