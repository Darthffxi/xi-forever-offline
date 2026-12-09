-- Discord batches 3-4 sweep (2026-11-29): PARTY_COUNT "below N% HP", ENEMY_ECOSYSTEM, OUT_OF_COMBAT (the default WHM
-- Protectra / Shellra), the -ga nuke against the weakness (gaweak), per-job Role / mode / party role / range / position, and the
-- editor's new options. Stand-in tests, no game, no server, no Ashita.
--   luajit test_gambits_batch34.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--                                   <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <work folder> <server root>
-- What does NOT run here: the C++ (the HP filter, the ecosystem, OUT_OF_COMBAT, BestAoeAgainstWeakness, the add retarget and
-- the roll reach): checked in game on DEV.
local LUA_DIR, GAMBITS, JA_ENUM, ADDON_DIR, WORK, SERVER_ROOT, OLD_ADDON = arg[1], arg[2], arg[3], arg[4], arg[5], arg[6], arg[7]
assert(LUA_DIR and GAMBITS and JA_ENUM and ADDON_DIR and WORK and SERVER_ROOT,
       'usage: test_gambits_batch34.lua lua-dir gambits.lua job_ability.lua addon-dir work-dir server-root [old-addon-dir]')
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
xi.effectFlag = xi.effectFlag or { DISPELABLE = 1, ERASABLE = 2 }
xi.mobFamily = { GOBLIN = 58 }
xi.objType = { PC = 1, TRUST = 2 }
xi.msg = { channel = { SYSTEM_3 = 121 } }
xi.settings = { main = { RESTRICT_CONTENT = 1, ENABLE_COP = 1, ENABLE_ROTZ = 1, ENABLE_TOAU = 1, ENABLE_WOTG = 0 } }
SquadOwnerMerit = function() return 0 end
SquadJobExpansionEngine = function() return 1 end
SquadRoleFilterEngine = function() return 1 end
SquadApplyWeaponSkills = function() return true end
SquadStatusTierEngine = function() return 1 end
SquadFeedbackEngine = function() return 1 end
local function engineOn() SquadCondSubjectEngine = function() return 1 end end
local function engineOff() SquadCondSubjectEngine = nil end
engineOn()
GetAbility = function(id) return { id = id } end
GetSpell = function() return { getSpellFamily = function() return 0 end } end

package.preload['modules/custom/lua/squad_rulesets'] = function() return dofile(LUA_DIR .. '/squad_rulesets.lua') end
package.preload['modules/custom/lua/squad_ability_rules'] = function() return dofile(LUA_DIR .. '/squad_ability_rules.lua') end
package.preload['modules/custom/lua/squad_ja_jobs_data'] = function() return dofile(LUA_DIR .. '/squad_ja_jobs_data.lua') end
package.preload['modules/custom/lua/squad_rulesets_store'] = function() return dofile(LUA_DIR .. '/squad_rulesets_store.lua') end
package.preload['modules/custom/lua/squad_spell_jobs_data'] = function() return dofile(LUA_DIR .. '/squad_spell_jobs_data.lua') end
package.preload['modules/custom/lua/squad_ws'] = function() return dofile(LUA_DIR .. '/squad_ws.lua') end
package.preload['modules/custom/lua/squad_rulesets_data'] = function() return { format = 'xifo-ruleset-store', version = 1, sets = {} } end
local R = require('modules/custom/lua/squad_rulesets')

do -- xi.squad.levelsFor from squad.lua itself (the catalog asks it for a mate's levels)
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local a = assert(src:find('local function jobLevel%('))
    local b = assert(src:find('\nxi%.squad%.levelsFor = levelsFor', a))
    xi.squad = xi.squad or {}
    xi.squad.levelsFor = assert(loadChunk('local SUB_UNLOCK_LEVEL = ' .. src:match('local SUB_UNLOCK_LEVEL = (%d+)')
        .. '\n' .. src:sub(a, b) .. '\nreturn levelsFor', '=squad.lua levelsFor'))()
end

-- squad.lua's rule builder: ruleArg .. applyRules, as the file has them, with stand-ins for what they call
local gambits = {}
local builder
do
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local a = assert(src:find('local function ruleArg%('))
    local b = assert(src:find('\n%-%- Runs one part', a))
    local function cond(id, arg) return { id, type(arg) == 'string' and xi.effect[arg] or (arg or 0) } end
    local function both(x, y) if x == nil or y == nil then return nil end return { x, y } end
    local env = setmetatable({
        cond = cond, both = both, profileLevel = 75,
        spell = function(name) return xi.magic.spell[name] and { ai.r.MA, ai.s.SPECIFIC, xi.magic.spell[name] } or nil end,
        family = function(name) return { ai.r.MA, ai.s.HIGHEST, xi.magic.spellFamily[name] or 0 } end,
        addGambit = function(mob, target, condition, action, retry)
            if condition == nil or action == nil then
                return -- (as squad.lua's addGambit: a rule without both is never added)
            end

            gambits[#gambits + 1] = { target = target, condition = condition, action = action, retry = retry }
        end,
    }, { __index = _G })
    local text = src:sub(a, b) .. '\nreturn { ruleCondition = ruleCondition, ruleAction = ruleAction, applyRules = applyRules }'
    local chunk
    if setfenv then
        chunk = assert(loadChunk(text, '=squad.lua rules'))
        setfenv(chunk, env)
    else
        chunk = assert(load(text, '=squad.lua rules', 't', env))
    end
    builder = chunk()
end
squadScrollsOn = function() return false end
GetSquadUnlocks = function() return {} end

local srv = { cv = {}, lv = {}, printed = {}, party = {} }
function srv:getID() return 1 end
function srv:getCharVar(k) return self.cv[k] or 0 end
function srv:setCharVar(k, v) self.cv[k] = v end
function srv:getLocalVar(k) return self.lv[k] or 0 end
function srv:setLocalVar(k, v) self.lv[k] = v end
function srv:printToPlayer(text) self.printed[#self.printed + 1] = text end
function srv:getPartyWithTrusts() return self.party end
function srv:getMainLvl() return 75 end
function srv:getMainJob() return 1 end
function srv:hasJob() return true end
function srv:getObjType() return xi.objType.PC end
GetSquad = function() return { { slot = 1, id = 101, name = 'Heala', mjob = 5, sjob = 0, jobs = { [5] = { level = 75 } } } } end

local G = dofile(LUA_DIR .. '/gambits_squad.lua')
local function run(line) srv.printed = {}; G.handle(srv, line); return srv.printed end
local function F(line) return G.splitPlain(line, '|') end
local function problems(rule) return table.concat(R.ruleProblems(rule), '; ') end
local function has(text, part) return text ~= nil and string.find(text, part, 1, true) ~= nil end

xi.ecosystem = { UNDEAD = 19, AQUAN = 2, ARCANA = 3 }
local function newOn() SquadPartyCountHp = function() return 1 end; SquadEcosystemEngine = function() return 1 end end
local function newOff() SquadPartyCountHp = nil; SquadEcosystemEngine = nil end
newOn()
local function r(t) t.id, t.on = t.id or 'r1', true; return t end

-- ================================================================= the engine's numbers
section('gambits.lua: the new numbers (as gambits_container.h)')
check(ai.c.ENEMY_ECOSYSTEM == 49 and ai.c.OUT_OF_COMBAT == 50, 'ENEMY_ECOSYSTEM 49, OUT_OF_COMBAT 50')
check(ai.s.BEST_AOE_WEAKNESS == 20, 'BEST_AOE_WEAKNESS 20')
check(R.HP_BELOW_FILTER == 0xF000, 'the "below HP %" filter range starts at 0xF000 (gambits_container.cpp PartyCountHpBelow)')

-- ================================================================= the Rule Set checks
section('squad_rulesets.lua: hp_below, ENEMY_ECOSYSTEM, OUT_OF_COMBAT, gaweak')
do
    local curaga = r({ target = 'SELF', cond = { 'PARTY_COUNT', { cmp = 'AT_LEAST', count = 3, hp_below = 75 } }, action = { 'family', 'CURAGA' } })
    check(problems(curaga) == '', 'Curaga when 3+ members are below 75% HP is valid: ' .. problems(curaga))
    check(R.partyCountArg({ cmp = 'AT_LEAST', count = 3, hp_below = 75 }) % 65536 == 0xF000 + 75, 'packed: filter 0xF000 + 75')
    check(has(problems(r({ target = 'SELF', cond = { 'PARTY_COUNT', { cmp = 'AT_LEAST', count = 3, hp_below = 75, status = 'POISON' } },
        action = { 'family', 'CURAGA' } })), 'cannot both'), 'hp_below and a status together are refused')
    check(has(problems(r({ target = 'SELF', cond = { 'PARTY_COUNT', { cmp = 'AT_LEAST', count = 3, hp_below = 100 } },
        action = { 'family', 'CURAGA' } })), 'hp_below'), 'hp_below 100 is refused')
    check(R.partyCountArg({ cmp = 'AT_LEAST', count = 3, hp_below = 0 }) == nil, 'hp_below 0 does not pack')

    check(problems(r({ target = 'SELF', cond = { 'ENEMY_ECOSYSTEM', { ecosystem = 'UNDEAD' } }, action = { 'family', 'BANISH' } })) == '',
        'Undead -> Banish is valid')
    check(R.ecosystemArg({ ecosystem = 'UNDEAD' }) == 19 and R.ecosystemArg({ ecosystem = 'NOPE' }) == nil, 'ecosystemArg: the xi.ecosystem id')
    check(has(problems(r({ target = 'SELF', cond = { 'ENEMY_ECOSYSTEM', { ecosystem = 'NOPE' } }, action = { 'family', 'BANISH' } })),
        'unknown ecosystem'), 'an unknown ecosystem is refused')
    check(has(problems(r({ target = 'SELF', cond = { 'ENEMY_ECOSYSTEM', 'UNDEAD' }, action = { 'family', 'BANISH' } })), 'ecosystem = NAME'),
        'a bare name is refused (the table form)')
    check(has(problems(r({ target = 'SELF', conds = { { 'ENEMY_ECOSYSTEM', { ecosystem = 'UNDEAD' }, of = 'SELF' } },
        action = { 'family', 'BANISH' } })), 'subject'), 'a subject on ENEMY_ECOSYSTEM is refused')

    check(problems(r({ target = 'PARTY', cond = { 'NOT_STATUS', 'PROTECT' }, cond2 = { 'OUT_OF_COMBAT' }, action = { 'family', 'PROTECTRA' } })) == '',
        'Protectra out of combat is valid')
    check(problems(r({ target = 'TARGET', cond = { 'ALWAYS' }, action = { 'gaweak' } })) == '', 'the -ga nuke against the weakness is valid')

    newOff()
    check(has(problems(curaga), 'updated map server'), 'an older xi_map: hp_below is refused')
    check(has(problems(r({ target = 'SELF', cond = { 'ENEMY_ECOSYSTEM', { ecosystem = 'UNDEAD' } }, action = { 'family', 'BANISH' } })),
        'updated map server'), '... and ENEMY_ECOSYSTEM')
    check(has(problems(r({ target = 'PARTY', cond = { 'OUT_OF_COMBAT' }, action = { 'family', 'PROTECTRA' } })), 'updated map server'),
        '... and OUT_OF_COMBAT')
    check(has(problems(r({ target = 'TARGET', cond = { 'ALWAYS' }, action = { 'gaweak' } })), 'updated map server'), '... and gaweak')
    newOn()
end

-- ================================================================= the rules the engine gets (squad.lua)
section('squad.lua: what the engine is given')
do
    local function build(rule)
        gambits = {}
        local mob = { vars = {} }
        function mob:getLocalVar(k) return self.vars[k] or 0 end
        function mob:setLocalVar(k, v) self.vars[k] = v end
        builder.applyRules(mob, { rule }, false)
        return gambits[1]
    end

    local eco = build({ on = true, target = 'SELF', cond = { 'ENEMY_ECOSYSTEM', { ecosystem = 'UNDEAD' } }, action = { 'family', 'BANISH' } })
    check(eco and eco.condition[1] == ai.c.ENEMY_ECOSYSTEM and eco.condition[2] == 19, 'ENEMY_ECOSYSTEM Undead -> condition 49, argument 19')
    local hp = build({ on = true, target = 'SELF', cond = { 'PARTY_COUNT', { cmp = 'AT_LEAST', count = 3, hp_below = 40 } }, action = { 'family', 'CURAGA' } })
    check(hp and hp.condition[1] == ai.c.PARTY_COUNT and hp.condition[2] % 65536 == 0xF000 + 40, 'PARTY_COUNT below 40% -> filter 0xF028')
    local ga = build({ on = true, target = 'TARGET', cond = { 'ALWAYS' }, action = { 'gaweak' } })
    check(ga and ga.action[1] == ai.r.MA and ga.action[2] == ai.s.BEST_AOE_WEAKNESS, 'gaweak -> MA, BEST_AOE_WEAKNESS')
    local ooc = build({ on = true, target = 'PARTY', cond = { 'NOT_STATUS', 'PROTECT' }, cond2 = { 'OUT_OF_COMBAT' }, action = { 'family', 'PROTECTRA' } })
    check(ooc and ooc.condition[2][1] == ai.c.OUT_OF_COMBAT, 'OUT_OF_COMBAT reaches the engine as condition 50')

    newOff()
    check(build({ on = true, target = 'SELF', cond = { 'ENEMY_ECOSYSTEM', { ecosystem = 'UNDEAD' } }, action = { 'family', 'BANISH' } }) == nil,
        'an older xi_map: an ecosystem rule is left out')
    check(build({ on = true, target = 'TARGET', cond = { 'ALWAYS' }, action = { 'gaweak' } }) == nil, '... and a gaweak rule')
    newOn()

    -- the default WHM Protectra / Shellra: out of combat only, with this map server
    local src = readAll(LUA_DIR .. '/squad.lua')
    -- (the sweep, 2026-12-07) the built-in lists are gone: the rule is a row of the Stock White Mage
    src = readAll(LUA_DIR .. '/squad_default_sets.lua')
    local whm = src:match('WHM = {(.-)\n        BLM = {') or ''
    check(whm:find("cond = { 'NOT_STATUS', 'PROTECT' }, cond2 = { 'OUT_OF_COMBAT' }, action = { 'family', 'PROTECTRA' }", 1, true)
        and whm:find("cond = { 'NOT_STATUS', 'SHELL' }, cond2 = { 'OUT_OF_COMBAT' }, action = { 'family', 'SHELLRA' }", 1, true),
        'the default WHM Protectra / Shellra wait for the end of the fight')
end

-- ================================================================= the wire
section('!gsq: HPLT, ecosystem, gaweak, catm "jmfso", caps')
do
    local wire = G.encodeRule({ id = 'r1', on = true, target = 'SELF', cond = { 'PARTY_COUNT', { cmp = 'AT_LEAST', count = 3, hp_below = 40 } },
        action = { 'family', 'CURAGA' } }, 1)
    check(wire == '1,SELF,PARTY_COUNT,AT_LEAST.3.HPLT40,,,f,CURAGA,', 'below 40% HP on the wire: ' .. tostring(wire))
    local back = wire and G.decodeRule(wire, 1)
    check(back and back.cond[2].hp_below == 40 and back.cond[2].count == 3 and problems(back) == '', 'and back, valid')

    local ew = G.encodeRule({ id = 'r1', on = true, target = 'SELF', cond = { 'ENEMY_ECOSYSTEM', { ecosystem = 'UNDEAD' } },
        action = { 'family', 'BANISH' } }, 1)
    check(ew == '1,SELF,ENEMY_ECOSYSTEM,UNDEAD,,,f,BANISH,', 'ecosystem on the wire: ' .. tostring(ew))
    local eb = ew and G.decodeRule(ew, 1)
    check(eb and eb.cond[2].ecosystem == 'UNDEAD' and problems(eb) == '', 'and back, valid')

    local gw = G.encodeRule({ id = 'r1', on = true, target = 'TARGET', cond = { 'ALWAYS' }, action = { 'gaweak' } }, 1)
    check(gw == '1,TARGET,ALWAYS,,,,g,,', 'gaweak on the wire: ' .. tostring(gw))
    local gb = gw and G.decodeRule(gw, 1)
    check(gb and gb.action[1] == 'gaweak' and problems(gb) == '', 'and back, valid')
    local gn, why = G.decodeRule('1,TARGET,ALWAYS,,,,g,FIRAGA,', 1)
    check(gn == nil and has(why, 'no name'), 'gaweak with a name is refused: ' .. tostring(why))

    local function cEntries(lines)
        local out = {}
        for _, l in ipairs(lines) do
            local ff = F(l)
            if ff[3] == 'cat' and ff[5] == 'c' then for e in (ff[6] .. ','):gmatch('([^,]+),') do out[e] = true end end
        end
        return out
    end
    local o, s = cEntries(run('catm 2 1 jmfso')), cEntries(run('catm 3 1 jmfs'))
    check(o['ENEMY_ECOSYSTEM:o'] and o['OUT_OF_COMBAT:n'], 'catm "jmfso" offers ENEMY_ECOSYSTEM (o) and OUT_OF_COMBAT')
    check(not s['ENEMY_ECOSYSTEM:o'] and s['OUT_OF_COMBAT:n'], 'catm "jmfs" (an older editor): no ecosystem kind it cannot read')
    local caps = G.caps()
    check(has(caps, 'pchp') and has(caps, 'ecosys') and has(caps, 'gaweak'), 'caps say pchp, ecosys, gaweak: ' .. caps)
    newOff()
    local off = cEntries(run('catm 4 1 jmfso'))
    check(not off['ENEMY_ECOSYSTEM:o'] and not off['OUT_OF_COMBAT:n'] and not has(G.caps(), 'gaweak') and not has(G.caps(), 'pchp'),
        'an older xi_map: none offered, no caps')
    newOn()
end

-- ================================================================= per-job settings (squad_jobs.lua)
section('squad_jobs.lua: Role, mode, party role, range and position per main job')
do
    local J = dofile(LUA_DIR .. '/squad_jobs.lua')
    local p = { cv = {} }
    function p:getCharVar(k) return self.cv[k] or 0 end
    function p:setCharVar(k, v) self.cv[k] = v end
    p.cv.SQUAD_AI_7, p.cv.SQUAD_PROLE_7, p.cv.SQUAD_RANGE_7, p.cv.SQUAD_POS_7 = 11, 1, 2, 2 -- NIN: tank, melee range, TA partner
    check(J.swapJobSettings(p, 7, 13, 3) == false, 'NIN -> WHM the first time: nothing saved for WHM, nothing loaded')
    check(p.cv.SQUAD_AI_7 == 11 and p.cv.SQUAD_POS_7 == 2, '... the mate keeps its values (the fallback)')
    check(p.cv.SQUAD_AI_7_J13 == 12 and p.cv.SQUAD_POS_7_J13 == 3 and p.cv.SQUAD_PROLE_7_J13 == 2, '... and the NIN values are saved (+1)')
    p.cv.SQUAD_AI_7, p.cv.SQUAD_PROLE_7, p.cv.SQUAD_RANGE_7, p.cv.SQUAD_POS_7 = 20, 0, 0, 0 -- set up as a healer on WHM
    check(J.swapJobSettings(p, 7, 3, 13) == true, 'WHM -> NIN: the NIN values are loaded')
    check(p.cv.SQUAD_AI_7 == 11 and p.cv.SQUAD_PROLE_7 == 1 and p.cv.SQUAD_RANGE_7 == 2 and p.cv.SQUAD_POS_7 == 2, '... tank, melee, TA partner again')
    check(J.swapJobSettings(p, 7, 13, 3) == true and p.cv.SQUAD_AI_7 == 20 and p.cv.SQUAD_POS_7 == 0, 'NIN -> WHM: the healer values again')
    check(J.swapJobSettings(p, 7, 3, 3) == false, 'the same job: nothing happens')
    J.clearJobSettings(p, 7)
    local left = 0
    for k, v in pairs(p.cv) do if k:find('_7', 1, true) and v ~= 0 then left = left + 1 end end
    check(left == 0, 'a deleted mate: every per-job value is cleared')
end

-- ================================================================= the editor
section('editor: below HP %, ecosystem, out of combat, -ga against the weakness')
local M = dofile(ADDON_DIR .. '/squad_editor.lua')
M.init({ now = function() return 100 end, queue_command = function() end })
local S = M._S
local function catalogFor(flags)
    local lines = run('catm 30 1' .. (flags and (' ' .. flags) or ''))
    local items, endF = {}, nil
    for _, l in ipairs(lines) do local ff = F(string.sub(l, 1, 150)); if ff[3] == 'end' then endF = ff else items[#items + 1] = ff end end
    return M.parse_catalog(items, endF)
end
do
    S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { live = true, subj = true, pchp = true, ecosys = true, gaweak = true } }
    local cat = catalogFor('jmfso')
    check(cat ~= nil and cat.conds.ENEMY_ECOSYSTEM ~= nil and cat.conds.ENEMY_ECOSYSTEM.kind == 'o' and cat.conds.OUT_OF_COMBAT ~= nil,
        'the catalog parses with the ecosystem kind (o)')

    -- (2026-12-03, DEV r52) with the Healer map server the editor asks "jmfsoh": the server lists IMMUNE_TO:i, and the
    -- editor must read the kind i (it said "an entry of the list was cut or changed (IMMUNE_TO:i)")
    local oldHealer = rawget(_G, 'SquadHealerEngine')
    SquadHealerEngine = function() return 1 end
    local catH, whyH = catalogFor('jmfsoh')
    check(catH ~= nil and catH.conds.IMMUNE_TO ~= nil and catH.conds.IMMUNE_TO.kind == 'i' and catH.conds.MAGIC_IMMUNE ~= nil,
        'the Healer catalog parses with the immunity kind (i): ' .. tostring(whyH))

    -- (2026-12-05, Discord Jaymz) "takes physical / magic damage": listed only with the map server that knows them
    -- (SquadDmgTakeEngine; a server without them does not list them, so the editor does not offer them)
    if catH ~= nil and catH.conds.PHYSICAL_TAKES == nil then
        local oldTake = rawget(_G, 'SquadDmgTakeEngine')
        SquadDmgTakeEngine = function() return 1 end
        local catT, whyT = catalogFor('jmfsoh')
        local serverHasThem = io.open(GAMBITS, 'rb'):read('*a'):find('PHYSICAL_TAKES', 1, true) ~= nil
        if serverHasThem then
            check(catT ~= nil and catT.conds.PHYSICAL_TAKES ~= nil and catT.conds.MAGIC_TAKES ~= nil,
                'with that map server the catalog lists PHYSICAL_TAKES / MAGIC_TAKES: ' .. tostring(whyT))
            local takeRow = { on = true, target = 'TARGET', cond = 'MAGIC_TAKES', kind = 'family', name = 'FIRE' }
            local tw = M.encode_rule(takeRow)
            check(problems(G.decodeRule(tw, 1)) == '' and M.check_draft({ name = 'X', job = 'BLM', rules = { takeRow } }, catT) == nil,
                'a "takes magic damage" rule passes both checks: ' .. tw)
        end
        SquadDmgTakeEngine = oldTake
        check(catH.conds.PHYSICAL_TAKES == nil, 'without it they are not listed')
    end
    SquadHealerEngine = oldHealer

    local hpRow = { on = true, target = 'SELF', cond = 'PARTY_COUNT', arg = 'AT_LEAST.3.HPLT40', kind = 'family', name = 'CURAGA' }
    check(M.encode_rule(hpRow) == '1,SELF,PARTY_COUNT,AT_LEAST.3.HPLT40,,,f,CURAGA,', 'the editor writes HPLT as the server reads it')
    check(M.check_draft({ name = 'X', job = 'WHM', rules = { hpRow } }, cat) == nil, 'and its check accepts it')
    check(has(M.count_text('PARTY_COUNT', 'AT_LEAST.3.HPLT40'), 'below 40% HP'), 'text: ' .. M.count_text('PARTY_COUNT', 'AT_LEAST.3.HPLT40'))
    check(M.count_problem('p', 'AT_LEAST.3.HPLT0') ~= nil and M.count_problem('p', 'AT_LEAST.3.HPLT99') == nil, 'HP 0 refused, 99 fine')

    local ecoRow = { on = true, target = 'SELF', cond = 'ENEMY_ECOSYSTEM', arg = 'UNDEAD', kind = 'family', name = 'BANISH' }
    local ew = M.encode_rule(ecoRow)
    check(ew == '1,SELF,ENEMY_ECOSYSTEM,UNDEAD,,,f,BANISH,', 'ecosystem row: ' .. ew)
    check(problems(G.decodeRule(ew, 1)) == '', 'the server accepts it')
    check(M.check_draft({ name = 'X', job = 'WHM', rules = { ecoRow } }, cat) == nil, 'the editor accepts it')
    check(M.count_text('ENEMY_ECOSYSTEM', 'UNDEAD') == 'Enemy is Undead', 'text: Enemy is Undead')

    local gaRow = { on = true, target = 'TARGET', cond = 'ALWAYS', kind = 'gaweak' }
    local gw = M.encode_rule(gaRow)
    check(gw == '1,TARGET,ALWAYS,,,,g,,', 'gaweak row: ' .. gw)
    check(problems(G.decodeRule(gw, 1)) == '' and M.check_draft({ name = 'X', job = 'BLM', rules = { gaRow } }, cat) == nil, 'valid both ends')
    check(M.kind_label('gaweak') == 'Best -ga nuke for its weakness', 'its label (0.4.9)')

    local oocRow = { on = true, target = 'PARTY', cond = 'NOT_STATUS', arg = 'PROTECT', cond2 = 'OUT_OF_COMBAT', kind = 'family', name = 'PROTECTRA' }
    check(problems(G.decodeRule(M.encode_rule(oocRow), 1)) == '' and M.check_draft({ name = 'X', job = 'WHM', rules = { oocRow } }, cat) == nil,
        'Protectra out of combat: valid both ends')

    check(has(M.TARGET_HELP.ENEMY_ADD, 'Provoke') and has(M.TARGET_HELP.ENEMY_ADD, '"Target" means the add'), 'the Add tooltip explains JAs and Target / Enemy')
end

-- ================================================================= Out of combat waits for the squad (source shape)
section('Out of combat waits while the squad comes out (Call all: the WHM first, then Protectra for everyone at once)')
do
    local gc = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_container.cpp') or ''
    local ooc = gc:match('case G_CONDITION::OUT_OF_COMBAT:(.-)continue;') or ''
    check(ooc:find('GetLocalVar("SQUAD_SETTLE_UNTIL") > nowSeconds()', 1, true) and ooc:find('!settling', 1, true),
        'OUT_OF_COMBAT is false while SQUAD_SETTLE_UNTIL (on you) is in the future')
    local sq = readAll(LUA_DIR .. '/squad.lua') or ''
    local call = sq:match('local function callMate%((.-)\nend\n') or ''
    local spawnAt = call:find('SpawnSquadMate(', 1, true)
    local settleAt = call:find("player:setLocalVar('SQUAD_SETTLE_UNTIL', os.time() + SQUAD_SETTLE_SECS)", 1, true)
    check(spawnAt and settleAt and settleAt > spawnAt, 'callMate pushes it on after each mate comes out')
    local gap = tonumber(sq:match('local CALL_GAP_MS = (%d+)')) or 0
    local settle = tonumber(sq:match('\nSQUAD_SETTLE_SECS = (%d+)')) or 0
    check(gap > 0 and settle * 1000 > gap + 1000, string.format('the wait (%d s) outlasts the gap between two calls (%d ms) with room', settle, gap))
end

-- ================================================================= single-target songs (source shape, not the C++ itself)
section('trust_controller.cpp: a song without an area goes to the member (pre-Abyssea Prelude, Etudes)')
do
    local tc = readAll(SERVER_ROOT .. '/src/map/ai/controllers/trust_controller.cpp') or ''
    check(tc:find('(validTargets & TARGET_ENEMY) == 0 && PSpell->getAOE() != SPELLAOE_NONE &&', 1, true) ~= nil,
        'songOnSelf needs an area: a single-target song is cast on the member the rule chose')
end

io.write(string.format('\n%d passed, %d failed\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
